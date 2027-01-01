import os
import re
import sys
import json
import base64
import hashlib
import subprocess
import requests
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
new_tags_raw = extract_section(r"New Tags \(optional\)", issue_body)
new_size_raw = extract_section(r"New Monster Size \(optional\)", issue_body)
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
    # Support matching by id or file name for older entries
    if item.get("id") == sprite_id or item.get("file") == f"images/{sprite_id}.png":
        target_idx = idx
        break

if target_idx is None:
    fail(f"Could not find any sprite with ID `{sprite_id}`.")

target = sprites[target_idx]
original_author = target.get("author", "")

if actor != original_author and actor != repo_owner:
    fail(f"Permission denied: only the original author (`@{original_author}`) or repo owner can modify `{sprite_id}`.")

if action == "delete":
    file_path = target.get("file")
    if file_path and os.path.exists(file_path):
        os.remove(file_path)
    sprites.pop(target_idx)
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(sprites, f, indent=2)
    with open("bot_message.txt", "w", encoding="utf-8") as f:
        f.write(f"Sprite `{sprite_id}` (**{target.get('name')}**) has been deleted.")
    sys.exit(0)

# Otherwise: UPDATE
if new_name:
    target["name"] = new_name

if new_tags_raw:
    target["tags"] = [t.strip().lower() for t in new_tags_raw.split(",") if t.strip()]

if new_size_raw and new_size_raw.lower() != "keep current":
    if new_size_raw.lower() == "none" or "monster" not in target.get("tags", []):
        target["size"] = None
    else:
        target["size"] = new_size_raw.lower()
elif "monster" not in target.get("tags", []):
    target["size"] = None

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