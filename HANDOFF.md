# Handoff (2026-12-31)

Goal: YouTube channel where a script becomes a finished film with no hand work.
Owner works on a phone and watches token use: send links, never retype media into chat.

## Story machine (current focus)
`PYTHONPATH=src python -m tms.story run script.txt --out output/story` (needs kokoro-onnx, soundfile, models/; BLENDER_PYTHON for bpy)
- `src/tms/story.py`: director (agent via JOJ_URL/JOJ_API_KEY, `--screenplay`, or rules), repair, continuity, narrator, captions, cut
- `blender/stage.py`: sets (road, house_outside, house_inside, palace), props, KayKit CC0 actors, actions, camera
- Test: `.github/workflows/story-test.yml` (6 shards) publishes branch `films` (film.mp4, sheet.jpg)
- First test `examples/stories/dschahan.*`: screenplay came from the owner's agent unchanged
  (asked through n8n workflow LFnbwGviEndDRbUO)

Limit: only what is in the library can be staged; stairs, chicken, soap, straw doll and disguise were written for the first tale.
Visible flaws: headscarf looks like a ball, robbers identical, soap looks like pebbles, side wall blocks the climb,
lord never shown. film.mp4 is 19 MB, close to the 20 MB CDN link limit.

## Presenter machine (anime host)
`src/tms/episode.py`, `blender/actor.py`, `blender/perform.py`; test publishes branch `renders`.

## Open
1. Owner to confirm the character style
2. Render host (Modal suggested); GitHub Actions is for testing only, not channel production
3. Phone form in n8n: script -> render -> YouTube upload

Rules: no image or video generator AI.
