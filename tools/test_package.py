"""Exercise the distributed files outside the source checkout."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from package import build


class PackageTest(unittest.TestCase):
    def test_namespaced_and_unprefixed(self):
        for ns in ("", "demo_scripts"):
            with tempfile.TemporaryDirectory() as tmp:
                target = Path(tmp) / "runtime.zip"
                build(target, ns)
                self.assertRaises(FileExistsError, build, target, ns)
                dest = Path(tmp) / ns
                if ns:
                    dest.mkdir()
                    (dest / "__init__.py").touch()
                with ZipFile(target) as archive:
                    self.assertIn("netease_physics/LICENSE", archive.namelist())
                    archive.extractall(dest)
                module = (ns + "." if ns else "") + "netease_physics"
                code = "from " + module + " import runtime, picking, placement, model"
                subprocess.check_call([sys.executable, "-E", "-B", "-c", code], cwd=tmp)

    def test_invalid_namespace(self):
        self.assertRaises(ValueError, build, None, "../outside")


if __name__ == "__main__":
    unittest.main()
