import base64
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

from tests import helpers  # noqa: F401

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "b64dump.py"


class B64DumpTests(unittest.TestCase):
    def test_round_trip_with_line_checksums(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "x.bin"
            payload = bytes(range(256)) * 5
            f.write_bytes(payload)
            out = subprocess.run([sys.executable, str(SCRIPT), str(f), "demo"], capture_output=True,
                                 text=True, check=True).stdout.splitlines()
            self.assertEqual(out[1], "B64BEGIN demo")
            self.assertEqual(out[-1], "B64END demo")
            parts = []
            for line in out:
                if line.startswith("B64 "):
                    _, idx, crc, chunk = line.split(" ", 3)
                    self.assertEqual(int(crc, 16), zlib.crc32(chunk.encode()) & 0xffffffff)
                    self.assertEqual(int(idx), len(parts))
                    parts.append(chunk)
            self.assertEqual(base64.b64decode("".join(parts)), payload)


if __name__ == "__main__":
    unittest.main()
