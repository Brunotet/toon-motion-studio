"""Script -> shot plan. LLM planner with strict validation, retries and a rule-based fallback.

The pipeline never fails because the LLM misbehaves: after `retries` bad answers
(or if no LLM is configured) the deterministic rules planner takes over.
"""
from __future__ import annotations

import json
import re
import urllib.request
from typing import Any, Callable

from .schema import Plan, PlanError, validate_plan

SYSTEM_PROMPT = """You are a motion director for a 3D toon animation tool.
Turn the user's script into a shot list. Reply with ONE JSON object and nothing else.

Schema:
{"title": str, "fps": 24,
 "shots": [{"motion": str, "duration_s": number 1-10,
            "camera": {"mode": "orbit"|"static"|"dolly_in"|"dolly_out",
                       "start_angle_deg": number, "sweep_deg": number,
                       "distance": 3-8, "height": 0.5-3}}]}

Rules:
- "motion" describes ONLY what the body does, in the style "a person walks forward slowly".
  Plain physical movement, one action per shot, under 20 words. No camera words, no names.
- start_angle_deg: 0 = front view, 90 = character's left side, 180 = back, 270 = right side.
- Use orbit for reveals and dances, static for dialogue-like beats, dolly_in for emphasis.
- Total duration under 60 seconds unless the script clearly needs more.

Example output:
{"title":"Greeting","fps":24,"shots":[
 {"motion":"a person waves with the right hand","duration_s":3,"camera":{"mode":"static","start_angle_deg":0,"distance":4}},
 {"motion":"a person dances energetically swinging both arms","duration_s":5,"camera":{"mode":"orbit","start_angle_deg":0,"sweep_deg":180,"distance":5}}]}
"""


def extract_json(text: str) -> Any:
    """Pull the first balanced JSON object/array out of an LLM answer."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S | re.I)
    text = re.sub(r"<think>.*\Z", "", text, flags=re.S | re.I)   # unclosed think block
    text = re.sub(r"```(?:json)?", "", text)
    start = next((i for i, ch in enumerate(text) if ch in "{["), None)
    if start is None:
        raise ValueError("no JSON found in LLM output")
    depth, in_str, esc = 0, False, False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "{[":
            depth += 1
        elif ch in "}]":
            depth -= 1
            if depth == 0:
                return json.loads(text[start:i + 1])
    raise ValueError("unterminated JSON in LLM output")


_CAMERA_CYCLE = [
    {"mode": "orbit", "start_angle_deg": 0, "sweep_deg": 120, "distance": 4.8},
    {"mode": "static", "start_angle_deg": 0, "distance": 4.2},
    {"mode": "dolly_in", "start_angle_deg": 30, "distance": 6.0},
    {"mode": "static", "start_angle_deg": 90, "distance": 4.5},
    {"mode": "orbit", "start_angle_deg": 180, "sweep_deg": -150, "distance": 5.0},
]


_LEAD = re.compile(r"^(?:(?:and\s+)?then|next|finally|suddenly|after that|meanwhile)\b[,\s]*", re.I)
_SUBJECT = re.compile(r"^(?:he|she|they|it|i|we|the character|the person|the hero|the girl|the boy|the man|the woman)\b\s*", re.I)
_CAMERA_SENTENCE = re.compile(r"^(?:the\s+)?camera\b", re.I)


def _motion_from_sentence(sentence: str) -> str:
    s = sentence.strip().rstrip(".!? ")
    s = _LEAD.sub("", s)
    s = _SUBJECT.sub("", s).strip()
    s = s or sentence.strip().rstrip(".!? ")
    if re.match(r"^(a|an|the)\s", s, re.I):
        return s
    return "a person " + s[0].lower() + s[1:]


def rules_plan(script: str, fps: int = 24) -> dict:
    """Deterministic planner: one shot per sentence, cycling camera presets."""
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+|\n+", script) if p.strip()]
    if not parts:
        raise PlanError(["script is empty"])
    action = [p for p in parts if not _CAMERA_SENTENCE.match(p)]
    parts = action or parts          # camera-only sentences are skipped unless nothing else is left
    shots = []
    for i, sentence in enumerate(parts):
        words = len(sentence.split())
        shots.append({"motion": _motion_from_sentence(sentence),
                      "duration_s": min(8.0, max(2.5, 1.5 + 0.4 * words)),
                      "camera": dict(_CAMERA_CYCLE[i % len(_CAMERA_CYCLE)])})
    return {"title": parts[0][:60], "fps": fps, "shots": shots}


class OpenAICompatBackend:
    """Any OpenAI-compatible /chat/completions endpoint (llama-cpp-python server, Ollama, vLLM...)."""

    def __init__(self, url: str, model: str = "local", api_key: str | None = None, timeout: int = 300):
        self.url, self.model, self.api_key, self.timeout = url, model, api_key, timeout

    def chat(self, messages: list) -> str:
        body = json.dumps({"model": self.model, "messages": messages, "temperature": 0.2,
                           "max_tokens": 1500}).encode()
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        req = urllib.request.Request(self.url, body, headers)
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return json.loads(r.read())["choices"][0]["message"]["content"]


class LlamaCppBackend:
    """In-process GGUF model through llama-cpp-python (e.g. the Qwen3.5 4B Q4_K_M file)."""

    def __init__(self, model_path: str, n_ctx: int = 8192, n_gpu_layers: int = -1):
        from llama_cpp import Llama  # lazy import: optional dependency
        self.llm = Llama(model_path=model_path, n_ctx=n_ctx, n_gpu_layers=n_gpu_layers, verbose=False)

    def chat(self, messages: list) -> str:
        out = self.llm.create_chat_completion(messages=messages, temperature=0.2, max_tokens=1500)
        return out["choices"][0]["message"]["content"]


def build_backend(cfg: dict):
    p = cfg.get("planner", {})
    kind = p.get("backend", "rules")
    if kind == "rules":
        return None
    if kind == "llama_cpp":
        if not p.get("model_path"):
            raise ValueError("planner.model_path is required for backend 'llama_cpp'")
        return LlamaCppBackend(p["model_path"], p.get("n_ctx", 8192), p.get("n_gpu_layers", -1))
    if kind == "openai":
        return OpenAICompatBackend(p["url"], p.get("model", "local"), p.get("api_key"))
    raise ValueError(f"unknown planner backend {kind!r}")


def make_plan(script: str, backend=None, *, fps: int = 24, retries: int = 2,
              max_total_s: float = 120.0, max_shots: int = 40,
              log: Callable[[str], None] = lambda m: None) -> Plan:
    script = (script or "").strip()
    if not script:
        raise PlanError(["script is empty"])
    limits = dict(max_total_s=max_total_s, max_shots=max_shots, default_fps=fps)
    if backend is not None:
        messages = [{"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": script[:6000]}]
        for attempt in range(retries + 1):
            try:
                raw = backend.chat(messages)
                plan = validate_plan(extract_json(raw), **limits)
                log(f"LLM plan accepted on attempt {attempt + 1}")
                return plan
            except Exception as e:  # noqa: BLE001 - any backend/parse/validation error -> retry
                log(f"LLM plan attempt {attempt + 1} failed: {e}")
                messages.append({"role": "user",
                                 "content": f"Your reply was invalid ({e}). Reply with ONLY the JSON object."})
        log("falling back to rules planner")
    plan = validate_plan(rules_plan(script, fps), **limits)
    return plan
