#!/usr/bin/env python3
"""Pick frames at chosen camera azimuths, stitch them into one small indexed PNG and print it as base64.

  python scripts/showcase.py output/showcase [--views 0,90,180,270]

The base64 block lets CI logs carry the picture (between B64BEGIN / B64END markers) so a render can be
inspected without downloading artifacts. Writes <out>/sheet.png and prints its sha256.
"""
import argparse
import base64
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path


def eased_azimuth(shot: dict, i: int) -> float:
    n = shot["frames"]
    u = i / (n - 1) if n > 1 else 0.0
    ue = u * u * (3 - 2 * u)
    cam = shot["camera"]
    return cam["start_angle_deg"] + cam.get("sweep_deg", 0.0) * ue


def pick_frames(job: dict, views: list) -> list:
    """Return global frame numbers whose camera azimuth is closest to each requested view angle."""
    shot = job["timeline"][0]
    az = [eased_azimuth(shot, i) for i in range(shot["frames"])]
    picks = []
    for v in views:
        best = min(range(len(az)), key=lambda i: abs(((az[i] - v + 180.0) % 360.0) - 180.0))
        picks.append(shot["start_frame"] + best)
    return picks


def build_sheet(frames: list, out_png: Path, colors: int = 20) -> None:
    ff = shutil.which("ffmpeg")
    if not ff:
        raise SystemExit("ffmpeg not found")
    n = len(frames)
    cmd = [ff, "-y", "-loglevel", "error"]
    for f in frames:
        cmd += ["-i", str(f)]
    inputs = "".join(f"[{i}]" for i in range(n))
    graph = (f"{inputs}hstack=inputs={n},split[a][b];[a]palettegen=max_colors={colors}[p];"
             f"[b][p]paletteuse=dither=none")
    cmd += ["-filter_complex", graph, "-frames:v", "1", "-compression_level", "9", str(out_png)]
    subprocess.run(cmd, check=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--views", default="0,90,180,270")
    ap.add_argument("--name", default="sheet")
    args = ap.parse_args(argv)
    out = Path(args.out)
    job = json.loads((out / "job.json").read_text())
    views = [float(v) for v in args.views.split(",")]
    picks = pick_frames(job, views)
    files = [out / "frames" / f"frame_{g:06d}.png" for g in picks]
    missing = [str(f) for f in files if not f.is_file()]
    if missing:
        raise SystemExit(f"missing frames: {missing}")
    sheet = out / "sheet.png"
    build_sheet(files, sheet)
    data = sheet.read_bytes()
    print(f"frames {picks} for views {views}")
    print(f"sheet {args.name}: {len(data)} bytes sha256 {hashlib.sha256(data).hexdigest()}")
    print(f"B64BEGIN {args.name}")
    b64 = base64.b64encode(data).decode()
    for i in range(0, len(b64), 300):
        print("B64 " + b64[i:i + 300])
    print(f"B64END {args.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
