"""Themed Shadcn-style dialogs replacing native QMessageBox and QInputDialog."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from qv.desktop import keycaps, theme
from qv.preview.views import ThemedDialog


def resolve_panel(parent, panel=None):
    """Resolve the active QuickView or Settings palette dict from a parent widget."""
    if isinstance(panel, dict):
        return panel
    for candidate in (parent, parent.window() if parent is not None and hasattr(parent, "window") else None):
        if candidate is None:
            continue
        for attr in ("theme", "control_colours"):
            value = getattr(candidate, attr, None)
            if isinstance(value, dict):
                return value
        colours = getattr(candidate, "colours", None)
        if callable(colours):
            try:
                value = colours()
                if isinstance(value, dict):
                    return value
            except Exception:
                pass
    return theme.QUICKLOOK


def _dialog_button(label, variant="outline", *, default=False):
    btn = QPushButton(label)
    btn.setProperty("variant", variant)
    btn.setAutoDefault(default)
    btn.setDefault(default)
    btn.setMinimumHeight(28)
    return btn


class AlertDialog(ThemedDialog):
    """Shadcn-style alert, warning, and confirmation dialog."""

    _TONES = {
        "info": ("info", "info"),
        "warning": ("circle-alert", "warn"),
        "danger": ("circle-alert", "danger"),
        "success": ("circle-check", "ok"),
    }

    def __init__(
        self,
        parent,
        title,
        text,
        *,
        tone="info",
        detail=None,
        buttons=None,
        panel=None,
    ):
        resolved = resolve_panel(parent, panel)
        super().__init__(parent, title, panel=resolved)
        self.setModal(True)
        self.setMinimumWidth(380)
        self.setMaximumWidth(520)
        self.chosen = None

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(14)

        header = QHBoxLayout()
        header.setSpacing(12)
        header.setAlignment(Qt.AlignTop)

        icon_name, ink_key = self._TONES.get(tone, self._TONES["info"])
        badge = QLabel()
        badge.setFixedSize(36, 36)
        badge.setAlignment(Qt.AlignCenter)
        badge.setPixmap(theme.icon(icon_name, resolved.get(ink_key, resolved["text"])).pixmap(18, 18))
        bg_key = {"info": "info_bg", "warning": "warn_bg", "danger": "danger_bg", "success": "ok_bg"}.get(
            tone, "surface"
        )
        border_key = {
            "info": "info_border",
            "warning": "warn_border",
            "danger": "danger_border",
            "success": "ok_border",
        }.get(tone, "border")
        theme.set_theme_style(
            badge,
            f"QLabel {{ background: ${bg_key}; border: 1px solid ${border_key}; border-radius: 8px; }}",
            resolved,
        )
        header.addWidget(badge, 0, Qt.AlignTop)

        copy = QVBoxLayout()
        copy.setSpacing(4)
        heading = QLabel(title)
        heading.setProperty("qvRole", "messageTitle")
        heading.setTextFormat(Qt.PlainText)
        heading.setWordWrap(True)
        copy.addWidget(heading)

        body = QLabel(text)
        body.setProperty("qvRole", "messageDetail")
        body.setTextFormat(Qt.PlainText)
        body.setWordWrap(True)
        copy.addWidget(body)

        if detail:
            extra = QLabel(detail)
            extra.setProperty("qvRole", "messageDetail")
            extra.setTextFormat(Qt.PlainText)
            extra.setWordWrap(True)
            copy.addWidget(extra)

        header.addLayout(copy, 1)
        root.addLayout(header)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        actions.addStretch(1)
        specs = buttons or [("OK", "default", True)]
        self.action_buttons = {}
        for label, variant, is_default in specs:
            btn = _dialog_button(label, variant, default=is_default)
            btn.clicked.connect(lambda _=False, choice=label: self._choose(choice))
            actions.addWidget(btn)
            self.action_buttons[label] = btn
        root.addLayout(actions)

    def _choose(self, label):
        self.chosen = label
        self.accept()

    @classmethod
    def information(cls, parent, title, text, detail=None, ok_label="OK"):
        dlg = cls(parent, title, text, tone="info", detail=detail, buttons=[(ok_label, "default", True)])
        dlg.exec()
        dlg.deleteLater()
        return dlg.chosen

    @classmethod
    def warning(cls, parent, title, text, detail=None, ok_label="OK"):
        dlg = cls(parent, title, text, tone="warning", detail=detail, buttons=[(ok_label, "default", True)])
        dlg.exec()
        dlg.deleteLater()
        return dlg.chosen

    @classmethod
    def critical(cls, parent, title, text, detail=None, ok_label="OK"):
        dlg = cls(parent, title, text, tone="danger", detail=detail, buttons=[(ok_label, "default", True)])
        dlg.exec()
        dlg.deleteLater()
        return dlg.chosen

    @classmethod
    def question(
        cls,
        parent,
        title,
        text,
        *,
        confirm_label="Continue",
        cancel_label="Cancel",
        destructive=False,
        detail=None,
    ):
        tone = "danger" if destructive else "warning"
        variant = "destructive" if destructive else "default"
        dlg = cls(
            parent,
            title,
            text,
            tone=tone,
            detail=detail,
            buttons=[(cancel_label, "outline", False), (confirm_label, variant, not destructive)],
        )
        ok = dlg.exec() == cls.Accepted and dlg.chosen == confirm_label
        dlg.deleteLater()
        return ok

    @classmethod
    def ask(cls, parent, title, text, choices, *, tone="warning", detail=None):
        """Show a multi-choice dialog; `choices` is a list of (label, variant, is_default)."""
        dlg = cls(parent, title, text, tone=tone, detail=detail, buttons=choices)
        choice = dlg.chosen if dlg.exec() == cls.Accepted else None
        dlg.deleteLater()
        return choice


class PromptDialog(ThemedDialog):
    """Shadcn-style text, integer, or choice prompt replacing QInputDialog."""

    def __init__(self, parent, title, label, editor, *, ok_label="OK", cancel_label="Cancel", panel=None):
        resolved = resolve_panel(parent, panel)
        super().__init__(parent, title, panel=resolved)
        self.setModal(True)
        self.setMinimumWidth(360)
        self.setMaximumWidth(480)
        self.editor = editor

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)

        heading = QLabel(title)
        heading.setProperty("qvRole", "messageTitle")
        heading.setTextFormat(Qt.PlainText)
        root.addWidget(heading)

        if label:
            caption = QLabel(label)
            caption.setProperty("qvRole", "messageDetail")
            caption.setTextFormat(Qt.PlainText)
            caption.setWordWrap(True)
            caption.setBuddy(editor)
            root.addWidget(caption)

        root.addWidget(editor)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        actions.addStretch(1)
        cancel = _dialog_button(cancel_label, "outline", default=False)
        cancel.clicked.connect(self.reject)
        ok = _dialog_button(ok_label, "default", default=True)
        ok.clicked.connect(self.accept)
        actions.addWidget(cancel)
        actions.addWidget(ok)
        root.addLayout(actions)

        if isinstance(editor, QLineEdit):
            editor.returnPressed.connect(self.accept)

    @classmethod
    def get_text(cls, parent, title, label, text="", *, placeholder="", password=False, ok_label="OK"):
        editor = QLineEdit(text)
        editor.setMinimumHeight(28)
        if placeholder:
            editor.setPlaceholderText(placeholder)
        if password:
            editor.setEchoMode(QLineEdit.Password)
        editor.selectAll()
        dlg = cls(parent, title, label, editor, ok_label=ok_label)
        editor.setFocus()
        accepted = dlg.exec() == cls.Accepted
        value = editor.text()
        dlg.deleteLater()
        return value, accepted

    @classmethod
    def get_int(
        cls,
        parent,
        title,
        label,
        value=0,
        minimum=-2147483647,
        maximum=2147483647,
        step=1,
        *,
        suffix="",
        ok_label="OK",
    ):
        editor = QSpinBox()
        editor.setRange(minimum, maximum)
        editor.setSingleStep(step)
        editor.setValue(value)
        editor.setAlignment(Qt.AlignCenter)
        if suffix:
            editor.setSuffix(suffix)
        dlg = cls(parent, title, label, editor, ok_label=ok_label)
        editor.setFocus()
        editor.selectAll()
        accepted = dlg.exec() == cls.Accepted
        result = editor.value()
        dlg.deleteLater()
        return result, accepted

    @classmethod
    def get_item(cls, parent, title, label, items, current=0, *, editable=False, ok_label="OK"):
        editor = QComboBox()
        editor.setEditable(editable)
        editor.addItems(list(items))
        if 0 <= current < editor.count():
            editor.setCurrentIndex(current)
        dlg = cls(parent, title, label, editor, ok_label=ok_label)
        editor.setFocus()
        accepted = dlg.exec() == cls.Accepted
        result = editor.currentText()
        dlg.deleteLater()
        return result, accepted


class ShortcutSheet(ThemedDialog):
    """Keyboard shortcuts overview modal (? / Ctrl+/) for the active preview."""

    def __init__(self, parent, sections, *, title="Keyboard Shortcuts", panel=None):
        resolved = resolve_panel(parent, panel)
        super().__init__(parent, title, panel=resolved)
        self.setModal(True)
        self.resize(520, 460)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)

        header = QHBoxLayout()
        header.setSpacing(8)
        icon_lbl = QLabel()
        icon_lbl.setPixmap(theme.icon("keyboard", resolved.get("accent", resolved["text"])).pixmap(QSize(18, 18)))
        header.addWidget(icon_lbl)
        heading = QLabel(title)
        heading.setProperty("qvRole", "messageTitle")
        header.addWidget(heading, 1)
        close_btn = _dialog_button("Close", "outline", default=False)
        close_btn.clicked.connect(self.accept)
        header.addWidget(close_btn)
        root.addLayout(header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        body = QWidget()
        col = QVBoxLayout(body)
        col.setContentsMargins(0, 0, 6, 0)
        col.setSpacing(14)

        for section_title, bindings in sections:
            if not bindings:
                continue
            sec = QLabel(section_title)
            sec.setObjectName("section")
            col.addWidget(sec)
            for label, keys in bindings:
                row = QHBoxLayout()
                row.setSpacing(12)
                name = QLabel(label)
                name.setTextFormat(Qt.PlainText)
                row.addWidget(name, 1)
                caps = QFrame(objectName="keycaps")
                caps_row = QHBoxLayout(caps)
                caps_row.setContentsMargins(0, 0, 0, 0)
                caps_row.setSpacing(3)
                seq = keys if isinstance(keys, QKeySequence) else QKeySequence(keys)
                keycaps.add_keys(caps_row, seq)
                if not caps_row.count():
                    cap = QLabel(str(keys))
                    cap.setObjectName("keycap")
                    cap.setTextFormat(Qt.PlainText)
                    caps_row.addWidget(cap)
                row.addWidget(caps)
                col.addLayout(row)

        col.addStretch(1)
        scroll.setWidget(body)
        root.addWidget(scroll, 1)
