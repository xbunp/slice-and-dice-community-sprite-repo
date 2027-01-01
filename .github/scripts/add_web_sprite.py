import os
import re
import sys
import json
import base64
import hashlib
import subprocess
from PIL import Image
from io import BytesIO

Image.MAX_IMAGE_PIXELS = 10_000_000

raw_payload = os.environ.get("WEB_PAYLOAD", "")
if not raw_payload:
    print("No WEB_PAYLOAD provided.")
    sys.exit(1)

payload = json.loads(raw_payload)
name = str(payload.get("name", "")).strip()
uploader = str(payload.get("uploader", "Community")).strip() or "Community"
artist = str(payload.get("artist", "")).strip() or uploader
tags = payload.get("tags", [])
size = payload.get("size")
keywords = payload.get("keywords", [])
image_b64 = payload.get("imageBase64", "")

if not name or not tags or not image_b64:
    print("Missing required fields in web payload.")
    sys.exit(1)

try:
    img_bytes = base64.b64decode(image_b64)
except Exception:
    print("Invalid base64 image.")
    sys.exit(1)

if len(img_bytes) > 512 * 1024:
    print("Image exceeds 500 KB.")
    sys.exit(1)

try:
    img = Image.open(BytesIO(img_bytes))
except Exception:
    print("Not a valid image.")
    sys.exit(1)

if img.format != "PNG":
    print(f"Expected PNG, got {img.format}.")
    sys.exit(1)

width, height = img.size
if width < 1 or height < 1 or width > 63 or height > 126:
    print(f"Dimensions {width}x{height} out of bounds (max 63x126).")
    sys.exit(1)

rgba = img.convert("RGBA")
raw_pixels = rgba.tobytes()
pixel_hash = hashlib.sha256(raw_pixels).hexdigest()

# Block previously deleted images from auto-uploading via web
deleted_path = "deleted_hashes.json"
if os.path.exists(deleted_path):
    with open(deleted_path, "r", encoding="utf-8") as f:
        try:
            deleted_list = json.load(f)
        except json.JSONDecodeError:
            deleted_list = []
    if any(d.get("hash") == pixel_hash for d in deleted_list):
        print("Skipped: matches a previously deleted sprite (requires GitHub Issue + owner approval).")
        sys.exit(0)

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
        print(f"Duplicate sprite skipped (matches {existing.get('name')}).")
        sys.exit(0)

enc_input = json.dumps({
    "width": width,
    "height": height,
    "pixels": base64.b64encode(raw_pixels).decode("ascii")
})

proc = subprocess.run(
    ["node", ".github/scripts/run_encoder.js"],
    input=enc_input,
    text=True,
    capture_output=True
)

if proc.returncode != 0:
    print("Encoding failed:", proc.stderr or proc.stdout)
    sys.exit(1)

enc = json.loads(proc.stdout)

os.makedirs("images", exist_ok=True)
clean_name = re.sub(r'[^a-zA-Z0-9_-]', '_', name.lower()).strip('_') or "sprite"
sprite_id = f"{clean_name}_{pixel_hash[:6]}"
save_path = f"images/{sprite_id}.png"

rgba.save(save_path, "PNG", optimize=True)

monster_size = size.lower() if (isinstance(size, str) and "monster" in tags) else None
clean_keywords = [str(k).strip() for k in (keywords or []) if str(k).strip()][:15]

new_entry = {
    "id": sprite_id,
    "name": name,
    "artist": artist,
    "uploader": uploader,
    "tags": [str(t).lower() for t in tags],
    "size": monster_size,
    "keywords": clean_keywords,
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

print(f"Published web sprite '{name}' ({sprite_id}) artist='{artist}' uploader='{uploader}'!")