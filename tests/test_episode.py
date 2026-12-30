import unittest

from tests import helpers  # noqa: F401
from tms import episode


class EpisodeTests(unittest.TestCase):
    def test_script_to_direction_and_captions(self):
        text = "# title\nHello everyone! What if you never slept?\n[sad][close] It was gone."
        lines = episode.auto_direct(episode.parse_script(text))
        self.assertEqual([x["gesture"] for x in lines][:2], ["wave", "think"])
        self.assertEqual(lines[0]["emotion"], "happy")
        self.assertEqual((lines[2]["emotion"], lines[2]["shot"]), ("sad", "close"))
        for i, line in enumerate(lines):
            line.update(speech_start=i * 2.0, speech_end=i * 2.0 + 1.5)
        self.assertIn("Dialogue: 0,0:00:00.00,", episode.captions(lines, 1080, 1920))


if __name__ == "__main__":
    unittest.main()
