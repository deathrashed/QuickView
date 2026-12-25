import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QFileDialog, QLabel, QPushButton

from qv.app import window as q
from qv.desktop import theme
from qv.preview import file_tools, listing, views
from tests.support.qt import Job

DAY = 86400


class Folder(unittest.TestCase):
    SETTINGS = {}

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name)
        self.root = self.out / "work"
        self.root.mkdir()
        for patcher in (patch.object(q, "SandboxJob", Job), patch.object(q, "QThreadPool"),
                        patch.dict(q.SETTINGS, {"show_hidden": "off", "folder_sort": "name",
                                                "folder_mode": "list", **self.SETTINGS})):
            patcher.start()
            self.addCleanup(patcher.stop)

    def write(self, name, size=0, days=0):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * size)
        when = time.time() - days * DAY
        os.utime(path, (when, when))
        return path

    def open(self):
        self.w = q.QuickView()
        self.addCleanup(self.w.deleteLater)
        self.addCleanup(self.w.dismiss)
        self.w.show_files([str(self.root)])
        self.view = self.w._folder_view
        return self.w

    def rows(self):
        return {self.view.topLevelItem(i).text(0): self.view.topLevelItem(i)
                for i in range(self.view.topLevelItemCount())}


class Columns(Folder):
    def test_size_column_has_bars_and_modified_is_tinted_by_age(self):
        self.write("big", 400)
        self.write("small", 100, days=3)
        self.write("old", 0, days=90)
        self.open()
        rows = self.rows()
        self.assertEqual([rows[n].data(1, views.FRACTION_ROLE) for n in ("big", "small", "old")], [1.0, 0.25, 0.0])
        self.assertIsInstance(self.view.itemDelegateForColumn(1), views.SizeBarDelegate)
        colour = lambda name: rows[name].foreground(3).color()
        self.assertEqual(colour("big"), QColor(theme.SCARLET))
        self.assertEqual(colour("small"), QColor(theme.BLAZE))
        self.assertEqual(colour("old"), QColor(self.w.theme["text_faint"]))


class CopyTree(Folder):
    def setUp(self):
        super().setUp()
        self.write("src/deep/er/a.py", 2048)
        self.write("src/build.log", 1)
        self.write(".env", 3)
        self.write("keep.log", 1)
        (self.root / ".gitignore").write_text("*.log\n!keep.log\ndeep/er/\n")
        self.open()

    def tree(self, **options):
        return listing.tree(str(self.root), self.w._list_folder, **options)

    def test_depth_hidden_sizes_and_fence(self):
        self.assertEqual(self.tree(depth=1), "work\n├── src …\n└── keep.log")
        self.assertIn("├── .env", self.tree(hidden=True))
        self.assertIn("a.py  (2.0 kB)", self.tree(sizes=True))
        fenced = self.tree(depth=1, fence=True)
        self.assertEqual(fenced, "```\nwork\n├── src …\n└── keep.log\n```")

    def test_gitignore_skips_what_git_would(self):
        (self.root / "src/.gitignore").write_text("/deep\n")
        text = self.tree(ignore=True, hidden=True)
        self.assertNotIn("build.log", text)
        self.assertNotIn("deep", text)
        self.assertIn("keep.log", text)

    def test_dialog_copies_and_saves_with_the_chosen_options(self):
        dialog = listing.TreeOptions(self.w, str(self.root))
        dialog.depth.setValue(1)
        dialog.fence.setChecked(True)
        dialog.copy.click()
        self.assertEqual(QApplication.clipboard().text(), "```\nwork\n├── src …\n└── keep.log\n```")
        target = str(self.out / "tree.md")
        with patch.object(QFileDialog, "getSaveFileName", return_value=(target, "")):
            dialog.save.click()
        self.assertTrue(Path(target).read_text().startswith("```\nwork\n"))

class Search(Folder):
    def test_including_subfolders_lists_nearer_matches_first_and_follows_typing(self):
        self.write("notes.txt")
        self.write("a/b/deeper-notes.txt", 5)
        self.write("z/notes-too.md")
        self.write("node_modules/dep/notes.js")
        self.open()
        filters = self.w._shell.filters
        filters.name.setText("notes")
        self.view = self.w._folder_view
        self.assertEqual(list(self.rows()), ["notes.txt"])
        filters.deep.setChecked(True)
        filters.refresh()
        self.view = self.w._folder_view
        self.assertEqual(sorted(self.rows()), sorted(["notes.txt", "z/notes-too.md", "a/b/deeper-notes.txt"]))
        names = [e[0] for e in self.w._filtered_folder_entries()]
        self.assertEqual(names, ["notes.txt", "z/notes-too.md", "a/b/deeper-notes.txt"])
        self.assertEqual(self.rows()["a/b/deeper-notes.txt"].data(0, Qt.UserRole),
                         str(self.root / "a/b/deeper-notes.txt"))
        filters.name.setText("deeper")
        self.view = self.w._folder_view
        self.assertEqual(list(self.rows()), ["a/b/deeper-notes.txt"])

class Order(Folder):
    def names(self):
        return [e[0] for e in self.w._list_folder(str(self.root))[0]]

    def test_folders_first_can_be_turned_off(self):
        (self.root / "zed").mkdir()
        self.write("apple")
        self.open()
        self.assertEqual(self.names(), ["zed", "apple"])
        with patch.dict(q.SETTINGS, folders_first="off"):
            self.assertEqual(self.names(), ["apple", "zed"])
            self.open()
            self.view.sortItems(0, Qt.AscendingOrder)
            self.assertEqual(self.view.topLevelItem(0).text(0), "apple")

    def test_hide_and_pin_rules_use_wildcards_or_regular_expressions(self):
        for name in ("a.tmp", "b.txt", "c10", "readme.md"):
            self.write(name)
        self.open()
        with patch.dict(q.SETTINGS, folder_hide="*.tmp, re:c\\d+", folder_pin="readme*"):
            self.assertEqual(self.names(), ["readme.md", "b.txt"])
            self.assertEqual(self.w._list_folder(str(self.root))[1], 2)

    def test_sort_order_is_remembered_for_each_folder(self):
        self.write("small", 1)
        self.write("large", 50)
        with patch.dict(q.SETTINGS, folder_remember="on", privacy_mode="off"):
            self.open()
            self.view.header().setSortIndicator(1, Qt.DescendingOrder)
            self.open()
            self.assertEqual(self.view.header().sortIndicatorSection(), 1)
            self.assertEqual(self.view.topLevelItem(0).text(0), "large")

    def test_recent_folders_are_in_the_window_menu_not_the_sidebar(self):
        from PySide6.QtWidgets import QAbstractButton

        self.open()
        first = self.root
        self.root = self.out / "second"
        self.root.mkdir()
        self.open()
        self.assertFalse([b for b in self.w._shell.inspector.findChildren(QAbstractButton)
                          if first.name in b.accessibleName()])

        def recent():
            listed = []

            class Menu(q.QMenu):
                def exec(menu, pos):
                    for action in menu.actions():
                        if action.text() == "Recent Folders":
                            listed.extend(a.text() for a in action.menu().actions())

            with patch.object(q, "QMenu", Menu):
                self.w.show_options_menu()
            return listed

        self.assertIn(first.name, recent())
        with patch.dict(q.SETTINGS, folder_history="off"):
            self.assertEqual(recent(), [])

class Insight(Folder):
    def select(self, *names):
        rows = self.rows()
        for name, row in rows.items():
            row.setSelected(name in names)

    def labels(self):
        return [w.text() for w in self.w._shell.inspector.findChildren(QLabel)]

    def scan(self):
        scanner = q.FolderScanner(str(self.root))
        results = []
        scanner.done.connect(results.append)
        scanner.run()
        return results[0]

    def test_selection_totals_show_in_the_status_line(self):
        self.write("a", 1000)
        self.write("b", 500, days=90)
        self.write("c", 1)
        self.open()
        self.select("a", "b")
        tip = self.w._shell.status.toolTip()
        self.assertIn("2</b> selected", tip)
        self.assertIn("1.5 kB", tip)
        self.assertIn(q.friendly_time((self.root / "b").stat().st_mtime), tip)
        self.select("a")
        self.assertNotIn("selected", self.w._shell.status.toolTip())
        self.assertIn(" free", self.w._shell.status.toolTip())

    def test_the_status_line_is_filled_before_the_scan_finishes(self):
        self.write("a")
        with patch.object(q.QuickView, "_folder_inspector"):
            self.open()
        self.assertIn("item", self.w._shell.status.toolTip())

    def test_rules_select_by_age_size_and_type(self):
        self.write("old.txt", 1, days=90)
        self.write("big.bin", 11_000_000)
        self.write("pic.png", 1)
        self.open()

        def choose(label):
            menu = listing.select_menu(self.w)
            next(a for a in menu.actions() if a.text() == label).trigger()
            return sorted(item.text(0) for item in self.view.selectedItems())

        self.assertEqual(choose("Older Than 30 Days"), ["old.txt"])
        self.assertEqual(choose("Larger Than 10 MB"), ["big.bin"])
        self.assertEqual(choose("All Images"), ["pic.png"])
        self.assertIn("Select by Rule…", dict(file_tools.actions(self.w, str(self.root))))

    def test_scan_warns_about_unreadable_folders_and_broken_links(self):
        os.symlink("nowhere", self.root / "gone")
        os.symlink("loop", self.root / "loop")
        (self.root / "locked").mkdir()
        (self.root / "locked").chmod(0)
        self.addCleanup((self.root / "locked").chmod, 0o755)
        self.open()
        result = self.scan()
        self.assertEqual(result["broken_links"], 2)
        self.assertEqual(result["unreadable"], 0 if os.geteuid() == 0 else 1)
        self.w._folder_inspector(str(self.root), result)
        self.assertIn("Broken Links", self.labels())

    def test_changes_since_the_last_visit_are_listed(self):
        kept = self.write("kept", 1, days=5)
        self.write("edited", 1, days=5)
        self.write("dropped", 1)
        self.open()
        self.assertNotIn("Since Last Visit", self.sections())
        self.write("edited", 9)
        self.write("added")
        (self.root / "dropped").unlink()
        self.open()
        self.assertIn("Since Last Visit", self.sections())
        _recent, changes = self.w._folder_memory
        self.assertEqual(changes, {"New": ["added"], "Changed": ["edited"], "Removed": ["dropped"]})
        self.assertTrue(kept.exists())

    def sections(self):
        return [s.accessibleName() for s in self.w._shell.inspector._sections]

class Overview(Folder):
    def test_contents_age_and_type_share_one_section_with_one_measure_button(self):
        self.write("a.txt", 3000)
        self.write("b.png", 10, days=90)
        self.open()
        scanner = q.FolderScanner(str(self.root))
        results = []
        scanner.done.connect(results.append)
        scanner.run()
        self.w._folder_inspector(str(self.root), results[0])
        panel = self.w._shell.inspector

        def flush():
            QApplication.sendPostedEvents(None, QEvent.DeferredDelete)

        def button(name):
            return next(b for b in panel.findChildren(QPushButton) if b.accessibleName() == name)

        def shown():
            flush()
            return {w.text() for w in panel.findChildren(QLabel)}

        flush()
        heads = [s.accessibleName() for s in panel._sections]
        self.assertIn("Contents", heads)
        self.assertNotIn("Age", heads)
        self.assertNotIn("File Types", heads)
        tabs = {b.text(): b for b in panel.findChildren(QPushButton)
                if b.accessibleDescription() == "Breakdown"}
        self.assertEqual(list(tabs), ["Kind", "Age", "Type"])
        self.assertNotIn(".png  ·  1", shown())
        tabs["Type"].click()
        self.assertIn(".png  ·  1", shown())
        tabs["Age"].click()
        self.assertIn("Over 30 Days  ·  1", shown())
        measure = button("Measure by Size")
        measure.click()
        self.assertEqual(measure.accessibleName(), "Measure by Count")
        # The choice survives a rebuild of the sidebar.
        self.w._folder_inspector(str(self.root), results[0])
        self.assertIn("Over 30 Days  ·  1", shown())
        self.assertEqual(button("Measure by Count").text(), "Count")

class Sidebar(Folder):
    def scanned(self):
        scanner = q.FolderScanner(str(self.root))
        results = []
        scanner.done.connect(results.append)
        scanner.run()
        self.w._folder_scan_data = results[0]
        self.w._folder_inspector(str(self.root), results[0])
        QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        return self.w._shell.inspector

    def heads(self):
        return [s.accessibleName() for s in self.scanned()._sections]

    def test_name_keeps_room_in_a_narrow_list_by_dropping_other_columns(self):
        self.write("a-rather-long-file-name.txt")
        self.open()
        self.view.setFixedWidth(330)
        QApplication.processEvents()
        self.assertGreaterEqual(self.view.columnWidth(0), 120)
        self.assertFalse(self.view.isColumnHidden(3))  # dates stay at the usual width
        self.assertTrue(self.view.isColumnHidden(2))
        self.view.setFixedWidth(900)
        QApplication.processEvents()
        self.assertFalse(self.view.isColumnHidden(2))

    def test_largest_files_has_one_heading(self):
        self.write("a", 10)
        self.open()
        heads = self.heads()
        self.assertIn("Largest Files", heads)
        self.assertNotIn("Storage", heads)
        nested = [b.accessibleName() for b in self.w._shell.inspector.findChildren(QPushButton, "inspHead")]
        self.assertNotIn("Largest", nested)

    def test_warnings_come_first(self):
        self.write("a")
        os.symlink("nowhere", self.root / "gone")
        self.open()
        self.assertEqual(self.heads()[0], "Warnings")

    def test_a_type_row_lists_every_file_of_that_type_and_clears_again(self):
        self.write("a.zip")
        self.write("sub/b.zip")
        self.write("c.txt")
        self.open()
        panel = self.scanned()

        def button(name):
            return next(b for b in panel.findChildren(QPushButton)
                        if b.accessibleName() == name or b.text() == name)

        button("Type").click()
        button(".zip  ·  2").click()
        self.view = self.w._folder_view
        self.assertEqual(sorted(self.rows()), ["a.zip", "sub/b.zip"])
        filters = self.w._shell.filters
        self.assertTrue(filters.suffix_chips[".zip"].isChecked())
        filters.reset()
        self.view = self.w._folder_view
        self.assertEqual(sorted(self.rows()), ["a.zip", "c.txt", "sub"])


if __name__ == "__main__":
    unittest.main()
