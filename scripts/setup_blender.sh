#!/usr/bin/env bash
# Make Blender available: pip `bpy` on Python 3.11, otherwise a portable Blender under third_party/.
set -euo pipefail
cd "$(dirname "$0")/.."

if command -v apt-get >/dev/null 2>&1 && [ "$(id -u)" = "0" ]; then
  apt-get update -qq >/dev/null 2>&1 || true
  apt-get install -y -qq libxi6 libxxf86vm1 libxfixes3 libxrender1 libgl1 libsm6 libxkbcommon0 libegl1 \
    libxext6 xz-utils ffmpeg >/dev/null 2>&1 || echo "warning: apt packages not installed (continuing)"
fi

if python3 -c "import bpy" >/dev/null 2>&1; then
  echo "bpy already importable"; exit 0
fi
if ls third_party/blender*/blender >/dev/null 2>&1; then
  echo "portable Blender already present"; exit 0
fi

PYV="$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
if [ "$PYV" = "3.11" ]; then
  echo "Python 3.11: trying pip bpy"
  if pip install --quiet "bpy==4.5.3" && python3 -c "import bpy; print('bpy', bpy.app.version_string)"; then
    exit 0
  fi
  echo "pip bpy failed, falling back to portable Blender"
fi

VER="${BLENDER_VERSION:-4.5.3}"
MAJOR="${VER%.*}"
URL="${BLENDER_URL:-https://download.blender.org/release/Blender${MAJOR}/blender-${VER}-linux-x64.tar.xz}"
echo "Downloading portable Blender from $URL"
mkdir -p third_party && cd third_party
curl -fL --retry 3 --retry-delay 5 "$URL" -o blender.tar.xz
tar -xf blender.tar.xz
rm -f blender.tar.xz
BIN="$(ls -d blender*/blender | head -n1)"
"$BIN" -b --version | head -n1
echo "OK: $BIN"
