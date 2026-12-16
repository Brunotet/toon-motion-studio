# Toon Motion Studio

Script in, toon-shaded 3D animation out. A 3D character that **looks 2D** (cel shading + ink outlines) so the camera can
orbit to the front, side or back, driven by motion that is *not* limited to a fixed preset list.

```
script ──► LLM shot planner ──► motion (library → MoMask text-to-motion → procedural)
       ──► Blender (CPU): toon shading + outlines + camera moves ──► frames ──► MP4
```

No image generators anywhere. Everything is rig, motion data and rendering. Runs on **CPU**, so it does not touch
your Kaggle GPU quota (the GPU is only useful for the optional LLM planner and MoMask).

## Status (read this first)

| Part | State |
|---|---|
| Shot schema, planner, LLM retries + rules fallback, motion resolver, orchestration, crash-resume | Unit tested (40 tests) |
| Toon mannequin render in real Blender | Written, verified only by the CI `smoke-render` job (check the Actions tab) |
| Retarget onto a real character (`--character`) | **Experimental**, CI job `character-smoke` may be red until bones are tuned |
| MoMask text-to-motion | Wrapper written against MoMask's README, needs your first-run check |

## Quick start (Kaggle, CPU)

1. New notebook, Internet **On**. Optionally add a Kaggle secret `GITHUB_TOKEN` if this repo is private.
2. Upload `notebooks/kaggle_run.ipynb` (or paste its cells) and run top to bottom.
3. Output: `/kaggle/working/demo/video.mp4` plus all PNG frames in `frames/`.

Local: `bash scripts/setup_blender.sh && pip install -e . && python -m tms doctor`

```bash
python -m tms run --script examples/demo_script.txt --out output/demo
python -m tms run --plan examples/shots_example.json --out output/manual   # your own shot list, no planner
python -m tms run --text "She dances." --character characters/Hero.glb      # real rigged character
```

## Shots and camera

Angle 0 is the front, 90 the character's left side, 180 the back, 270 the right side.
Modes: `orbit` (start angle + `sweep_deg`), `static`, `dolly_in`, `dolly_out`. See `examples/shots_example.json`.
Invalid or out-of-range values are clamped with a warning, never a crash.

## Motion, in priority order (`motion.backends`)

1. `library`: your own BVH clips in `motion_library/` matched by tags.
2. `momask`: text-to-motion (`scripts/setup_momask.sh`). Quality is bounded by its training data (HumanML3D),
   so niche moves can look weak: add real mocap BVH to the library for those.
3. `builtin`: procedural idle / wave / dance / walk. Always works, so a render never fails for lack of motion.

## Characters

Built-in: a toon mannequin built from the motion skeleton (guaranteed to work, plain looking).
Real character: `.glb`, `.fbx` or `.vrm` with a humanoid rig in T-pose. See `characters/README.md`.
Best free option is Quaternius Universal Base Characters (CC0). Mixamo and itch.io downloads are manual
(login or click-through), so upload once as a private Kaggle Dataset and use `fetch_character.py --from-dir`.
If bone mapping is wrong, pass `character.mapping_file` (JSON `{"source_bone": "target_bone"}`).

## LLM planner

`planner.backend`: `rules` (default), `llama_cpp` (in-process GGUF, e.g. your Qwen3.5 4B Q4_K_M) or `openai`
(any OpenAI-compatible server). Output is validated; on bad JSON it retries with the error, then falls back to rules.

## Reliability

- Frames are written atomically and skipped if present: re-run the same command to resume after a crash or timeout.
- Blender is relaunched up to `attempts` times; the run fails loudly (with log tail) only if frames stay missing.
- `--start-frame/--end-frame` renders a slice, useful to split a long job across sessions.

## Limits

Single-image-to-3D is deliberately not included: it needs a generative model to invent unseen sides.
Toon look is emission-only (no cast shadows). Cycles on CPU is slow at high resolution; start at 960x540.
Check licences of characters, mocap and MoMask weights before commercial use.
