# Handoff (2026-12-29)

Goal: YouTube channel where a script becomes a finished video with no hand work.
Owner works on a phone and watches token use: deliver links, never retype media into chat.

## The machine
`python -m tms.episode script.txt --character X.vrm --out DIR [--format short|long]` (env PYTHONPATH=src)
- `src/tms/episode.py` voice (Kokoro, local), direction, lip-sync track, captions, encode
- `blender/actor.py` gestures, face, camera, moods; `blender/perform.py` the anime look
- Director: built-in rules, or the owner's agent when JOJ_URL and JOJ_API_KEY are set (never commit them)
- `.github/workflows/episode-test.yml` renders `examples/episode_demo.txt` to branch `renders`
  (episode.mp4, sheet.jpg, timing.txt). Link: https://cdn.jsdelivr.net/gh/Brunotet/toon-motion-studio@<sha>/episode.mp4

Speed: about 4.5 s per frame on 4 vCPU (roughly 1 hour per minute of 12 fps video).

## Checked
- AvatarSample_C embedded licence: everyone may use it, commercially too (copy came from madjin/vrm-samples mirror)
- Kokoro voice: Apache 2.0
- YouTube: mass-produced or repetitive 'inauthentic content' cannot be monetized
- GitHub Actions terms: testing the software only, NOT producing channel videos

## Open
1. Pick the render host (Modal suggested; owner's choice)
2. Phone form in n8n: script -> render -> YouTube upload (n8n has YouTube credentials; API uploads can be
   locked private until Google audits the project)

Rules: no image or video generator AI.
