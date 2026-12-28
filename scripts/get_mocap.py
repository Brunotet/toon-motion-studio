#!/usr/bin/env python3
"""Download a CMU motion-capture clip, trim it, and register it as a motion library.

Data: CMU Graphics Lab Motion Capture Database (mocap.cs.cmu.edu), free to use;
BVH conversion by B. Hahne, mirrored at github.com/una-dinosauria/cmu-mocap.

  python scripts/get_mocap.py --clip 05_02 --start 2 --seconds 5 --tags dance --out output/mocap
"""
from __future__ import annotations

import argparse
import json
import urllib.request
from pathlib import Path

URL = ("https://raw.githubusercontent.com/una-dinosauria/cmu-mocap/"
       "09a07f54f3bbb58797325f009282d0b2048a2871/data/{subject:03d}/{clip}.bvh")


def trim(text: str, start_s: float, seconds: float) -> str:
    lines = text.splitlines()
    i = next(k for k, line in enumerate(lines) if line.strip().lower().startswith("frame time:"))
    dt = float(lines[i].split(":", 1)[1])
    data = [line for line in lines[i + 1:] if line.strip()]
    first = min(int(round(start_s / dt)), max(0, len(data) - 2))
    last = min(len(data), first + int(round(seconds / dt)) + 1)
    head = lines[:i - 1] + [f"Frames: {last - first}", lines[i]]
    return "\n".join(head + data[first:last]) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--clip", default="05_02", help="CMU subject_trial")
    ap.add_argument("--start", type=float, default=2.0)
    ap.add_argument("--seconds", type=float, default=5.0)
    ap.add_argument("--tags", nargs="+", default=["dance"])
    ap.add_argument("--out", default="output/mocap")
    args = ap.parse_args(argv)
    url = URL.format(subject=int(args.clip.split("_")[0]), clip=args.clip)
    with urllib.request.urlopen(url, timeout=120) as r:
        text = r.read().decode("utf-8", errors="replace")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    name = f"cmu_{args.clip}.bvh"
    (out / name).write_text(trim(text, args.start, args.seconds), encoding="utf-8")
    (out / "index.json").write_text(json.dumps([{"name": f"cmu_{args.clip}", "tags": args.tags, "file": name}]),
                                    encoding="utf-8")
    print(out / name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
