# Motion library

Drop `.bvh` clips here and list them in `index.json`; the pipeline matches shot prompts to `tags`/`name`
before it falls back to text-to-motion (MoMask) and then to the built-in procedural clips.

```json
[
  {"name": "slow walk", "tags": ["walk", "stroll", "forward"], "file": "walk_slow.bvh"},
  {"name": "hip hop groove", "tags": ["dance", "groove", "hip", "hop"], "file": "hiphop_01.bvh"}
]
```

Good free sources: CMU mocap BVH conversions, 100STYLE, Mixamo (manual, Adobe login), your own
video -> BVH via a pose estimator. Check each source's licence before redistributing clips.
The skeleton just needs a T-pose rest pose and standard joint names (Hips/Spine/Arm/Leg or SMPL style).
