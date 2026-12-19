#!/usr/bin/env python3
"""Print a few rendered frames as ASCII art so a render can be judged from CI logs.

  python scripts/ascii_preview.py output/ci [--cols 64]

Legend: . background   , ground   B body colour   A accent colour   S skin   # dark outline   o other
Pure standard library (own tiny PNG decoder for 8-bit RGB/RGBA, non-interlaced).
"""
import json
import struct
import sys
import zlib
from pathlib import Path

PALETTE = {  # default style colours (sRGB); toon shading only darkens them, so compare by hue
    ".": (0xfb, 0xe9, 0xd0), ",": (0xd9, 0xc3, 0xa5), "B": (0xe8, 0x60, 0x7a),
    "A": (0x3d, 0x4f, 0x8f), "S": (0xf2, 0xc6, 0xa0),
}


def read_png(path):
    data = Path(path).read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    pos, idat, width = 8, b"", 0
    while pos < len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + length]
        if kind == b"IHDR":
            width, height, depth, ctype, _, _, interlace = struct.unpack(">IIBBBBB", body)
            if depth != 8 or ctype not in (2, 6) or interlace:
                raise ValueError(f"unsupported PNG (depth={depth}, type={ctype}, interlace={interlace})")
            bpp = 3 if ctype == 2 else 4
        elif kind == b"IDAT":
            idat += body
        pos += 12 + length
    raw = zlib.decompress(idat)
    stride = width * bpp
    rows, prev = [], bytearray(stride)
    for y in range(height):
        f = raw[y * (stride + 1)]
        line = bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if f == 1:
                line[i] = (line[i] + a) & 255
            elif f == 2:
                line[i] = (line[i] + b) & 255
            elif f == 3:
                line[i] = (line[i] + (a + b) // 2) & 255
            elif f == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pr) & 255
        rows.append(line)
        prev = line
    return width, height, bpp, rows


def _norm(rgb):
    m = max(rgb) or 1
    return tuple(v / m for v in rgb)


def classify(rgb):
    lum = (0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2])
    if lum < 38:
        return "#"
    n = _norm(rgb)
    best, score = "o", 0.09
    for ch, pal in PALETTE.items():
        d = sum((a - b) ** 2 for a, b in zip(n, _norm(pal)))
        if d < score:
            best, score = ch, d
    return best


def ascii_frame(path, cols=64):
    width, height, bpp, rows = read_png(path)
    bw = max(1, width // cols)
    bh = bw * 2
    out = []
    for y0 in range(0, height - bh + 1, bh):
        line = []
        for x0 in range(0, width - bw + 1, bw):
            votes = {}
            for y in range(y0, y0 + bh, max(1, bh // 3)):
                for x in range(x0, x0 + bw, max(1, bw // 3)):
                    px = rows[y][x * bpp:x * bpp + 3]
                    ch = classify(tuple(px))
                    votes[ch] = votes.get(ch, 0) + 1
            line.append(max(votes, key=votes.get))
        out.append("".join(line))
    return out


def main(argv):
    out = Path(argv[1])
    cols = int(argv[argv.index("--cols") + 1]) if "--cols" in argv else 64
    job = json.loads((out / "job.json").read_text())
    names = [f"frame_{s['start_frame'] + i:06d}.png" for s in job["timeline"] for i in range(s["frames"])]
    picks = sorted({0, len(names) // 3, 2 * len(names) // 3, len(names) - 1})
    for idx in picks:
        print(f"--- {names[idx]} ({idx + 1}/{len(names)}) ---")
        print("\n".join(ascii_frame(out / "frames" / names[idx], cols)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
