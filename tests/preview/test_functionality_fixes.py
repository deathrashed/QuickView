"""Regression coverage for media, folder search and text previews."""

import codecs
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QSlider

from qv.media.tools import Analysis, CuePoints
from qv.rendering.log_page import read_page
from tests.preview.test_folder_tools import Folder
from tests.support.fake_host import FakePreviewHost


class LogPages(unittest.TestCase):
    def test_utf16_both_orders_keep_records_and_density_across_pages(self):
        for bom, encoding in ((codecs.BOM_UTF16_LE, "utf-16-le"), (codecs.BOM_UTF16_BE, "utf-16-be")):
            with self.subTest(encoding=encoding), tempfile.TemporaryFile() as log:
                first = "INFO old\nWARN slow\n"
                last = "ERROR 🦉\n  café\nDEBUG x\n"
                log.write(bom + (first + last).encode(encoding))
                log.flush()
                limit = len(last.encode(encoding)) + 1
                page = read_page(log.fileno(), limit)
                self.assertEqual(page["text"], last)
                previous = read_page(log.fileno(), limit, end=page["start"])
                self.assertEqual((previous["start"], previous["text"]), (0, first))
                errors = read_page(log.fileno(), limit, start=previous["end"], level="Errors")
                self.assertEqual(errors["text"], "ERROR 🦉\n  café\n")
                self.assertEqual(errors["counts"]["Debug"], 1)
                self.assertEqual(errors["timeline"], [[1, 1, 0, 0, 0]])
                self.assertEqual(errors["errors"], [1])

    def test_utf16_oversize_lines_fit_the_utf8_highlighter_without_splitting_characters(self):
        with tempfile.TemporaryFile() as log:
            text = "🦉" * 30 + "猫" * 35
            size = log.write(text.encode("utf-16"))
            log.flush()
            for forwards in (True, False):
                result = ""
                offset = 0 if forwards else size
                while offset != (size if forwards else 0):
                    page = read_page(log.fileno(), 11, **{"start" if forwards else "end": offset})
                    self.assertGreater(page["end"], page["start"])
                    self.assertLessEqual(len(page["text"].encode()), 11)
                    offset = page["end" if forwards else "start"]
                    result = result + page["text"] if forwards else page["text"] + result
                self.assertEqual(result, text)


class GitPatterns(unittest.TestCase):
    def test_gitignore_keeps_whole_patterns_and_classifies_only_unescaped_prefixes(self):
        from qv.preview.build_inspector import analyze

        info = analyze(".gitignore", r"""# comment
My Files/
path\ with\ spaces
!"keep this.txt"
\!literal
\#notes
"quoted name"
""")
        self.assertEqual([(r[1], r[2], r[4]) for r in info["outline"]], [
            ("My Files/", "pattern", 2), ("path with spaces", "pattern", 3),
            ("keep this.txt", "exception", 4), ("!literal", "pattern", 5),
            ("#notes", "pattern", 6), ("quoted name", "pattern", 7)])

    def test_git_attributes_keeps_quoted_and_escaped_names_without_exposing_values(self):
        from qv.preview.build_inspector import analyze

        info = analyze(".gitattributes", '"my docs/*" text eol=lf\nmy\\ files/* filter=hidden\n')
        self.assertEqual([r[1] for r in info["outline"]], ["my docs/*", "my files/*"])
        self.assertEqual(dict(info["facts"])["Attributes"], "3")
        self.assertNotIn("hidden", str(info))


class FolderTrees(unittest.TestCase):
    def test_tree_inherits_repository_excludes_and_relative_rules_in_order(self):
        from qv.preview.listing import tree

        def listed(path, **options):
            return [(p.name, p.is_dir(), 0) for p in Path(path).iterdir() if not p.name.startswith(".")], 0

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            root = repo / "src" / "lib"
            (root / "sub").mkdir(parents=True)
            (repo / ".git/info").mkdir(parents=True)
            (Path(tmp) / ".gitignore").write_text("visible\n")
            (repo / ".git/info/exclude").write_text("/src/lib/local\n*.keep\n")
            (repo / ".gitignore").write_text("/src/lib/generated\n!*.keep\n*.log\nsrc/lib/**/*.bak\n")
            (repo / "src/.gitignore").write_text("lib/private\n!lib/keep.log\n")
            (root / "sub/.gitignore").write_text("!saved.log\n")
            for name in ("local", "generated", "private", "omit.log", "visible", "file.keep",
                         "keep.log", "sub/saved.log", "sub/private", "copy.bak", "sub/copy.bak"):
                (root / name).touch()
            output = tree(str(root), listed, ignore=True)
            for name in ("local", "generated", "omit.log", "copy.bak"):
                self.assertNotIn(name, output)
            self.assertEqual(output.count("private"), 1)
            for name in ("visible", "file.keep", "keep.log", "saved.log"):
                self.assertIn(name, output)
            (repo / ".gitignore").write_text("src/\n")
            self.assertEqual(tree(str(root), listed, ignore=True), "lib")


class FolderSearch(Folder):
    def test_pending_search_cannot_export_an_empty_result_and_stops_on_dismiss(self):
        from qv.preview import listing

        for i in range(200):
            self.write(f"nested/item-{i}.txt")
        self.open()
        shell = self.w._shell
        shell.filters.deep.setChecked(True)
        shell.filters.name.setText("item")
        with patch.object(listing.QFileDialog, "getSaveFileName", return_value=("", "")) as save:
            listing.export(self.w, str(self.root))
            save.assert_not_called()
        self.w.dismiss()
        QTest.qWait(30)
        self.assertIsNone(self.w._folder_view)

    def test_deep_search_yields_and_only_publishes_the_latest_query(self):
        for i in range(300):
            self.write(f"nested/old-{i}.txt")
        self.write("nested/new.txt")
        self.open()
        filters = self.w._shell.filters
        filters.deep.setChecked(True)
        filters.name.setText("old")
        self.assertEqual(self.w._folder_view.topLevelItemCount(), 0)
        filters.name.setText("new")
        for _ in range(100):
            QTest.qWait(10)
            if self.w._folder_view.topLevelItemCount():
                break
        self.view = self.w._folder_view
        self.assertEqual(list(self.rows()), ["nested/new.txt"])
        filters.name.setText("old")
        filters.name.clear()
        QTest.qWait(30)
        self.view = self.w._folder_view
        self.assertEqual(list(self.rows()), ["nested"])


class AudioCues(unittest.TestCase):
    def test_only_the_last_128_files_keep_cues(self):
        host = FakePreviewHost()
        slider = QSlider()
        with tempfile.TemporaryDirectory() as folder:
            files = [Path(folder) / str(index) for index in range(129)]
            for path in files:
                path.touch()
                cues = CuePoints(slider, host.theme, path=path)
                cues.mark(1)
                cues.deleteLater()
            self.assertFalse(CuePoints(slider, host.theme, path=files[0]).points)
            self.assertTrue(CuePoints(slider, host.theme, path=files[1]).points)

    def test_session_restores_names_and_copies_chapters_in_order(self):
        host = FakePreviewHost()
        slider = QSlider()
        slider.setMaximum(30000)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "song.wav"
            path.touch()
            cues = CuePoints(slider, host.theme, path=path)
            self.assertFalse(cues.findChild(QPushButton, "copyCues").isEnabled())
            cues.mark(12400)
            cues.points[12400].setText("Chorus Drop")
            cues.mark(2000, "Intro")
            cues.mark(6000)
            cues.remove(6000)
            alias = path.with_suffix(".link")
            alias.symlink_to(path)
            other = QSlider()
            other.setMaximum(0)
            restored = CuePoints(other, host.theme, path=alias, notify=host.notify)
            inspector = host._make_shell(cues.windowIcon()).inspector
            restored.attach(inspector)
            other.setMaximum(30000)
            button = restored.findChild(QPushButton, "copyCues")
            self.assertTrue(button.isEnabled())
            self.assertIn("2 cues", button.toolTip())
            self.assertTrue(any("session" in label.accessibleName() and "2" in label.accessibleName()
                                for label in inspector.findChildren(QLabel, "inspNote")))
            button.click()
            self.assertEqual(QApplication.clipboard().text(), "0:02.0 Intro\n0:12.4 Chorus Drop")
            self.assertEqual(host.notifications, [("Cues copied", "success")])
            path.write_bytes(b"updated")
            self.assertFalse(CuePoints(slider, host.theme, path=path).points)
            self.assertFalse(CuePoints(slider, host.theme).points)


class MediaAnalysis(unittest.TestCase):
    def panel(self, script, *, video=True, columns=1):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "clip"
        self.path.touch()
        slider = QSlider()
        slider.setMaximum(800)
        command = [sys.executable, "-c", script]
        panel = Analysis(str(self.path), command, slider, video, FakePreviewHost(), columns)
        self.addCleanup(panel.deleteLater)
        self.addCleanup(panel.close)
        panel.show()
        self.wait_for_analysis(panel)
        return panel

    def wait_for_analysis(self, panel):
        for _ in range(200):
            QTest.qWait(10)
            if panel.complete:
                return
        self.fail("Analysis did not finish")

    def test_failed_storyboard_reports_bounded_stderr_and_retry_recovers(self):
        panel = self.panel("""
import sys
if sys.stdin.read():
    sys.stdout.buffer.write(bytes(320 * 180 * 4))
else:
    print("x" * 10000 + "unsupported codec", file=sys.stderr)
    sys.exit(1)
""")
        self.assertIn("unsupported codec", panel.text())
        self.assertLess(len(panel.text()), 512)
        retry = next(b for b in panel.findChildren(QPushButton) if b.text() == "Retry")
        self.assertTrue(retry.isVisible())
        self.assertEqual(retry.property("variant"), "outline")
        self.assertIn("$", retry.property("quickviewThemeStyle"))
        self.path.write_text("ready")
        retry.click()
        self.wait_for_analysis(panel)
        self.assertTrue(retry.isHidden())
        self.assertTrue(panel.frames[0])
        self.assertNotIn("unsupported codec", panel.toolTip())

    def test_short_clip_retries_at_zero_and_marks_partial_failures(self):
        panel = self.panel("""
import sys
seek = float(sys.argv[sys.argv.index("-ss") + 1])
if seek in (0, 0.5, 0.7):
    sys.stdout.buffer.write(bytes(320 * 180 * 4))
else:
    print("no matching frame", file=sys.stderr)
""", columns=2)
        self.assertEqual(panel.positions, [0, 300, 500, 700])
        self.assertEqual([bool(pix) for pix in panel.frames], [True, False, True, True])
        self.assertIn("no matching frame", panel.toolTip())
        self.assertIn("1 frame", panel.accessibleDescription())

    def test_empty_spectrogram_offers_retry(self):
        panel = self.panel("pass", video=False)
        self.assertIn("empty", panel.text().lower())
        self.assertTrue(panel.findChild(QPushButton).isVisible())

    def test_missing_ffmpeg_explains_what_is_unavailable(self):
        slider = QSlider()
        panel = Analysis("/dev/null", [], slider, True, FakePreviewHost())
        self.addCleanup(panel.close)
        panel.show()
        self.assertIn("ffmpeg", panel.text().lower())
        self.assertTrue(panel.findChild(QPushButton).isVisible())

    def test_spectrogram_timeout_gives_a_reason(self):
        slider = QSlider()
        panel = Analysis("/dev/null", [sys.executable, "-c", "import time; time.sleep(10)"],
                         slider, False, FakePreviewHost())
        self.addCleanup(panel.close)
        panel.show()
        panel.deadline.start(5)
        self.wait_for_analysis(panel)
        self.assertIn("timed out", panel.text())
