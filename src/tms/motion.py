"""Motion resolution: prompt -> BVH clip, trying backends in order with caching."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import momask_runner, synth_bvh

STOP = {"a", "an", "the", "person", "someone", "and", "with", "his", "her", "their", "of", "to",
        "in", "on", "while", "then", "is", "are", "who", "it", "up", "down"}
BUILTIN_KEYWORDS = {
    "wave": ("wave", "waves", "waving", "hello", "greet", "greets", "hi", "goodbye"),
    "dance": ("dance", "dances", "dancing", "twerk", "twerks", "groove", "party", "sway", "swing", "swings"),
    "walk": ("walk", "walks", "walking", "stroll", "march", "step", "steps", "run", "runs", "jog"),
    "idle": ("stand", "stands", "idle", "wait", "waits", "breathe", "still"),
}


class ClipError(RuntimeError):
    pass


@dataclass
class MotionClip:
    path: str
    src_fps: float
    frames: int
    source: str
    prompt: str


def bvh_info(path) -> tuple:
    """Return (frames, fps) from a BVH header; raise ClipError if the file is unusable."""
    frames, ft = None, None
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                s = line.strip()
                if s.startswith("Frames:"):
                    frames = int(s.split(":", 1)[1])
                elif s.lower().startswith("frame time:"):
                    ft = float(s.split(":", 1)[1])
                    break
    except (OSError, ValueError) as e:
        raise ClipError(f"cannot read BVH {path}: {e}") from e
    if not frames or frames < 2 or not ft or ft <= 0:
        raise ClipError(f"BVH {path} has no valid Frames/Frame Time header")
    return frames, 1.0 / ft


def _stem(word: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)]
    return word


def _tokens(text: str) -> set:
    return {_stem(t) for t in re.findall(r"[a-z]+", text.lower()) if t not in STOP and len(t) > 1}


def _library_lookup(prompt: str, lib_dir: Path, min_score: int):
    index = lib_dir / "index.json"
    if not index.is_file():
        raise ClipError(f"no library index at {index}")
    items = json.loads(index.read_text(encoding="utf-8"))
    want = _tokens(prompt)
    best, best_score = None, 0
    for it in items:
        have = _tokens(" ".join(it.get("tags", [])) + " " + it.get("name", ""))
        score = len(want & have)
        f = lib_dir / it.get("file", "")
        if score > best_score and f.is_file():
            best, best_score = f, score
    if best is None or best_score < min_score:
        raise ClipError("no library match")
    return best


def _builtin_kind(prompt: str) -> str:
    want = _tokens(prompt)
    best, score = "idle", 0
    for kind, words in BUILTIN_KEYWORDS.items():
        s = len(want & {_stem(w) for w in words})
        if s > score:
            best, score = kind, s
    return best


def resolve(prompt: str, cfg: dict, duration_s: float, root: Path,
            log: Callable[[str], None] = lambda m: None) -> MotionClip:
    mc = cfg["motion"]
    cache = Path(mc["cache_dir"])
    cache = cache if cache.is_absolute() else root / cache
    cache.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(json.dumps([prompt, round(duration_s, 1), mc["backends"],
                                   mc.get("prefer_ik")]).encode()).hexdigest()[:16]
    cached = cache / f"{key}.bvh"
    meta = cache / f"{key}.json"
    if cached.is_file() and meta.is_file():
        try:
            frames, fps = bvh_info(cached)
            return MotionClip(str(cached), fps, frames, json.loads(meta.read_text())["source"], prompt)
        except (ClipError, ValueError, KeyError):
            cached.unlink(missing_ok=True)

    errors = []
    for backend in mc["backends"] + ["builtin"]:      # builtin is always the last resort
        try:
            if backend == "library":
                lib = Path(mc["library_dir"])
                lib = lib if lib.is_absolute() else root / lib
                src = _library_lookup(prompt, lib, mc.get("min_score", 1))
                shutil.copyfile(src, cached)
            elif backend == "momask":
                md = Path(mc["momask_dir"])
                md = md if md.is_absolute() else root / md
                src = momask_runner.run(prompt, duration_s, str(md), mc.get("momask_gpu_id", -1),
                                        mc.get("momask_timeout_s", 900), mc.get("prefer_ik", False), tag=key[:8])
                shutil.copyfile(src, cached)
            elif backend == "builtin":
                synth_bvh.generate(_builtin_kind(prompt), cached, seconds=max(2.0, min(duration_s, 8.0)))
            else:
                raise ClipError(f"unknown motion backend {backend!r}")
            frames, fps = bvh_info(cached)
            meta.write_text(json.dumps({"source": backend, "prompt": prompt}))
            log(f"motion '{prompt[:50]}' <- {backend}")
            return MotionClip(str(cached), fps, frames, backend, prompt)
        except Exception as e:  # noqa: BLE001 - fall through to next backend
            errors.append(f"{backend}: {e}")
            cached.unlink(missing_ok=True)
            log(f"motion backend {backend} failed: {e}")
    raise ClipError("all motion backends failed: " + " | ".join(errors))
