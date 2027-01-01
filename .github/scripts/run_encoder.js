const fs = require('fs');
const path = require('path');
const { encodeSliceDicePixels } = require(path.resolve(__dirname, '../../js/encoder.js'));

const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const pixels = Buffer.from(input.pixels, 'base64');

const levels = [0, 1, 2, 4, 6, 8, 10, 15];
let result = null;

for (const level of levels) {
  const attempt = encodeSliceDicePixels(pixels, input.width, input.height, level);
  if (attempt.ok) {
    result = attempt;
    break;
  }
}

if (!result) {
  console.log(JSON.stringify({ ok: false, error: 'Too many colors (exceeds 63 even at max compression).' }));
  process.exit(1);
}

console.log(JSON.stringify(result));