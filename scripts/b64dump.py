#!/usr/bin/env python3
"""Print a small file as base64 between markers so CI logs can carry it: b64dump.py FILE [NAME]"""
import base64
import hashlib
import sys
from pathlib import Path


def main(argv):
    path = Path(argv[1])
    name = argv[2] if len(argv) > 2 else path.stem
    data = path.read_bytes()
    print(f"file {name}: {len(data)} bytes sha256 {hashlib.sha256(data).hexdigest()}")
    print(f"B64BEGIN {name}")
    b = base64.b64encode(data).decode()
    for i in range(0, len(b), 300):
        print("B64 " + b[i:i + 300])
    print(f"B64END {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
