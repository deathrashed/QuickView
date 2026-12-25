"""Running scripts and programs from their preview, and what a binary file shows."""

import struct
import unittest
from unittest.mock import patch

from PySide6.QtWidgets import QLabel, QMessageBox, QPushButton

from tests.preview import test_developer
from tests.support.qt import app

ELF = b"\x7fELF\x02\x01\x01" + bytes(9) + struct.pack("<HH", 3, 0x3E) + bytes(400)


class Runs(unittest.TestCase):
    setUp = test_developer.Preview.setUp

    def script(self, name, text, mode=0o644):
        path = self.root / name
        path.write_text(text)
        path.chmod(mode)
        self.w.show_files([str(path)])
        import json
        self.w._render_job.frame(json.dumps({"text": text, "lexer": "Bash"}).encode())
        app.processEvents()
        return path

    def binary(self, mode=0o755):
        path = self.root / "tool"
        path.write_bytes(ELF)
        path.chmod(mode)
        self.w.current_path, self.w.current_kind = str(path), "binary"
        self.w.show_fallback(str(path), "application/x-executable")
        app.processEvents()
        return path

    def button(self, text):
        return next((b for b in self.w._shell.findChildren(QPushButton) if b.text() == text), None)

    def launched(self, button):
        with patch.object(self.w, "_launch") as launch, \
                patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            button.click()
        return launch.call_args.args[0]

    @patch("shutil.which", lambda name: "/usr/bin/" + name)
    def test_a_script_without_an_extension_is_run_by_its_shebang(self):
        self.script("tool", "#!/usr/bin/env bash\necho hi\n")
        self.assertEqual(self.launched(self.button("Run Script")),
                         ["konsole", "--hold", "-e", "/bin/bash", "%f"])

    @patch("shutil.which", lambda name: "/usr/bin/" + name)
    def test_an_executable_script_runs_itself_whatever_its_shebang_says(self):
        self.script("tool", "#!/usr/bin/python3 -u\nprint(1)\n", 0o755)
        self.assertEqual(self.launched(self.button("Run Script")), ["konsole", "--hold", "-e", "%f"])

    @patch("shutil.which", lambda name: "/usr/bin/" + name)
    def test_text_with_neither_shebang_nor_script_name_gets_no_run_button(self):
        self.script("notes", "echo hi\n", 0o755)
        self.assertIsNone(self.button("Run Script"))

    @patch("shutil.which", lambda name: "/usr/bin/" + name)
    def test_a_link_to_a_script_can_be_run_as_the_link(self):
        real = self.root / "launcher"
        real.write_text("#!/bin/sh\necho hi\n")
        real.chmod(0o755)
        link = self.root / "cmd"
        link.symlink_to(real)
        self.w.show_files([str(link)])
        import json
        self.w._render_job.frame(json.dumps({"text": real.read_text(), "lexer": "Bash"}).encode())
        app.processEvents()
        with patch.object(self.w, "_launch") as launch, \
                patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            self.button("Run Script").click()
        self.assertEqual(launch.call_args.args[:2], (["konsole", "--hold", "-e", "%f"], str(link)))

    @patch("shutil.which", lambda name: "/usr/bin/" + name)
    def test_an_executable_program_can_be_run_after_a_question(self):
        self.binary()
        button = self.button("Run Program")
        with patch.object(self.w, "_launch") as launch, \
                patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            button.click()
        launch.assert_not_called()
        self.assertEqual(self.launched(button), ["konsole", "--hold", "-e", "%f"])

    def test_a_program_that_is_not_executable_gets_no_run_button(self):
        self.binary(0o644)
        self.assertIsNone(self.button("Run Program"))

    def test_a_binary_opens_on_a_page_of_facts_with_the_bytes_a_tab_away(self):
        self.binary()
        shell = self.w._shell
        self.assertEqual(list(shell._modes), ["Overview", "Hex", "Text"])
        self.assertEqual(shell.current_mode, "Overview")
        page = " ".join(label.text() for label in shell.body().findChildren(QLabel) if label.isVisibleTo(shell.body()))
        for fact in ("tool", "64-bit", "x86-64", "application/x-executable"):
            self.assertIn(fact, page)
        shell.activate_mode("Hex")
        app.processEvents()
        self.assertIn("7f 45 4c 46", shell.body().currentWidget().toPlainText())

    @patch("shutil.which", lambda name: "/usr/bin/" + name)
    def test_a_lone_run_button_has_no_empty_room_beside_it(self):
        self.binary()
        self.w.panel.setFixedSize(1150, 760)
        self.w.show()
        for _ in range(3):
            app.processEvents()
        tools = self.w._shell.tools
        self.assertEqual(tools.width(), self.button("Run Program").width() + 2 * tools.PAD)

    def test_the_page_and_the_header_give_the_same_size(self):
        self.binary()
        page = [label.text() for label in self.w._shell.body().findChildren(QLabel)]
        from qv.app.window import human_size
        self.assertIn("Size     " + human_size(len(ELF)), page)


if __name__ == "__main__":
    unittest.main()
