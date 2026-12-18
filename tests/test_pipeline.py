import json
import os
import shutil
import stat
import sys
import tempfile
import unittest
from pathlib import Path

from tests import helpers  # noqa: F401
from tms import blender_job
from tms.config import load_config
from tms.pipeline import run

FAKE = '''#!{py}
import json, struct, sys, zlib, os
from pathlib import Path
argv = sys.argv
job = json.load(open(argv[argv.index("--job") + 1]))
frames = Path(job["frames_dir"])
state = frames.parent / "fake_state"
attempt = int(state.read_text()) + 1 if state.exists() else 1
state.write_text(str(attempt))
def png():
    raw = b"".join(b"\\x00" + b"\\xff\\x80\\x40" * 2 for _ in range(2))
    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return b"\\x89PNG\\r\\n\\x1a\\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0)) \\
        + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
todo = []
for shot in job["timeline"]:
    for i in range(shot["frames"]):
        p = frames / f"frame_{{shot['start_frame'] + i:06d}}.png"
        if not p.exists():
            todo.append(p)
limit = len(todo) // 2 if attempt == 1 and os.environ.get("FAKE_CRASH") else len(todo)
for p in todo[:limit]:
    p.write_bytes(png())
sys.exit(1 if limit < len(todo) else 0)
'''


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        fake = self.root / "fake_blender"
        fake.write_text(FAKE.format(py=sys.executable))
        fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
        os.environ["TMS_BLENDER"] = str(fake)
        self.cfg = load_config(None, {"motion": {"backends": ["builtin"], "cache_dir": str(self.root / "cache")}})

    def tearDown(self):
        os.environ.pop("TMS_BLENDER", None)
        os.environ.pop("FAKE_CRASH", None)
        self.tmp.cleanup()

    def test_end_to_end_with_crash_and_resume(self):
        os.environ["FAKE_CRASH"] = "1"
        out = self.root / "out"
        report = run("She waves. Then she dances.", self.cfg, out, self.root, log=lambda m: None)
        job = json.loads((out / "job.json").read_text())
        self.assertEqual(len(blender_job.missing_frames(job, out / "frames")), 0)
        self.assertEqual(report["frames"], sum(s["frames"] for s in job["timeline"]))
        self.assertEqual((out / "fake_state").read_text(), "2")        # crashed once, resumed once
        self.assertTrue((out / "plan.json").is_file())
        if shutil.which("ffmpeg"):
            self.assertTrue(Path(report["video"]).is_file())
        # timeline frames are contiguous and 1-based
        cursor = 1
        for s in job["timeline"]:
            self.assertEqual(s["start_frame"], cursor)
            cursor += s["frames"]

    def test_second_run_is_a_noop(self):
        out = self.root / "out"
        run("A person walks.", self.cfg, out, self.root, log=lambda m: None)
        first = (out / "fake_state").read_text()
        run("A person walks.", self.cfg, out, self.root, log=lambda m: None)
        self.assertEqual((out / "fake_state").read_text(), first)       # blender not launched again

    def test_persistent_failure_raises_clear_error(self):
        os.environ["FAKE_CRASH"] = "1"
        cfg = load_config(None, {"attempts": 1, "motion": {"backends": ["builtin"],
                                                          "cache_dir": str(self.root / "cache")}})
        with self.assertRaises(blender_job.RenderError) as cm:
            run("A person walks. A person waves.", cfg, self.root / "out2", self.root, log=lambda m: None)
        self.assertIn("still missing", str(cm.exception))

    def test_missing_blender_message(self):
        os.environ.pop("TMS_BLENDER", None)
        old_path = os.environ["PATH"]
        os.environ["PATH"] = ""
        try:
            if blender_job.find_runner(self.root) is None:
                with self.assertRaises(blender_job.RenderError) as cm:
                    run("A person walks.", self.cfg, self.root / "o3", self.root, log=lambda m: None)
                self.assertIn("setup_blender", str(cm.exception))
        finally:
            os.environ["PATH"] = old_path

    def test_hand_written_plan_bypasses_planner(self):
        plan = {"title": "manual", "fps": 12, "shots": [
            {"motion": "a person waves", "duration_s": 1.0, "camera": "side"},
            {"motion": "a person walks", "duration_s": 2.0, "camera": {"mode": "orbit", "sweep_deg": 90}}]}
        report = run("", self.cfg, self.root / "o5", self.root, log=lambda m: None, plan_data=plan)
        self.assertEqual(report["frames"], 12 + 24)
        job = json.loads((self.root / "o5" / "job.json").read_text())
        self.assertEqual(job["render"]["fps"], 12)
        self.assertEqual(job["timeline"][0]["camera"]["start_angle_deg"], 90.0)

    def test_partial_range_skips_encode(self):
        cfg = load_config(None, {"render": {"start_frame": 1, "end_frame": 10},
                                 "motion": {"backends": ["builtin"], "cache_dir": str(self.root / "cache")}})
        report = run("A person waves.", cfg, self.root / "o4", self.root, log=lambda m: None)
        self.assertEqual(report["frames"], 10)
        self.assertIsNone(report["video"])


if __name__ == "__main__":
    unittest.main()
