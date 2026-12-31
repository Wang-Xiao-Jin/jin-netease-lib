"""Build a runtime-only zip. Run with Python 3 outside the game."""
import argparse
import keyword
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED, ZipInfo

ROOT = Path(__file__).resolve().parents[1]


def runtime_files(namespace=""):
    """Return archive-relative paths and bytes for a host's script package."""
    if namespace and any(not part.isascii() or not part.isidentifier() or keyword.iskeyword(part)
                         for part in namespace.split(".")):
        raise ValueError("Use a dotted Python package name")
    package = (namespace + "." if namespace else "") + "jin_netease_lib"
    files = {"jin_netease_lib/LICENSE": (ROOT / "LICENSE").read_bytes()}
    for path in sorted((ROOT / "jin_netease_lib").glob("*.py")):
        source = path.read_text(encoding="utf-8")
        files["jin_netease_lib/" + path.name] = source.replace("from jin_netease_lib", "from " + package).encode("utf-8")
    return files


def write_archive(output, files):
    """Write a reproducible script or resource archive without overwriting an artifact."""
    with ZipFile(output, "x") as archive:
        for name, data in sorted(files.items()):
            entry = ZipInfo(name)
            entry.external_attr = 0o644 << 16
            archive.writestr(entry, data, compress_type=ZIP_DEFLATED)


def build(output, namespace=""):
    write_archive(output, runtime_files(namespace))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--namespace", default="", help="e.g. my_scripts")
    args = parser.parse_args()
    build(args.output, args.namespace)
