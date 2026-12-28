"""Config loading: JSON file deep-merged over defaults."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

DEFAULTS = {
    "render": {"engine": "CYCLES", "width": 960, "height": 540, "samples": 8,
               "fps": 24, "start_frame": None, "end_frame": None},
    "character": {"source": "mannequin", "path": None, "height_m": 1.7,
                  "facing_yaw_deg": 0.0, "mapping_file": None},
    "motion": {"backends": ["library", "momask", "builtin"], "library_dir": "motion_library",
               "min_score": 1, "momask_dir": "third_party/momask-codes", "momask_gpu_id": -1,
               "momask_timeout_s": 900, "prefer_ik": False, "fit": "loop", "cache_dir": "output/motion_cache"},
    "planner": {"backend": "rules", "model_path": None, "url": "http://127.0.0.1:8000/v1/chat/completions",
                "model": "local", "n_ctx": 8192, "n_gpu_layers": -1, "retries": 2, "api_key": None},
    "limits": {"max_total_s": 120, "max_shots": 40},
    "camera": {"follow": True},
    "light_dir": [0.4, -0.6, 0.7],
    "attempts": 3,
}


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config(path=None, overrides: dict | None = None) -> dict:
    cfg = copy.deepcopy(DEFAULTS)
    if path:
        p = Path(path)
        if not p.is_file():
            raise FileNotFoundError(f"config not found: {p}")
        try:
            cfg = _merge(cfg, json.loads(p.read_text(encoding="utf-8")))
        except json.JSONDecodeError as e:
            raise ValueError(f"config {p} is not valid JSON: {e}") from e
    if overrides:
        cfg = _merge(cfg, overrides)
    planner = cfg.get("planner", {})
    for key in ("url", "api_key"):      # "url_env"/"api_key_env" keep private endpoints out of the repo
        name = planner.get(key + "_env")
        if name and os.environ.get(name):
            planner[key] = os.environ[name]
    return cfg
