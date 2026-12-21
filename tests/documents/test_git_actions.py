import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QPlainTextEdit, QPushButton

from qv.app import window as q
from qv.documents import extra_formats, git_actions
from tests.support.qt import app


class GitActions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "project"
        self.root.mkdir()
        self.remote = Path(tmp.name) / "mirror.git"
        self.git("init", "-q", "-b", "main")
        self.git("init", "-q", "--bare", "-b", "main", str(self.remote))
        self.git("config", "user.name", "Example")
        self.git("config", "user.email", "example@example.test")
        self.git("remote", "add", "origin", str(self.remote))
        (self.root / "notes.md").write_text("draft")
        (self.root / "other").write_text("untouched")

    def git(self, *args, root=None):
        return subprocess.run(
            ["git", *args],
            cwd=root or self.root,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()

    def read(self):
        result = subprocess.run(
            extra_formats.repository_command(self.root),
            input=b"",
            capture_output=True,
            check=True,
        )
        return json.loads(result.stdout)

    def act(self, action, value="", remote="origin"):
        git_actions.run(self.root, self.read(), action, value, remote)

    def test_branch_merge_push_and_sync(self):
        self.act("Stage File", "notes.md")
        self.assertEqual(self.read()["staged"], ["notes.md"])
        self.act("Unstage File", "notes.md")
        self.assertFalse(self.read()["staged"])
        self.act("Stage File", "notes.md")
        self.act("Commit & Push Main", "First")
        self.assertEqual(self.git("ls-tree", "--name-only", "HEAD"), "notes.md")
        self.assertEqual(
            self.git("rev-parse", "HEAD"),
            self.git("rev-parse", "main", root=self.remote),
        )
        self.act("New Branch", "feature/demo")
        self.assertEqual(self.git("branch", "--show-current"), "feature/demo")
        self.act("Stage File", "other")
        with self.assertRaises(ValueError):
            self.act("Commit & Push Main", "wrong branch")
        self.act("Commit", "Second")
        self.act("Switch Branch", "main")
        self.act("Merge", "feature/demo")
        self.act("Push")
        self.assertEqual(
            self.git("log", "-1", "--format=%s", root=self.remote), "Second"
        )
        peer = self.root.parent / "peer"
        self.git("clone", "-q", str(self.remote), str(peer))
        (peer / "new").write_text("remote")
        self.git("add", "new", root=peer)
        self.git(
            "-c",
            "user.name=Demo",
            "-c",
            "user.email=e@local",
            "commit",
            "-m",
            "Third",
            root=peer,
        )
        self.git("push", root=peer)
        self.act("Sync")
        self.assertEqual((self.root / "new").read_text(), "remote")

    def test_stale_state_and_unsafe_arguments_stop_before_writing(self):
        self.git("add", "notes.md")
        doc = self.read()
        self.git("add", "other")
        with self.assertRaisesRegex(ValueError, "staged"):
            git_actions.run(self.root, doc, "Commit", "No")
        for action, value in (
            ("New Branch", "--detach"),
            ("Stage File", "."),
            ("Commit", "  "),
        ):
            with self.assertRaises(ValueError):
                self.act(action, value)
        self.act("Commit", "Local")
        with self.assertRaises(ValueError):
            self.act("Push", remote="--mirror")
        doc = self.read()
        self.git("switch", "-c", "different")
        with self.assertRaisesRegex(ValueError, "branch"):
            git_actions.run(self.root, doc, "Push")
        self.assertEqual(self.git("branch", "--list", root=self.remote), "")

    def test_rejected_push_keeps_local_commit_and_diverged_sync_stops(self):
        self.act("Stage File", "notes.md")
        self.act("Commit & Push Main", "First")
        peer = self.root.parent / "peer"
        self.git("clone", "-q", str(self.remote), str(peer))
        (peer / "remote-only").touch()
        self.git("add", "remote-only", root=peer)
        self.git(
            "-c",
            "user.name=Demo",
            "-c",
            "user.email=e@local",
            "commit",
            "-m",
            "Peer",
            root=peer,
        )
        self.git("push", root=peer)
        self.act("Stage File", "other")
        with self.assertRaisesRegex(ValueError, "Committed locally"):
            self.act("Commit & Push Main", "Local")
        with self.assertRaises(ValueError):
            self.act("Sync")
        self.assertEqual(self.git("log", "-1", "--format=%s"), "Local")
        self.assertEqual(self.git("log", "-1", "--format=%s", root=self.remote), "Peer")

    def test_stage_cannot_stage_a_replacement_directory(self):
        doc = self.read()
        file = self.root / "other"
        file.unlink()
        file.mkdir()
        (file / "unexpected").touch()
        with self.assertRaises(ValueError):
            git_actions.run(self.root, doc, "Stage File", "other")
        self.assertFalse(self.read()["staged"])

    def test_preview_skips_hooks_and_confirmed_commit_honours_them(self):
        hook = self.root / ".git/hooks/pre-commit"
        hook.write_text("#!/bin/sh\ntouch hook-ran\nexit 1\n")
        hook.chmod(0o755)
        self.git("add", "notes.md")
        doc = self.read()
        self.assertFalse((self.root / "hook-ran").exists())
        with self.assertRaises(ValueError):
            git_actions.run(self.root, doc, "Commit", "Test")
        self.assertTrue((self.root / "hook-ran").exists())
        self.assertFalse(self.git("branch", "--list"))

    def test_dialog_cancel_then_commit_and_refresh(self):
        self.git("add", "notes.md")
        window = q.QuickView()
        self.addCleanup(window.deleteLater)
        self.addCleanup(window.dismiss)
        window.current_path = str(self.root)
        shell = window._make_shell("folder")
        extra_formats._present(window, str(self.root), shell, self.read(), {})
        window.show()
        app.processEvents()
        overview = shell.body().widget(0)
        staged = overview.findItems("Staged", q.Qt.MatchRecursive)
        self.assertEqual([item.text(1) for item in staged], ["1"])
        self.assertFalse(any(b.text() == "Actions" for b in shell.bar.findChildren(QPushButton)))
        actions = {b.text().replace("&&", "&"): b for b in shell.inspector.findChildren(QPushButton, "inspAction")}
        for name in ("Commit", "Push", "Pull", "Sync", "Stage File", "Unstage File", "New Branch",
                     "Switch Branch", "Merge", "Refresh", "Commit & Push Main"):
            self.assertFalse(actions[name].icon().isNull(), name)
        self.assertTrue(actions["Commit & Push Main"].isEnabled())
        actions["Commit"].click()
        dialog = window.findChild(QDialog, "gitAction")
        self.assertIn(
            "notes.md", dialog.findChild(QPlainTextEdit, "review").toPlainText()
        )
        dialog.reject()
        QTest.qWait(30)
        self.assertFalse(self.git("branch", "--list"))
        actions["Commit"].click()
        dialog = window.findChild(QDialog, "gitAction")
        go = dialog.findChild(QPushButton, "runGit")
        self.assertFalse(go.isEnabled())
        dialog.findChild(QPlainTextEdit, "message").setPlainText("From QuickView")
        with patch.object(extra_formats, "_show_repository") as refresh:
            go.click()
            for _ in range(100):
                QTest.qWait(20)
                if refresh.called:
                    break
            refresh.assert_called_once_with(window, str(self.root))
        self.assertEqual(self.git("log", "-1", "--format=%s"), "From QuickView")
