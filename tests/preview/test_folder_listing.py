import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QFileDialog

from qv.app import window as q
from qv.preview import file_tools
from tests.support.qt import Job


class FolderListing(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "zsh"
        (self.root / "assets/readme").mkdir(parents=True)
        (self.root / "node_modules/dep").mkdir(parents=True)
        (self.root / "assets/banner.png").write_bytes(b"x")
        (self.root / "=1+1.txt").write_bytes(b"abc")
        (self.root / "a|b.md").write_bytes(b"")
        (self.root / ".hidden").write_bytes(b"")
        os.symlink("assets", self.root / "link")
        self.out = Path(folder.name)
        for patcher in (patch.object(q, "SandboxJob", Job), patch.object(q, "QThreadPool"),
                        patch.dict(q.SETTINGS, show_hidden="off", folder_sort="name")):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.w = q.QuickView()
        self.addCleanup(self.w.deleteLater)
        self.addCleanup(self.w.dismiss)
        self.w.show_files([str(self.root)])

    def action(self, name):
        return dict(file_tools.actions(self.w, str(self.root)))[name]

    def test_copy_tree_draws_nested_folders_without_following_links(self):
        self.action("Copy Tree")()
        self.assertEqual(QApplication.clipboard().text(), "\n".join((
            "zsh",
            "├── assets",
            "│   ├── readme",
            "│   └── banner.png",
            "├── link -> assets",
            "├── node_modules …",
            "├── =1+1.txt",
            "└── a|b.md",
        )))

    def test_names_sort_by_their_numbers_in_the_list_and_the_tree(self):
        from qv.preview import views

        run = self.out / "run"
        run.mkdir()
        for name in ("file10", "File2", "file1"):
            (run / name).write_bytes(b"")
        entries, _ = self.w._list_folder(str(run))
        self.assertEqual([e[0] for e in entries], ["file1", "File2", "file10"])
        self.w.show_files([str(run)])
        dict(file_tools.actions(self.w, str(run)))["Copy Tree"]()
        self.assertEqual(QApplication.clipboard().text(), "run\n├── file1\n├── File2\n└── file10")
        first, second = views.SortItem(["file10"]), views.SortItem(["File2"])
        self.assertLess(second, first)

    def test_copy_tree_marks_what_it_left_out(self):
        from qv.preview import listing

        deep = self.root / "assets/readme/a/b/c"
        deep.mkdir(parents=True)
        self.action("Copy Tree")()
        self.assertIn("│   │       └── b …", QApplication.clipboard().text())
        with patch.object(listing, "MAX_ENTRIES", 2):
            self.action("Copy Tree")()
        self.assertTrue(QApplication.clipboard().text().endswith("… stopped after 2 entries"))

    def export(self, name):
        target = str(self.out / name)
        with patch.object(QFileDialog, "getSaveFileName", return_value=(target, "")):
            self.action("Export Listing…")()
        return Path(target).read_text(encoding="utf-8-sig")

    def test_export_csv_holds_the_filtered_listing_with_size_and_date(self):
        self.w._shell.filters.name.setText("1+1")
        lines = self.export("list.csv").splitlines()
        self.assertEqual(lines[0], '"Name","Type","Bytes","Modified"')
        self.assertEqual(len(lines), 2)
        self.assertRegex(lines[1], r'^"\'=1\+1\.txt","File","3","\d{4}-\d\d-\d\d \d\d:\d\d"$')

    def test_export_markdown_escapes_table_characters(self):
        text = self.export("list.md")
        self.assertTrue(text.startswith("| Name | Type | Bytes | Modified |\n| --- | --- | --- | --- |\n"))
        self.assertIn("| a\\|b.md | File | 0 |", text)


if __name__ == "__main__":
    unittest.main()
