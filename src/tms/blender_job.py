"""Locate Blender (pip `bpy` or a blender executable) and run the render job robustly."""
from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable

SCRIPT = Path(__file__).resolve().parents[2] / "blender" / "render_scene.py"


class RenderError(RuntimeError):
    pass


def find_runner(root: Path):
    """Return ('bpy'|'exe', command_prefix) or None."""
    env = os.environ.get("TMS_BLENDER")
    if env and Path(env).is_file():
        return "exe", [env, "-b", "-noaudio", "--python"]
    exe = shutil.which("blender")
    if exe:
        return "exe", [exe, "-b", "-noaudio", "--python"]
    for cand in sorted((root / "third_party").glob("blender*/blender")):
        if cand.is_file():
            return "exe", [str(cand), "-b", "-noaudio", "--python"]
    if importlib.util.find_spec("bpy") is not None:
        return "bpy", [sys.executable]
    return None


def expected_frames(job: dict) -> list:
    lo = job["render"].get("start_frame")
    hi = job["render"].get("end_frame")
    names = []
    for shot in job["timeline"]:
        for i in range(shot["frames"]):
            g = shot["start_frame"] + i
            if (lo is not None and g < lo) or (hi is not None and g > hi):
                continue
            names.append(f"frame_{g:06d}.png")
    return names


def missing_frames(job: dict, frames_dir: Path) -> list:
    out = []
    for n in expected_frames(job):
        p = frames_dir / n
        if not p.is_file() or p.stat().st_size == 0:
            out.append(n)
    return out


def run_render(job_path: Path, job: dict, root: Path, frames_dir: Path, attempts: int = 3,
               log: Callable[[str], None] = print) -> None:
    runner = find_runner(root)
    if runner is None:
        raise RenderError("Blender not found. Run scripts/setup_blender.sh (installs bpy or a portable "
                          "Blender), or set TMS_BLENDER=/path/to/blender.")
    kind, prefix = runner
    if kind == "bpy":
        cmd = prefix + [str(SCRIPT), "--job", str(job_path)]
    else:
        cmd = prefix + [str(SCRIPT), "--", "--job", str(job_path)]
    log_file = job_path.parent / "render.log"
    for attempt in range(1, attempts + 1):
        todo = missing_frames(job, frames_dir)
        if not todo:
            return
        log(f"render attempt {attempt}/{attempts}: {len(todo)} frame(s) to go ({kind})")
        with open(log_file, "a", encoding="utf-8") as lf:
            lf.write(f"\n=== attempt {attempt} ===\n")
            lf.flush()
            proc = subprocess.run(cmd, stdout=lf, stderr=subprocess.STDOUT, text=True)
        log(f"  blender exited with code {proc.returncode}")
    left = missing_frames(job, frames_dir)
    if left:
        tail = log_file.read_text(encoding="utf-8", errors="replace")[-1500:]
        raise RenderError(f"{len(left)} frame(s) still missing after {attempts} attempts. "
                          f"See {log_file}. Tail:\n{tail}")
