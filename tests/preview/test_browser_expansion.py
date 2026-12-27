import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QComboBox, QLineEdit, QListWidget, QPushButton

from qv.app import window as q
from qv.desktop import config
from qv.rendering import renderers
from tests.support.qt import Job, app


class BrowserExpansion(unittest.TestCase):
    @unittest.skipUnless(shutil.which("git"), "Requires git")
    def test_folder_groups_repository_copy_and_archive_commands_in_pairs(self):
        subprocess.run(["git", "init", "-q", self.root], check=True)
        with patch.dict(q.SETTINGS, project_preview="on", enhanced_previews="on"), patch.object(q, "QThreadPool"):
            self.w.show_files([str(self.root)])
            self.w._shell.set_side_width(344)
            QTest.qWait(40)
            buttons = {b.text(): b for b in self.w._shell.inspector.findChildren(QPushButton)}
            for left, right in (("Repository", "Clone Repository…"), ("Copy Listing", "Copy File"),
                                ("Create Archive", "Find Duplicates")):
                self.assertGreater(buttons[right].x(), buttons[left].x())
                self.assertEqual(buttons[left].y(), buttons[right].y())

    def test_project_rankings_can_exclude_generated_files_without_changing_totals(self):
        (self.root / "node_modules").mkdir()
        (self.root / "node_modules/lib.js").write_bytes(b"x" * 800)
        (self.root / "app.js").write_text("Hello")
        scanner = q.FolderScanner(str(self.root))
        results = []
        scanner.done.connect(results.append)
        scanner.run()
        self.assertEqual(results[0]["total"], 805)
        self.assertEqual(results[0]["source_rankings"]["largest"], [(5,str(self.root / "app.js"))])
        with patch.object(q, "QThreadPool") as pool:
            self.w.show_files([str(self.root)])
        pool.globalInstance().start.call_args.args[0]()
        app.processEvents()
        inspector = self.w._shell.inspector
        button = next(b for b in inspector.findChildren(QPushButton) if b.text()=="All Files")
        button.click()
        app.processEvents()
        self.assertTrue(any(b.isVisible() and "lib.js" in b.accessibleName()
                            for b in inspector.findChildren(QPushButton)))

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        jobs = patch.object(q, "SandboxJob", Job)
        jobs.start()
        self.addCleanup(jobs.stop)
        self.w = q.QuickView()
        self.addCleanup(self.w.deleteLater)
        self.addCleanup(self.w.dismiss)

    def test_preferences(self):
        path = self.root / "settings"
        path.write_text("[folders]\nfolder_mode=auto\n[media]\nsubtitle_cps=256\n")
        settings = config.load(str(path))
        self.assertEqual(settings["folder_mode"], "auto")
        self.assertEqual(settings["subtitle_cps"], 60)
        self.assertEqual(settings["reading_position"], "off")
        self.assertEqual(settings["log_latest"], "on")

    def test_adaptive_navigation(self):
        photos = self.root / "Photos"
        photos.mkdir()
        for name in ("a.jpg", "b.png", "c.jpg", "readme.txt"):
            (photos / name).touch()
        with patch.dict(q.SETTINGS, folder_mode="auto", folder_preview="on"):
            self.w._folder_mode = "Auto"
            self.w.show_files([str(self.root)])
            self.assertEqual(self.w._shell.current_mode, "List")
            self.w.open_externally()
            self.assertEqual(self.w._shell.current_mode, "Grid")
            self.assertIsNotNone(self.w._shell.findChild(q.QWidget, "selectionPreview"))
            back = next(
                b
                for b in self.w._shell.findChildren(QPushButton)
                if b.toolTip() == str(self.root)
            )
            back.click()
            self.assertEqual(self.w.current_path, str(self.root))

    def test_project_storage_avoids_symlinks_and_nested_double_counting(self):
        for path in (
            "node_modules/mod/build/code",
            "target/a",
            ".cache/object",
            "src/main",
        ):
            file = self.root / path
            file.parent.mkdir(parents=True)
            file.write_bytes(b"hello")
        (self.root / "build").symlink_to(self.root / "target")
        with patch.dict(q.SETTINGS, show_hidden="on"):
            scan = q.FolderScanner(str(self.root))
            result = {}
            scan.done.connect(result.update)
            scan.run()
        self.assertEqual(
            result["project"], {"Dependencies": 5, "Build Outputs": 5, "Caches": 5}
        )

    def chip(self, name):
        return next(b for b in self.w._shell.findChildren(QPushButton, "typeChip")
                    if b.accessibleName() == name)

    def test_empty_folder_keeps_contents_unobstructed(self):
        with patch.object(q, "QThreadPool"):
            self.w.show_files([str(self.root)])
        app.processEvents()
        self.assertFalse(any(b.isVisible() for b in self.w._shell.findChildren(QPushButton, "typeChip")))

    def browse_button(self):
        return next(b for b in self.w._shell.findChildren(QPushButton)
                    if b.accessibleName() == "Browse")

    def test_browse_floats_over_folder_and_reopens_with_shortcut_and_icon(self):
        (self.root / "notes.txt").touch()
        with patch.object(q, "QThreadPool"):
            self.w.show_files([str(self.root)])
        app.processEvents()
        shell = self.w._shell
        query = shell.findChild(QLineEdit, "filterName")
        self.assertFalse(shell.inspector.isAncestorOf(query))
        self.assertFalse(query.isVisible())
        button = self.browse_button()
        self.assertFalse(button.icon().isNull())
        self.assertIn("Ctrl+B", button.toolTip())
        if shell.side_btn.isChecked():
            shell.side_btn.click()
        app.processEvents()
        bounds = shell.body().geometry()
        button.click()
        app.processEvents()
        self.assertTrue(query.hasFocus())
        self.assertEqual(shell.body().geometry(), bounds)
        QTest.keyClicks(query, "notes")
        QTest.keyClick(query, q.Qt.Key_Escape)
        app.processEvents()
        self.assertFalse(query.isVisible())
        self.assertIn("1 Filter", button.toolTip())
        self.assertTrue(button.isChecked())
        self.assertTrue(self.w.isVisible())
        QTest.keyClick(self.w, q.Qt.Key_B, q.Qt.ControlModifier)
        app.processEvents()
        self.assertTrue(query.hasFocus())
        self.assertEqual(query.text(), "notes")
        shell.filters.clear.click()
        QTest.keyClick(query, q.Qt.Key_B, q.Qt.ControlModifier)
        app.processEvents()
        self.assertFalse(query.isVisible())
        self.assertFalse(button.isChecked())
        button.click()
        app.processEvents()
        self.assertTrue(query.hasFocus())
        self.w.dismiss()
        self.assertIsNone(app.activePopupWidget())
        self.w.show_files([str(self.root)])
        app.processEvents()
        QTest.keyClick(self.w, q.Qt.Key_B, q.Qt.ControlModifier)
        app.processEvents()
        self.assertTrue(self.w._shell.findChild(QLineEdit, "filterName").hasFocus())

    def test_browse_uses_enabled_listing_when_list_is_disabled(self):
        (self.root / "notes.txt").touch()
        (self.root / "photo.png").touch()
        self.w._folder_mode = "Treemap"
        with patch.object(q, "QThreadPool"), patch.dict(
            q.SETTINGS, folder_view_list="off", folder_view_treemap="on", folder_remember="off"
        ):
            self.w.show_files([str(self.root)])
            app.processEvents()
            self.assertEqual(self.w._shell.current_mode, "Treemap")
            self.browse_button().click()
            self.chip("Images").click()
            self.assertEqual(self.w._shell.current_mode, "Grid")
            self.assertEqual(self.w._folder_view.count(), 1)
            self.assertEqual(self.w._folder_view.currentItem().text(), "photo.png")
            QTest.keyClick(app.focusWidget(), q.Qt.Key_Escape)
            self.w._shell.activate_mode("Treemap")
            self.w.open_find()
            self.assertEqual(self.w._shell.current_mode, "Grid")
            self.assertTrue(self.w._find_input.isVisible())

    def test_folder_count_and_size_keep_filters_and_measure_empty_files(self):
        (self.root / "one.png").write_bytes(b"abc")
        (self.root / "two.txt").touch()
        (self.root / "three.txt").touch()
        with patch.object(q, "QThreadPool"):
            self.w.show_files([str(self.root)])
        panel = self.w._shell.inspector
        self.chip("Images").click()
        for label, expected, amount in (("Count", "33%", "1 item"), ("Size", "100%", "3 bytes")):
            app.sendPostedEvents(None, q.QEvent.DeferredDelete)
            measure = next(b for b in panel.findChildren(QPushButton)
                           if b.accessibleName().startswith("Measure by"))
            if measure.text() != label:
                measure.click()
            app.sendPostedEvents(None, q.QEvent.DeferredDelete)
            app.processEvents()
            ring = panel.findChild(q.QLabel, "contentsRing")
            self.assertEqual(ring.text().partition("<br>")[0], expected)
            self.assertIn(amount, ring.accessibleDescription())
            self.assertTrue(self.chip("Images").isChecked())
            self.assertEqual(panel.horizontalScrollBar().maximum(), 0)

    def test_folder_legend_and_ring_share_space_above_eight_extensions(self):
        for suffix in ("pak", "so", "dat", "hyb", "bin", "png", "json", "py"):
            (self.root / f"demo.{suffix}").write_bytes(b"example")
        with patch.object(q, "QThreadPool") as pool:
            self.w.show_files([str(self.root)])
            pool.globalInstance().start.call_args.args[0]()
        shell = self.w._shell
        panel = shell.inspector
        for width in (344, 250):
            shell.set_side_width(width)
            app.processEvents()
            panel.widget().layout().activate()
            ring = panel.findChild(q.QLabel, "contentsRing")
            row = ring.buttons[0]
            self.assertLess(row.mapTo(panel, row.rect().topLeft()).y(),
                            ring.mapTo(panel, ring.rect().bottomLeft()).y())
            below = panel._sections[1]  # the section after Contents stays in view
            self.assertLess(below.mapTo(panel, below.rect().topLeft()).y(), 505)
            self.assertEqual(panel.horizontalScrollBar().maximum(), 0)

    def test_contents_ring_filters_files_and_tracks_combined_share(self):
        for name, data in (("photo.png", "abc"), ("notes.txt", "d")):
            (self.root / name).write_text(data)
        with patch.object(q, "QThreadPool"):
            self.w.show_files([str(self.root)])
        app.processEvents()
        panel = self.w._shell.inspector
        ring = panel.findChild(q.QLabel, "contentsRing")
        self.assertIsNotNone(ring)
        QTest.mouseClick(ring, q.Qt.LeftButton, pos=q.QPoint(ring.width()-10, ring.height()//2))
        self.assertTrue(self.chip("Images").isChecked())
        QTest.mouseMove(ring, ring.rect().center())
        self.assertIn("75%", ring.text())
        self.chip("Documents").click()
        self.assertIn("100%", ring.text())
        self.assertIn("4 bytes", ring.accessibleDescription())
        self.assertEqual(panel.horizontalScrollBar().maximum(), 0)

    def test_folder_contents_filters_combine_with_names_and_survive_scan_and_mode(self):
        for name, content in (("a.png", "abc"), ("b.txt", "d"), ("c.py", "")):
            (self.root / name).write_text(content)
        self.w._folder_mode = "List"
        with patch.object(q, "QThreadPool") as pool:
            self.w.show_files([str(self.root)])
        shell = self.w._shell
        bar = shell.findChild(q.views.StackBar)
        app.processEvents()
        QTest.mouseClick(bar, q.Qt.LeftButton, pos=q.QPoint(5, 4))
        self.assertTrue(self.chip("Images").isChecked())
        self.assertTrue(self.browse_button().isChecked())
        self.assertIn("1 Filter", self.browse_button().accessibleDescription())
        self.assertEqual(self.w._folder_view.topLevelItemCount(), 1)
        self.assertEqual(self.w._folder_view.currentItem().text(0), "a.png")
        pool.globalInstance().start.call_args.args[0]()
        app.sendPostedEvents(None, q.QEvent.DeferredDelete)
        app.processEvents()
        legend = next(b for b in shell.findChildren(QPushButton, "inspItem")
                      if b.accessibleName().startswith("Images"))
        legend.setFocus()
        app.processEvents()
        self.assertIn("75.0%", legend.accessibleDescription())
        self.assertEqual(legend.findChild(q.QLabel, "inspVal").text(), "3 bytes · 75%")
        self.assertTrue(self.chip("Images").isChecked())
        self.chip("Documents").click()
        self.assertEqual(self.w._folder_view.topLevelItemCount(), 2)
        query = shell.findChild(QLineEdit, "filterName")
        self.browse_button().click()
        app.processEvents()
        QTest.keyClicks(query, "B.")
        self.assertTrue(query.hasFocus())
        self.assertIn("3 Filters", shell.browse.findChild(q.QLabel, "browseTitle").text())
        shell.activate_mode("Grid")
        self.assertEqual(self.w._folder_view.count(), 1)
        self.assertEqual(self.w._folder_view.currentItem().text(), "b.txt")
        self.chip("Clear").click()
        self.assertEqual(self.w._folder_view.count(), 3)
        self.assertEqual(query.text(), "")

    def test_nested_categories_filter_containing_folders_and_exclude_unrelated_ones(self):
        for path in ("photos/a.png", "photos/README.txt", "letters/b.txt"):
            file = self.root / path
            file.parent.mkdir(exist_ok=True)
            file.write_bytes(b"abc")
        self.w._folder_mode = "Tree"
        with patch.object(q, "QThreadPool") as pool:
            self.w.show_files([str(self.root)])
            pool.globalInstance().start.call_args.args[0]()
        app.sendPostedEvents(None, q.QEvent.DeferredDelete)
        self.chip("Images").click()
        tree = self.w._folder_view
        self.assertEqual(tree.topLevelItemCount(), 1)
        photos = tree.topLevelItem(0)
        self.assertEqual(photos.text(0), "photos")
        photos.setExpanded(True)
        self.assertEqual(photos.childCount(), 1)
        self.assertEqual(photos.child(0).text(0), "a.png")

    def test_archive_names_keep_room_in_a_narrow_listing(self):
        archive = self.root / "test.zip"
        with ZipFile(archive, "w") as z:
            z.writestr("a-rather-long-member-name.txt", b"memo" * 100)
        with archive.open("rb") as fd:
            listing = renderers.list_archive(fd.fileno(), archive.name)
        self.w.show_files([str(archive)])
        self.w._render_job.frame(json.dumps(listing).encode())
        tree = self.w._archive_tree
        tree.setFixedWidth(330)
        app.processEvents()
        self.assertGreaterEqual(tree.columnWidth(0), 120)
        self.assertFalse(tree.isColumnHidden(1))

    def test_archive_filter_and_encoding_preserve_original_id(self):
        archive = self.root / "test.zip"
        with ZipFile(archive, "w") as z:
            z.writestr("nested/cafe.png", b"photo")
            z.writestr("other/notes.txt", b"memo")
        archive.write_bytes(archive.read_bytes().replace(b"cafe.png", b"caf\xe9.png"))
        with archive.open("rb") as fd:
            listing = renderers.list_archive(fd.fileno(), archive.name)
        self.w.show_files([str(archive)])
        self.w._render_job.frame(json.dumps(listing).encode())
        shell = self.w._shell
        encoding = shell.findChild(QComboBox, "archiveEncoding")
        app.processEvents()
        self.assertFalse(encoding.isVisible())
        self.browse_button().click()
        app.processEvents()
        self.assertTrue(encoding.isVisible())
        encoding.setCurrentIndex(encoding.findData("cp1252"))
        self.chip("Images").click()
        self.assertEqual(self.w._archive_tree.topLevelItemCount(), 1)
        self.chip("Documents").click()
        self.assertEqual(self.w._archive_tree.topLevelItemCount(), 2)
        query = shell.findChild(QLineEdit, "filterName")
        query.setText("CAFÉ")
        QTest.keyClick(query, q.Qt.Key_Return)
        app.processEvents()
        self.assertFalse(encoding.isVisible())
        QTest.keyClick(self.w, q.Qt.Key_B, q.Qt.ControlModifier)
        app.processEvents()
        self.assertTrue(encoding.isVisible())
        self.assertEqual(encoding.currentData(), "cp1252")
        self.assertEqual(query.text(), "CAFÉ")
        QTest.keyClick(query, q.Qt.Key_Escape)
        tree = self.w._archive_tree
        self.assertEqual(tree.topLevelItemCount(), 1)
        row = tree.topLevelItem(0).child(0)
        self.assertEqual(row.text(0), "café.png")
        tree.setCurrentItem(row)
        app.processEvents()
        from qv.preview import file_tools

        with patch.object(file_tools, "save_copy") as save:
            file_tools._run(self.w, str(archive), "Extract Selected")
            self.w._action_job.frame(b"photo")
            self.w._action_job.done(True, "")
            self.assertEqual(save.call_args.args[2], "café.png")
        self.w.open_externally()
        self.assertEqual(self.w._render_job.request["member"], listing["entries"][0][0])

    @unittest.skipUnless(shutil.which("zip"), "zip needed to create test fixture")
    def test_encrypted_zip_member(self):
        (self.root / "file").write_bytes(b"hello")
        subprocess.run(
            ["zip", "-q", "-P", "example", "a.zip", "file"], cwd=self.root, check=True
        )
        with (self.root / "a.zip").open("rb") as file:
            with self.assertRaises(RuntimeError):
                renderers.read_archive_member(file.fileno(), "file", password="wrong")
            self.assertEqual(
                renderers.read_archive_member(
                    file.fileno(), "file", password="example"
                ),
                b"hello",
            )

    def test_volume_and_comic_routing(self):
        for name, kind in [
            ("book.cbt", "extra"),
            ("book.cb7", "extra"),
            ("f.zipx", "archive"),
            ("source.tar.lz4", "archive"),
            ("photos.7z.002", "archive"),
        ]:
            path = self.root / name
            path.touch()
            self.assertEqual(self.w.classify(str(path))[0], kind, name)

    def test_palette_finds_actions_for_selection(self):
        path = self.root / "notes.txt"
        path.write_text("notes")
        self.w.show_files([str(path)])
        self.w._render_job.frame(json.dumps({"text": "notes"}).encode())
        self.w.show_actions()
        field = self.w.findChild(QLineEdit, "actionSearch")
        self.assertEqual(
            field.window().palette().window().color(), q.QColor(self.w.theme["bg"])
        )
        field.setText("copy path")
        results = self.w.findChild(QListWidget, "actionResults")
        self.assertEqual(results.count(), 1)
        field.returnPressed.emit()
        self.assertEqual(app.clipboard().text(), str(path))

    def test_batch_conflicts_and_publish_race(self):
        from qv.preview.file_tools import publish_copy
        from qv.preview.quick_actions import plan_images

        paths = [
            self.root / name for name in ("one.png", "one.jpg", "two.jpg", "three.jpg")
        ]
        for p in paths:
            p.touch()
        (self.root / "two.webp").symlink_to(self.root / "missing")
        plan = plan_images(paths, self.root, "webp")
        self.assertEqual(
            [r[2] for r in plan], ["Ready", "Duplicate Name", "Already Exists", "Ready"]
        )
        target = plan[-1][1]
        target.write_bytes(b"existing")
        with self.assertRaises(FileExistsError):
            publish_copy(target, b"copy")
        self.assertEqual(target.read_bytes(), b"existing")

    @unittest.skipUnless(shutil.which("git") and q.find_bwrap(), "Git sandbox required")
    def test_worktrees_distinguish_local_changes_and_uninspected_locations(self):
        from qv.documents import project_view
        from qv.documents.extra_formats import repository_command

        root = self.root / "repo"
        subprocess.run(["git", "init", "-q", "-b", "main", str(root)], check=True)
        subprocess.run(
            [
                "git",
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.org",
                "commit",
                "--allow-empty",
                "-qm",
                "base",
            ],
            cwd=root,
            check=True,
        )
        other = self.root / "sibling"
        subprocess.run(
            ["git", "worktree", "add", "-q", "-b", "develop", str(other)],
            cwd=root,
            check=True,
        )
        (root / "new.txt").touch()
        (root / "build").mkdir()
        (root / "build/tracked.txt").touch()
        (root / "build/local.txt").touch()
        subprocess.run(["git", "add", "build/tracked.txt"], cwd=root, check=True)
        result = subprocess.run(
            repository_command(root), input=b"", capture_output=True, check=True
        )
        doc = json.loads(result.stdout)
        self.w.current_path = str(root)
        tabs = project_view.overview(
            self.w, self.w._make_shell(self.w._file_icon(str(root), True)), doc
        )
        self.addCleanup(tabs.deleteLater)
        view = next(
            tabs.widget(i)
            for i in range(tabs.count())
            if tabs.tabText(i) == "Worktrees"
        )
        self.assertEqual(doc["tracked_storage"], {"Build Outputs": 1})
        self.assertEqual(view.topLevelItem(0).text(1), "main")
        self.assertEqual(view.topLevelItem(0).text(2), "Modified")
        self.assertEqual(view.topLevelItem(1).text(0), str(other))
        self.assertEqual(view.topLevelItem(1).text(2), "Not Inspected")

    def test_multipart_distinguishes_missing_part(self):
        from qv.preview.archive_options import volume_notice

        path = self.root / "recording.7z.002"
        self.assertIn("Missing recording.7z.001", volume_notice(path))
        (self.root / "recording.7z.001").touch()
        self.assertNotIn("Missing", volume_notice(path))
        self.assertEqual(volume_notice("data.001"), "")
        (self.root / "Photos.zip.001").touch()
        self.assertNotIn("Missing", volume_notice(self.root / "Photos.zip.002"))

    def test_git_overview_and_formatted_tabs(self):
        from qv.desktop.theme import ARTWORK
        from qv.documents.extra_formats import _present

        self.w.current_path = str(self.root)
        shell = self.w._make_shell("folder")
        doc = {
            "kind": "Repository",
            "stats": [["Branch", "main"]],
            "changes": [[" M", "app.py"], ["??", "notes.md"]],
            "contributors": 2,
            "branches": ["main"],
            "tags": ["v1"],
            "totals": [],
            "languages": {"Python": 2, "Go": 1},
            "graph": ["* abc1234 (HEAD -> main) Fix labels"],
            "worktrees": [["/work", "main"]],
            "readme_path": "README.md",
            "dependencies": {"requirements.txt": "package==3"},
        }
        with patch.dict(q.SETTINGS, project_preview="on", enhanced_previews="on"):
            _present(self.w, self.w.current_path, shell, doc, {})
        app.processEvents()
        logo = q.QIcon(str(ARTWORK / "file-type-git.png"))
        self.assertFalse(logo.isNull())
        self.assertEqual(
            shell.bar.findChild(q.QLabel, "infoIcon").pixmap().toImage(),
            logo.pixmap(22).toImage(),
        )
        tabs = shell.body()
        pages = {tabs.tabText(i): tabs.widget(i) for i in range(tabs.count())}
        self.assertFalse(pages["Overview"].topLevelItem(0).icon(0).isNull())
        self.assertTrue(shell.inspector.findChildren(q.views.StackBar))
        listing = pages["Changes"].findChild(QListWidget)
        selected = next(b for b in shell.inspector.findChildren(QPushButton) if b.accessibleName()=="Untracked")
        selected.click()
        self.assertIs(tabs.currentWidget(), pages["Changes"])
        self.assertEqual(listing.currentRow(), 1)
        self.assertIn("Modified", listing.item(0).text())
        self.assertIn("Untracked", listing.item(1).text())
        self.assertNotEqual(listing.item(0).foreground(), listing.item(1).foreground())
        self.assertNotEqual(
            pages["Worktrees"].topLevelItem(0).foreground(2).style(), q.Qt.NoBrush
        )
        for label in ("History", "Dependencies"):
            self.assertTrue(
                pages[label].document().firstBlock().layout().formats(), label
            )
        (self.root / "README.md").write_text("# Title")
        (self.root / "notes.md").write_text("# Notes")
        self.w.show()
        tabs.setCurrentWidget(pages["README"])
        app.processEvents()
        self.assertEqual(shell.file_preview.current_path, str(self.root / "README.md"))
        tabs.setCurrentWidget(pages["Changes"])
        listing.setCurrentRow(1)
        app.processEvents()
        self.assertEqual(shell.file_preview.current_path, str(self.root / "notes.md"))
        self.assertEqual(shell.file_preview._render_job.request["op"], "mdhtml")

    def test_lz4_limit_applies_to_member(self):
        try:
            import libarchive
        except (ImportError, OSError):
            self.skipTest("libarchive unavailable")
        path = self.root / "test.tar.lz4"
        with libarchive.file_writer(str(path), "ustar", "lz4") as output:
            output.add_file_from_memory("note.txt", 6, b"sample")
        with path.open("rb") as f:
            self.assertEqual(renderers.list_archive(f.fileno(), path.name)["total"], 6)
            self.assertEqual(
                renderers.read_archive_member(
                    f.fileno(), "note.txt", archive_name=path.name
                ),
                b"sample",
            )
            with self.assertRaises(RuntimeError):
                renderers.read_archive_member(
                    f.fileno(), "note.txt", limit=5, archive_name=path.name
                )

    @unittest.skipUnless(
        Path("/usr/bin/7z").exists(), "7z needed for encrypted headers"
    )
    def test_locked_directory_and_member(self):
        (self.root / "sample.txt").write_text("contents")
        subprocess.run(
            ["7z", "a", "-mhe=on", "-pexample", "test.7z", "sample.txt"],
            cwd=self.root,
            check=True,
            capture_output=True,
        )
        with (self.root / "test.7z").open("rb") as file:
            fd = file.fileno()
            self.assertTrue(renderers.list_archive(fd, "test.7z")["locked"])
            listing = renderers.list_archive(fd, "test.7z", password="example")
            self.assertEqual(listing["entries"][0][0], "sample.txt")
            with self.assertRaises(RuntimeError):
                renderers.read_archive_member(
                    fd, "sample.txt", archive_name="test.7z", password="wrong"
                )
            self.assertEqual(
                renderers.read_archive_member(
                    fd, "sample.txt", archive_name="test.7z", password="example"
                ),
                b"contents",
            )

    def test_side_preview_follows_sidebar_visibility(self):
        from PySide6.QtTest import QTest

        (self.root / "note.txt").write_text("A note")
        with patch.dict(q.SETTINGS, folder_preview="on"):
            self.w.show_files([str(self.root)])
            QTest.qWait(260)
            shell = self.w._shell
            preview = shell.findChild(q.QWidget, "selectionPreview")
            self.assertTrue(preview.isVisible())
            self.assertIn("#" + preview.objectName(), preview.styleSheet())
            shell.side_btn.click()
            self.assertFalse(preview.isVisible())
            shell.side_btn.click()
            self.assertTrue(preview.isVisible())

    def test_encrypted_sibling_requires_password(self):
        from PySide6.QtCore import QTimer

        archive = self.root / "private.zip"
        archive.touch()
        self.w.show_files([str(archive)])
        self.w._render_job.frame(
            json.dumps(
                {"entries": [["a.txt", 1], ["b.txt", 1, False, 1, True]]}
            ).encode()
        )
        self.w._open_member(self.w._archive_tree.topLevelItem(0))
        self.assertEqual(self.w._render_job.request.get("member"), "a.txt")
        self.w._render_job.frame(b"a")
        self.w._render_job.done(True, "")
        app.processEvents()
        modes = []

        def unlock():
            dialog = app.activeModalWidget()
            field = dialog.findChild(QLineEdit)
            modes.append(field.echoMode())
            field.setText("example")
            dialog.accept()

        QTimer.singleShot(0, unlock)
        self.assertTrue(self.w._step_member(1))
        self.assertEqual(modes, [QLineEdit.Password])
        self.assertEqual(self.w._render_job.request.get("password"), "example")

    def test_locked_listing_only_offers_unlock(self):
        archive = self.root / "private.7z"
        archive.touch()
        self.w.show_files([str(archive)])
        self.w._render_job.frame(b'{"entries":[],"locked":true}')
        self.assertNotIn("Flat List", self.w._shell.available_modes)

    def test_batch_convert_from_comparison(self):
        from PySide6.QtCore import QTimer

        from qv.preview import file_tools

        files = [self.root / name for name in ("a.jpg", "b.jpg")]
        for path in files:
            path.touch()
        self.w.show_files(list(map(str, files)))
        self.assertEqual(self.w.current_kind, "compare")
        actions = dict(
            action for group in self.w._file_actions(str(files[0])) for action in group
        )
        self.assertIn("Batch Convert", actions)

        def confirm():
            dialog = app.activeModalWidget()
            dialog.findChild(QComboBox).setCurrentText("PNG")
            dialog.accept()

        QTimer.singleShot(0, confirm)
        actions["Batch Convert"]()
        for path in files:
            job = self.w._action_job
            self.assertEqual(job.request["format"], "PNG")
            job.frame(path.name.encode())
            job.done(True, "")
            self.assertEqual(path.with_suffix(".png").read_bytes(), path.name.encode())
        self.assertIsNone(self.w._action_job)
        for label in ["Open As", "Language Server", "Stop Language Server"]:
            self.assertIn(label, file_tools.LABELS)
