#!/usr/bin/env python3
"""Fetch a rigged character into characters/ (binary assets stay out of git).

  python scripts/fetch_character.py --preset anime
  python scripts/fetch_character.py --url https://example.com/Hero.glb
  python scripts/fetch_character.py --url https://example.com/pack.zip --pick Regular
  python scripts/fetch_character.py --from-dir /kaggle/input/my-characters --pick Superhero

The last line printed is the character path, ready for:  python -m tms run --character <path>
Only direct file links work. Mixamo (Adobe login) and itch.io (click-through) cannot be scripted:
download those once by hand, then upload them as a private Kaggle Dataset and use --from-dir.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "characters"
EXTS = (".glb", ".gltf", ".fbx", ".vrm")
MAX_MB = 400
PRESETS = {
    "anime": {
        "url": "https://raw.githubusercontent.com/pixiv/three-vrm/d381848d37a6342b9e4b0c1dc94a91e0d0b95648/packages/three-vrm/examples/models/VRM1_Constraint_Twist_Sample.vrm",
        "file": "AnimeSample.vrm",
        "credit": "VRM1 Constraint Twist Sample (c) pixiv Inc., VRM Public License 1.0, via the three-vrm examples.",
        "note": "Anime character. Check its VRM licence terms before publishing videos.",
    },
    "cesium_man": {
        "url": "https://raw.githubusercontent.com/KhronosGroup/glTF-Sample-Assets/main/Models/CesiumMan/glTF-Binary/CesiumMan.glb",
        "file": "CesiumMan.glb",
        "credit": "CesiumMan (c) 2017 Cesium, CC BY 4.0 (with trademark limitations): keep this credit if you publish.",
        "note": "Plain test rig. Good for proving the pipeline, not for looks.",
    },
    "robot": {
        "url": "https://raw.githubusercontent.com/mrdoob/three.js/dev/examples/models/gltf/RobotExpressive/RobotExpressive.glb",
        "file": "RobotExpressive.glb",
        "credit": "RobotExpressive by Tomas Laulhe (modifications by Don McCurdy), CC0 1.0, via the three.js examples.",
        "note": "Cartoon robot, CC0. Small and stylised: a good toon candidate.",
    },
    "xbot": {
        "url": "https://raw.githubusercontent.com/mrdoob/three.js/dev/examples/models/gltf/Xbot.glb",
        "file": "Xbot.glb",
        "credit": "Xbot: Mixamo (Adobe) character, fetched from the three.js examples. Check Mixamo's terms before redistributing.",
        "note": "Mixamo-rigged humanoid robot. Check Mixamo's terms before publishing it.",
    },
}


def die(msg: str):
    print(f"ERROR: {msg}", file=sys.stderr)
    raise SystemExit(2)


def validate(path: Path) -> None:
    ext = path.suffix.lower()
    head = path.read_bytes()[:32]
    if ext in (".glb", ".vrm") and head[:4] != b"glTF":
        die(f"{path.name} is not a valid binary glTF (bad header; maybe an HTML error page was saved)")
    if ext == ".fbx" and not (head.startswith(b"Kaydara FBX Binary") or head.lstrip().startswith(b"; FBX")):
        die(f"{path.name} is not a valid FBX file")
    if ext == ".gltf":
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            die(f"{path.name} is not valid glTF JSON: {e}")


def download(url: str, dest: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (toon-motion-studio)"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r, open(dest, "wb") as f:
            total = 0
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_MB * (1 << 20):
                    die(f"download larger than {MAX_MB} MB, aborting")
                f.write(chunk)
    except Exception as e:  # noqa: BLE001
        die(f"download failed: {e}")


def candidates(folder: Path) -> list:
    found = [p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in EXTS
             and "__MACOSX" not in p.parts and not p.name.startswith(".")]
    return sorted(found, key=lambda p: (EXTS.index(p.suffix.lower()), len(p.name), p.name))


def choose(files: list, pick: str | None) -> Path:
    if not files:
        die("no .glb/.gltf/.fbx/.vrm file found")
    if pick:
        hit = [p for p in files if pick.lower() in p.name.lower() or pick.lower() in str(p.parent).lower()]
        if not hit:
            die(f"nothing matches --pick {pick!r}. Available: " + ", ".join(p.name for p in files[:30]))
        return hit[0]
    if len(files) > 1:
        print("several characters found, using the first (use --pick to choose):", file=sys.stderr)
        for p in files[:20]:
            print("  -", p.name, file=sys.stderr)
    return files[0]


def safe_extract(zpath: Path, dest: Path) -> None:
    with zipfile.ZipFile(zpath) as z:
        for name in z.namelist():
            target = (dest / name).resolve()
            if not str(target).startswith(str(dest.resolve())):
                die(f"unsafe path in zip: {name}")
        z.extractall(dest)


def install(src: Path, credit: str | None) -> Path:
    OUT.mkdir(exist_ok=True)
    final = OUT / src.name
    shutil.copyfile(src, final)
    validate(final)
    if src.suffix.lower() == ".gltf":
        print("note: .gltf may reference external textures; prefer .glb", file=sys.stderr)
    if credit:
        with open(OUT / "ATTRIBUTION.txt", "a", encoding="utf-8") as f:
            f.write(credit + "\n")
    return final


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--preset", choices=sorted(PRESETS))
    g.add_argument("--url")
    g.add_argument("--from-dir")
    ap.add_argument("--pick", help="substring of the file/folder name when an archive has many characters")
    args = ap.parse_args(argv)

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        credit = None
        if args.preset:
            p = PRESETS[args.preset]
            credit = p["credit"]
            print(p["note"], file=sys.stderr)
            dl = tmp / p["file"]
            download(p["url"], dl)
            final = install(dl, credit)
        elif args.url:
            name = Path(args.url.split("?")[0]).name or "download"
            dl = tmp / name
            download(args.url, dl)
            if dl.suffix.lower() == ".zip" or zipfile.is_zipfile(dl):
                ex = tmp / "x"
                ex.mkdir()
                safe_extract(dl, ex)
                final = install(choose(candidates(ex), args.pick), None)
            else:
                final = install(dl, None)
        else:
            d = Path(args.from_dir)
            if not d.is_dir():
                die(f"--from-dir {d} is not a directory")
            zips = list(d.rglob("*.zip"))
            files = candidates(d)
            if zips:                      # archives are searched too, not only loose files
                ex = tmp / "x"
                ex.mkdir()
                for z in zips:
                    safe_extract(z, ex)
                files = files + candidates(ex)
            final = install(choose(files, args.pick), None)
    print(final)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
