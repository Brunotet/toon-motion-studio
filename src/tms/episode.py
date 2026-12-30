"""Script in, finished video out: voice, lip sync, gestures, camera cuts, captions.

    python -m tms.episode script.txt --character presenter.vrm --out output/ep [--format short|long]

Script: plain sentences. Lines starting with # are ignored. Optional tags in front of a line:
[wave] [explain] [think] [point] [shrug] [present] [nod] [shake] [happy] [sad] [angry] [surprised]
[close] [medium] [left] [right]. Without tags, the director picks (your agent if JOJ_URL and
JOJ_API_KEY are set, otherwise built-in rules).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GESTURES = ("idle", "wave", "explain", "think", "point", "shrug", "present", "nod", "shake")
EMOTIONS = ("neutral", "happy", "sad", "angry", "surprised")
SHOTS = ("medium", "close", "left", "right")
CHOICES = (("gesture", GESTURES), ("emotion", EMOTIONS), ("shot", SHOTS))
FORMATS = {"short": (720, 1280, 1080, 1920), "long": (1280, 720, 1920, 1080)}
RULES_GESTURE = (
    (r"\b(hi|hello|hey|welcome|bye|goodbye|see you)\b", "wave"),
    (r"\b(what if|why|how come|wonder)\b", "think"),
    (r"\b(no|never|don't|cannot|can't|wrong)\b", "shake"),
    (r"\b(yes|exactly|agreed|true)\b", "nod"),
    (r"\b(first|second|third|remember|important|listen|rule|tip)\b", "point"),
    (r"\b(look|here is|here's|introducing|check)\b", "present"),
)
RULES_EMOTION = (
    (r"\b(wow|unbelievable|secret|shocking|suddenly)\b|\?!", "surprised"),
    (r"\b(sad|lost|sorry|unfortunately|died|alone|fail\w*)\b", "sad"),
    (r"\b(angry|hate|furious)\b", "angry"),
    (r"!|\b(happy|great|love|amazing|awesome|cool)\b", "happy"),
)


def parse_script(text: str) -> list:
    lines = []
    for raw in text.splitlines():
        raw = raw.strip()
        if not raw or raw.startswith("#"):
            continue
        tags = {}
        while True:
            match = re.match(r"\[(\w+)\]\s*", raw)
            if not match:
                break
            word = match.group(1).lower()
            for key, allowed in CHOICES:
                if word in allowed:
                    tags[key] = word
            raw = raw[match.end():]
        lines += [dict(tags, text=part) for part in re.split(r"(?<=[.!?])\s+", raw) if part]
    return lines


def auto_direct(lines: list) -> list:
    filler = ("explain", "idle", "present", "explain", "point", "idle")
    shots = ("medium", "close", "left", "medium", "close", "right")
    for n, line in enumerate(lines):
        low = line["text"].lower()
        if "gesture" not in line:
            found = next((g for p, g in RULES_GESTURE if re.search(p, low)), None)
            line["gesture"] = found or ("shrug" if low.endswith("?") else filler[n % len(filler)])
        line.setdefault("emotion", next((e for p, e in RULES_EMOTION if re.search(p, low)), "neutral"))
        line.setdefault("shot", shots[n % len(shots)])
    return lines


def agent_direct(lines: list, url: str, key: str) -> None:
    """Ask an OpenAI-style endpoint to direct; tags written in the script always win."""
    ask = ("You direct an animated presenter video. For each numbered sentence pick gesture from "
           f"{GESTURES}, emotion from {EMOTIONS}, shot from {SHOTS}. Reply with ONLY a JSON array, one object "
           'per sentence in order: {"gesture":"","emotion":"","shot":""}\n'
           + "\n".join(f"{i + 1}. {line['text']}" for i, line in enumerate(lines)))
    body = json.dumps({"model": "joj-3d", "messages": [{"role": "user", "content": ask}]}).encode()
    request = urllib.request.Request(url, data=body, headers={
        "Content-Type": "application/json", "Authorization": f"Bearer {key}", "x-api-key": key})
    with urllib.request.urlopen(request, timeout=300) as response:
        answer = json.load(response)["choices"][0]["message"]["content"]
    picks = json.loads(answer[answer.index("["):answer.rindex("]") + 1])
    for line, pick in zip(lines, picks):
        for name, allowed in CHOICES:
            value = str(pick.get(name, "")).lower()
            if name not in line and value in allowed:
                line[name] = value


def chunk_words(text: str, max_words: int = 4, max_chars: int = 22) -> list:
    chunks, current = [], []
    for word in text.split():
        if current and (len(current) >= max_words or len(" ".join(current + [word])) > max_chars):
            chunks.append(" ".join(current))
            current = []
        current.append(word)
    if current:
        chunks.append(" ".join(current))
    return chunks


def stamp(seconds: float) -> str:
    cs = int(round(seconds * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def captions(lines: list, width: int, height: int) -> str:
    margin = int(height * (0.2 if height > width else 0.07))
    size = int(min(width, height) * 0.07)
    head = ("[Script Info]\nScriptType: v4.00+\n"
            f"PlayResX: {width}\nPlayResY: {height}\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, Outline, Shadow, "
            "Alignment, MarginL, MarginR, MarginV\n"
            f"Style: Cap,DejaVu Sans,{size},&H00FFFFFF,&H00201420,&H00000000,1,7,0,2,60,60,{margin}\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Text\n")
    events = []
    for line in lines:
        chunks = chunk_words(line["text"])
        total = sum(len(c) for c in chunks) or 1
        at, span = line["speech_start"], line["speech_end"] - line["speech_start"]
        for chunk in chunks:
            length = span * len(chunk) / total
            clean = chunk.replace("{", "(").replace("}", ")")
            events.append(f"Dialogue: 0,{stamp(at)},{stamp(at + length)},Cap,{clean}")
            at += length
    return head + "\n".join(events) + "\n"


def synthesize(lines: list, wav: Path, voice: str, speed: float, models: Path):
    """Local Kokoro TTS (Apache 2.0). Fills each line's timing and writes the narration."""
    import numpy as np
    import soundfile as sf
    from kokoro_onnx import Kokoro

    tts = Kokoro(str(models / "kokoro-v1.0.onnx"), str(models / "voices-v1.0.bin"))
    rate, cursor = 24000, 0.4
    parts = [np.zeros(int(rate * cursor), dtype="float32")]
    for line in lines:
        samples, rate = tts.create(line["text"], voice=voice, speed=speed, lang="en-us")
        line["speech_start"] = cursor
        cursor += len(samples) / rate
        line["speech_end"] = cursor
        parts += [samples.astype("float32"), np.zeros(int(rate * 0.28), dtype="float32")]
        cursor += 0.28
    parts.append(np.zeros(int(rate * 0.6), dtype="float32"))
    audio = np.concatenate(parts)
    sf.write(str(wav), audio, rate)
    for i, line in enumerate(lines):
        line["start"] = 0.0 if i == 0 else line["speech_start"] - 0.12
        line["end"] = lines[i + 1]["speech_start"] - 0.12 if i + 1 < len(lines) else len(audio) / rate
    return audio, rate


def mouth_track(audio, rate: int, fps: int, lines: list, frames: int):
    """Per frame: how open the mouth is (loudness) and which vowel shape (from the words)."""
    import numpy as np

    hop = rate / fps
    rms = np.zeros(frames)
    for i in range(frames):
        chunk = audio[int(i * hop):int((i + 1) * hop)]
        if len(chunk):
            rms[i] = np.sqrt(np.mean(np.square(chunk)))
    loud = rms[rms > 0.005]
    peak = float(np.percentile(loud, 90)) if len(loud) else 1.0
    mouth = [round(float(v), 3) for v in np.clip((rms - 0.006) / peak, 0, 1)]
    vowels = []
    for i in range(frames):
        t = i / fps
        line = next((x for x in lines if x["speech_start"] <= t < x["speech_end"]), None)
        seq = [c for c in line["text"].lower() if c in "aeiou"] if line else []
        if not seq:
            vowels.append("a")
            continue
        share = (t - line["speech_start"]) / (line["speech_end"] - line["speech_start"])
        vowels.append(seq[min(len(seq) - 1, int(share * len(seq)))])
    return mouth, vowels


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("script")
    ap.add_argument("--character", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--format", choices=sorted(FORMATS), default="short")
    ap.add_argument("--voice", default="am_michael")
    ap.add_argument("--speed", type=float, default=1.05)
    ap.add_argument("--fps", type=int, default=12)
    ap.add_argument("--models", default="models")
    args = ap.parse_args(argv)

    lines = parse_script(Path(args.script).read_text(encoding="utf-8"))
    if not lines:
        raise SystemExit("the script has no sentences")
    url, key = os.environ.get("JOJ_URL"), os.environ.get("JOJ_API_KEY")
    if url and key:
        try:
            agent_direct(lines, url, key)
            print("director: agent")
        except Exception as e:  # noqa: BLE001 - never lose a video because the director is down
            print(f"director: agent failed ({type(e).__name__}), using rules")
    auto_direct(lines)

    out = Path(args.out).resolve()
    (out / "frames").mkdir(parents=True, exist_ok=True)
    audio, rate = synthesize(lines, out / "narration.wav", args.voice, args.speed, Path(args.models))
    render_w, render_h, video_w, video_h = FORMATS[args.format]
    frames = int(len(audio) / rate * args.fps)
    mouth, vowels = mouth_track(audio, rate, args.fps, lines, frames)
    job = {"fps": args.fps, "width": render_w, "height": render_h, "frames": frames,
           "character": str(Path(args.character).resolve()), "frames_dir": str(out / "frames"),
           "lines": lines, "mouth": mouth, "vowel": vowels}
    (out / "job.json").write_text(json.dumps(job), encoding="utf-8")
    (out / "captions.ass").write_text(captions(lines, video_w, video_h), encoding="utf-8")

    python = os.environ.get("BLENDER_PYTHON", sys.executable)
    with open(out / "render.log", "w", encoding="utf-8") as log:
        result = subprocess.run([python, str(ROOT / "blender" / "actor.py"), "--job", str(out / "job.json")],
                                stdout=log, stderr=subprocess.STDOUT)
    if result.returncode:
        print((out / "render.log").read_text(errors="replace")[-3000:])
        raise SystemExit("render failed")
    subprocess.run([
        "ffmpeg", "-loglevel", "error", "-y", "-framerate", str(args.fps), "-i", "frames/frame_%05d.png",
        "-i", "narration.wav", "-vf", f"scale={video_w}:{video_h}:flags=lanczos,ass=captions.ass",
        "-af", "loudnorm=I=-14:TP=-1.5", "-ar", "48000", "-c:v", "libx264", "-crf", "19", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "-shortest", "episode.mp4"], cwd=out, check=True)
    print(out / "episode.mp4")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
