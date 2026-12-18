#!/usr/bin/env python3
"""CI sanity check: every expected frame exists, is non-trivial, and the animation actually changes."""
import hashlib
import json
import sys
from pathlib import Path

out = Path(sys.argv[1])
job = json.loads((out / "job.json").read_text())
frames = out / "frames"
names = [f"frame_{s['start_frame'] + i:06d}.png" for s in job["timeline"] for i in range(s["frames"])]
missing = [n for n in names if not (frames / n).is_file()]
if missing:
    sys.exit(f"FAIL: {len(missing)} missing frames, first: {missing[:3]}")
small = [n for n in names if (frames / n).stat().st_size < 600]
if small:
    sys.exit(f"FAIL: suspiciously small frames: {small[:3]}")
digests = {hashlib.sha1((frames / n).read_bytes()).hexdigest() for n in names}
if len(digests) < max(2, len(names) // 4):
    sys.exit(f"FAIL: only {len(digests)} distinct frames out of {len(names)} (nothing moves?)")
print(f"OK: {len(names)} frames, {len(digests)} distinct")
