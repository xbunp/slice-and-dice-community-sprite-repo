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
author = os.environ.get("AUTHOR", "Anonymous")
issue_number = os.environ.get("ISSUE_NUMBER", "0")

def fail(msg):
    with open("bot_message.txt", "w", encoding="utf-8") as f:
        f.write(msg)
    print("ERROR:", msg)
    sys.exit(1)

def extract_section(title, text):
    pattern = rf"### {title}\s*\n\s*(.*?)(?=\n### |$)"
    match = re.search(pattern, text, re.DOTALL)
    return match.group(1).strip() if match else None

name = extract_section("Sprite Name", issue_body)
tags_raw = extract_section("Tags", issue_body)
size_raw = extract_section(r"Monster Size \(if monster\)", issue_body)
image_section = extract_section(r"Upload PNG \(.*?\)", issue_body)

if not name or not tags_raw or not image_section or tags_raw == "_No response_":
    fail("Missing required fields in the submission form.")

tags = [t.strip().lower() for t in tags_raw.split(",") if t.strip()]
monster_size = None
if "monster" in tags and size_raw and size_raw.lower() not in ("n/a", "none", "_no response_"):
    monster_size = size_raw.lower()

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
    "tags": tags,
    "size": monster_size,
    "author": author,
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

with open("bot_message.txt", "w", encoding="utf-8") as f:
    f.write(
        f"Sprite **{name}** (`{sprite_id}`, {width}x{height}, {enc['paletteSize']} colors) published!\n\n"
        f"**Slice & Dice string:**\n```\n{enc['code']}\n```"
    )

print(f"Published '{name}' ({sprite_id}) by {author}!")