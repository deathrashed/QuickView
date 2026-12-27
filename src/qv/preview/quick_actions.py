"""Search the current preview's actions and review batch image exports."""

import os
from pathlib import Path
from string import Template

from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtGui import QImageWriter
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from qv.desktop import keycaps, theme
from qv.preview import action_ui, file_tools
from qv.preview.views import EmptyState, ThemedDialog


class ActionSearch(ThemedDialog):
    margin = 0
    STYLE = Template(ThemedDialog.STYLE.template + """
        #commandFrame { background: $popover; border: 1px solid $popover_border; border-radius: 10px; }
        #commandHeader { border: none; border-bottom: 1px solid $line; }
        #actionSearch { background: transparent; border: none; padding: 0 4px; min-height: 32px; max-height: 32px; }
        #actionResults { background: $popover; border: none; outline: none; padding: 4px; }
        #actionResults QScrollBar:vertical, #actionResults QScrollBar::add-page:vertical,
        #actionResults QScrollBar::sub-page:vertical { background: $popover; }
        #actionResults::item { padding: 5px 9px; border-radius: 5px; }
        #actionResults::item:disabled { color: $muted_fg; background: transparent; }
        #actionResults::item:selected { color: $sel_text; background: $sel_tree; }
        #actionResults QLabel#keycap { background: $bg_alt; color: $muted_fg; border: 1px solid $line;
            border-radius: 4px; padding: 0 4px; font-size: 11px; }
        #commandHelp { border-top: 1px solid $line; padding: 7px 12px; color: $muted_fg; font-size: 11px; }
    """)

    def __init__(self, window):
        super().__init__(window, "Quick Actions")
        self.setWindowFlag(Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.resize(430, 360)
        self.window_owner = window
        self.source = window.current_path
        self.shell = window._shell
        preview = {
            "Preview Details": window._show_preview_details,
            "Quick View Settings": window.open_settings,
        }
        self.shortcuts = window.preview_shortcuts()
        for label, shortcut in self.shortcuts.items():
            preview[label] = shortcut.activated.emit
        files = {"Copy Path": lambda: window._copy_path(self.source)}
        for group in window._file_actions(self.source):
            files.update(group)
        modes = {}
        if self.shell:
            for mode in self.shell.available_modes:
                modes["View " + mode] = lambda m=mode: self.shell.activate_mode(m)
        self.groups = {"File": files, "Views": modes, "Preview": preview}
        self.commands = {**files, **modes, **preview}
        colours = window.theme
        root = QVBoxLayout(self)
        frame = QFrame(objectName="commandFrame")
        root.addWidget(frame)
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(1, 1, 1, 1)
        layout.setSpacing(0)
        header = QFrame(objectName="commandHeader")
        line = QHBoxLayout(header)
        line.setContentsMargins(12, 4, 8, 4)
        line.setSpacing(4)
        icon = QLabel()
        icon.setPixmap(theme.icon("search", colours["muted_fg"]).pixmap(16))
        line.addWidget(icon)
        layout.addWidget(header)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setObjectName("actionSearch")
        self.search.setPlaceholderText("Find an action or view")
        self.search.setAccessibleName("Find an Action")
        self.search.installEventFilter(self)
        self.search.setFixedHeight(32)
        line.addWidget(self.search, 1)
        self.results = QListWidget()
        self.results.setObjectName("actionResults")
        self.results.setIconSize(QSize(16, 16))
        self.results.setAccessibleName("Available Actions")
        layout.addWidget(self.results, 1)
        self.empty = EmptyState("No Results", description="No matching actions", icon_name="search", colours=colours)
        layout.addWidget(self.empty, 1)
        layout.addWidget(QLabel("↑ ↓  Navigate     Enter  Run     Esc  Close", objectName="commandHelp"))
        self.search.textChanged.connect(self.filter)
        self.search.returnPressed.connect(self.run_selected)
        self.results.itemActivated.connect(self.run_selected)
        self.filter("")

    def filter(self, text):
        words = text.casefold().split()
        self.results.clear()
        first = None
        groups = self.groups
        actions = self.commands
        recent = {}
        if words:
            def rank(label):
                text = label.casefold()
                if all(word in text for word in words):
                    return 0 if text.startswith(words[0]) else 1
                chars = iter(text)
                return 2 if all(c in chars for word in words for c in word) else 3

            matches = sorted((rank(label), label) for label in actions)
            groups = {"Matches": {label: actions[label] for score, label in matches if score < 3}}
        else:
            recent = {label: actions[label] for label in self.window_owner._recent_actions if label in actions}
            groups = {"Recent": recent, **groups}
        for name, group in groups.items():
            labels = [label for label in group if group is recent or label not in recent]
            if not labels:
                continue
            if not words:
                heading = QListWidgetItem(name, self.results)
                heading.setFlags(Qt.NoItemFlags)
                font = heading.font()
                font.setBold(True)
                heading.setFont(font)
            for label in labels:
                item = QListWidgetItem(label, self.results)
                item.setData(Qt.UserRole, group[label])
                colours = self.window_owner.theme
                item.setIcon(theme.icon(action_ui.symbol(label), colours["text"], colours["sel_text"]))
                item.setToolTip(action_ui.HINTS.get(label, label))
                if first is None:
                    first = item
                if label in self.shortcuts:
                    sequence = self.shortcuts[label].key()
                    item.setData(Qt.AccessibleDescriptionRole, sequence.toString())
                    hints = QWidget()
                    hints.setAttribute(Qt.WA_TransparentForMouseEvents)
                    row = QHBoxLayout(hints)
                    row.setContentsMargins(0, 0, 10, 0)
                    row.setSpacing(3)
                    row.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    keycaps.add_keys(row, sequence)
                    self.results.setItemWidget(item, hints)
        self.results.setVisible(first is not None)
        self.empty.setVisible(first is None)
        if first is not None:
            self.results.setCurrentItem(first)
            self.results.scrollToTop()

    def eventFilter(self, obj, event):
        if (
            obj is self.search
            and event.type() == QEvent.KeyPress
            and event.key() in (Qt.Key_Up, Qt.Key_Down, Qt.Key_PageUp, Qt.Key_PageDown)
        ):
            QApplication.sendEvent(self.results, event)
            return True
        return super().eventFilter(obj, event)

    def run_selected(self):
        item = self.results.currentItem()
        if not item or not item.flags() & Qt.ItemIsSelectable:
            return
        action = item.data(Qt.UserRole)
        label = item.text()
        self.accept()
        if (
            self.source == self.window_owner.current_path
            and self.window_owner._shell is self.shell
        ):
            recent = self.window_owner._recent_actions
            if label in recent:
                recent.remove(label)
            recent.insert(0, label)
            del recent[3:]
            action()


def plan_images(paths, directory, suffix):
    result = []
    seen = set()
    for path in paths:
        dest = directory / (path.stem + "." + suffix)
        state = "Ready"
        if path.is_symlink() or not path.is_file():
            state = "Unavailable"
        elif os.path.lexists(dest):
            state = "Already Exists"
        elif dest in seen:
            state = "Duplicate Name"
        else:
            seen.add(dest)
        result.append((path, dest, state))
    return result


def batch_images(window):
    from qv.app.window import SandboxJob

    paths = [Path(name) for name in window.selection]
    shell = window._shell
    dialog = ThemedDialog(window, "Preview Changes")
    dialog.resize(680, 430)
    layout = QVBoxLayout(dialog)
    form = QFormLayout()
    layout.addLayout(form)
    formats = QComboBox()
    available = {
        bytes(f).decode().upper() for f in QImageWriter.supportedImageFormats()
    }
    formats.addItems(
        [fmt for fmt in ("WEBP", "PNG", "JPEG", "TIFF", "BMP") if fmt in available]
    )
    form.addRow("Convert To", formats)
    width = QSpinBox()
    width.setRange(0, 16384)
    width.setSpecialValueText("Keep Dimensions")
    width.setSuffix(" px")
    form.addRow("Width", width)
    folder = QPushButton(str(paths[0].parent).replace("&", "&&"))
    form.addRow("Save To", folder)
    table = QTreeWidget()
    table.setHeaderLabels(["Original", "New Copy", "Status"])
    table.setRootIsDecorated(False)
    table.setAccessibleName("Planned Copies")
    table.setColumnWidth(0, 210)
    table.setColumnWidth(1, 210)
    layout.addWidget(table)
    notice = QLabel()
    layout.addWidget(notice)
    buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
    apply = buttons.addButton("Save Copies", QDialogButtonBox.AcceptRole)
    apply.setObjectName("saveCopies")
    layout.addWidget(buttons)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    directory = paths[0].parent
    ready = []

    def update():
        table.clear()
        ready.clear()
        for src, dest, state in plan_images(
            paths, directory, formats.currentText().lower()
        ):
            item = QTreeWidgetItem(table, [src.name, dest.name, state])
            item.setToolTip(0, str(src).replace("<", "&lt;"))
            if state == "Ready":
                ready.append((src, dest))
        notice.setText(
            f"{len(ready)} to save · {len(paths) - len(ready)} skipped · Originals stay unchanged"
        )
        apply.setEnabled(bool(ready) and bool(formats.currentText()))

    def choose():
        nonlocal directory
        name = QFileDialog.getExistingDirectory(
            dialog, "Save Copies To", str(directory)
        )
        if name:
            directory = Path(name)
            folder.setText(name.replace("&", "&&"))
            update()

    folder.clicked.connect(choose)
    formats.currentTextChanged.connect(update)
    update()
    confirmed = dialog.exec()
    job = {"op": "image_export", "action": "Convert", "format": formats.currentText()}
    if width.value():
        job["width"] = width.value()
    dialog.deleteLater()
    if not confirmed or window._shell is not shell:
        return
    if window._action_job:
        window._action_job.cancel()
    queue = iter(ready)
    saved = 0

    def advance():
        pair = next(queue, None)
        if not pair:
            window.notify(
                f"{saved} saved · {len(paths) - saved} skipped or failed",
                "followup" if saved < len(ready) else "info",
            )
            return
        src, dest = pair
        data = bytearray()

        def done(ok, error):
            nonlocal saved
            if window._action_job is not task or window._shell is not shell:
                return
            window._action_job = None
            if ok and data:
                try:
                    file_tools.publish_copy(dest, data)
                    saved += 1
                except OSError:
                    pass
            advance()

        window.notify(f"Converting {src.name}…", "info")
        task = window._action_job = SandboxJob(
            window.pool, str(src), job, data.extend, done, window
        )

    advance()
