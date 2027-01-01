import os
import re
import json
import requests
from PIL import Image
from io import BytesIO

issue_body = os.environ.get("ISSUE_BODY", "")
author = os.environ.get("AUTHOR", "Anonymous")
issue_number = os.environ.get("ISSUE_NUMBER", "0")

def extract_section(title, text):
    pattern = rf"### {title}\s*\n\s*(.*?)(?=\n### |$)"
    match = re.search(pattern, text, re.DOTALL)
    return match.group(1).strip() if match else None

name = extract_section("Sprite Name", issue_body)
tags_raw = extract_section("Tags", issue_body)
image_section = extract_section("Upload PNG \\(64x64 max\\)", issue_body)

if not name or not tags_raw or not image_section or tags_raw == "_No response_":
    raise ValueError("Missing required fields in the issue.")

tags = [t.strip().lower() for t in tags_raw.split(",") if t.strip()]

# Extract image URL from GitHub markdown or HTML img tag
img_match = re.search(r'https://[^\s\)\"\'\>]+', image_section)
if not img_match:
    raise ValueError("No valid image URL found in submission.")
image_url = img_match.group(0)

# Download and validate the PNG
headers = {'User-Agent': 'Mozilla/5.0'}
response = requests.get(image_url, headers=headers)
response.raise_for_status()

img = Image.open(BytesIO(response.content))

if img.format != 'PNG':
    raise ValueError(f"File must be a PNG, got {img.format}.")

width, height = img.size
if width > 64 or height > 64:
    raise ValueError(f"Image too large! Maximum is 64x64, yours was {width}x{height}.")

# Save image into images/ folder
os.makedirs("images", exist_ok=True)
clean_name = re.sub(r'[^a-zA-Z0-9_-]', '_', name.lower()).strip('_') or "sprite"
file_name = f"{clean_name}_{issue_number}.png"
save_path = f"images/{file_name}"

img.save(save_path, "PNG")

# Update sprites.json
json_path = "sprites.json"
sprites = []
if os.path.exists(json_path):
    with open(json_path, "r") as f:
        try:
            sprites = json.load(f)
        except json.JSONDecodeError:
            sprites = []

new_entry = {
    "name": name,
    "tags": tags,
    "author": author,
    "file": save_path,
    "width": width,
    "height": height
}

sprites.append(new_entry)

with open(json_path, "w") as f:
    json.dump(sprites, f, indent=2)

print(f"Successfully processed '{name}' ({width}x{height}) by {author}!")