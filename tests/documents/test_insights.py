import json
import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    import tests  # noqa: F401 - Isolate HOME, XDG paths and session buses for direct runs.
from qv.app import window as q
from tests.support.qt import Job, app
from qv.documents import extra_formats


class Source(unittest.TestCase):
    def test_file_details_and_icons(self):
        from qv.documents import source_info
        from qv.desktop import theme

        sample = dict(
            text="from pathlib import Path\nclass A:\n    async def read(self): pass\nif __name__ == '__main__': pass"
        )
        source_info.enrich(sample, "example.py")
        self.assertEqual(
            sample["facts"],
            {"Classes": 1, "Functions": 1, "Imports": 1, "Entry Point": "Line 4"},
        )
        script = dict(text="#!/usr/bin/env bash\n# f() {}\nrun() { echo hello; }")
        source_info.enrich(script, "test.sh")
        self.assertEqual(
            script["facts"], {"Interpreter": "/usr/bin/env bash", "Functions": 1}
        )
        self.assertIsNone(theme.file_icon("no.unknown", "application/octet-stream"))
        for name in (
            "main.PY",
            "readme.md",
            "test.yml",
            "app.toml",
            "img.jpg",
            "music.mp3",
            "test.sh",
        ):
            icon = theme.file_icon(name, "")
            self.assertFalse(icon.pixmap(18).isNull(), name)
        self.assertFalse(
            theme.file_icon("data", "application/json").pixmap(18).isNull()
        )

    @unittest.skipUnless(
        importlib.util.find_spec("tree_sitter_python")
        and importlib.util.find_spec("tree_sitter"),
        "Tree-sitter Python",
    )
    def test_structure(self):
        from qv.documents import source_info

        source = "import math\nclass Example:\n    def sample(self, x):\n        # TODO check\n        return '#123456'\n"
        doc = dict(text=source)
        source_info.enrich(doc, "demo.py")
        self.assertIn("sample(self", str(doc["symbols"]))
        self.assertIn([2, 5], doc["folds"])
        self.assertIn("math", str(doc["imports"]))
        self.assertIn("TODO", str(doc["tasks"]))
        self.assertIn("#123456", str(doc["colours"]))
        w = q.QuickView()
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.dismiss)
        w.current_kind = "text"
        w._show_text_widget(
            source, path="/tmp/demo.py", info={**doc, "lexer": "Python"}
        )
        edit = w._code_view
        edit.fold(2)
        self.assertFalse(edit.document().findBlockByNumber(3).isVisible())
        edit.go_to_line(4)
        self.assertTrue(edit.document().findBlockByNumber(3).isVisible())
        w._shell.activate_mode("Structure")
        self.assertTrue(edit.isHidden())

    def test_structure_group_and_filtered_outline_navigate_to_source(self):
        w = q.QuickView()
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.dismiss)
        w.current_kind = "text"
        items = [["C", "Example", 1, 0]] + [["f", f"method{i}", i+1, 1] for i in range(1, 12)]
        w._show_text_widget("\n".join(item[1] for item in items), path="/tmp/outline.py",
                            info={"lexer": "Python", "outline": items, "symbols": items,
                                  "tasks": [["!", "TODO", 5, 0]]})
        side = w._shell.inspector
        rows = side.findChildren(q.QPushButton, "inspItem")
        next(b for b in rows if b.accessibleName() == "Tasks").click()
        self.assertEqual(w._shell.current_mode, "Structure")
        tree = w._shell.body().currentWidget()
        self.assertEqual(tree.currentItem().text(0), "TODO")
        next(b for b in side.findChildren(q.QPushButton) if b.text() == "Outline").click()
        rows = side.findChildren(q.QPushButton, "inspItem")
        fold = side.findChild(q.QWidget, "outlineFold")
        fold.click()
        search = side.findChild(q.QLineEdit, "outlineSearch")
        search.setText("MeTHod7")
        self.assertTrue(next(b for b in rows if b.accessibleName() == "method7").isVisibleTo(side))
        self.assertFalse(next(b for b in rows if b.accessibleName() == "method6").isVisibleTo(side))
        search.returnPressed.emit()
        self.assertEqual(w._code_view.textCursor().blockNumber(), 7)
        search.clear()
        self.assertFalse(fold.isChecked())
        self.assertFalse(next(b for b in rows if b.accessibleName() == "method7").isVisibleTo(side))

    def test_file_changes_without_symbols_and_malformed_structure(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "plain.py"
            path.write_text("x = 1")
            (path.parent / ".git").mkdir()
            (path.parent / ".git/config").touch()
            w = q.QuickView()
            self.addCleanup(w.deleteLater)
            self.addCleanup(w.dismiss)
            w.current_kind = "text"
            w._show_text_widget(
                "x = 1",
                path=str(path),
                info={
                    "lexer": "Python",
                    "folds": [[1, None]],
                    "symbols": [["x", None, 2, {}]],
                    "imports": "invalid",
                },
            )
            self.assertEqual(
                list(w._shell.available_modes), ["Formatted", "Changes"]
            )
            self.assertEqual(w._code_view.folds, {})
            header = w._shell.bar.findChild(q.QLabel, "infoIcon")
            original = header.pixmap().toImage()
            w._shell.activate_mode("Changes")
            self.assertFalse(header.pixmap().isNull())
            self.assertNotEqual(header.pixmap().toImage(), original)
            w._shell.activate_mode("Formatted")
            self.assertEqual(header.pixmap().toImage(), original)

    def test_repository_discovery_bounds(self):
        import os

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q", tmp], check=True)
            (root / "images").mkdir()
            (root / "docs").mkdir()
            (root / "docs/binary.txt").write_bytes(b"abc\x00def")
            os.mkfifo(root / "docs/fifo.md")
            for i in range(30):
                (root / f"docs/page{i}.txt").write_text("x" * 15000 + "excluded")
            for i in range(110):
                (root / f"images/{i}.png").touch()
            doc = json.loads(
                subprocess.run(
                    extra_formats.repository_command(tmp),
                    input=b"",
                    capture_output=True,
                    check=True,
                    timeout=10,
                ).stdout
            )
            self.assertEqual(len(doc["documentation"]), 24)
            self.assertNotIn("excluded", str(doc["documentation"]))
            self.assertNotIn("docs/binary.txt", doc["documentation"])
            self.assertNotIn("docs/fifo.md", doc["documentation"])
            self.assertLessEqual(len(doc["resources"]["Images"]), 100)
            self.assertIn("images/", doc["resources"]["Images"])

    @patch.object(q, "SandboxJob", Job)
    def test_repository_guides_and_resources(self):
        from PySide6.QtWidgets import (
            QComboBox,
            QLineEdit,
            QPushButton,
            QTreeWidget,
        )

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q", tmp], check=True)
            for name, text in {
                "Readme.md": "# Demo\n\n**Bold** ![logo](file:///etc/passwd)\n\n| OS | Command |\n|---|---|\n| Linux | make |\n\n## Installation\n\n`make install`",
                "docs/start/guide.md": "# Guide\n\n<img src='https://example.org/image'>",
                "requirements/dev.txt": "pytest>=8",
                "package.json": '{"engines":{"node":">=20"},"dependencies":{"react":"18"}}',
                "install.sh": "touch EXECUTED",
                "src/components/Card.tsx": "export default Card",
                "assets/logo.svg": "<svg/>",
                "node_modules/docs/private.md": "excluded",
                ".hidden/docs/private.md": "excluded",
            }.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text)
            (root / "docs/link.md").symlink_to(root / "package.json")
            (root / "docs/alias").symlink_to(root / "docs/start")
            doc = json.loads(
                subprocess.run(
                    extra_formats.repository_command(tmp),
                    input=b"",
                    capture_output=True,
                    check=True,
                    timeout=10,
                ).stdout
            )
            self.assertEqual(list(doc["documentation"]), ["docs/start/guide.md"])
            self.assertEqual(doc["readme_path"], "Readme.md")
            self.assertEqual(set(doc["install"]), {"Readme.md", "requirements/dev.txt", "package.json", "install.sh"})
            self.assertFalse((root / "EXECUTED").exists())
            w = q.QuickView()
            self.addCleanup(w.deleteLater)
            self.addCleanup(w.dismiss)
            w.current_path = tmp
            shell = w._make_shell("folder")
            extra_formats._present(w, tmp, shell, doc, {})
            tabs = shell.body()
            pages = {tabs.tabText(i): tabs.widget(i) for i in range(tabs.count())}
            self.assertIn("Install", pages)
            w.show()
            tabs.setCurrentWidget(pages["README"])
            app.processEvents()
            preview = shell.file_preview
            self.assertEqual(preview.current_path, str(root / "Readme.md"))
            self.assertEqual(preview._render_job.request["op"], "mdhtml")
            tabs.setCurrentWidget(pages["Documentation"])
            self.assertIsNone(preview.current_path)
            self.assertEqual(shell.file_preview.current_path, str(root / "docs/start/guide.md"))
            tabs.setCurrentWidget(pages["Install"])
            picker = pages["Install"].findChild(QComboBox)
            self.assertFalse(picker.itemIcon(picker.findText("package.json")).isNull())
            picker.setCurrentText("package.json")
            self.assertEqual(shell.file_preview.current_path, str(root / "package.json"))
            self.assertEqual(shell.file_preview.current_kind, "json")
            resources = pages["Resources"]
            tabs.setCurrentWidget(resources)
            tree = resources.findChild(QTreeWidget)
            self.assertEqual(
                {tree.topLevelItem(i).text(0) for i in range(tree.topLevelItemCount())},
                {"Assets", "Components", "Images"},
            )
            self.assertFalse(tree.topLevelItem(1).child(0).icon(0).isNull())
            self.assertFalse(tree.topLevelItem(0).isExpanded())
            next(b for b in resources.findChildren(QPushButton) if b.text() == "Expand All").click()
            self.assertTrue(tree.topLevelItem(0).isExpanded())
            search = resources.findChild(QLineEdit)
            search.ensurePolished()
            self.assertEqual(search.palette().text().color().name(), w.theme["text"])
            search.setText("card")
            self.assertTrue(tree.topLevelItem(0).isHidden())
            self.assertFalse(tree.topLevelItem(1).isHidden())
            search.clear()
            self.assertFalse(tree.topLevelItem(0).isHidden())
            tree.setCurrentItem(
                tree.findItems("src/components/Card.tsx", q.Qt.MatchRecursive)[0]
            )
            app.processEvents()
            self.assertTrue(tree.viewport().rect().intersects(tree.visualItemRect(tree.currentItem())))
            self.assertEqual(shell.file_preview.current_path, str(root / "src/components/Card.tsx"))
            button = next(
                b for b in resources.findChildren(QPushButton) if b.text() == "Open File"
            )
            with patch.object(w, "_open_folder_child") as visit:
                button.click()
                visit.assert_called_once_with(str(root / "src/components/Card.tsx"))
                (root / "src").rename(root / "old")
                (root / "src").symlink_to(root / "old")
                button.click()
                self.assertEqual(visit.call_count, 1)
                tree.setCurrentItem(tree.findItems("assets/", q.Qt.MatchRecursive)[0])
                button.click()
                visit.assert_called_with(str(root / "assets"))
                self.assertIsNotNone(shell.file_preview.tree)
                tree.setCurrentItem(tree.findItems("src/components/Card.tsx", q.Qt.MatchRecursive)[0])
                self.assertIsNone(shell.file_preview.current_path)
                tree.setCurrentItem(tree.findItems("assets/logo.svg", q.Qt.MatchRecursive)[0])
                self.assertEqual(shell.file_preview.current_kind, "svg")
                search.setText("missing")
                self.assertIsNone(shell.file_preview)

    def test_real_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)

            def git(*args):
                subprocess.run(
                    [
                        "git",
                        "-c",
                        "user.email=a@example.test",
                        "-c",
                        "user.name=Demo",
                        *args,
                    ],
                    cwd=tmp,
                    check=True,
                    capture_output=True,
                )

            git("init", "-b", "master")
            (path / "demo.py").write_text("one\ntwo\n")
            (path / "README.md").write_text("# Project")
            (path / "requirements.txt").write_text("Pygments\n")
            git("add", ".")
            git("commit", "-m", "Initial")
            git("tag", "v1")
            (path / "demo.py").write_text("one\nthree\n")

            def read(*args):
                result = subprocess.run(
                    extra_formats.repository_command(tmp, *args),
                    capture_output=True,
                    input=b"",
                    timeout=10,
                    check=True,
                )
                return json.loads(result.stdout)

            doc = read()
            self.assertIn("Python", doc["languages"])
            self.assertIn("v1", doc["tags"])
            self.assertIn("Pygments", str(doc["dependencies"]))
            self.assertEqual(doc["readme_path"], "README.md")
            self.assertNotIn("readme", doc)
            self.assertIn("demo.py", str(doc["changes"]))
            from PySide6.QtWidgets import QListWidget, QPlainTextEdit
            from PySide6.QtTest import QTest

            w = q.QuickView()
            self.addCleanup(w.deleteLater)
            self.addCleanup(w.dismiss)
            w.current_path = tmp
            shell = w._make_shell(w._file_icon(tmp, is_dir=True))
            extra_formats._present(w, tmp, shell, doc, {})
            tabs = shell.body()
            readme = next(tabs.widget(i) for i in range(tabs.count()) if tabs.tabText(i) == "README")
            with patch.object(q, "SandboxJob", Job):
                w.show()
                tabs.setCurrentWidget(readme)
                app.processEvents()
                self.assertEqual(shell.file_preview.current_path, str(path / "README.md"))
            tabs.setCurrentIndex(1)
            tabs.currentWidget().findChild(QListWidget).setCurrentRow(0)
            for _ in range(100):
                QTest.qWait(20)
                if any(
                    "+three" in e.toPlainText()
                    for e in tabs.findChildren(QPlainTextEdit)
                ):
                    break
            else:
                self.fail("Selected file changes did not load")
            for marker in ("+three", "Demo", "Initial"):
                edits = [e for e in tabs.findChildren(QPlainTextEdit) if marker in e.toPlainText()]
                self.assertTrue(edits, marker)
                for edit in edits:
                    self.assertTrue(edit.document().find(marker).block().layout().formats(), marker)
            details = read("demo.py")
            self.assertIn("+three", details["diff"])
            self.assertIn("Demo", details["blame"])
            with self.assertRaises(ValueError):
                read("../secret")


class PDF(unittest.TestCase):
    def preview(self, ocr=True, pages=1):
        from qv.documents import pdf_info

        jobs = []

        def start(*args):
            job = Job(*args)
            job.cancel = Mock()
            jobs.append(job)
            return job

        jobs_patch = patch.object(q, "SandboxJob", start)
        jobs_patch.start()
        self.addCleanup(jobs_patch.stop)
        w = q.QuickView()
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.pool.shutdown)
        self.addCleanup(w.dismiss)
        modes = ("Pages", "Grid", "Text", "Details")
        if ocr:
            modes += ("OCR",)
        w.current_path = "/tmp/demo.pdf"
        shell = w._make_shell(w._file_icon(w.current_path), modes)
        page = q.QLabel()
        page.setPixmap(q.QPixmap(100, 150))
        w._pdf_labels = [page] * pages
        pdf_info.attach(w, w.current_path, shell, page, modes)
        return w, jobs

    def test_empty_text_only_recommends_available_ocr(self):
        for enabled in (True, False):
            with self.subTest(ocr=enabled):
                w, jobs = self.preview(ocr=enabled)
                w._shell.activate_mode("Text")
                jobs[0].frame(b'{"text":""}')
                jobs[0].done(True, "")
                message = w._shell.body().currentWidget().toPlainText()
                self.assertIn("No text layer", message)
                self.assertEqual("Try OCR" in message, enabled)

    def test_failed_extraction_is_not_an_empty_text_layer(self):
        from qv.app.settings import make_sample
        from qv.documents import pdf_info

        run = subprocess.run

        def fail_extraction(args, **kwargs):
            if args[0] == "/usr/bin/pdftotext":
                raise subprocess.CalledProcessError(1, args)
            return run(args, **kwargs)

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.pdf"
            make_sample(path, "Document")
            with path.open("rb") as f, patch("subprocess.run", side_effect=fail_extraction):
                data = pdf_info.inspect(f.fileno(), 1)
        w, jobs = self.preview()
        w._shell.activate_mode("Text")
        jobs[0].frame(json.dumps(data).encode())
        jobs[0].done(True, "")
        message = w._shell.body().currentWidget().toPlainText()
        self.assertIn("Could not extract text", message)
        self.assertNotIn("No text layer", message)

    def test_failed_document_job_clears_the_loading_message(self):
        for frame in (None, b"null"):
            with self.subTest(frame=frame):
                w, jobs = self.preview()
                w._shell.activate_mode("Text")
                if frame is None:
                    jobs[0].done(False, "Timeout")
                else:
                    jobs[0].frame(frame)
                    jobs[0].done(True, "")
                self.assertIn("Could not extract text", w._shell.body().currentWidget().toPlainText())

    def test_document_and_page_load_independently(self):
        from PySide6.QtWidgets import QPlainTextEdit, QPushButton

        for first in ("OCR", "Details"):
            with self.subTest(first=first):
                w, jobs = self.preview()
                stack = w._shell.body()
                switch = w._shell.activate_mode
                if first == "Details":
                    switch("Details")
                switch("OCR")
                panel = stack.currentWidget()
                panel.findChild(QPushButton).click()
                switch("Text")
                text = stack.currentWidget()
                expected = [1, None] if first == "OCR" else [None, 1]
                self.assertEqual([job.request["page"] for job in jobs], expected)
                switch("Details")
                details = stack.currentWidget()
                for job in jobs:
                    if job.request["page"] is None:
                        job.frame(b'{"text":"Document","attachments":["notes.txt"]}')
                    else:
                        job.frame(b'{"words":[[0,0,0.5,0.2,"Scan"]]}')
                    job.done(True, "")
                self.assertEqual(text.toPlainText(), "Document")
                attachments, = details.findItems("Attachments", q.Qt.MatchExactly)
                self.assertEqual(attachments.child(0).text(1), "notes.txt")
                self.assertEqual(panel.findChild(QPlainTextEdit).toPlainText(), "Scan")
                switch("Text")
                self.assertEqual(len(jobs), 2)
                w.dismiss()
                for job in jobs:
                    job.cancel.assert_not_called()

    def test_replacing_a_scan_and_leaving_the_preview_drop_stale_replies(self):
        from PySide6.QtWidgets import QPlainTextEdit, QPushButton

        for leave in ("dismiss", "switch"):
            with self.subTest(leave=leave):
                w, jobs = self.preview()
                stack = w._shell.body()
                w._shell.activate_mode("Text")
                text = stack.currentWidget()
                w._shell.activate_mode("OCR")
                panel = stack.currentWidget()
                read = panel.findChild(QPushButton)
                read.click()
                read.click()
                document, old, current = jobs
                old.cancel.assert_called_once()
                old.frame(b'{"words":[[0,0,0.5,0.2,"Old"]]}')
                old.done(True, "")
                self.assertEqual(panel.findChild(QPlainTextEdit).toPlainText(), "")
                document.cancel.assert_not_called()
                current.cancel.assert_not_called()
                if leave == "dismiss":
                    w.dismiss()
                else:
                    w.show_file(__file__)
                document.cancel.assert_called_once()
                current.cancel.assert_called_once()
                document.frame(b'{"text":"Late"}')
                document.done(True, "")
                current.frame(b'{"words":[[0,0,0.5,0.2,"Late"]]}')
                current.done(True, "")
                self.assertNotIn("Late", text.toPlainText())

    def test_real_document(self):
        from qv.app.settings import make_sample

        try:
            from pypdf import PdfWriter
            from pypdf.annotations import Text
        except ImportError:
            self.skipTest("pypdf missing")
        from qv.documents import pdf_info

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.pdf"
            make_sample(path, "Document")
            writer = PdfWriter(clone_from=str(path))
            writer.add_attachment("sample.txt", b"hello")
            writer.add_annotation(
                page_number=0, annotation=Text(rect=(10, 10, 40, 40), text="Check this")
            )
            target = path.with_name("annotated.pdf")
            writer.write(str(target))
            with target.open("rb") as f:
                data = pdf_info.inspect(f.fileno(), 1)
                self.assertIn("Welcome", data["text"])
                self.assertIn("Check this", str(data["annotations"]))
                self.assertIn("sample.txt", str(data["attachments"]))
                self.assertTrue(data["fonts"])
            w = q.QuickView()
            self.addCleanup(w.deleteLater)
            self.addCleanup(w.dismiss)
            w.current_path = str(target)
            w.current_kind = "pdf"
            w._pdf_begin_view(str(target), 1, [(300, 400)])
            w._pdf_fill_page(0, q.QImage(100, 150, q.QImage.Format_RGB32))
            w._shell.activate_mode("Grid")
            self.assertFalse(w._shell.body().currentWidget().item(0).icon().isNull())

    def test_pdf_inspector_and_ocr_copy_text(self):
        from PySide6.QtWidgets import QPushButton, QTreeWidget
        from tests.support.qt import app

        w, jobs = self.preview()
        w._shell.activate_mode("Details")
        jobs[0].frame(json.dumps({
            "annotations": [["1", "Signature Field", "Sign · Unverified"]],
            "attachments": ["notes.txt"],
            "fonts": ["DejaVuSans"],
            "properties": [["Title", "Report"]],
        }).encode())
        jobs[0].done(True, "")
        details = w._shell.body().currentWidget()
        self.assertIsInstance(details, QTreeWidget)
        self.assertFalse(details.topLevelItem(0).icon(0).isNull())

        w._shell.activate_mode("OCR")
        panel = w._shell.body().currentWidget()
        copy_btn = next(b for b in panel.findChildren(QPushButton) if b.text() == "Copy Text")
        self.assertFalse(copy_btn.isEnabled())
        read_btn = next(b for b in panel.findChildren(QPushButton) if b.text() == "Read Page")
        read_btn.click()
        jobs[1].frame(b'{"words":[[0,0,0.5,0.2,"Recognised"]]}')
        jobs[1].done(True, "")
        self.assertTrue(copy_btn.isEnabled())
        self.addCleanup(app.clipboard().clear)
        copy_btn.click()
        self.assertEqual(app.clipboard().text(), "Recognised")

    def test_ocr_retry_drops_the_previous_page_even_if_the_scan_fails(self):
        from PySide6.QtWidgets import QPlainTextEdit, QPushButton, QScrollArea

        w, jobs = self.preview()
        w._shell.activate_mode("OCR")
        panel = w._shell.body().currentWidget()
        buttons = {b.text(): b for b in panel.findChildren(QPushButton)}
        for ok in (True, False):
            buttons["Read Page"].click()
            jobs[-1].frame(b'{"words":[[0,0,0.5,0.2,"Previous"]]}')
            jobs[-1].done(True, "")
            self.assertTrue(buttons["Copy Text"].isEnabled())
            buttons["Read Page"].click()
            self.assertFalse(buttons["Copy Text"].isEnabled())
            jobs[-1].frame(b'{"words":[]}')
            jobs[-1].done(ok, "")
            self.assertFalse(buttons["Copy Text"].isEnabled())
            self.assertEqual(panel.findChild(QPlainTextEdit).toPlainText(), "")
            self.assertIsNone(panel.findChild(QScrollArea).widget())

    def test_changing_page_discards_pending_ocr(self):
        from PySide6.QtWidgets import QPlainTextEdit, QPushButton, QSpinBox

        w, jobs = self.preview(pages=2)
        w._shell.activate_mode("OCR")
        panel = w._shell.body().currentWidget()
        buttons = {b.text(): b for b in panel.findChildren(QPushButton)}
        buttons["Read Page"].click()
        panel.findChild(QSpinBox).setValue(2)
        jobs[0].frame(b'{"words":[[0,0,0.5,0.2,"Page One"]]}')
        jobs[0].done(True, "")
        self.assertFalse(buttons["Copy Text"].isEnabled())
        self.assertEqual(panel.findChild(QPlainTextEdit).toPlainText(), "")

    def test_pdf_begin_view_and_workbook_populate_inspector_sections(self):
        from PySide6.QtWidgets import QPushButton, QTabWidget

        w = q.QuickView()
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.pool.shutdown)
        self.addCleanup(w.dismiss)
        w.current_kind = "pdf"
        w.current_path = "/tmp/doc.pdf"
        w._pdf_begin_view(w.current_path, 3, [(300, 400)] * 3)
        heads = {b.accessibleName() for b in w._shell.inspector.findChildren(QPushButton, "inspHead")}
        self.assertIn("Document", heads)

        w.current_kind = "sheets"
        w.current_path = "/tmp/book.xlsx"
        w._show_sheets_widget([
            {"name": "Summary", "rows": [["A"], ["1"]], "cols": 1},
            {"name": "Details", "rows": [["B"], ["2"], ["3"]], "cols": 1},
        ], False, w.current_path)
        heads = {b.accessibleName() for b in w._shell.inspector.findChildren(QPushButton, "inspHead")}
        self.assertIn("Workbook", heads)
        self.assertIn("Sheets", heads)
        sheets = {b.accessibleName(): b for b in w._shell.inspector.findChildren(QPushButton, "inspItem")}
        self.assertTrue(sheets["Summary"].isChecked())
        sheets["Details"].click()
        tabs = w._shell.body().findChild(QTabWidget)
        self.assertEqual(tabs.currentIndex(), 1)
        sheets["Details"].click()
        self.assertTrue(sheets["Details"].isChecked())
        self.assertFalse(sheets["Summary"].isChecked())
        tabs.setCurrentIndex(0)
        self.assertTrue(sheets["Summary"].isChecked())
        self.assertFalse(sheets["Details"].isChecked())
        with patch.object(q, "SandboxJob", Job):
            w._shell.activate_mode("Formulas")
            sheets["Details"].click()
            self.assertEqual(w._shell.current_mode, "Table")
            self.assertEqual(tabs.currentIndex(), 1)


if __name__ == "__main__":
    unittest.main()
