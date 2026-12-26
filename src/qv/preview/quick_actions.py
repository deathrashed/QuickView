"""Search the current preview's actions and review batch image exports."""

import os
from pathlib import Path

from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtGui import QImageWriter
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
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


class ActionSearch(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.setWindowTitle("Quick Actions")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.resize(430, 360)
        self.window_owner = window
        self.source = window.current_path
        self.shell = window._shell
        preview = {
            "Preview Details": window._show_preview_details,
            "Quick View Settings": window.open_settings,
        }
        self.shortcuts = {
            "Fullscreen": window._keys["fullscreen_key"],
            "Unpin Window" if window._pinned else "Pin Window": window._keys["pin_key"],
            "Scratchpad": window._keys["scratchpad_key"],
        }
        if window._search_target() is not None:
            self.shortcuts["Find"] = window._keys["find_key"]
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
        colours = window.theme
        self.setStyleSheet(f"""
            #actionSearch {{ padding: 7px 10px; border-radius: 6px; }}
            #actionSearch:focus {{ border-color: {colours['ring']}; }}
            #actionResults::item {{ padding: 5px 9px; border-radius: 5px; }}
            #actionResults::item:disabled {{ color: {colours['text_muted']}; background: transparent; }}
            #actionResults::item:selected {{ color: {colours['sel_text']}; background: {colours['sel_tree']}; }}
            #commandHelp {{ border-top: 1px solid {colours['line']}; padding-top: 7px;
                color: {colours['text_muted']}; font-size: 11px; }}
        """)
        layout = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setObjectName("actionSearch")
        self.search.setPlaceholderText("Find an action or view")
        self.search.setAccessibleName("Find an Action")
        self.search.installEventFilter(self)
        layout.addWidget(self.search)
        self.results = QListWidget()
        self.results.setObjectName("actionResults")
        self.results.setIconSize(QSize(16, 16))
        self.results.setAccessibleName("Available Actions")
        layout.addWidget(self.results, 1)
        self.empty = QLabel("No Results")
        self.empty.setAlignment(Qt.AlignCenter)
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
        for name, group in self.groups.items():
            labels = [label for label in group if all(w in label.casefold() for w in words)]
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
        self.accept()
        if (
            self.source == self.window_owner.current_path
            and self.window_owner._shell is self.shell
        ):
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
    dialog = QDialog(window)
    dialog.setWindowTitle("Preview Changes")
    dialog.resize(680, 430)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(18, 18, 18, 18)
    layout.setSpacing(12)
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
