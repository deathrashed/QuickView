"""Exercise format presenters through QuickView with controlled worker replies."""

import ast
from importlib.util import resolve_name
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtWidgets import QTableWidget, QTreeWidget

from qv.app import window
from qv.preview import presenters
from tests.media.test_media import FakePlayer
from tests.support.qt import Job


class PresenterTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        jobs = patch.object(window, "SandboxJob", Job)
        jobs.start()
        self.addCleanup(jobs.stop)
        self.view = window.QuickView()
        self.addCleanup(self.view.deleteLater)
        self.addCleanup(self.view.pool.shutdown)
        self.addCleanup(self.view.dismiss)

    def preview(self, name, document):
        path = self.root / name
        path.touch()
        self.view.show_files([str(path)])
        self.view._render_job.frame(json.dumps(document).encode())
        return self.view._shell

    def test_json_preserves_boolean_values_and_keys(self):
        self.preview("flags.json", {
            "valid": True, "tree": ["object", None, None, 1, [["boolean", "enabled", False]]],
        })
        item = self.view._json_tree.topLevelItem(0).child(0)
        self.assertEqual([item.text(i) for i in range(3)], ["enabled:", "false", "Boolean"])

    def test_csv_preserves_leading_zeroes(self):
        shell = self.preview("codes.csv", {"names": ["Code"], "rows": [["007"]]})
        table = shell.findChild(QTableWidget)
        self.assertEqual(table.horizontalHeaderItem(0).text(), "Code")
        self.assertEqual(table.item(0, 0).text(), "007")

    def test_archive_switches_from_tree_to_full_member_names(self):
        shell = self.preview("notes.zip", {"entries": [["docs/readme.txt", 12]]})
        self.assertEqual(shell.body().topLevelItem(0).child(0).text(0), "readme.txt")
        shell.activate_mode("Flat List")
        self.assertEqual(shell.body().topLevelItem(0).text(0), "docs/readme.txt")

    def test_folder_rows_keep_the_original_child_path(self):
        child = self.root / "release notes.txt"
        child.touch()
        with patch.object(window, "QThreadPool"):
            self.view.show_files([str(self.root)])
            self.view._shell.activate_mode("List")
        row = self.view._folder_view.topLevelItem(0)
        self.assertEqual(self.view._folder_item_path(row), str(child))

    def test_media_probe_populates_stream_details(self):
        path = self.root / "track.mp3"
        path.touch()
        with (patch.object(window, "MediaSession", FakePlayer),
              patch.object(window.media_tools, "command", return_value=None)):
            self.view.show_files([str(path)])
            self.view._probe_job.frame(b'{"streams":[{"type":"audio","codec":"MP3","sample_rate":44100}]}')
        tree = self.view._shell.findChild(QTreeWidget)
        self.assertEqual(tree.currentItem().text(1), "MP3")
        self.assertEqual(tree.currentItem().text(3), "44.1 kHz")


class PresenterBoundaries(unittest.TestCase):
    def test_presenters_do_not_import_the_application(self):
        for source in Path(presenters.__file__).parent.glob("*.py"):
            for node in ast.walk(ast.parse(source.read_text())):
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    module = resolve_name("." * node.level + (node.module or ""), presenters.__name__)
                    names = [f"{module}.{alias.name}" for alias in node.names]
                else:
                    continue
                for name in names:
                    self.assertFalse(name == "qv.app" or name.startswith("qv.app."),
                                     f"{source.name}:{node.lineno} imports {name}")

    def test_window_retains_at_least_1400_lines_of_savings(self):
        self.assertLessEqual(len(Path(window.__file__).read_text().splitlines()), 8804 - 1400)
