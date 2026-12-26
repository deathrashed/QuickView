"""Git writes are explicit, confirmed actions. Preview reads stay in the sandbox."""

import os
import re
import subprocess
from pathlib import Path
from string import Template

from PySide6.QtCore import QObject, Qt, QThreadPool, Signal, Slot
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QVBoxLayout,
)

from qv.desktop.settings_ui import BUTTON_STYLE, SearchCombo, action_button
from qv.documents import extra_formats
from qv.documents.project_files import STAGED
from qv.preview.views import set_theme_style

MAIN = "Commit & Push Main"
COMMITS = ("Commit", MAIN)
NETWORK = ("Push", "Pull", "Sync", MAIN)


def choices(doc, action):
    if action == "Stage File":
        return [
            path
            for code, path in doc["changes"]
            if code[1] != " " and not path.endswith("/")
        ]
    if action == "Unstage File":
        return doc["staged"]
    if action in ("Merge", "Switch Branch"):
        return [name[2:] for name in doc["branches"] if name.startswith("  ")]
    return None


def run(root, doc, action, value="", remote="origin"):
    root = Path(root)
    if not extra_formats._repository_root(root) or root.is_symlink():
        raise ValueError("Repository no longer available.")
    branch = doc["branch"]
    if not branch or (action == MAIN and branch != "main"):
        raise ValueError("Check the current branch and refresh.")
    options = choices(doc, action)
    if options is not None and value not in options:
        raise ValueError("Choose a listed branch or file.")
    if action == "New Branch" and (not value or value.startswith(("-", "@{"))):
        raise ValueError("Enter a new branch name.")
    if action in COMMITS and (not value.strip() or not 0 < len(doc["staged"]) <= 500):
        raise ValueError("Review the staged files and enter a commit message.")

    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_TERMINAL_PROMPT="0", GIT_MERGE_AUTOEDIT="no")

    def git(*args):
        result = subprocess.run(
            [
                "/usr/bin/git",
                "--no-pager",
                "--literal-pathspecs",
                "--git-dir=.git",
                "--work-tree=.",
                *args,
            ],
            check=False,
            cwd=root,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=120,
        )
        if result.returncode == 1 and args == ("rev-parse", "--verify", "-q", "HEAD"):
            return ""
        if result.returncode:
            error = (result.stderr or result.stdout).decode("utf8", "replace")
            raise ValueError(
                re.sub(r"(://)[^/\s]+@", r"\1…@", error.strip()[-1500:])
                or "Git failed."
            )
        return result.stdout.decode("utf8", "replace").rstrip("\n")

    ref = "refs/heads/" + branch

    def check_branch():
        if git("symbolic-ref", "HEAD") != ref:
            raise ValueError("The branch changed. Refresh and try again.")

    check_branch()
    if git("rev-parse", "--verify", "-q", "HEAD") != doc["head"]:
        raise ValueError("The last commit changed. Refresh and try again.")
    if action in NETWORK and (
        not re.fullmatch(r"[\w][\w.-]*", remote)
        or remote not in git("remote").splitlines()
    ):
        raise ValueError("Choose an existing Git remote by name.")
    if action in COMMITS:
        staged = git(*STAGED).rstrip("\0").split("\0")
        if staged[::2] != doc["index_entries"] or staged[1::2] != doc["staged"]:
            raise ValueError("The staged files changed. Refresh and review them again.")
        git("commit", "-m", value)
    elif action == "Stage File":
        if (
            (root / value).is_dir()
            or not value
            or ".." in Path(value).parts
            or Path(value).is_absolute()
        ):
            raise ValueError("Select a single file and refresh.")
        git("add", "--", value)
    elif action == "Unstage File":
        if doc["head"]:
            git("restore", "--staged", "--", value)
        else:
            git("rm", "--cached", "--", value)
    elif action == "New Branch":
        git("check-ref-format", "refs/heads/" + value)
        git("switch", "-c", value)
    elif action == "Switch Branch":
        git("switch", "--no-guess", "--no-overwrite-ignore", "--", value)
    elif action == "Merge":
        git(
            "merge",
            "--no-edit",
            "--no-autostash",
            "--no-overwrite-ignore",
            "--",
            "refs/heads/" + value,
        )
    elif action in ("Pull", "Sync"):
        git(
            "pull",
            "--ff-only",
            "--no-rebase",
            "--no-autostash",
            "--no-recurse-submodules",
            remote,
            ref,
        )
    elif action != "Push":
        raise ValueError("Unknown Git action.")
    if action in ("Push", "Sync", MAIN):
        try:
            check_branch()
            git(
                "push",
                "--no-follow-tags",
                "--recurse-submodules=no",
                remote,
                f"{ref}:{ref}",
            )
        except (OSError, ValueError, subprocess.TimeoutExpired) as error:
            prefix = {MAIN: "Committed locally. ", "Sync": "Pull succeeded. "}.get(
                action, ""
            )
            raise ValueError(f"{prefix}Push failed. {error}") from error


class _Job(QObject):
    finished = Signal(str)

    def run(self):
        try:
            run(*self.args)
        except subprocess.TimeoutExpired:
            self.finished.emit("Git timed out. Check the repository before retrying.")
        except (OSError, ValueError) as error:
            self.finished.emit(str(error))
        else:
            self.finished.emit("")


class _Review(QDialog):
    def __init__(self, window, root, doc, action):
        super().__init__(window, objectName="gitAction")
        self.setWindowTitle(action)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setMinimumWidth(410)
        self.job = _Job()
        self.job.finished.connect(self.complete)
        self.root = root
        set_theme_style(self, Template("""
            #gitAction { background: $bg; color: $text; }
            #gitTitle { font-size: 16px; font-weight: 600; color: $text_bright; }
            #review, #message, QLineEdit, QComboBox { background: $surface_alt; color: $text;
                border: 1px solid $border; border-radius: $radius_btn; padding: 6px; }
            #message:focus, QLineEdit:focus, QComboBox:focus { border-color: $ring; }
            QFrame#choicePopup { background: $surface_alt; border: 1px solid $border; border-radius: $radius_btn; }
            QFrame#choicePopup QListView { background: $surface_alt; color: $text;
                selection-background-color: $active; selection-color: $on_active; }
        """ + BUTTON_STYLE), window.theme)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.addWidget(QLabel(action, objectName="gitTitle"))
        layout.setSpacing(10)

        def note(text):
            label = QLabel(text, textFormat=Qt.PlainText, wordWrap=True)
            layout.addWidget(label)
            return label

        branch = doc["branch"]
        note(f"{root}\nCurrent branch   {branch}")

        def get_value():
            return ""

        if action in COMMITS:
            note(f"Staged Files ({len(doc['staged'])})")
            review = QPlainTextEdit(objectName="review", readOnly=True)
            review.setAccessibleName("Staged Files")
            review.setPlainText(
                "\n".join(
                    path if path.isprintable() else repr(path) for path in doc["staged"]
                )
            )
            review.setMaximumHeight(128)
            layout.addWidget(review)
            message = QPlainTextEdit(
                objectName="message", placeholderText="Commit Message"
            )
            message.setAccessibleName("Commit Message")
            message.setMaximumHeight(96)
            layout.addWidget(message)
            get_value = message.toPlainText
            message.setFocus()
        elif (items := choices(doc, action)) is not None:
            if action == "Merge":
                note(
                    f"Merge the selected branch into {branch}. Conflicts may need manual resolution."
                )
            selector = SearchCombo()
            selector.setAccessibleName(action)
            selector.addItems(items)
            layout.addWidget(selector)
            get_value = selector.currentText
        elif action == "New Branch":
            note("Create and switch to a new branch at the current commit.")
            name = QLineEdit(placeholderText="Branch Name")
            name.setAccessibleName("Branch Name")
            layout.addWidget(name)
            get_value = name.text

        remote = QLineEdit("origin")
        if action in NETWORK:
            direction = {
                "Sync": "Pull fast-forward only, then push",
                "Pull": "Pull fast-forward only",
            }.get(action, "Push")
            note(f"{direction} · {branch} on this remote")
            remote.setAccessibleName("Remote Name")
            layout.addWidget(remote)
        self.status = note(
            "Only continue in a trusted repository. Git may run hooks and use your credentials."
        )
        buttons = QHBoxLayout()
        layout.addLayout(buttons)
        buttons.addStretch()
        cancel = self.cancel = action_button("Cancel")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        go = self.go = action_button(action.replace("&", "&&"), "default")
        go.setObjectName("runGit")
        go.setAutoDefault(False)
        buttons.addWidget(go)
        if action in COMMITS or action == "New Branch":
            go.setEnabled(False)
            field = message if action in COMMITS else name
            field.textChanged.connect(lambda: go.setEnabled(bool(get_value().strip())))

        def submit():
            self.job.args = (root, doc, action, get_value(), remote.text().strip())
            self.setEnabled(False)
            self.status.setText("Running Git…")
            QThreadPool.globalInstance().start(self.job.run)

        go.clicked.connect(submit)

    @Slot(str)
    def complete(self, error):
        window = self.parentWidget()
        if window.current_path == self.root:
            extra_formats._show_repository(window, self.root)
        if error:
            self.setEnabled(True)
            self.go.hide()
            self.cancel.setText("Close")
            self.status.setText(error)
        else:
            self.accept()
            window.notify(f"{self.windowTitle()} completed")

    def reject(self):
        if self.isEnabled():
            super().reject()


def attach(window, shell, root, doc):
    icons = {
        "Stage File": "plus", "Unstage File": "minus",
        "Commit": "git-commit-horizontal", "Push": "arrow-up-from-line",
        MAIN: "git-pull-request", "Pull": "arrow-down-to-line", "Sync": "repeat",
        "New Branch": "git-branch-plus", "Switch Branch": "arrow-right-left",
        "Merge": "git-merge", "Refresh": "refresh-cw",
    }

    def activate(action):
        if action == "Refresh":
            extra_formats._show_repository(window, root)
        else:
            _Review(window, root, doc, action).open()

    buttons = {}
    for title, names in (
        ("Changes", ("Stage File", "Unstage File", "Commit", MAIN)),
        ("Remote", ("Push", "Pull", "Sync", "Refresh")),
        ("Branches", ("New Branch", "Switch Branch", "Merge")),
    ):
        with shell.inspector.subsection(title):
            actions = [(name, lambda _, a=name: activate(a)) for name in names]
            buttons.update(shell.inspector.file_actions(actions, icons=icons))
    for action, item in buttons.items():
        if action == "Refresh":
            continue
        enabled = bool(doc["branch"]) and choices(doc, action) != []
        if action in COMMITS and not 0 < len(doc["staged"]) <= 500:
            enabled = False
            item.setToolTip("Stage between 1 and 500 files to commit.")
        if action == MAIN and doc["branch"] != "main":
            enabled = False
            item.setToolTip("Switch to main to use this action.")
        item.setEnabled(enabled)
