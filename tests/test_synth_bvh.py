import tempfile
import unittest
from pathlib import Path

from tests import helpers  # noqa: F401
from tms import synth_bvh
from tms.motion import ClipError, bvh_info


def parse_bvh(path):
    text = Path(path).read_text().splitlines()
    channels, joints, depth = 0, 0, 0
    for line in text:
        s = line.strip()
        if s.startswith("CHANNELS"):
            channels += int(s.split()[1])
        if s.startswith(("ROOT", "JOINT")):
            joints += 1
        if s == "MOTION":
            break
    i = text.index("MOTION")
    frames = int(text[i + 1].split(":")[1])
    rows = [r for r in text[i + 3:] if r.strip()]
    return channels, joints, frames, rows


class SynthBvhTests(unittest.TestCase):
    def test_all_kinds_are_consistent(self):
        with tempfile.TemporaryDirectory() as d:
            for kind in synth_bvh.KINDS:
                p = synth_bvh.generate(kind, Path(d) / f"{kind}.bvh", seconds=2.0, fps=30)
                channels, joints, frames, rows = parse_bvh(p)
                self.assertEqual(joints, len(synth_bvh.JOINTS))
                self.assertEqual(channels, 6 + 3 * (joints - 1))
                self.assertEqual(frames, 60)
                self.assertEqual(len(rows), 60)
                self.assertTrue(all(len(r.split()) == channels for r in rows))
                n, fps = bvh_info(p)
                self.assertEqual((n, round(fps)), (60, 30))

    def test_motion_actually_moves(self):
        with tempfile.TemporaryDirectory() as d:
            p = synth_bvh.generate("dance", Path(d) / "x.bvh", seconds=2.0)
            rows = parse_bvh(p)[3]
            self.assertNotEqual(rows[0], rows[15])

    def test_unknown_kind(self):
        with self.assertRaises(ValueError):
            synth_bvh.generate("moonwalk", "/tmp/x.bvh")

    def test_bvh_info_rejects_bad_files(self):
        with tempfile.TemporaryDirectory() as d:
            bad = Path(d) / "bad.bvh"
            bad.write_text("HIERARCHY\nnothing useful\n")
            with self.assertRaises(ClipError):
                bvh_info(bad)
            with self.assertRaises(ClipError):
                bvh_info(Path(d) / "missing.bvh")


if __name__ == "__main__":
    unittest.main()
