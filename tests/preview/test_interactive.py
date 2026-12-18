import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QPushButton, QWidget

from qv.app import window as q
from tests.support.qt import Job, app


class Interactive(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for guard in (
            patch.object(q, "SandboxJob", Job),
            patch.dict(q.SETTINGS, folder_mode="grid", project_preview="on"),
        ):
            guard.start()
            self.addCleanup(guard.stop)
        self.w = q.QuickView()
        self.addCleanup(self.w.deleteLater)
        self.addCleanup(self.w.pool.shutdown)
        self.addCleanup(self.w.dismiss)

    def button(self, text):
        return next(
            b for b in self.w._shell.findChildren(QPushButton) if b.text() == text
        )

    def test_navigation_and_git(self):
        (self.root / ".git").mkdir()
        (self.root / ".git/config").touch()
        folder = self.root / "My stuff"
        folder.mkdir()
        path = folder / "test.json"
        path.write_text("{}")
        self.w.show_files([str(path)])
        self.w._render_job.frame(b'{"valid":true,"tree":["object",null,null,0,[]]}')
        bar = self.w._shell.findChild(QWidget, "pathBar")
        self.assertIsNotNone(bar)
        self.assertTrue(bar.isVisibleTo(self.w._shell))
        self.w._shell.present(True)
        self.assertTrue(bar.isHidden())
        self.w._shell.present(False)
        self.button(self.root.name).click()
        self.assertEqual(self.w.current_path, str(self.root))
        with patch.object(q.extra_formats, "_show_repository") as show:
            self.button("Git").click()
            show.assert_called_once_with(self.w, str(self.root))

    def test_sunburst(self):
        child = self.root / "Photos"
        child.mkdir()
        (child / "a.png").write_bytes(b"abc")
        (child / ".hidden").write_bytes(b"abcde")
        (child / "loop").symlink_to(self.root)
        (self.root / "song.wav").write_bytes(b"1234567")
        with patch.object(q, "QThreadPool") as pool:
            self.w.show_files([str(self.root)])
            shell = self.w._shell
            self.assertIn("Sunburst", shell.available_modes)
            shell.activate_mode("Sunburst")
            pool.globalInstance().start.call_args.args[0]()
        chart = shell.body()
        app.processEvents()
        chart.grab()
        self.assertEqual(chart.total, 10)
        self.assertIs(shell._side, chart.legend)
        shell.activate_mode("List")
        self.assertIs(shell._side, shell.inspector)
        shell.activate_mode("Sunburst")
        chart = shell.body()
        app.processEvents()
        chart.grab()
        self.assertEqual(len(chart.arcs), 3)
        self.assertEqual(chart.legend.topLevelItem(0).text(0), "song.wav")
        self.assertEqual(chart.legend.topLevelItem(0).text(2), "70.0%")
        self.assertIn("Audio", chart.legend.topLevelItem(0).toolTip(0))
        self.assertIn("Folder", chart.legend.topLevelItem(1).toolTip(0))
        chart.legend.itemActivated.emit(chart.legend.topLevelItem(1), 0)
        self.assertEqual(self.w.current_path, str(child))

    def test_install_hands_package_to_desktop_only_on_click(self):
        path = self.root / "example.rpm"
        path.touch()
        with (
            patch.object(self.w, "_launch") as launch,
            patch("shutil.which", return_value="/usr/bin/plasma-discover"),
        ):
            self.w.show_files([str(path)])
            self.w._render_job.frame(
                b'{"kind":"RPM","rows":[["Name","App"],["Size","2048"],["Arch","x86_64"],["Version","2"]]}'
            )
            launch.assert_not_called()
            self.assertIn(
                "App", [l.text() for l in self.w._shell.body().findChildren(q.QLabel)]
            )
            self.assertTrue(self.button("Install Here").isEnabled())
            self.assertTrue(self.button("Install in Terminal").isEnabled())
            self.button("Install").click()
            launch.assert_called_once_with(
                ["plasma-discover", "--local-filename", "%f"], str(path), dismiss=False
            )

    def test_script_run_and_outline(self):
        from PySide6.QtWidgets import QMessageBox

        path = self.root / "foo; touch bar.sh"
        path.write_text("#!/bin/bash\nfoo() { :; }")
        with (
            patch.object(self.w, "_launch") as launch,
            patch("shutil.which", return_value="/usr/bin/xdg-terminal-exec"),
        ):
            self.w.show_files([str(path)])
            self.w._render_job.frame(
                b'{"text":"#!/bin/bash\\nfoo() { :; }","lexer":"Bash","outline":[["f","foo",2,0]]}'
            )
            self.assertEqual(
                self.w._shell.findChild(q.QLabel, "inspBadge").toolTip(), "Function"
            )
            run = self.button("Run Script")
            with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
                run.click()
            launch.assert_not_called()
            with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
                run.click()
                path.write_text("changed")
                run.click()
            launch.assert_called_once_with(
                ["xdg-terminal-exec", "--hold", "--", "/bin/bash", "%f"],
                str(path),
                dismiss=False,
            )

    def test_remote_images_require_opt_in(self):
        from qv.app import profiles
        from qv.app.settings import Settings
        from qv.documents import notes_ui

        settings = Settings()
        self.addCleanup(settings.deleteLater)
        self.assertFalse(settings.fields["markdown_remote"].isChecked())
        self.assertNotIn("markdown_remote", profiles.snapshot(settings))
        url = "https://test.example/picture.jpg"
        images = []
        with patch(
            "qv.documents.remote_images.fetch",
            return_value="data:image/jpeg;base64,AA==",
        ) as fetch:
            reader = notes_ui.ImageReader(self.root, [url])
            reader.done.connect(images.append)
            reader.run()
            fetch.assert_not_called()
            self.assertEqual(images, [{}])
            reader = notes_ui.ImageReader(self.root, [url], remote=True)
            reader.done.connect(images.append)
            reader.run()
            self.assertEqual(images[-1][url], "data:image/jpeg;base64,AA==")

    def test_remote_private_hosts_and_unsafe_schemes_rejected(self):
        from qv.documents.remote_images import fetch

        with patch("socket.create_connection", side_effect=OSError) as connect:
            for url in [
                "https://127.0.0.1/x",
                "https://[::1]/x",
                "https://169.254.169.254/x",
                "https://user@localhost/x",
                "http://example.com/img",
                "https://localhost:8080/x",
                "file:///etc/passwd",
            ]:
                self.assertIsNone(fetch(url, 1000, 3))
            connect.assert_not_called()

    def test_folder_controls_and_details(self):
        from PySide6.QtWidgets import QSlider

        (self.root / "sample.zsh").write_text("echo hello")
        with patch.object(q, "QThreadPool") as pool:
            self.w.show_files([str(self.root)])
            shell = self.w._shell
            pool.globalInstance().start.call_args.args[0]()
        app.processEvents()
        self.assertIsNotNone(shell.path_bar.findChild(QSlider))
        self.assertFalse(self.button(self.root.parent.name).icon().isNull())
        self.assertTrue(shell.segmented.picker.isVisibleTo(shell))
        heads = {
            b.accessibleName()
            for b in shell.inspector.findChildren(QPushButton, "inspHead")
        }
        self.assertTrue(
            {"Breakdown", "Actions", "Properties", "Permissions"} <= heads, heads
        )
        shell.activate_mode("List")
        self.assertIn("Zsh", shell.body().topLevelItem(0).text(2))
        shell.activate_mode("Masonry")
        gallery = shell.body()
        self.assertLess(
            gallery.sizeHintForIndex(gallery.model().index(0, 0)).height(),
            gallery.tile.height(),
        )

    def test_breakdown_shows_age_and_independent_rankings(self):
        import os

        from PySide6.QtWidgets import QLabel

        older = self.root / "old.txt"
        older.write_text("small")
        os.utime(older, (1234567890, 1234567890))
        (self.root / "recent.py").write_text("print(123)")
        with patch.object(q, "QThreadPool") as pool:
            self.w.show_files([str(self.root)])
            pool.globalInstance().start.call_args.args[0]()
        app.processEvents()
        inspector = self.w._shell.inspector
        heads = {b.accessibleName(): b for b in inspector.findChildren(QPushButton, "inspHead")}
        self.assertTrue({"Largest", "Newest", "Oldest"} <= heads.keys())
        labels = {l.text() for l in inspector.findChildren(QLabel)}
        self.assertTrue({"Last 24 Hours", "Over 30 Days"} <= labels)
        meters = inspector.findChildren(q.views.Bar)
        self.assertEqual(len(meters), 2)
        heads["Largest"].click()
        self.assertFalse(meters[0].isVisibleTo(inspector))
        self.assertTrue(heads["Newest"].isVisibleTo(inspector))
        heads["Breakdown"].click()
        self.assertFalse(heads["Newest"].isVisibleTo(inspector))
        heads["Breakdown"].click()
        self.assertFalse(meters[0].isVisibleTo(inspector))
        heads["Largest"].click()
        self.assertTrue(meters[0].isVisibleTo(inspector))

    def test_sunburst_folder_colour_matches_the_contents_palette(self):
        from qv.preview.sunburst import Sunburst

        chart = Sunburst(lambda path: None, dict(self.w.theme, accent="#feb802"))
        self.addCleanup(chart.deleteLater)
        self.assertEqual(chart.colour("Folder").name(), q.views.CATEGORY_COLOUR["Folders"])

    def test_properties_path_is_plain_with_compact_copy_action(self):
        from PySide6.QtWidgets import QLabel

        self.w.show_files([str(self.root)])
        self.addCleanup(app.clipboard().clear)
        inspector = self.w._shell.inspector
        label = next(x for x in inspector.findChildren(QLabel) if x.accessibleName() == str(self.root))
        self.assertNotEqual(label.objectName(), "inspField")
        copy = next(b for b in inspector.findChildren(QPushButton) if b.accessibleName() == "Copy Path")
        self.assertLessEqual(copy.width(), 24)
        copy.click()
        self.assertEqual(app.clipboard().text(), str(self.root))

    def test_inspector_categories_and_nested_permissions(self):
        from PySide6.QtCore import QEvent

        (self.root / "example.txt").write_text("example")
        (self.root / "empty").mkdir()
        with patch.object(q, "QThreadPool") as pool:
            self.w.show_files([str(self.root)])
            pool.globalInstance().start.call_args.args[0]()
        app.processEvents()
        app.sendPostedEvents(None, QEvent.DeferredDelete)
        inspector = self.w._shell.inspector
        self.assertIn("1 file · 1 folder", [b.accessibleName() for b in inspector.findChildren(q.QLabel)])
        heads = {b.accessibleName(): b for b in inspector.findChildren(QPushButton, "inspHead")}
        self.assertIn("by size", heads["Contents"].toolTip())
        self.assertNotIn("Partial Scan", self.w._shell.status.toolTip())
        for category in ("Contents", "File Types", "Breakdown"):
            self.assertFalse(heads[category].findChildren(q.QLabel, "inspNote"))
        permissions = heads["Permissions"]
        apply = self.button("Apply Permissions")
        self.assertFalse(apply.isVisibleTo(inspector))
        permissions.click()
        self.assertTrue(apply.isVisibleTo(inspector))
        heads["Properties"].click()
        self.assertFalse(permissions.isVisibleTo(inspector))
        self.assertFalse(apply.isVisibleTo(inspector))
        self.assertTrue(heads["Actions"].isVisibleTo(inspector))
        heads["Properties"].click()
        self.assertTrue(apply.isVisibleTo(inspector))
        categories = ["Contents", "File Types", "Breakdown", "Properties", "Permissions", "Actions"]
        icons = [heads[name].icon().pixmap(16).toImage() for name in categories]
        for index, icon in enumerate(icons):
            self.assertFalse(icon.isNull(), categories[index])
            self.assertNotIn(icon, icons[:index])

    def test_incomplete_folder_scan_has_one_notice_at_the_total(self):
        for name in ("a.txt", "b.txt"):
            (self.root / name).write_text("sample")
        with patch.object(q, "QThreadPool") as pool, patch.object(q.FolderScanner, "MAX_ENTRIES", 1):
            self.w.show_files([str(self.root)])
            pool.globalInstance().start.call_args.args[0]()
        app.processEvents()
        shell = self.w._shell
        self.assertEqual(shell.status.toolTip().count("Partial Scan"), 1)
        for note in shell.inspector.findChildren(q.QLabel, "inspNote"):
            self.assertNotIn("partial", note.accessibleName().lower())

    def test_permission_edit_checks_identity(self):
        from PySide6.QtWidgets import QCheckBox, QMessageBox

        self.w.show_files([str(self.root)])
        app.processEvents()
        next(b for b in self.w._shell.inspector.findChildren(QPushButton, "inspHead")
             if b.accessibleName() == "Permissions").click()
        box = next(
            b
            for b in self.w._shell.inspector.findChildren(QCheckBox)
            if b.accessibleName() == "Other Read"
        )
        box.click()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            self.button("Apply Permissions").click()
            self.assertEqual(self.root.stat().st_mode & 7, 4)
            box.click()
            self.root.chmod(0o705)
            self.button("Apply Permissions").click()
            self.assertEqual(self.root.stat().st_mode & 7, 5)

    def test_skill_and_unknown_content(self):
        import zipfile

        path = self.root / "sample.skill"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("demo/SKILL.md", "# Hello")
        self.assertEqual(self.w.classify(str(path))[0], "archive")
        path = self.root / "sample.weirdtype"
        path.write_bytes(b"\x00\xfe\x83\x14plain")
        self.w.show_files([str(path)])
        self.assertIn("Hex", self.w._shell.available_modes)
        self.assertIn("00 fe 83 14", self.w._shell.body().toPlainText().lower())

    @patch("qv.preview.launch._terminal", new=lambda: ["xdg-terminal-exec", "--"])
    def test_project_install_confirm_progress_and_terminal(self):
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QMessageBox, QProgressBar

        script = self.root / "install.sh"
        script.write_text("#!/bin/bash\nprintf 'done\\n'\n")
        with patch.object(q, "QThreadPool") as pool:
            self.w.show_files([str(self.root)])
            pool.globalInstance().start.call_args.args[0]()
        app.processEvents()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            self.button("Install Here").click()
            self.assertIsNone(getattr(self.w, "_install_process", None))
        with (
            patch.object(QMessageBox, "question", return_value=QMessageBox.Yes),
            patch.object(self.w, "_launch") as run,
        ):
            self.button("Install in Terminal").click()
            self.assertIn(str(script), run.call_args.args[0])
            self.button("Install Here").click()
            for _ in range(80):
                QTest.qWait(20)
                if self.w._install_process is None:
                    break
            bar = self.w._shell.findChild(QProgressBar, "installProgress")
            self.assertEqual(bar.value(), 100)
            script.write_text("exit 1")
            self.button("Install in Terminal").click()
            run.assert_called_once()

    def test_make_target_and_clone_are_explicit(self):
        from qv.preview.launch import clone_command, project_command

        path = self.root / "Makefile"
        path.write_text("all:\n\techo hello\n")
        self.assertIsNone(project_command(self.root))
        path.write_text("install: all\n\techo hello\n")
        self.assertEqual(project_command(self.root)[1][-1], "install")
        self.assertIsNone(clone_command("file:///etc", self.root))
        self.assertIsNone(clone_command("https://example.org/..", self.root))
        command = clone_command("https://example.org/my/app.git", self.root)
        self.assertIsNotNone(command)
        args, destination = command
        self.assertEqual(destination, self.root / "app")
        self.assertEqual(args[-1], str(destination))
