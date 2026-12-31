"""Story script in, animated film out: scenes, characters, props, camera, narrator, captions.

    python -m tms.story run script.txt --out output/story            # everything on one machine
    python -m tms.story fetch | plan script.txt --out DIR | assemble --out DIR    # or in stages

The director turns the script into a screenplay: your agent when JOJ_URL and JOJ_API_KEY are
set, a saved screenplay with --screenplay, otherwise simple built-in rules.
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

from tms import episode

ROOT = Path(__file__).resolve().parents[2]
LOOKS = ("rogue", "rogue_hooded", "barbarian", "knight", "mage")
COSTUMES = ("none", "girl", "turban", "crown")
SETS = ("road", "house_outside", "house_inside", "palace")
MOODS = ("day", "evening", "night")
MARKS = ("far_left", "left", "center", "right", "far_right", "front", "back", "door",
         "stairs_bottom", "stairs_top", "roof")
ACTIONS = ("idle", "walk", "run", "sneak", "climb", "grab", "give", "wave", "cheer", "talk",
           "think", "fall", "lie", "kick", "bow")
SHOTS = ("wide", "medium", "close", "follow", "orbit", "low", "high")
HOUSE = ("house_outside", "house_inside")
PLACED = ("straw_doll", "soap")          # set up somewhere and left there
FORMATS = {"long": (960, 540, 1920, 1080), "short": (540, 960, 1080, 1920)}
PACKS = {"adventurers": "KayKit-Character-Pack-Adventures-1.0", "dungeon": "KayKit-Dungeon-Remastered-1.0"}


def sentences(text: str) -> list:
    text = " ".join(x.strip() for x in text.splitlines() if x.strip() and not x.startswith("#"))
    out = []
    for sentence in re.split(r"(?<=[.!?;])\s+", text):
        current = ""
        for part in re.split(r"(?<=,)\s+", sentence):
            if current and len(current) + len(part) > 95:
                out.append(current)
                current = part
            else:
                current = (current + " " + part).strip()
        if current:
            out.append(current)
    return out


def director_prompt(lines: list) -> str:
    schema = ('{"cast":[{"id","look","costume"}],"scenes":[{"set","mood","beats":[{"say":[sentence numbers],'
              '"cast":[{"id","at","to","do","costume"}],"props":[{"item","with","at","state"}],"shot","focus"}]}]}')
    return (f"You are the director of a 3D animated story. Reply with ONLY one JSON object.\nSchema: {schema}\n"
            f"look: {LOOKS}. costume: {COSTUMES}. set: {SETS}. mood: {MOODS}.\nat/to: {MARKS}.\ndo: {ACTIONS}.\n"
            "item: chicken, loot, soap, straw_doll, door, or any everyday object. with: cast id holding it. "
            f"state for door: closed, open, broken.\nshot: {SHOTS}. focus: a cast id.\nRules: every sentence number "
            "appears exactly once, in order. New beat whenever the action changes. List every visible character "
            "in each beat. The first cast member is the hero. A straw_doll resembles the hero. Show what "
            "happens, cinematically.\nSTORY:\n" + "\n".join(f"{i + 1}. {s}" for i, s in enumerate(lines)))


def ask_agent(lines: list, url: str, key: str) -> dict:
    body = json.dumps({"model": "joj-3d", "messages": [{"role": "user", "content": director_prompt(lines)}]}).encode()
    request = urllib.request.Request(url, data=body, headers={
        "Content-Type": "application/json", "Authorization": f"Bearer {key}", "x-api-key": key})
    with urllib.request.urlopen(request, timeout=600) as response:
        answer = json.load(response)["choices"][0]["message"]["content"]
    return json.loads(answer[answer.index("{"):answer.rindex("}") + 1])


def rules_play(lines: list) -> dict:
    """Last resort when no director is reachable: one beat per sentence, guessed from keywords."""
    verbs = (("fell|slipped", "fall"), ("ran|fled", "run"), ("climbed", "climb"), ("snatched|took", "grab"),
             ("kicked", "kick"), ("went|walked|way|came", "walk"))
    scenes = []
    for n, line in enumerate(lines, 1):
        low = line.lower()
        place = ("house_inside" if re.search("stairs|inside|maid", low) else
                 "house_outside" if re.search("roof|door|house", low) else
                 "palace" if re.search("palace|king|throne", low) else "road")
        do = next((a for p, a in verbs if re.search(p, low)), "idle")
        actors = [{"id": "hero", "do": do, "at": "left", "to": "center" if do in ("walk", "run") else "left"}]
        if re.search(r"\b(robbers?|they|them)\b", low):
            actors += [{"id": f"other{i}", "do": do, "at": "right"} for i in (1, 2, 3)]
        beat = {"say": [n], "cast": actors, "props": [], "shot": ("wide", "medium", "follow")[n % 3], "focus": "hero"}
        if scenes and scenes[-1]["set"] == place:
            scenes[-1]["beats"].append(beat)
        else:
            scenes.append({"set": place, "mood": "day", "beats": [beat]})
    return {"cast": [{"id": "hero", "look": "rogue"}], "scenes": scenes}


def _one(value, allowed, default):
    value = str(value or "").lower().strip()
    return value if value in allowed else default


def repair(play: dict, count: int) -> dict:
    """Make any director's answer safe to stage: known words only, every sentence once, in order."""
    cast, scenes, high = {}, [], 0
    for c in play.get("cast") or []:
        cid = str(c.get("id") or "").strip()
        if cid:
            cast[cid] = {"id": cid, "look": _one(c.get("look"), LOOKS, "rogue"),
                         "costume": _one(c.get("costume"), COSTUMES, "none")}
    for scene in play.get("scenes") or []:
        beats = []
        for beat in scene.get("beats") or []:
            say = []
            for n in beat.get("say") or []:
                if str(n).isdigit() and high < int(n) <= count:
                    high = int(n)
                    say.append(high)
            actors = []
            for a in beat.get("cast") or []:
                cid = str(a.get("id") or "").strip()
                if not cid or any(x["id"] == cid for x in actors):
                    continue
                cast.setdefault(cid, {"id": cid, "look": "rogue", "costume": "none"})
                actors.append({"id": cid, "at": _one(a.get("at"), MARKS, None), "to": _one(a.get("to"), MARKS, None),
                               "do": _one(a.get("do"), ACTIONS, "idle"),
                               "costume": _one(a.get("costume"), COSTUMES, None)})
            props = [{"item": str(p["item"]).lower().strip(), "with": str(p.get("with") or ""),
                      "at": _one(p.get("at"), MARKS, None), "state": _one(p.get("state"), ("closed", "open", "broken"), None)}
                     for p in beat.get("props") or [] if p.get("item")]
            beats.append({"say": say, "cast": actors, "props": props,
                          "shot": _one(beat.get("shot"), SHOTS, "medium"), "focus": str(beat.get("focus") or "")})
        if beats:
            scenes.append({"set": _one(scene.get("set"), SETS, "road"), "mood": _one(scene.get("mood"), MOODS, "day"),
                           "beats": beats})
    if not scenes or not cast:
        raise ValueError("the screenplay has no scenes or no cast")
    flat = [b for s in scenes for b in s["beats"]]
    for n in range(1, count + 1):          # sentences the director skipped
        if not any(n in b["say"] for b in flat):
            previous = next((b for b in flat if n - 1 in b["say"]), flat[0])
            previous["say"] = sorted(previous["say"] + [n])
    return {"cast": list(cast.values()), "scenes": scenes}


def resolve(play: dict) -> list:
    """Carry positions, costumes, props and the door from beat to beat, so any frame can be staged alone."""
    costumes = {c["id"]: c["costume"] for c in play["cast"]}
    house_items, beats = {}, []
    for index, scene in enumerate(play["scenes"]):
        where, door = {}, "closed"
        items = {k: dict(v) for k, v in house_items.items()} if scene["set"] in HOUSE else {}
        for beat in scene["beats"]:
            actors = []
            for a in beat["cast"]:
                at = a["at"] or where.get(a["id"]) or "center"
                to = a["to"] or at
                where[a["id"]] = to
                costumes[a["id"]] = a["costume"] or costumes.get(a["id"], "none")
                actors.append({"id": a["id"], "at": at, "to": to, "do": a["do"], "costume": costumes[a["id"]]})
            before = door
            for p in beat["props"]:
                if p["item"] == "door":
                    door = p["state"] or door
                    continue
                old = items.get(p["item"], {})
                items[p["item"]] = {"item": p["item"], "at": p["at"] or old.get("at"), "from": old.get("with", ""),
                                    "with": "" if p["item"] in PLACED else p["with"]}
            if door == "closed" and any(a["do"] == "kick" for a in actors):
                door = "broken"
            beats.append({"scene": index, "say": beat["say"], "actors": actors, "props": [dict(v) for v in items.values()],
                          "door": [before, door], "shot": beat["shot"], "focus": beat["focus"]})
            for item in items.values():
                item["from"] = item["with"]
        if scene["set"] in HOUSE:
            house_items = {k: v for k, v in items.items() if k in PLACED}
    return beats


def fetch() -> None:
    for folder, repo in PACKS.items():
        target = ROOT / "assets" / folder
        if not target.is_dir():
            subprocess.run(["git", "clone", "--quiet", "--depth", "1",
                            f"https://github.com/KayKit-Game-Assets/{repo}", str(target)], check=True)


def plan(args) -> None:
    import numpy as np
    import soundfile as sf
    from kokoro_onnx import Kokoro

    out = Path(args.out).resolve()
    (out / "frames").mkdir(parents=True, exist_ok=True)
    lines = sentences(Path(args.script).read_text(encoding="utf-8"))
    if args.screenplay:
        raw, who = json.loads(Path(args.screenplay).read_text(encoding="utf-8")), "saved screenplay"
        lines = raw.get("sentences") or lines
    else:
        url, key = os.environ.get("JOJ_URL"), os.environ.get("JOJ_API_KEY")
        try:
            raw, who = ask_agent(lines, url, key), "your agent"
        except Exception as e:  # noqa: BLE001 - never lose a video because the director is down
            print(f"agent unavailable ({type(e).__name__}), using built-in rules")
            raw, who = rules_play(lines), "built-in rules"
    play = repair(raw, len(lines))
    (out / "screenplay.json").write_text(json.dumps(dict(play, sentences=lines)), encoding="utf-8")

    tts = Kokoro(str(Path(args.models) / "kokoro-v1.0.onnx"), str(Path(args.models) / "voices-v1.0.bin"))
    beats, speech, captions, sounds, cursor, rate = resolve(play), [], [], [], 0.0, 24000
    say_as = dict(raw.get("pronounce") or {})
    for beat in beats:
        at = cursor + 0.25
        for n in beat["say"]:
            text = lines[n - 1]
            spoken = re.sub(r"\bDsch", "J", text)
            for word, sound in say_as.items():
                spoken = spoken.replace(word, sound)
            samples, rate = tts.create(spoken, voice=args.voice, speed=args.speed, lang="en-us")
            speech.append((at, samples.astype("float32")))
            captions.append({"text": text, "speech_start": at, "speech_end": at + len(samples) / rate})
            at += len(samples) / rate + 0.15
        busy = any(a["at"] != a["to"] or a["do"] in ("fall", "kick", "grab") for a in beat["actors"])
        length = max(at - cursor + 0.2, 2.8 if busy else 1.6)
        beat["start"], beat["end"] = cursor, cursor + length
        if any(a["do"] == "kick" for a in beat["actors"]):
            sounds.append(cursor + length * 0.45)
        if any(a["do"] == "fall" for a in beat["actors"]):
            sounds += [cursor + 0.6, cursor + 0.95, cursor + 1.3]
        cursor += length

    audio = np.zeros(int(cursor * rate) + rate // 2, dtype="float32")
    noise = np.random.default_rng(3)
    t = np.arange(int(rate * 0.3)) / rate
    for when in sounds:            # synthesised thuds for kicks and falls
        thud = np.convolve(noise.standard_normal(len(t)), np.ones(70) / 70, mode="same") * np.exp(-t * 16) * 2.2
        speech.append((when, thud.astype("float32")))
    for when, samples in speech:
        a = int(when * rate)
        n = min(len(samples), len(audio) - a)
        audio[a:a + n] += samples[:n]
    sf.write(str(out / "narration.wav"), np.clip(audio, -1, 1), rate)

    width, height, video_w, video_h = FORMATS[args.format]
    job = {"fps": args.fps, "width": width, "height": height, "video": [video_w, video_h],
           "frames": int(cursor * args.fps), "cast": play["cast"],
           "scenes": [{"set": s["set"], "mood": s["mood"]} for s in play["scenes"]], "beats": beats}
    (out / "job.json").write_text(json.dumps(job), encoding="utf-8")
    (out / "captions.ass").write_text(episode.captions(captions, video_w, video_h), encoding="utf-8")
    print(f"director: {who}; {len(job['scenes'])} scenes, {len(beats)} beats, {cursor:.0f} s, {job['frames']} frames")


def assemble(out: Path) -> None:
    job = json.loads((out / "job.json").read_text(encoding="utf-8"))
    width, height = job["video"]
    subprocess.run([
        "ffmpeg", "-loglevel", "error", "-y", "-framerate", str(job["fps"]), "-i", "frames/frame_%05d.png",
        "-i", "narration.wav", "-vf", f"scale={width}:{height}:flags=lanczos,ass=captions.ass",
        "-af", "loudnorm=I=-14:TP=-1.5", "-ar", "48000", "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "-shortest", "film.mp4"], cwd=out, check=True)
    seconds = job["frames"] / job["fps"]
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", "film.mp4", "-vf",
                    f"fps=12/{seconds},scale=400:-2,tile=3x4", "-frames:v", "1", "-q:v", "4", "sheet.jpg"],
                   cwd=out, check=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("fetch", "plan", "assemble", "run"))
    ap.add_argument("script", nargs="?")
    ap.add_argument("--out", default="output/story")
    ap.add_argument("--screenplay")
    ap.add_argument("--format", choices=sorted(FORMATS), default="long")
    ap.add_argument("--voice", default="bm_george")
    ap.add_argument("--speed", type=float, default=0.95)
    ap.add_argument("--fps", type=int, default=12)
    ap.add_argument("--models", default="models")
    args = ap.parse_args(argv)
    if args.command in ("fetch", "run"):
        fetch()
    if args.command in ("plan", "run"):
        plan(args)
    if args.command == "run":
        subprocess.run([os.environ.get("BLENDER_PYTHON", sys.executable), str(ROOT / "blender" / "stage.py"),
                        "--job", str(Path(args.out).resolve() / "job.json")], check=True)
    if args.command in ("assemble", "run"):
        assemble(Path(args.out).resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
