"""Frames -> MP4 via ffmpeg (frames are kept either way)."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path


def encode(frames_dir: Path, out_mp4: Path, fps: int) -> bool:
    ff = shutil.which("ffmpeg")
    if not ff:
        return False
    cmd = [ff, "-y", "-loglevel", "error", "-framerate", str(fps), "-i", str(frames_dir / "frame_%06d.png"),
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-movflags", "+faststart", str(out_mp4)]
    return subprocess.run(cmd).returncode == 0 and out_mp4.is_file()
