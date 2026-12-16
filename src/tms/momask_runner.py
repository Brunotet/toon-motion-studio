"""Thin, defensive wrapper around MoMask's gen_t2m.py (text -> BVH)."""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path


class MotionError(RuntimeError):
    pass


def frames_for(duration_s: float) -> int:
    """MoMask works at 20 fps, lengths in multiples of 4, HumanML3D tops out at 196 frames."""
    n = int(round(duration_s * 20 / 4)) * 4
    return max(40, min(196, n))


def run(prompt: str, duration_s: float, repo_dir: str, gpu_id: int = -1,
        timeout_s: int = 900, prefer_ik: bool = False, tag: str = "tms") -> Path:
    repo = Path(repo_dir)
    script = repo / "gen_t2m.py"
    if not script.is_file():
        raise MotionError(f"MoMask not found at {repo} (run scripts/setup_momask.sh)")
    if not (repo / "checkpoints").is_dir():
        raise MotionError(f"MoMask checkpoints missing in {repo}/checkpoints (see scripts/setup_momask.sh)")
    prompt_file = repo / f"_tms_prompt_{tag}.txt"
    clean = " ".join(prompt.replace("#", " ").split())
    prompt_file.write_text(f"{clean}#{frames_for(duration_s)}\n", encoding="utf-8")
    started = time.time() - 1
    cmd = [sys.executable, "gen_t2m.py", "--gpu_id", str(gpu_id), "--ext", f"tms_{tag}",
           "--text_path", prompt_file.name]
    try:
        proc = subprocess.run(cmd, cwd=repo, capture_output=True, text=True, timeout=timeout_s)
    except subprocess.TimeoutExpired as e:
        raise MotionError(f"MoMask timed out after {timeout_s}s") from e
    finally:
        prompt_file.unlink(missing_ok=True)
    found = [p for p in repo.rglob("*.bvh") if p.stat().st_mtime >= started]
    if proc.returncode != 0 or not found:
        tail = (proc.stderr or proc.stdout or "")[-600:]
        raise MotionError(f"MoMask failed (exit {proc.returncode}); no BVH produced. Tail: {tail}")
    plain = [p for p in found if "_ik" not in p.name]
    ik = [p for p in found if "_ik" in p.name]
    pool = (ik or plain) if prefer_ik else (plain or ik)
    return max(pool, key=lambda p: p.stat().st_mtime)
