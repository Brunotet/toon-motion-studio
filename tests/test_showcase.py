import importlib.util
import shutil
import tempfile
import unittest
from pathlib import Path

from tests import helpers  # noqa: F401

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "showcase.py"


def load():
    spec = importlib.util.spec_from_file_location("showcase", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


JOB = {"timeline": [{"start_frame": 1, "frames": 48,
                     "camera": {"start_angle_deg": 0, "sweep_deg": 360}}]}


class ShowcaseTests(unittest.TestCase):
    def test_picks_follow_the_orbit(self):
        sc = load()
        picks = sc.pick_frames(JOB, [0, 90, 180, 270])
        self.assertEqual(picks[0], 1)
        self.assertEqual(picks, sorted(picks))
        shot = JOB["timeline"][0]
        for frame, target in zip(picks, [0, 90, 180, 270]):
            az = sc.eased_azimuth(shot, frame - 1)
            self.assertLess(abs(((az - target + 180) % 360) - 180), 12)

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg needed")
    def test_sheet_is_built(self):
        import subprocess
        sc = load()
        with tempfile.TemporaryDirectory() as d:
            frames = []
            for i, color in enumerate(("red", "green", "blue")):
                p = Path(d) / f"f{i}.png"
                subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                                f"color=c={color}:s=64x36", "-frames:v", "1", str(p)], check=True)
                frames.append(p)
            out = Path(d) / "sheet.png"
            sc.build_sheet(frames, out)
            self.assertTrue(out.is_file())
            self.assertEqual(out.read_bytes()[:4], b"\x89PNG")


if __name__ == "__main__":
    unittest.main()
