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
uploader = os.environ.get("AUTHOR", "Anonymous")
issue_number = os.environ.get("ISSUE_NUMBER", "0")
is_approved = os.environ.get("IS_APPROVED", "false").lower() == "true"

def set_status(status, msg):
    with open("bot_status.txt", "w", encoding="utf-8") as f:
        f.write(status)
    with open("bot_message.txt", "w", encoding="utf-8") as f:
        f.write(msg)

def fail(msg):
    set_status("FAILED", msg)
    print("ERROR:", msg)
    sys.exit(1)

def extract_section(title, text):
    pattern = rf"### {title}\s*\n\s*(.*?)(?=\n### |$)"
    match = re.search(pattern, text, re.DOTALL)
    val = match.group(1).strip() if match else None
    return None if not val or val == "_No response_" else val

name = extract_section("Sprite Name", issue_body)
artist = extract_section(r"Artist Name \(if different from you\)", issue_body) or uploader
tags_raw = extract_section("Tags", issue_body)
size_raw = extract_section(r"Monster Size \(if monster\)", issue_body)
keywords_raw = extract_section(r"Search Keywords / Custom Tags \(optional\)", issue_body)
image_section = extract_section(r"Upload PNG \(.*?\)", issue_body)
rights_section = extract_section(r"Rights & Free-Use Confirmation", issue_body)

if not rights_section or "- [x]" not in rights_section.lower():
    fail("You must check the Rights & Free-Use Confirmation box before submitting.")

if not name or not tags_raw or not image_section:
    fail("Missing required fields in the submission form.")

tags = [t.strip().lower() for t in tags_raw.split(",") if t.strip()]
monster_size = None
if "monster" in tags and size_raw and size_raw.lower() not in ("n/a", "none"):
    monster_size = size_raw.lower()

keywords = []
if keywords_raw:
    seen = set()
    for k in keywords_raw.split(","):
        cleaned = k.strip()
        if cleaned and cleaned.lower() not in seen and len(cleaned) <= 30:
            seen.add(cleaned.lower())
            keywords.append(cleaned)
    keywords = keywords[:15]

img_match = re.search(r'https://[^\s\)\"\'\>]+', image_section)
if not img_match:
    fail("No valid image URL found. Please drag and drop a PNG into the upload box.")
image_url = img_match.group(0)

headers = {'User-Agent': 'Mozilla/5.0'}
response = requests.get(image_url, headers=headers, timeout=15)
response.raise_for_status()

if len(response.content) > 512 * 1024:
    fail("File is larger than 500 KB.")

try:
    img = Image.open(BytesIO(response.content))
except Exception:
    fail("Could not read file as an image.")

if img.format != 'PNG':
    fail(f"File must be a PNG, got {img.format}.")

width, height = img.size
if width < 1 or height < 1 or width > 63 or height > 126:
    fail(f"Image dimensions {width}x{height} exceed Slice & Dice limits (max 63px wide x 126px tall).")

rgba = img.convert("RGBA")
raw_pixels = rgba.tobytes()
pixel_hash = hashlib.sha256(raw_pixels).hexdigest()

# Check deleted_hashes.json
deleted_path = "deleted_hashes.json"
deleted_list = []
if os.path.exists(deleted_path):
    with open(deleted_path, "r", encoding="utf-8") as f:
        try:
            deleted_list = json.load(f)
        except json.JSONDecodeError:
            deleted_list = []

deleted_match = next((d for d in deleted_list if d.get("hash") == pixel_hash), None)
if deleted_match and not is_approved:
    set_status(
        "NEEDS_APPROVAL",
        f"Hold on: this exact image matches a previously deleted sprite (**'{deleted_match.get('name', 'unknown')}'**).\n\n"
        f"Automatic publishing is blocked. A repository owner must review this and add the **`approved`** label to allow re-uploading."
    )
    print("Matched deleted hash; awaiting owner approval.")
    sys.exit(0)

if deleted_match and is_approved:
    deleted_list = [d for d in deleted_list if d.get("hash") != pixel_hash]
    with open(deleted_path, "w", encoding="utf-8") as f:
        json.dump(deleted_list, f, indent=2)

# Check duplicates in sprites.json
json_path = "sprites.json"
sprites = []
if os.path.exists(json_path):
    with open(json_path, "r", encoding="utf-8") as f:
        try:
            sprites = json.load(f)
        except json.JSONDecodeError:
            sprites = []

for existing in sprites:
    if existing.get("hash") == pixel_hash:
        fail(f"Duplicate sprite detected! This exact image already exists as **'{existing['name']}'** (`{existing['file']}`).")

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
    try:
        err_data = json.loads(proc.stdout)
        fail(err_data.get("error", "Failed to encode sprite string."))
    except Exception:
        fail(f"Encoder error: {proc.stderr or proc.stdout}")

enc = json.loads(proc.stdout)

os.makedirs("images", exist_ok=True)
clean_name = re.sub(r'[^a-zA-Z0-9_-]', '_', name.lower()).strip('_') or "sprite"
sprite_id = f"{clean_name}_{issue_number}"
save_path = f"images/{sprite_id}.png"

rgba.save(save_path, "PNG", optimize=True)

new_entry = {
    "id": sprite_id,
    "name": name,
    "artist": artist,
    "uploader": uploader,
    "tags": tags,
    "size": monster_size,
    "keywords": keywords,
    "file": save_path,
    "width": width,
    "height": height,
    "colors": enc["paletteSize"],
    "compression": enc["compression"],
    "code": enc["code"],
    "hash": pixel_hash
}

sprites.append(new_entry)

with open(json_path, "w", encoding="utf-8") as f:
    json.dump(sprites, f, indent=2)

set_status(
    "PUBLISHED",
    f"Sprite **{name}** (`{sprite_id}`, {width}x{height}, {enc['paletteSize']} colors, artist: **{artist}**, uploaded by: @{uploader}) published!\n\n"
    f"**Slice & Dice string:**\n```\n{enc['code']}\n```"
)
print(f"Published '{name}' ({sprite_id})!")