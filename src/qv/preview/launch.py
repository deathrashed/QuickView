"""Explicit desktop actions for reviewed local files."""

import html
import os
import re
import shlex
import shutil
import stat
from pathlib import Path

from PySide6.QtCore import QMimeDatabase, Qt
from PySide6.QtWidgets import (
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from qv.preview import action_ui, views


def _identity(window, path):
    if path in window._member_of or window._snapshot or window._scratch_path:
        return None
    try:
        st = os.lstat(path)
    except OSError:
        return None
    if stat.S_ISREG(st.st_mode):
        return st.st_dev, st.st_ino, st.st_size, st.st_ctime_ns


def _action(window, shell, path, label, argv, confirm=False):
    real = os.path.realpath(path)  # a link to a script or program runs as that link
    original = _identity(window, real)
    if not original:
        return
    button = shell.bar.add_button(label, label)
    button.setIcon(views.control_icon(action_ui.symbol(label), shell.theme["text"]))
    if not argv:
        button.setDisabled(True)
        button.setToolTip("No compatible desktop application found.")
        return

    interpreter = argv[-2] if not argv[-2].startswith("-") else ""
    how = f" with {html.escape(interpreter)}" if interpreter else ""

    def start():
        if (
            confirm
            and QMessageBox.question(
                window,
                label,
                f"<p>Run <b>{html.escape(path)}</b>{how} in a terminal?</p>"
                "<p>This runs outside the preview sandbox with your account’s permissions. Only run scripts you trust.</p>",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            != QMessageBox.Yes
        ):
            return
        if window._shell is not shell or original != _identity(window, os.path.realpath(path)):
            window.notify("File changed. Reopen the preview first.", "failure")
            return
        window._launch(argv, path, dismiss=False)

    button.clicked.connect(start)


def script(window, shell, path, text):
    interpreters = {
        ".sh": "sh",
        ".bash": "bash",
        ".zsh": "zsh",
        ".fish": "fish",
        ".py": "python3",
        ".rb": "ruby",
        ".pl": "perl",
    }
    default = interpreters.get(Path(path).suffix.lower())
    shebang = text.startswith("#!")
    if not default and not shebang:
        return
    if shebang and os.access(path, os.X_OK):
        command = ["%f"]  # the kernel reads the shebang, whatever it names
    else:
        if shebang:
            words = text[2:256].split("\n", 1)[0].split()
            if words and words[0] == "/usr/bin/env":
                words = words[1:]
            if len(words) != 1 or os.path.basename(words[0]) not in interpreters.values():
                return
            default = os.path.basename(words[0])
        interpreter = next(
            (
                p
                for p in ("/bin/" + default, "/usr/bin/" + default)
                if os.access(p, os.X_OK)
            ),
            None,
        )
        if not interpreter:
            return
        command = [interpreter, "%f"]
    terminal = _terminal()
    _action(
        window,
        shell,
        path,
        "Run Script",
        terminal and [*terminal, *command],
        True,
    )


def program(window, shell, path, data):
    """A compiled program the user is allowed to execute can be run from here."""
    if data.startswith(b"\x7fELF") and os.access(path, os.X_OK):
        terminal = _terminal()
        _action(window, shell, path, "Run Program", terminal and [*terminal, "%f"], True)


def binary_page(shell, icon, path, mime, data):
    """What can be told about a file whose bytes are not text."""
    from qv.app.window import friendly_time, human_size

    st = os.stat(path)
    fields = {
        "Size": human_size(st.st_size),
        "MIME type": mime,
        "Permissions": stat.filemode(st.st_mode),
        "Modified": friendly_time(st.st_mtime),
    }
    category = "BINARY FILE"
    if data.startswith(b"\x7fELF") and len(data) >= 20:
        order = "big" if data[5] == 2 else "little"
        kind = int.from_bytes(data[16:18], order)
        machine = int.from_bytes(data[18:20], order)
        category = {1: "OBJECT FILE", 2: "PROGRAM", 3: "PROGRAM OR SHARED LIBRARY", 4: "CRASH DUMP"}.get(kind, category)
        fields["Format"] = f"ELF, {'64' if data[4] == 2 else '32'}-bit"
        fields["Architecture"] = {3: "x86", 40: "ARM", 62: "x86-64", 183: "AArch64", 243: "RISC-V"}.get(
            machine, f"machine {machine}")
    else:
        fields["Starts with"] = data[:8].hex(" ")
    return overview(shell, icon, category, os.path.basename(path), fields, QMimeDatabase().mimeTypeForName(mime).comment())


def _terminal():
    # Konsole first: xdg-terminal-exec may pick a terminal that ignores the command (Wave does).
    return next(
        (
            args
            for args in (
                ["konsole", "--hold", "-e"],
                ["xdg-terminal-exec", "--hold", "--"],
                ["x-terminal-emulator", "-e"],
            )
            if shutil.which(args[0])
        ),
        [],
    )


def overview(shell, icon, category, name, fields, summary=None):
    c = shell.theme
    page = QWidget()
    page.setStyleSheet(f"background:{c['bg']};")
    layout = QVBoxLayout(page)
    layout.setContentsMargins(30, 28, 30, 28)
    layout.setSpacing(14)

    def label(value, style):
        item = QLabel(value)
        item.setTextFormat(Qt.PlainText)
        item.setTextInteractionFlags(Qt.TextSelectableByMouse)
        item.setWordWrap(True)
        item.setStyleSheet(style)
        layout.addWidget(item)

    pic = QLabel()
    pic.setPixmap(icon.pixmap(54, 54))
    layout.addWidget(pic)
    label(
        category,
        f"color:{c['text_dim']}; font-weight:600;",
    )
    label(name, f"font-size:24px;font-weight:700;color:{c['text']};")
    if summary:
        label(summary, f"font-size:15px;color:{c['text']};")
    for key, value in fields.items():
        label(
            key + "     " + value,
            f"background:{c['bg_alt']};color:{c['text']};padding:10px 14px;border-radius:7px;",
        )
    layout.addStretch()
    scroll = QScrollArea()
    scroll.setFrameShape(QScrollArea.NoFrame)
    scroll.setWidgetResizable(True)
    scroll.setWidget(page)
    return scroll


def appimage(window, shell, path, doc):
    from base64 import b64decode
    from PySide6.QtCore import QCoreApplication, QObject, QThreadPool, Signal
    from PySide6.QtGui import QIcon, QPixmap
    from qv.preview import file_tools

    name = doc.get("app_name")
    if not isinstance(name, str) or not name.strip():
        name = re.sub(r"[-_.]v?\d.*$", "", Path(path).stem, flags=re.IGNORECASE) or Path(path).stem
    name = re.sub(r'[^\w .+-]', ' ', name[:120]).strip(" .-")
    name = " ".join(name.split()) or "Application"
    icon = window._file_icon(path)
    encoded = doc.get("app_icon")
    if isinstance(encoded, str) and len(encoded) <= 128 << 10:
        pix = QPixmap()
        try:
            if pix.loadFromData(b64decode(encoded, validate=True), "PNG") and max(pix.width(), pix.height()) <= 128:
                icon = QIcon(pix)
                shell.bar._icon.setPixmap(icon.pixmap(22))
        except ValueError:
            pass
    fields = {"Contents": f"{len(doc['rows']):,} listed paths"} if doc["rows"] else {}
    page = overview(shell, icon, "AppImage", name, fields)
    original = _identity(window, path)
    if not original:
        return page

    class CopyTask(QObject):
        done = Signal(str, str)

        def __init__(self, destination):
            super().__init__(QCoreApplication.instance())
            self.destination = destination
            self.done.connect(complete, Qt.QueuedConnection)
            self.done.connect(self.deleteLater, Qt.QueuedConnection)

        def run(self):
            try:
                with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as source:
                    info = os.fstat(source.fileno())
                    if (info.st_dev, info.st_ino, info.st_size, info.st_ctime_ns) != original:
                        raise ValueError("The AppImage changed. Reopen it before saving.")
                    def verify():
                        current = os.fstat(source.fileno())
                        if (current.st_size, current.st_ctime_ns) != original[2:]:
                            raise ValueError("The AppImage changed while saving.")

                    file_tools.publish_copy(self.destination, source,
                                            executable=bool(info.st_mode & 0o100), verify=verify)
            except (OSError, ValueError) as error:
                self.done.emit(str(error), "failure")
            else:
                self.done.emit("AppImage saved", "success")

    button = shell.inspector.file_actions([("Save AppImage…", lambda: save())])["Save AppImage…"]
    top = shell.bar.add_button("Save AppImage…", "Save AppImage…")
    top.setFixedWidth(top.fontMetrics().horizontalAdvance(top.text()) + 24)
    top.clicked.connect(lambda: save())
    def complete(message, kind):
        from shiboken6 import isValid

        if isValid(window) and window._shell is shell:
            button.setEnabled(True)
            top.setEnabled(True)
            window.notify(message, kind)

    def save():
        applications = Path.home() / "Applications"
        folder = applications if applications.is_dir() else Path(path).parent
        filename, _ = file_tools.QFileDialog.getSaveFileName(
            window, "Save AppImage", str(folder / f"{name}.AppImage"), "AppImages (*.AppImage)",
            options=file_tools.QFileDialog.DontConfirmOverwrite,
        )
        if filename and window._shell is shell:
            destination = filename if filename.lower().endswith(".appimage") else filename + ".AppImage"
            button.setEnabled(False)
            top.setEnabled(False)
            QThreadPool.globalInstance().start(CopyTask(destination).run)

    return page


def package(window, shell, path, doc):
    fields = {str(k): str(v) for k, v in doc["rows"] if v and v != "(none)"}
    name = fields.pop("Name", None) or fields.pop("Package", None) or Path(path).stem
    summary = fields.pop("Summary", None) or fields.pop("Description", None)
    c = shell.theme
    from PySide6.QtGui import QIcon

    ext = Path(path).suffix.lower()
    names = {
        ".rpm": "application-x-rpm",
        ".deb": "application-vnd.debian.binary-package",
    }
    icon = QIcon.fromTheme(names.get(ext, "application-vnd.flatpak"))
    if icon.isNull():
        from PySide6.QtGui import QColor, QPainter, QPixmap

        badge = QPixmap(96, 96)
        badge.fill(Qt.transparent)
        with QPainter(badge) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(c["accent"]))
            painter.drawRoundedRect(2, 2, 92, 92, 18, 18)
            painter.setPen(QColor(c["accent_text"]))
            font = painter.font()
            font.setBold(True)
            font.setPixelSize(32)
            painter.setFont(font)
            painter.drawText(
                badge.rect(),
                Qt.AlignCenter,
                {".rpm": "RPM", ".deb": "DEB"}.get(ext, "FP"),
            )
        icon = QIcon(badge)
    shell.bar._icon.setPixmap(icon.pixmap(22, 22))
    shell.bar.set_stats(
        [
            ("Format", doc["kind"]),
            ("Version", fields.get("Version")),
            ("Architecture", fields.get("Arch") or fields.get("Architecture")),
            ("Size", views.human_size(os.path.getsize(path))),
        ]
    )
    if fields.get("Size", "").isdecimal() and len(fields["Size"]) < 20:
        fields["Installed Size"] = views.human_size(int(fields.pop("Size")))
    shell.inspector.clear()
    shell.inspector.section("Package")
    shell.inspector.kv("File Size", views.human_size(os.path.getsize(path)))
    for key, value in fields.items():
        if key in (
            "Arch",
            "Architecture",
            "Version",
            "Release",
            "License",
            "Installed Size",
        ):
            shell.inspector.kv(key, value)
    scroll = overview(shell, icon, doc["kind"] + "   /   SOFTWARE PACKAGE", name, fields, summary)
    manager = next(
        (
            args
            for args in (
                ["plasma-discover", "--local-filename", "%f"],
                ["gnome-software", "--local-filename", "%f"],
            )
            if shutil.which(args[0])
        ),
        None,
    )
    _action(window, shell, path, "Install", manager)
    if ext in (".rpm", ".deb"):
        terminal = ["sudo", "dnf" if ext == ".rpm" else "apt", "install", path]
        inline = ["pkcon", "--plain", "--noninteractive", "install-local", path]
    else:
        terminal = [
            "flatpak",
            "install",
            "--user",
            "--from" if ext == ".flatpakref" else "--bundle",
            path,
        ]
        inline = [*terminal[:-1], "--noninteractive", "--assumeyes", path]
    install_controls(window, shell, path, inline, terminal)
    return scroll


def project_command(folder):
    from qv.app.window import SETTINGS
    from qv.desktop import config
    from qv.preview.properties import sample

    for name in ("install.sh", "install", "Makefile", "makefile", "GNUmakefile"):
        path = folder / name
        if config.sensitive(str(path), SETTINGS):
            continue
        data = sample(path)
        if not data or b"\0" in data:
            continue
        if name.lower().endswith("makefile"):
            if re.search(rb"(?m)^install[ \t]*:", data):
                return path, ["make", "-f", str(path), "install"]
        elif name == "install.sh" or data.startswith(
            (b"#!/bin/sh", b"#!/bin/bash", b"#!/usr/bin/env bash")
        ):
            return path, [
                "/bin/sh" if data.startswith(b"#!/bin/sh") else "/bin/bash",
                str(path),
            ]
    return None


def clone_command(url, folder):
    from urllib.parse import urlsplit

    try:
        parts = urlsplit(url)
        if (
            parts.scheme != "https"
            or not parts.hostname
            or parts.username is not None
            or parts.query
            or parts.fragment
            or not re.fullmatch(r"https://[a-zA-Z0-9.:_-]+/[a-zA-Z0-9._/-]+", url)
        ):
            return None
    except ValueError:
        return None
    name = parts.path.rstrip("/").split("/")[-1].removesuffix(".git")
    if not name or name.startswith("."):
        return None
    dest = folder / name
    if os.path.lexists(dest):
        return None
    return [
        "git",
        "-c",
        "protocol.allow=never",
        "-c",
        "protocol.https.allow=always",
        "clone",
        "--progress",
        "--",
        url,
        str(dest),
    ], dest


def _confirm(window, shell, cmd, cwd, warning):
    if getattr(window, "_install_process", None):
        window.notify("Another installation or download is running.", "info")
        return False
    approved = QMessageBox.question(
        window,
        "Review Command",
        f"{warning}<p>Working folder<br><b>{html.escape(str(cwd))}</b></p><pre>{html.escape(shlex.join(cmd))}</pre>",
        QMessageBox.Yes | QMessageBox.No,
        QMessageBox.No,
    )
    return approved == QMessageBox.Yes and window._shell is shell


def _run(window, shell, cmd, cwd, dest=None, *, page=None, method=""):
    from PySide6.QtCore import QProcess
    from PySide6.QtWidgets import QPlainTextEdit, QProgressBar

    previous = getattr(shell, "install_panel", None)
    if previous:
        previous.hide()
        previous.deleteLater()
    panel = shell.install_panel = QWidget()
    row = QVBoxLayout(panel)
    state = QLabel("Cloning Repository…" if dest else "Installing…")
    if method:
        state.setText(f"Installing with {method}…")
    row.addWidget(state)
    bar = QProgressBar()
    bar.setObjectName("installProgress")
    bar.setRange(0, 0)
    bar.setTextVisible(False)
    bar.setFixedHeight(6)
    bar.setAccessibleName(state.text())
    row.addWidget(bar)
    log = QPlainTextEdit()
    log.setObjectName("installOutput")
    log.setReadOnly(True)
    log.setMaximumBlockCount(100)
    log.setFixedHeight(76)
    log.setAccessibleName("Command Output")
    row.addWidget(log)
    if page:
        page.layout().insertWidget(1, panel)
    else:
        shell.layout().insertWidget(shell.layout().indexOf(shell.path_bar), panel)
    # The user's confirmed process outlives navigation to a different preview.
    process = window._install_process = QProcess(window)
    process.setWorkingDirectory(str(cwd))
    process.setProcessChannelMode(QProcess.MergedChannels)
    process.setStandardInputFile(QProcess.nullDevice())

    def read():
        data = (
            bytes(process.readAllStandardOutput())
            .decode(errors="replace")
            .replace("\r", "\n")
        )
        if window._shell is shell and data:
            log.appendPlainText(data[-8192:].rstrip())
            pc = re.findall(r"\b(\d{1,3})%", data)
            if pc:
                bar.setRange(0, 100)
                bar.setValue(min(99, int(pc[-1])))

    def finish(ok):
        if window._install_process is not process:
            return
        read()
        window._install_process = None
        process.deleteLater()
        title = "Clone" if dest else "Installation"
        message = title + (" complete" if ok else " failed")
        if window._shell is not shell:
            window.notify(message, "success" if ok else "failure")
            return
        bar.setRange(0, 100)
        bar.setValue(100 if ok else 0)
        state.setText(f"{method} · {message}" if method else message)
        bar.setAccessibleName(message)
        if ok and dest:
            from qv.desktop import theme
            open_btn = action_ui.FramedButton("Open Project", radius=5)
            open_btn.setIcon(theme.icon("folder-open", shell.theme["text"]))
            open_btn.clicked.connect(lambda: window.show_files([str(dest)]))
            row.addWidget(open_btn)
        from qv.desktop import theme
        close = action_ui.FramedButton("Close Output", radius=5)
        close.setIcon(theme.icon("x", shell.theme["text"]))
        close.clicked.connect(panel.hide)
        row.addWidget(close)

    process.readyReadStandardOutput.connect(read)
    process.finished.connect(
        lambda code, status: finish(code == 0 and status == QProcess.NormalExit)
    )
    process.errorOccurred.connect(
        lambda error: finish(False) if error == QProcess.FailedToStart else None
    )
    process.start(cmd[0], cmd[1:])


def install_controls(window, shell, path, inline, terminal):
    path = str(path)
    original = _identity(window, path)
    if not original:
        return
    insp = shell.inspector
    insp.section("Installation")
    insp.field(
        shlex.join(terminal),
        lambda: window._copy_text(shlex.join(terminal), "Command copied"),
    )
    cwd = Path(path).parent

    def start(external):
        cmd = terminal if external else inline
        if not _confirm(
            window,
            shell,
            cmd,
            cwd,
            "Install only from a source you trust. This command runs outside the preview sandbox and can change your system.",
        ):
            return
        if _identity(window, path) != original:
            window.notify("File changed. Reopen the preview first.", "failure")
            return
        if external:
            window._launch([*_terminal(), *cmd], path, dismiss=False)
        else:
            _run(window, shell, cmd, cwd)

    for label, cmd, external in (
        ("Install Here", inline, False),
        ("Install in Terminal", terminal, True),
    ):
        btn = insp._add(action_ui.button(label, shell.theme))
        program = cmd[1] if cmd[0] == "sudo" else cmd[0]
        btn.setEnabled(
            bool(
                shutil.which(cmd[0])
                and shutil.which(program)
                and (not external or _terminal())
            )
        )
        if not btn.isEnabled():
            btn.setToolTip(
                "Requires " + program + (" and a terminal" if external else "")
            )
        btn.clicked.connect(lambda _, ext=external: start(ext))


def project_actions(window, shell, path):
    from PySide6.QtWidgets import QInputDialog

    folder = Path(path)
    if (
        window._snapshot
        or window._scratch_path
        or path in window._member_of
        or folder.is_symlink()
    ):
        return None, None

    def clone():
        url, ok = QInputDialog.getText(
            window, "Clone Repository", "HTTPS Repository URL"
        )
        if not ok:
            return
        result = clone_command(url.strip(), folder)
        if not result:
            window.notify(
                "Use an HTTPS repository URL with a new folder name.", "failure"
            )
            return
        cmd, dest = result
        if _confirm(
            window,
            shell,
            cmd,
            folder,
            "Download this repository? Installation requires a separate confirmation.",
        ) and not os.path.lexists(dest):
            _run(window, shell, cmd, folder, dest)

    can_clone = shutil.which("git") and os.access(path, os.W_OK)
    return clone if can_clone else None, project_command(folder)


def install_command(method, path):
    file = str(path)
    return {
        "Bash": ["/bin/bash", file],
        "Shell": ["/bin/sh", file],
        "Makefile": ["make", "-f", file, "install"],
        "Cargo": ["cargo", "install", "--path", "."],
        "Flatpak": ["flatpak", "install", "--user", "--noninteractive", "--assumeyes",
                    "--from" if path.suffix.lower() == ".flatpakref" else "--bundle", file],
        "AppImage": ["install", "-D", "-m755", "--", file, str(Path.home() / ".local/bin" / path.name)],
        "RPM": ["pkcon", "--plain", "--noninteractive", "install-local", file],
        "Debian": ["pkcon", "--plain", "--noninteractive", "install-local", file],
        "Python": ["pip", "install", "--user", "."],
        "npm": ["npm", "install", "--global", "."],
    }[method]


def install_project(window, shell, page, root, methods):
    from PySide6.QtWidgets import QHBoxLayout

    from qv.app.window import SETTINGS
    from qv.desktop import config

    folder = Path(root)
    if folder.is_symlink() or window._snapshot or root in window._member_of or window._scratch_path:
        return
    priority = ("Bash", "Shell", "Flatpak", "Cargo", "Makefile", "Python", "npm", "AppImage", "RPM", "Debian")
    available = []
    for name, method in sorted(methods.items(), key=lambda pair: priority.index(pair[1])):
        path = folder / name
        if path.resolve() != path or not path.is_relative_to(folder) or config.sensitive(str(path), SETTINGS):
            continue
        cmd = install_command(method, path)
        if not shutil.which(cmd[0]):
            continue
        if method == "RPM" and (name.endswith(".src.rpm") or not shutil.which("rpm")):
            continue
        if method == "Debian" and not shutil.which("dpkg"):
            continue
        if original := _identity(window, str(path)):
            label = name if method in ("Shell", "Bash", "Makefile") else method
            available.append((path, label, cmd, original))
    if not available:
        return

    def start(item, external):
        path, label, cmd, original = item
        if not _confirm(window, shell, cmd, folder,
                        "Only install a project you trust. This runs outside the preview sandbox and may replace installed files."):
            return
        if path.resolve() != path or _identity(window, str(path)) != original:
            window.notify("Installer changed. Refresh the repository first.", "failure")
            return
        if external:
            window._launch([*_terminal(), "/usr/bin/env", "-C", root, *cmd], str(folder / path.name), dismiss=False)
        else:
            _run(window, shell, cmd, folder, page=page, method=label)

    page.setObjectName("projectInstall")
    page.setStyleSheet(f"#projectInstall, #methods {{background:{shell.theme['bg']};color:{shell.theme['text']};}}")
    top = QWidget()
    layout = QVBoxLayout(top)
    layout.setContentsMargins(0, 0, 0, 0)
    primary = QPushButton("Install Project")
    primary.setObjectName("installProject")
    primary.setIcon(views.control_icon("package", shell.theme["accent_text"]))
    primary.setStyleSheet(f"#installProject {{background:{shell.theme['accent']};color:{shell.theme['accent_text']};font-weight:600}}")
    primary.setToolTip(shlex.join(available[0][2]))
    primary.clicked.connect(lambda: start(available[0], False))
    header = QHBoxLayout()
    header.addWidget(primary)
    header.addWidget(QLabel("Using " + available[0][1], textFormat=Qt.PlainText), 1)
    layout.addLayout(header)
    listing = QWidget(objectName="methods")
    rows = QVBoxLayout(listing)
    rows.setContentsMargins(0, 0, 0, 0)
    for item in available:
        path, label, cmd, _ = item
        row = QHBoxLayout()
        title = views.FitLabel(label if label == path.name else f"{label} · {path.relative_to(folder)}")
        title.setToolTip(html.escape(shlex.join(cmd)))
        row.addWidget(title, 1)
        for text, external in (("Install", False), ("Run in Terminal", True)):
            button = QPushButton(text)
            button.setIcon(views.control_icon(action_ui.symbol(text), shell.theme["text"]))
            button.setAccessibleName(f"{text} · {label}")
            button.setToolTip(html.escape(shlex.join(cmd)))
            button.setEnabled(not external or bool(_terminal()))
            button.clicked.connect(lambda _, method=item, term=external: start(method, term))
            row.addWidget(button)
        rows.addLayout(row)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QScrollArea.NoFrame)
    scroll.setFixedHeight(min(148, len(available) * 36))
    scroll.setWidget(listing)
    layout.addWidget(scroll)
    page.layout().insertWidget(0, top)
