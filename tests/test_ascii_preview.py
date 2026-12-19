import importlib.util
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from tests import helpers  # noqa: F401

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "ascii_preview.py"


def load():
    spec = importlib.util.spec_from_file_location("ascii_preview", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def write_png(path, w, h, pixel, filter_type=0):
    raw = b""
    for y in range(h):
        line = b"".join(bytes(pixel(x, y)) for x in range(w))
        raw += bytes([filter_type]) + line

    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) \
        + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
    Path(path).write_bytes(png)


class AsciiPreviewTests(unittest.TestCase):
    def test_classifies_regions(self):
        ap = load()
        self.assertEqual(ap.classify((0xfb, 0xe9, 0xd0)), ".")
        self.assertEqual(ap.classify((0xe8, 0x60, 0x7a)), "B")
        self.assertEqual(ap.classify((0x3d * 0.6, 0x4f * 0.6, 0x8f * 0.6)), "A")   # shaded accent
        self.assertEqual(ap.classify((10, 10, 20)), "#")

    def test_renders_shape(self):
        ap = load()
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "f.png"

            def px(x, y):
                if 24 <= x < 40 and 8 <= y < 56:
                    return (0xe8, 0x60, 0x7a)          # a body-coloured bar on background
                return (0xfb, 0xe9, 0xd0)
            write_png(p, 64, 64, px)
            art = ap.ascii_frame(p, cols=32)
            self.assertTrue(any("B" in row for row in art))
            self.assertTrue(art[0].startswith("."))

    def test_decodes_filtered_rows(self):
        ap = load()
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "g.png"
            write_png(p, 8, 8, lambda x, y: (10, 20, 30), filter_type=0)
            w, h, bpp, rows = ap.read_png(p)
            self.assertEqual((w, h, bpp), (8, 8, 3))
            self.assertEqual(tuple(rows[3][6:9]), (10, 20, 30))


if __name__ == "__main__":
    unittest.main()
