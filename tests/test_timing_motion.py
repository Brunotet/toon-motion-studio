import json
import tempfile
import unittest
from pathlib import Path

from tests import helpers  # noqa: F401
from tms import motion, synth_bvh, timing
from tms.config import load_config

SHOT = {"src_fps": 20.0, "src_frames": 41, "duration_s": 4.0}   # 2.05 s of motion


class TimingTests(unittest.TestCase):
    def test_source_frame_modes(self):
        self.assertAlmostEqual(timing.source_frame(0, 24, SHOT, "loop"), 1.0)
        self.assertAlmostEqual(timing.source_frame(24, 24, SHOT, "clamp"), 1.0 + 1.0 * 20)
        self.assertAlmostEqual(timing.source_frame(95, 24, SHOT, "clamp"), 1.0 + 40)   # held on last
        last = timing.source_frame(95, 24, SHOT, "stretch")
        self.assertLessEqual(last, 41.0)
        looped = timing.source_frame(72, 24, SHOT, "loop")   # t=3.0 -> 3.0 % 2.05
        self.assertAlmostEqual(looped, 1.0 + (3.0 % 2.05) * 20)

    def test_camera_views(self):
        cam = {"mode": "static", "start_angle_deg": 0, "sweep_deg": 0, "distance": 4, "height": 1.5,
               "target_height": 1.0}
        front, tgt = timing.camera_position(cam, 0.0, 0, 0)
        self.assertAlmostEqual(front[1], -4.0)
        self.assertEqual(tgt, (0, 0, 1.0))
        side, _ = timing.camera_position({**cam, "start_angle_deg": 90}, 0.0, 0, 0)
        self.assertAlmostEqual(side[0], 4.0)
        back, _ = timing.camera_position({**cam, "start_angle_deg": 180}, 0.0, 0, 0)
        self.assertAlmostEqual(back[1], 4.0)

    def test_orbit_and_dolly(self):
        orb = {"mode": "orbit", "start_angle_deg": 0, "sweep_deg": 360, "distance": 4, "height": 1.4,
               "target_height": 1.0}
        end, _ = timing.camera_position(orb, 1.0, 0, 0)
        self.assertAlmostEqual(end[1], -4.0, places=5)           # full turn returns to front
        half, _ = timing.camera_position(orb, 0.5, 0, 0)
        self.assertAlmostEqual(half[1], 4.0, places=5)           # halfway is behind
        din = {**orb, "mode": "dolly_in", "sweep_deg": 0}
        near, _ = timing.camera_position(din, 1.0, 0, 0)
        self.assertLess(abs(near[1]), 4.0)

    def test_moving_average(self):
        self.assertEqual(timing.moving_average([1, 2, 3], 1), [1, 2, 3])
        out = timing.moving_average([0, 0, 10, 0, 0], 3)
        self.assertAlmostEqual(out[2], 10 / 3)


class MotionTests(unittest.TestCase):
    def cfg(self, d, backends):
        return load_config(None, {"motion": {"backends": backends, "cache_dir": str(Path(d) / "cache"),
                                             "library_dir": str(Path(d) / "lib"),
                                             "momask_dir": str(Path(d) / "nomask")}})

    def test_builtin_keywords_and_cache(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = self.cfg(d, ["builtin"])
            a = motion.resolve("a person dances wildly", cfg, 4.0, Path(d))
            self.assertEqual(a.source, "builtin")
            self.assertGreater(a.frames, 10)
            mtime = Path(a.path).stat().st_mtime_ns
            b = motion.resolve("a person dances wildly", cfg, 4.0, Path(d))
            self.assertEqual(Path(b.path).stat().st_mtime_ns, mtime)   # served from cache

    def test_library_match_then_fallback(self):
        with tempfile.TemporaryDirectory() as d:
            lib = Path(d) / "lib"
            lib.mkdir()
            synth_bvh.generate("walk", lib / "walk.bvh", seconds=2.0)
            (lib / "index.json").write_text(json.dumps(
                [{"name": "slow walk", "tags": ["walk", "stroll"], "file": "walk.bvh"}]))
            cfg = self.cfg(d, ["library", "momask"])
            hit = motion.resolve("a person strolls along", cfg, 3.0, Path(d))
            self.assertEqual(hit.source, "library")
            miss = motion.resolve("a person does a backflip", cfg, 3.0, Path(d))
            self.assertEqual(miss.source, "builtin")                    # momask absent -> builtin

    def test_unknown_backend_still_resolves(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = self.cfg(d, ["does_not_exist"])
            self.assertEqual(motion.resolve("a person waves", cfg, 3.0, Path(d)).source, "builtin")


if __name__ == "__main__":
    unittest.main()
