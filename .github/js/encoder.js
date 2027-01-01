// JS Encoder Code by Thunder: https://codepen.io/zivujrxn-the-builder/pen/dPoqYva

const SD_FORMAT = '0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ%=';

function findUnusedChar(data) {
  for (let i = 0; i < SD_FORMAT.length; i++) {
    const ch = SD_FORMAT[i];
    if (!data.includes(ch)) {
      return ch;
    }
  }
  return null;
}

function compressV3(data) {
  const encodingParts = [];
  for (let repLen = 2; repLen <= 6; repLen++) {
    for (let attempt = 0; attempt < 64; attempt++) {
      const map = new Map();
      for (let stringIndex = 0; stringIndex < data.length - repLen; stringIndex++) {
        const part = data.substring(stringIndex, stringIndex + repLen);
        map.set(part, (map.get(part) || 0) + 1);
      }
      if (map.size === 0) continue;
      const val = [...map.entries()].reduce((a, e) => (e[1] > a[1] ? e : a));
      const charsRemoved = val[1] * (repLen - 1) - 2 - repLen;
      if (charsRemoved <= 0) break;
      const unusedChar = findUnusedChar(data);
      if (unusedChar == null) break;
      data = data.replaceAll(val[0], unusedChar);
      encodingParts.push(unusedChar + val[0]);
    }
  }

  let result = '3' + SD_FORMAT[encodingParts.length];
  for (let i = 0; i < encodingParts.length; i++) {
    result += (encodingParts[i].length - 1) + encodingParts[i];
  }
  result += data;
  return result;
}

function closeEnough(a, b, compressionFactor) {
  if (a === b) return true;
  if (a === '000' || b === '000') return false;
  let diff = 0;
  for (let i = 0; i < 3; i++) {
    diff += Math.pow(
      Math.abs(SD_FORMAT.indexOf(a[i]) - SD_FORMAT.indexOf(b[i])),
      2
    );
  }
  return Math.sqrt(diff) <= compressionFactor * 4;
}

function getColStr(pixels, i, palette, compressionFactor) {
  const ratio = 4;
  const r = pixels[i] / ratio;
  const g = pixels[i + 1] / ratio;
  const b = pixels[i + 2] / ratio;
  const a = pixels[i + 3];
  if (a < 12) {
    return '000';
  }
  const colStr =
    SD_FORMAT[Math.floor(r)] +
    SD_FORMAT[Math.floor(g)] +
    SD_FORMAT[Math.floor(b)];

  for (let j = 0; j < palette.length; j++) {
    if (closeEnough(palette[j], colStr, compressionFactor)) {
      return palette[j];
    }
  }
  return colStr;
}

function getString(sameCol, paletteIndex, paletteSize, posBits, paletteBits, extraVals) {
  const baseMax = Math.pow(2, posBits);
  const ev = paletteIndex >= extraVals.length ? 0 : extraVals[paletteIndex];
  const extraBitValue = Math.pow(2, posBits);
  const extraBitsMax = extraBitValue * ev;
  const actualMax = baseMax + extraBitsMax;

  let result = '!';
  const advance = Math.min(sameCol, actualMax);

  if (advance <= baseMax) {
    const charIndex = (paletteIndex << posBits) + (advance - 1);
    sameCol -= advance;
    result = SD_FORMAT[charIndex];
  } else {
    const actualAdvance = Math.min(advance, actualMax);
    sameCol -= actualAdvance;
    const ebv = Math.floor(actualAdvance / extraBitValue);
    const ebvn = ebv * extraBitValue;
    const rightBits = actualAdvance - ebvn - 1;
    let leftBits = paletteIndex << posBits;
    if (ebvn > 0) {
      let extraOffset = 0;
      for (let i = 0; i < paletteIndex; i++) {
        extraOffset += extraVals[i];
      }
      leftBits = (paletteSize - 1 + ebv + extraOffset) << posBits;
    }
    const charIndex = leftBits + rightBits;
    result = SD_FORMAT[charIndex];
  }

  if (sameCol > 0) {
    return result + getString(sameCol, paletteIndex, paletteSize, posBits, paletteBits, extraVals);
  }
  return result;
}

function encodeSliceDicePixels(pixels, width, height, compressionFactor = 0) {
  if (width < 1 || width > 63 || height < 1 || height > 126) {
    return { ok: false, error: `Dimensions ${width}x${height} exceed Slice & Dice limits (max 63x126).` };
  }

  const palette = [];
  const colCnt = {};

  for (let i = 0; i < pixels.length; i += 4) {
    const colStr = getColStr(pixels, i, palette, compressionFactor);
    if (!palette.includes(colStr)) {
      palette.push(colStr);
      colCnt[colStr] = 1;
      if (palette.length > 63) {
        return { ok: false, error: 'Palette exceeds 63 colors.' };
      }
    } else {
      colCnt[colStr]++;
    }
  }

  palette.sort((a, b) => colCnt[b] - colCnt[a]);

  const paletteBits = Math.ceil(Math.log(palette.length) / Math.log(2));
  const extraPaletteSlots = Math.pow(2, paletteBits) - palette.length;
  const extraBits = [];
  let epsc = extraPaletteSlots;
  while (epsc > 0) {
    const half = Math.round(epsc / 2);
    extraBits.push(half);
    epsc -= half;
  }

  const posBits = 6 - paletteBits;
  let currentCol = -1;
  let sameCol = 0;
  let dataString = '';

  for (let i = 0; i < pixels.length; i += 4) {
    const colStr = getColStr(pixels, i, palette, compressionFactor);
    if (currentCol === -1) {
      currentCol = colStr;
    } else if (currentCol !== colStr) {
      dataString += getString(sameCol, palette.indexOf(currentCol), palette.length, posBits, paletteBits, extraBits);
      sameCol = 0;
    }
    currentCol = colStr;
    sameCol++;

    if (i === pixels.length - 4) {
      dataString += getString(sameCol, palette.indexOf(currentCol), palette.length, posBits, paletteBits, extraBits);
    }
  }

  let finalData = '2' + SD_FORMAT[width] + SD_FORMAT[palette.length] + palette.join('') + dataString;
  const compressed = compressV3(finalData);
  if (compressed.length < finalData.length) {
    finalData = compressed;
  }

  return {
    ok: true,
    code: finalData,
    paletteSize: palette.length,
    compression: compressionFactor
  };
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = { encodeSliceDicePixels };
}