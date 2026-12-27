"""The portable packages ship every library the app imports."""
import ast
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
# Import names that differ from the name in requirements/package.in.
NAMES = {"PIL": "pillow", "libarchive": "libarchive-c", "yaml": "pyyaml", "shiboken6": "pyside6",
         "fontTools": "fonttools", "tree_sitter": "tree-sitter"}
# Comes from the distribution, never from pip.
SYSTEM = {"gi", "qv"}
# Imported by bare name from beside the importer. Listed one by one: matching every
# module's file name would hide a library, as rendering/markdown.py hid `markdown`.
LOCAL = {"protocol"}


def declared(name):
    lines = (ROOT / "requirements" / name).read_text().splitlines()
    found = set()
    for line in lines:
        if line.startswith("-r "):
            found |= declared(line[3:].strip())
        elif line and not line.startswith("#"):
            found.add(line.split(";")[0].split("<")[0].split(">")[0].split("=")[0].strip().lower())
    return found


class Packaging(unittest.TestCase):
    def test_every_imported_library_is_in_the_package_requirements(self):
        imported = set()
        for source in (ROOT / "src/qv").rglob("*.py"):
            for node in ast.walk(ast.parse(source.read_text())):
                if isinstance(node, ast.Import):
                    imported.update(a.name.split(".")[0] for a in node.names)
                elif isinstance(node, ast.ImportFrom) and not node.level:
                    imported.add(node.module.split(".")[0])
        needed = {NAMES.get(n, n).lower() for n in imported - set(sys.stdlib_module_names) - SYSTEM - LOCAL}
        self.assertEqual(sorted(needed - declared("package.in")), [])

    def test_portable_builds_install_the_package_requirements(self):
        for build in ("appimage", "flatpak"):
            with self.subTest(build=build):
                self.assertIn("requirements/package.txt", (ROOT / f"packaging/{build}/build.sh").read_text())


if __name__ == "__main__":
    unittest.main()
