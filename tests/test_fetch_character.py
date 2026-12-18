import importlib.util
import tempfile
import unittest
import zipfile
from pathlib import Path

from tests import helpers  # noqa: F401

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "fetch_character.py"
GLB = b"glTF" + b"\x02\x00\x00\x00" + b"\x00" * 40


def load():
    spec = importlib.util.spec_from_file_location("fetch_character", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FetchCharacterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.fc = load()
        self.fc.OUT = self.dir / "chars"

    def tearDown(self):
        self.tmp.cleanup()

    def make_zip(self, name="pack.zip", extra=None):
        z = self.dir / name
        with zipfile.ZipFile(z, "w") as zf:
            zf.writestr("Pack/Regular_Male.glb", GLB)
            zf.writestr("Pack/Superhero_Female.glb", GLB)
            zf.writestr("__MACOSX/Pack/._x.glb", b"junk")
            for k, v in (extra or {}).items():
                zf.writestr(k, v)
        return z

    def test_url_zip_with_pick(self):
        z = self.make_zip()
        self.assertEqual(self.fc.main(["--url", z.as_uri(), "--pick", "superhero"]), 0)
        self.assertTrue((self.fc.OUT / "Superhero_Female.glb").is_file())
        self.assertFalse((self.fc.OUT / "._x.glb").exists())

    def test_from_dir_finds_zip_contents(self):
        self.make_zip("sub.zip")
        self.assertEqual(self.fc.main(["--from-dir", str(self.dir), "--pick", "Regular"]), 0)
        self.assertTrue((self.fc.OUT / "Regular_Male.glb").is_file())

    def test_rejects_html_error_page(self):
        bad = self.dir / "bad.glb"
        bad.write_text("<html>404</html>")
        with self.assertRaises(SystemExit) as cm:
            self.fc.main(["--url", bad.as_uri()])
        self.assertEqual(cm.exception.code, 2)

    def test_blocks_zip_slip(self):
        evil = self.dir / "evil.zip"
        with zipfile.ZipFile(evil, "w") as zf:
            zf.writestr("../../evil.glb", GLB)
        with self.assertRaises(SystemExit):
            self.fc.main(["--url", evil.as_uri()])

    def test_pick_without_match_is_clear_error(self):
        z = self.make_zip()
        with self.assertRaises(SystemExit):
            self.fc.main(["--url", z.as_uri(), "--pick", "zzz"])


if __name__ == "__main__":
    unittest.main()
