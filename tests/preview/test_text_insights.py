"""Format-specific navigation on bounded text previews."""

import base64
import hashlib
import io
import unittest
from unittest.mock import Mock, patch

from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from qv.documents import source_info
from qv.preview import developer
from qv.rendering import renderers
from tests.preview import test_developer
from tests.support.qt import app


class TextInsights(unittest.TestCase):
    setUp = test_developer.Preview.setUp
    open = test_developer.Preview.open
    frame = test_developer.Preview.frame
    click = test_developer.Preview.click

    def preview(self, name, text):
        self.open(name, text)
        doc = {"text": text}
        source_info.enrich(doc, name)
        return self.frame(**doc)

    def test_subtitles_count_cues_and_copy_dialogue_or_webvtt(self):
        text = ("1\n00:00:01,000 --> 00:00:03,000\n<i>Hello</i> there\n\n"
                "2\n00:00:07,000 --> 00:00:11,000\nGoodbye\n")
        self.open("a.srt", text)
        self.frame(text)
        self.assertIn("2 cues", [x.text() for x in self.w._shell.inspector.findChildren(QLabel)])
        self.click("Copy Dialogue")
        self.assertEqual(QApplication.clipboard().text(), "Hello there\nGoodbye")
        self.click("Copy as WebVTT")
        self.assertTrue(QApplication.clipboard().text().startswith(
            "WEBVTT\n\n1\n00:00:01.000 --> 00:00:03.000\n<i>Hello</i> there\n"))

    def test_script_function_shortcuts_jump_in_source_order_and_copy_names_only(self):
        for name, text in (("main.py", "# Demo\ndef mix(volume=1): pass\ndef play(): pass"),
                           ("main.sh", "#!/bin/sh\nmix() { :; }\nplay() { :; }")):
            self.open(name, text)
            self.frame(text, facts={"Functions": 2},
                       outline=[["F", "mix(volume=1)", 2, 0], ["F", "play()", 3, 0]])
            for target in (1, 2, 1):
                self.click("Next Function")
                self.assertEqual(self.w._code_view.textCursor().blockNumber(), target)
            self.click("Copy Functions")
            self.assertEqual(app.clipboard().text(), "mix\nplay")

    def test_paragraphs_are_navigable_in_notes_with_or_without_extension(self):
        for name in ("memo.txt", "memo"):
            shell = self.preview(name, "First paragraph\ncontinued\n \nLast paragraph")
            self.click("Next Paragraph")
            self.assertEqual(self.w._code_view.textCursor().blockNumber(), 3)
            self.assertIn(
                "Characters", [v.text() for v in shell.inspector.findChildren(QLabel)]
            )

    def test_licence_notice_can_be_copied_without_terms(self):
        for name in ("LICENSE", "LICENCE.txt", "License-MIT"):
            self.preview(
                name,
                "MIT License\n\nCopyright (c) 2026 Example\n\nPermission is hereby granted",
            )
            self.click("Copy Notice")
            self.assertEqual(app.clipboard().text(), "Copyright (c) 2026 Example")

    def test_reading_view_keeps_the_original_text_and_source_available(self):
        text = "MIT License\n\nCopyright (c) 2026\n\nTerms <b>stay literal</b>."
        for name in ("notes.txt", "LICENCE"):
            shell = self.preview(name, text)
            edit = self.w._code_view
            self.assertTrue(edit._gutter.isHidden())
            self.assertEqual(edit.toPlainText(), text)
            if name == "LICENCE":
                self.assertGreater(edit.document().firstBlock().begin().fragment().charFormat().fontWeight(), 500)
            toggle = next(button for button in shell.findChildren(QPushButton)
                          if button.accessibleName() == "Reading View")
            toggle.click()
            self.assertFalse(edit._gutter.isHidden())
            self.assertEqual(edit.toPlainText(), text)

    def test_gitignore_names_the_format_and_distinguishes_exceptions(self):
        from qv.preview.views import StackBar

        shell = self.preview(".gitignore", "# Build\nout/\n*.log\n!report.log\n")
        self.assertIn("Git Ignore", shell.bar.accessibleDescription())
        bar = shell.inspector.findChild(StackBar)
        self.assertIn("Ignored", bar.accessibleName())
        self.assertIn("Exceptions", bar.accessibleName())
        exception = next(button for button in shell.inspector.findChildren(QPushButton)
                         if button.accessibleName() == "!report.log")
        self.assertIn("Exception", exception.accessibleDescription())

    def test_ignore_exception_skips_comments_and_escaped_bangs(self):
        self.preview(".gitignore", "# files\ncache/\n\\!literal\n!keep.log\n")
        self.click("Next Exception")
        self.assertEqual(self.w._code_view.textCursor().blockNumber(), 3)

    def test_exception_navigation_includes_rules_beyond_the_sidebar(self):
        self.preview(".gitignore", "output/\n" * 500 + "!keep\n")
        self.click("Next Exception")
        self.assertEqual(self.w._code_view.textCursor().blockNumber(), 500)

    def test_licence_named_python_module_remains_code(self):
        doc = {"text": "def feature(): pass"}
        source_info.enrich(doc, "license.py")
        self.assertEqual(doc["facts"]["Functions"], 1)

    def test_text_retains_task_and_colour_structure(self):
        doc = {"text": "TODO update palette\n\nUse #ffffff"}
        source_info.enrich(doc, "memo.txt")
        self.assertEqual(doc["tasks"][0][2], 1)
        self.assertEqual(doc["colours"][0][2], 3)

    def test_script_facts_jump_to_first_definition_and_real_import(self):
        text = (
            "# Example\nfrom os import path\nclass Demo:\n    async def start(self): pass\n"
            "def run(): pass\nif __name__ == '__main__': run()\n"
        )
        shell = self.preview("demo.py", text)
        rows = {
            b.accessibleName(): b
            for b in shell.inspector.findChildren(QPushButton, "inspItem")
        }
        for key, count, line in (
            ("Imports", "1", 2),
            ("Classes", "1", 3),
            ("Functions", "2", 4),
            ("Entry Point", "Line 6", 6),
        ):
            self.assertEqual(rows[key].accessibleDescription(), count)
            rows[key].click()
            self.assertEqual(self.w._code_view.textCursor().blockNumber(), line - 1)

    def test_shell_function_count_jumps_past_comments(self):
        shell = self.preview(
            "demo.sh", "#!/bin/bash\n# fake() {}\nfunction run { :; }\n"
        )
        row = next(
            b
            for b in shell.inspector.findChildren(QPushButton)
            if b.accessibleName() == "Functions"
        )
        row.click()
        self.assertEqual(self.w._code_view.textCursor().blockNumber(), 2)

    def test_script_fact_returns_to_code_and_skips_invalid_targets(self):
        text = "# Intro\nimport os\n"
        self.open("test.py", text)
        shell = self.frame(
            text,
            lexer="Python",
            facts={"Imports": 1, "Functions": 0, "Entry Point": "No main guard"},
            fact_lines={"Imports": 2, "Functions": True, "Entry Point": 999},
            imports=[["I", "import os", 2, 0]],
        )
        shell.activate_mode("Structure")
        rows = shell.inspector.findChildren(QPushButton, "inspItem")
        names = [row.accessibleName() for row in rows]
        self.assertNotIn("Functions", names)
        self.assertNotIn("Entry Point", names)
        rows[names.index("Imports")].click()
        self.assertIs(shell.body().currentWidget(), self.w._code_view)
        self.assertEqual(self.w._code_view.textCursor().blockNumber(), 1)

    def test_css_copies_distinct_detected_colours_in_source_order(self):
        self.preview("style.css", "a {color:#abc; background:#123456}\nb {color:#abc}")
        self.click("Copy Colours")
        self.assertEqual(app.clipboard().text(), "#abc\n#123456")

    def test_log_copy_respects_filter_and_includes_error_continuations(self):
        from qv.rendering.log_page import read_page

        text = "INFO ready\nERROR failure\n  detail\nWARN wait\nFATAL stop\n  details\n"
        for level in ("All", "Errors", "Warnings", "Debug"):
            with self.subTest(level=level):
                name = f"{level}.log"
                self.open(name, text)
                with (self.root / name).open("rb") as stream:
                    page = read_page(stream.fileno(), 4096, level=level)
                displayed = page.pop("text")
                shell = self.frame(displayed, lexer="Log", log_page=page)
                buttons = {b.text() for b in shell.inspector.findChildren(QPushButton)}
                if level in ("All", "Errors"):
                    self.click("Copy Errors")
                    self.assertEqual(
                        app.clipboard().text(),
                        "ERROR failure\n  detail\nFATAL stop\n  details\n",
                    )
                else:
                    self.assertNotIn("Copy Errors", buttons)
                if displayed:
                    self.click("Copy Page")
                    self.assertEqual(app.clipboard().text(), displayed)
                else:
                    self.assertNotIn("Copy Page", buttons)

    def test_extensionless_private_key_cannot_become_a_paragraph_outline(self):
        text = "-----BEGIN OPENSSH PRIVATE KEY-----\n\nsynthetic"
        self.open("memo", "ordinary note")
        self.frame(text)
        self.assertNotIn("synthetic", self.w._code_view.toPlainText())

    def test_private_key_after_preamble_is_hidden_before_rendering_and_analysis(self):
        for prefix in (
            "\ufeff",
            "preface\n" * 100,
            "-----BEGIN CERTIFICATE-----\nexample\n-----END CERTIFICATE-----\n",
        ):
            text = prefix + "-----BEGIN ENCRYPTED PRIVATE KEY-----\n\nsynthetic"
            with self.subTest(prefix=prefix[:20]):
                for excerpt in (True, False):
                    doc = renderers.highlight_text(
                        io.BytesIO(text.encode()), "note.txt", 4096, excerpt=excerpt
                    )
                    self.assertNotIn("synthetic", str(doc))
                doc = {"text": text}
                source_info.enrich(doc, "note.txt")
                self.assertNotIn("reading", doc)
                self.open("note.txt", "ordinary note")
                self.frame(text, outline=[["§", "synthetic", 1, 0]])
                self.assertNotIn("synthetic", self.w._code_view.toPlainText())
                self.assertNotIn(
                    "Copy Contents",
                    [
                        name
                        for group in self.w._file_actions(self.w.current_path)
                        for name, _ in group
                    ],
                )

    def test_worker_failure_hides_private_key_after_a_certificate(self):
        text = "-----BEGIN CERTIFICATE-----\n" + "A" * 500
        text += (
            "\n-----END CERTIFICATE-----\n-----BEGIN RSA PRIVATE KEY-----\nsynthetic"
        )
        self.open("cert.txt", text)
        with patch("qv.app.window.QThreadPool.globalInstance") as pool:
            self.w._render_job.done(False, "no worker")
            pool.return_value.start.call_args.args[0]()
        self.assertNotIn("synthetic", self.w._code_view.toPlainText())

    def test_utf16_private_key_is_hidden_in_direct_fallback(self):
        self.open("key.txt", "ordinary note")
        path = self.root / "key.txt"
        path.write_bytes(
            "preamble\n-----BEGIN PRIVATE KEY-----\nsynthetic".encode("utf-16")
        )
        with patch("qv.app.window.QThreadPool.globalInstance") as pool:
            self.w._render_job.done(False, "no worker")
            pool.return_value.start.call_args.args[0]()
        self.assertTrue(self.w._code_view.private_key)

    def test_interpreter_metadata_excludes_credentials_and_untrusted_arguments(self):
        for line, expected in (
            (
                "/usr/bin/env -S TOKEN=synthetic bash -eu --password synthetic",
                "/usr/bin/env -S bash -eu",
            ),
            ("/bin/bash -c 'echo synthetic'", "/bin/bash"),
            ("/custom/synthetic/sh -e", "sh -e"),
            ("/usr/bin/env TOKEN=synthetic bash", "/usr/bin/env bash"),
            ("/usr/bin/env bash --token=synthetic", "/usr/bin/env bash"),
        ):
            with self.subTest(line=line):
                doc = {"text": f"#!{line}\nrun() {{ :; }}"}
                source_info.enrich(doc, "example.sh")
                self.assertEqual(doc["facts"]["Interpreter"], expected)

    def test_invalid_key_blobs_do_not_get_fingerprints(self):
        for text in ("ssh-ed25519 AAAA", "ssh-ed25519 ?!", "ssh-rsa AAAA\nsecret"):
            self.assertFalse(source_info.public_key(text))

    def test_public_key_only_displays_metadata(self):
        blob = b"\0\0\0\x0bssh-ed25519\0\0\0 " + bytes(range(32))
        encoded = base64.b64encode(blob).decode()
        shell = self.preview("example.pub", f"ssh-ed25519 {encoded} hidden-comment")
        self.click("Copy Fingerprint")
        digest = base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip("=")
        self.assertEqual(app.clipboard().text(), "SHA256:" + digest)
        content = [label.text() for label in shell.body().findChildren(QLabel)]
        self.assertIn("SHA256:" + digest, content)
        self.assertIn("ssh-ed25519", content)
        self.assertNotIn(encoded, str(content))
        self.assertNotIn("hidden-comment", str(content))
        self.assertIsNone(self.w._code_view)

    def test_mislabeled_private_material_is_hidden_without_worker_insights(self):
        text = "-----BEGIN OPENSSH PRIVATE KEY-----\nsynthetic"
        self.open("sample.pub", "ssh-ed25519 AAAA")
        self.frame(text)
        self.assertNotIn("synthetic", self.w._code_view.toPlainText())

    def test_markdown_outline_and_code_navigation(self):
        self.open("note.txt", "sample")
        shell = self.frame("sample")
        navigate = Mock()
        doc = {
            "toc": [{"title": "Setup", "level": 0}, {"title": "Run", "level": 1}],
            "stats": {"code_blocks": 2},
        }
        developer.markdown_controls(self.w, shell, doc, navigate)
        self.click("Copy Outline")
        self.assertEqual(app.clipboard().text(), "# Setup\n## Run")
        self.click("Next Code Block")
        self.click("Next Code Block")
        self.assertEqual(navigate.call_args.args, (1,))

    def test_markdown_language_jumps_cycle_through_matching_blocks(self):
        self.open("note.txt", "sample")
        shell = self.frame("sample")
        jumps = []
        doc = {
            "stats": {"code_blocks": 3, "code_languages": {"python": [0, 2], "sh": [1]}}
        }
        developer.markdown_controls(self.w, shell, doc, jumps.append)
        rows = {
            row.accessibleName(): row
            for row in shell.inspector.findChildren(QPushButton, "inspItem")
        }
        self.assertEqual(rows["python"].accessibleDescription(), "2")
        for language in ("python", "sh", "python", "python"):
            rows[language].click()
        self.assertEqual(jumps, [0, 1, 2, 0])
