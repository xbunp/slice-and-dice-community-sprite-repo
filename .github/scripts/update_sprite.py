import os
import re
import sys
import json
import base64
import hashlib
import subprocess
import requests
from datetime import datetime, timezone
from PIL import Image
from io import BytesIO

Image.MAX_IMAGE_PIXELS = 10_000_000

issue_body = os.environ.get("ISSUE_BODY", "")
actor = os.environ.get("AUTHOR", "")
repo_owner = os.environ.get("REPO_OWNER", "")

def fail(msg):
    with open("bot_message.txt", "w", encoding="utf-8") as f:
        f.write(msg)
    print("ERROR:", msg)
    sys.exit(1)

def extract_section(title, text):
    pattern = rf"### {title}\s*\n\s*(.*?)(?=\n### |$)"
    match = re.search(pattern, text, re.DOTALL)
    val = match.group(1).strip() if match else None
    return None if not val or val == "_No response_" else val

sprite_id = extract_section("Sprite ID", issue_body)
action = extract_section("Action", issue_body)
new_name = extract_section(r"New Sprite Name \(optional\)", issue_body)
new_artist = extract_section(r"New Artist Name \(optional\)", issue_body)
new_tags_raw = extract_section(r"New Tags \(optional\)", issue_body)
new_size_raw = extract_section(r"New Monster Size \(optional\)", issue_body)
new_keywords_raw = extract_section(r"New Search Keywords \(optional\)", issue_body)
new_image_section = extract_section(r"New PNG \(optional\)", issue_body)

if not sprite_id or not action:
    fail("Missing Sprite ID or Action.")

json_path = "sprites.json"
if not os.path.exists(json_path):
    fail("sprites.json does not exist yet.")

with open(json_path, "r", encoding="utf-8") as f:
    sprites = json.load(f)

target_idx = None
for idx, item in enumerate(sprites):
    if item.get("id") == sprite_id or item.get("file") == f"images/{sprite_id}.png":
        target_idx = idx
        break

if target_idx is None:
    fail(f"Could not find any sprite with ID `{sprite_id}`.")

target = sprites[target_idx]
original_uploader = target.get("uploader") or target.get("author", "")

if actor != original_uploader and actor != repo_owner:
    fail(f"Permission denied: only the original uploader (`@{original_uploader}`) or repo owner can modify `{sprite_id}`.")

if action == "delete":
    file_path = target.get("file")
    pixel_hash = target.get("hash")

    # Compute hash from file if older entry didn't have one
    if not pixel_hash and file_path and os.path.exists(file_path):
        with Image.open(file_path) as old_img:
            pixel_hash = hashlib.sha256(old_img.convert("RGBA").tobytes()).hexdigest()

    if pixel_hash:
        deleted_path = "deleted_hashes.json"
        deleted_list = []
        if os.path.exists(deleted_path):
            with open(deleted_path, "r", encoding="utf-8") as f:
                try:
                    deleted_list = json.load(f)
                except json.JSONDecodeError:
                    deleted_list = []
        if not any(d.get("hash") == pixel_hash for d in deleted_list):
            deleted_list.append({
                "hash": pixel_hash,
                "name": target.get("name", sprite_id),
                "deletedBy": actor,
                "deletedAt": datetime.now(timezone.utc).isoformat()
            })
            with open(deleted_path, "w", encoding="utf-8") as f:
                json.dump(deleted_list, f, indent=2)

    if file_path and os.path.exists(file_path):
        os.remove(file_path)
    sprites.pop(target_idx)
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(sprites, f, indent=2)
    with open("bot_message.txt", "w", encoding="utf-8") as f:
        f.write(f"Sprite `{sprite_id}` (**{target.get('name')}**) has been deleted and its image hash was added to `deleted_hashes.json`.")
    sys.exit(0)

if new_name:
    target["name"] = new_name

if new_artist:
    target["artist"] = new_artist

if new_tags_raw:
    target["tags"] = [t.strip().lower() for t in new_tags_raw.split(",") if t.strip()]

if new_size_raw and new_size_raw.lower() != "keep current":
    if new_size_raw.lower() in ("remove size", "n/a", "none") or "monster" not in target.get("tags", []):
        target["size"] = None
    else:
        target["size"] = new_size_raw.lower()
elif "monster" not in target.get("tags", []):
    target["size"] = None

if new_keywords_raw is not None:
    seen = set()
    kw = []
    for k in new_keywords_raw.split(","):
        cleaned = k.strip()
        if cleaned and cleaned.lower() not in seen and len(cleaned) <= 30:
            seen.add(cleaned.lower())
            kw.append(cleaned)
    target["keywords"] = kw[:15]

if new_image_section:
    img_match = re.search(r'https://[^\s\)\"\'\>]+', new_image_section)
    if not img_match:
        fail("No valid image URL found in the New PNG field.")
    headers = {'User-Agent': 'Mozilla/5.0'}
    response = requests.get(img_match.group(0), headers=headers, timeout=15)
    response.raise_for_status()
    if len(response.content) > 512 * 1024:
        fail("File is larger than 500 KB.")
    img = Image.open(BytesIO(response.content))
    if img.format != 'PNG':
        fail(f"File must be a PNG, got {img.format}.")
    width, height = img.size
    if width < 1 or height < 1 or width > 63 or height > 126:
        fail(f"Image dimensions {width}x{height} exceed Slice & Dice limits (max 63x126).")

    rgba = img.convert("RGBA")
    raw_pixels = rgba.tobytes()
    pixel_hash = hashlib.sha256(raw_pixels).hexdigest()

    deleted_path = "deleted_hashes.json"
    if os.path.exists(deleted_path) and actor != repo_owner:
        with open(deleted_path, "r", encoding="utf-8") as f:
            try:
                deleted_list = json.load(f)
            except json.JSONDecodeError:
                deleted_list = []
        if any(d.get("hash") == pixel_hash for d in deleted_list):
            fail("This replacement image matches a previously deleted sprite. Contact the repo owner to allow it.")

    for idx, other in enumerate(sprites):
        if idx != target_idx and other.get("hash") == pixel_hash:
            fail(f"Duplicate sprite detected! Matches existing sprite **'{other['name']}'**.")

    payload = json.dumps({
        "width": width,
        "height": height,
        "pixels": base64.b64encode(raw_pixels).decode("ascii")
    })
    proc = subprocess.run(
        ["node", ".github/scripts/run_encoder.js"],
        input=payload,
        text=True,
        capture_output=True
    )
    if proc.returncode != 0:
        fail("Too many colors or invalid dimensions for Slice & Dice encoding.")

    enc = json.loads(proc.stdout)
    rgba.save(target["file"], "PNG", optimize=True)
    target["width"] = width
    target["height"] = height
    target["colors"] = enc["paletteSize"]
    target["compression"] = enc["compression"]
    target["code"] = enc["code"]
    target["hash"] = pixel_hash

with open(json_path, "w", encoding="utf-8") as f:
    json.dump(sprites, f, indent=2)

with open("bot_message.txt", "w", encoding="utf-8") as f:
    f.write(f"Sprite `{sprite_id}` (**{target['name']}**) has been updated!")