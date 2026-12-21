import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QMessageBox, QPlainTextEdit, QProgressBar, QPushButton

from qv.app import window as q
from qv.documents import extra_formats
from qv.preview import launch
from tests.support.qt import app


class ProjectInstall(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "with spaces"
        self.root.mkdir()
        subprocess.run(["git", "init", "-q", self.root], check=True)

    def read(self):
        result = subprocess.run(
            extra_formats.repository_command(self.root),
            input=b"",
            capture_output=True,
            check=True,
        )
        return json.loads(result.stdout)

    @patch("shutil.which", side_effect=lambda name: "/usr/bin/" + name)
    def test_supported_methods(self, _which):
        (self.root / "Makefile").write_text("all:\n\techo hi")
        (self.root / "Cargo.toml").write_text('[package]\nname = "lib"')
        (self.root / "empty.rpm").touch()
        (self.root / "package.json").write_text('{"dependencies":{"react":"18"}}')
        (self.root / "fake.AppImage").write_text("error")
        self.assertFalse(self.read()["installers"])
        (self.root / "Makefile").write_text("install:\n\techo hi")
        (self.root / "src").mkdir()
        (self.root / "src/main.rs").touch()
        dist = self.root / "dist/release"
        dist.mkdir(parents=True)
        (dist / "x.flatpak").write_bytes(b"flatpak\x00")
        (dist / "x.rpm").write_bytes(b"\xed\xab\xee\xdb")
        (dist / "x.AppImage").write_bytes(b"\x7fELF\x02\x01\x01\0AI\x02")
        (dist / "link.rpm").symlink_to(dist / "x.rpm")
        methods = self.read()["installers"]
        self.assertEqual(
            set(methods.values()), {"Makefile", "Cargo", "Flatpak", "RPM", "AppImage"}
        )
        self.assertNotIn("dist/release/link.rpm", methods)
        self.assertEqual(
            launch.install_command("Cargo", self.root / "Cargo.toml"),
            ["cargo", "install", "--path", "."],
        )

    def test_inline_and_terminal_use_same_command(self):
        script = self.root / "install.sh"
        script.write_text("#!/bin/bash\npwd; echo started; sleep 0.2; exit 2\n")
        (self.root / "Makefile").write_text("install:\n\t@echo done\n")
        w = q.QuickView()
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.dismiss)
        w.current_path = str(self.root)
        shell = w._make_shell("folder")
        extra_formats._present(w, w.current_path, shell, self.read(), {})
        w.show()
        tabs = shell.body()
        tabs.setCurrentIndex(
            next(i for i in range(tabs.count()) if tabs.tabText(i) == "Install")
        )
        app.processEvents()
        page = tabs.currentWidget()
        buttons = page.findChildren(QPushButton)
        primary = next(b for b in buttons if b.text() == "Install Project")
        self.assertIn("install.sh", primary.toolTip())
        self.assertEqual(sum(b.text() == "Install" for b in buttons), 2)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            primary.click()
            self.assertFalse(getattr(w, "_install_process", None))
        with (
            patch.object(QMessageBox, "question", return_value=QMessageBox.Yes),
            patch.object(w, "_launch") as run,
        ):
            next(b for b in buttons if b.text() == "Run in Terminal").click()
            primary.click()
            self.assertEqual(w._install_process.workingDirectory(), str(self.root))
            self.assertEqual(
                run.call_args.args[0][-2:],
                [w._install_process.program(), *w._install_process.arguments()],
            )
            log = page.findChild(QPlainTextEdit, "installOutput")
            bar = page.findChild(QProgressBar, "installProgress")
            process = w._install_process
            self.assertTrue(process.waitForReadyRead(5000))
            self.assertIn(str(self.root), log.toPlainText())
            self.assertEqual(bar.maximum(), 0)
            self.assertTrue(process.waitForFinished(5000))
            self.assertIn("failed", bar.accessibleName())
            next(
                b for b in buttons if b.text() == "Install" and "make" in b.toolTip()
            ).click()
            self.assertTrue(w._install_process.waitForFinished(5000))
            self.assertEqual(
                shell.install_panel.findChild(QProgressBar, "installProgress").value(), 100
            )
