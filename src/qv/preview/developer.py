"""Controls shared by source, log and document previews."""

from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QColor, QPainter, QPolygon
from PySide6.QtWidgets import QButtonGroup, QComboBox, QHBoxLayout, QSizePolicy, QWidget

from qv.desktop import theme
from qv.preview import action_ui
from qv.preview.dialogs import PromptDialog


class LogTimeline(QWidget):
    def __init__(self, bins, edit):
        super().__init__()
        self.setObjectName("logTimeline")
        self.setAccessibleName("Log Timeline")
        self.setFixedHeight(52)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        self.bins = bins
        self.edit = edit
        self.index = 0
        self.peak = max(sum(row[1:]) for row in bins)
        self.describe()

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            colours = self.edit.theme
            p.setBrush(QColor(colours["bg"]))
            p.setPen(QColor(colours["ring" if self.hasFocus() else "line"]))
            p.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 7, 7)
            step = (self.width() - 12) / len(self.bins)
            for i, row in enumerate(self.bins):
                x = round(6 + (i + .5) * step)
                y = self.height() - 7
                width = max(2, min(12, int(step) - 2))
                # Draw routine traffic at the base so error spikes remain visible.
                for amount, colour in zip(row[:0:-1], (theme.STONE, colours["text_muted"], theme.BLAZE, theme.SCARLET)):
                    if amount:
                        height = max(2, round(amount * (self.height() - 20) / self.peak))
                        y -= height
                        p.fillRect(x - width // 2, y, width, height, QColor(colour))
            x = round(6 + (self.index + .5) * step)
            p.setPen(QColor(theme.TURBO))
            p.drawLine(x, 5, x, self.height() - 4)
            p.setBrush(QColor(theme.TURBO))
            p.drawPolygon(QPolygon([QPoint(x - 4, 3), QPoint(x + 4, 3), QPoint(x, 9)]))

    def describe(self):
        line, errors, warnings, info, debug = self.bins[self.index]
        text = f"Line {line} · {errors} errors · {warnings} warnings · {info} info · {debug} debug"
        self.setToolTip(text)
        self.setAccessibleDescription(text)
        self.update()

    def mouseMoveEvent(self, event):
        index = int((event.position().x() - 6) * len(self.bins) / max(1, self.width() - 12))
        self.index = max(0, min(len(self.bins) - 1, index))
        self.describe()
        if event.buttons() & Qt.LeftButton:
            self.edit.go_to_line(self.bins[self.index][0])

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.mouseMoveEvent(event)

    def event(self, event):
        if event.type() == QEvent.ShortcutOverride and event.key() in (Qt.Key_Left, Qt.Key_Right):
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Left, Qt.Key_Right):
            self.index = (
                self.index + (1 if event.key() == Qt.Key_Right else -1)
            ) % len(self.bins)
            self.describe()
            self.edit.go_to_line(self.bins[self.index][0])
        else:
            super().keyPressEvent(event)


def log_controls(window, shell, edit, path, page):
    if not isinstance(page, dict):
        return
    start, end, size = (page.get(k) for k in ("start", "end", "size"))
    if (
        not all(type(n) is int for n in (start, end, size))
        or not 0 <= start <= end <= size
    ):
        return
    insp = shell.inspector
    insp.section("Log Page")
    insp.note(f"Bytes {start:,}–{end:,} of {size:,}")
    from qv.app.window import SETTINGS

    timeline = page.get("timeline")
    if SETTINGS.get("log_timeline", "on") == "on" and isinstance(timeline, list):
        bins = [
            b
            for b in timeline[:32]
            if isinstance(b, list)
            and len(b) == 5
            and all(type(n) is int and 0 <= n <= edit.blockCount() for n in b)
            and b[0]
            and any(b[1:])
        ]
        if bins:
            insp.note("Log Density")
            insp._add(LogTimeline(bins, edit))
    filters = insp._add(QWidget(accessibleName="Log Level"))
    row = QHBoxLayout(filters)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(3)
    group = QButtonGroup(filters)
    counts = page.get("counts")
    labels = {"All": "All", "Errors": "Err", "Warnings": "Warn", "Info": "Info", "Debug": "Debug"}
    current = page.get("level")
    if not isinstance(current, str) or current not in labels:
        current = "All"
    for level, short in labels.items():
        count = counts.get(level) if isinstance(counts, dict) else None
        text = short
        hint = level
        if type(count) is int and 0 <= count <= size:
            text += "\n" + (str(count) if count < 10000 else f"{count / 1000:.0f}k")
            hint = f"{level} · {count:,} {'entry' if count == 1 else 'entries'} on this page"
        pill = action_ui.FramedButton(text, objectName="logLevel", checkable=True, checked=current == level)
        if level in ("Errors", "Warnings") and count:
            ink = "$danger" if level == "Errors" else "$warn"
            theme.set_theme_style(pill, f"#logLevel {{color: {ink};}}", insp.theme)
        pill.setAccessibleName(level)
        pill.setAccessibleDescription(hint)
        pill.setToolTip(hint)
        pill.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        group.addButton(pill)
        row.addWidget(pill, 1)

    def load(**position):
        if window._shell is shell:
            window.show_text(path, log_page=dict(position, level=group.checkedButton().accessibleName()))

    group.buttonClicked.connect(lambda _: load(start=start))
    actions = []
    if start:
        actions += [
            ("Beginning", lambda: load(start=0)),
            ("Earlier", lambda: load(end=start)),
        ]
    if end < size:
        actions += [("Later", lambda: load(start=end)), ("Latest", load)]
    lines = page.get("errors")
    errors = (
        [n for n in lines if type(n) is int and 1 <= n <= edit.blockCount()]
        if isinstance(lines, list)
        else []
    )
    if errors:

        def jump(back):
            here = edit.textCursor().blockNumber() + 1
            if back:
                target = next((n for n in reversed(errors) if n < here), errors[-1])
            else:
                target = next((n for n in errors if n > here), errors[0])
            edit.go_to_line(target)

        insp.note(
            "1 error on this page" if len(errors) == 1 else f"{len(errors):,}{'+' if len(errors) == 10000 else ''} errors on this page"
        )
        previous = action_ui.button("Previous Error", insp.theme)
        following = action_ui.button("Next Error", insp.theme)
        previous.clicked.connect(lambda: jump(True))
        following.clicked.connect(lambda: jump(False))
        for button in (previous, following):
            button.setProperty("emphasis", True)
            theme.set_theme_style(button, "#inspAction { padding: 2px; font-size: 12px; }", insp.theme)
        pair = insp._row(previous, following)
        pair.layout().setStretch(0, 7)
        pair.layout().setStretch(1, 6)
        if current in ("All", "Errors"):

            def copy_errors():
                from qv.rendering.log_page import error_text

                content = error_text(edit.toPlainText())
                if content:
                    window._copy_text(content, "Errors copied")

            actions.append(("Copy Errors", copy_errors))
    if not edit.document().isEmpty():
        actions.append(
            ("Copy Page", lambda: window._copy_text(edit.toPlainText(), "Page copied"))
        )
    if actions:
        insp.file_actions(actions, None)
    if end == size:
        edit.go_to_line(edit.blockCount())


def public_key_card(window, path, key):
    from PySide6.QtWidgets import QLabel, QVBoxLayout

    shell = window._make_shell(window._file_icon(path))
    shell.bar.set_stats([("Format", "OpenSSH"), ("Algorithm", key["Algorithm"])])
    panel = QWidget()
    column = QVBoxLayout(panel)
    column.setContentsMargins(32, 32, 32, 32)
    column.setSpacing(12)
    mark = QLabel()
    mark.setPixmap(theme.icon("lock-keyhole", theme.BLAZE).pixmap(32, 32))
    column.addWidget(mark)
    title = QLabel("SSH Public Key")
    theme.set_theme_style(title, "color: $text_bright; font-size: 22px; font-weight: 600;", shell.theme)
    column.addWidget(title)
    column.addWidget(QLabel(key["Algorithm"], objectName="inspKey"))
    column.addSpacing(12)
    column.addWidget(QLabel("Fingerprint", objectName="inspTitle"))
    fingerprint = key["Fingerprint"]
    label = QLabel(fingerprint, objectName="inspField")
    label.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
    label.setWordWrap(True)
    label.setMinimumWidth(0)
    label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    column.addWidget(label)
    column.addStretch()
    shell.set_body(panel)
    shell.inspector.section("SSH Public Key")
    shell.inspector.kv("Algorithm", key["Algorithm"])
    shell.inspector.kv("Fingerprint", "SHA-256")
    shell.inspector.file_actions([
        ("Copy Fingerprint", lambda: window._copy_text(fingerprint, "Fingerprint copied")),
    ])
    window._path_actions(shell.inspector, path)


def reading_controls(window, shell, edit, info, jump):
    insp = shell.inspector
    facts = info.get("reading")
    if not isinstance(facts, dict):
        return
    rules = "Rules" in facts
    insp.section(
        "Git Ignore" if rules else "Licence" if "Licence" in facts else "Document"
    )
    if rules:
        count, exceptions = facts["Rules"], facts.get("Exceptions")
        if type(count) is int and type(exceptions) is int and 0 <= exceptions <= count:
            insp.ratio("Ignored", "Exceptions", count - exceptions, count)
    elif "Paragraphs" in facts:
        from PySide6.QtGui import QFont, QTextCursor

        source_style = edit.property("quickviewThemeStyle") or edit.styleSheet().replace("$", "$$")
        source_font = edit.document().defaultFont()
        book_font = shell.font()
        book_font.setPixelSize(max(14, shell.fontMetrics().height()))
        heading = QTextCursor(edit.document())
        if facts.get("Licence"):
            while not heading.block().text().strip() and heading.movePosition(QTextCursor.NextBlock):
                pass
            if heading.block().text().strip() == facts["Licence"]:
                heading.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
        original_format = heading.charFormat()
        reader = shell.bar.add_button("", "Reading View", checkable=True)
        reader.setIcon(theme.icon("book-open", shell.theme["text"]))

        def reading(enabled):
            edit._gutter.setVisible(not enabled)
            edit.show_minimap(not enabled and edit.settings.get("code_minimap") == "on")
            padding = "QPlainTextEdit { padding: 22px 28px; }" if enabled else ""
            theme.set_theme_style(edit, source_style + padding, shell.theme)
            edit.document().setDefaultFont(book_font if enabled else source_font)
            if heading.hasSelection():
                fmt = heading.charFormat() if enabled else original_format
                if enabled:
                    fmt.setFontWeight(QFont.DemiBold)
                    fmt.setFontPointSize(16)
                heading.setCharFormat(fmt)
            edit._mark_line()

        reader.toggled.connect(reading)
        reader.setChecked(True)
    for key in (
        "Licence",
        "Rules",
        "Exceptions",
        "Directories",
        "Paragraphs",
        "Characters",
        "Reading Time",
    ):
        value = facts.get(key)
        if type(value) in (int, str):
            insp.kv(
                "Title" if key == "Licence" else key,
                f"{value:,}" if type(value) is int else value[:100],
            )
    rows = info["outline"]
    lines = info.get("reading_lines")
    targets = (
        [n for n in lines[:16000] if type(n) is int and 1 <= n <= edit.blockCount()]
        if isinstance(lines, list)
        else []
    )

    def advance():
        here = edit.textCursor().blockNumber() + 1
        jump(next((line for line in targets if line > here), targets[0]))

    actions = []
    if targets and (rules or len(targets) > 1):
        actions.append(("Next Exception" if rules else "Next Paragraph", advance))
    notice = info.get("notice")
    if isinstance(notice, str) and notice:
        actions.append(
            ("Copy Notice", lambda: window._copy_text(notice[:512], "Notice copied"))
        )
    insp.file_actions(actions)
    if not rules and "Licence" not in facts:
        from qv.documents.reading_guides import checklist

        checklist(window, insp, edit, jump)
    if rows:
        count = facts.get("Rules" if rules else "Paragraphs")
        total = (
            f"{len(rows)} of {count}"
            if type(count) is int and count > len(rows)
            else str(len(rows))
        )
        insp.section("Patterns" if rules else "Paragraphs", total)
        def badge(label):
            if not rules:
                return "paragraph"
            return "exception" if label.startswith("!") else "pattern"

        insp.symbols(
            [
                (badge(label), label, line, 0, lambda n=line: jump(n))
                for _, label, line, _ in rows
            ]
        )


def markdown_controls(window, shell, doc, navigate):
    outline = "\n".join(
        "#" * (entry["level"] + 1) + " " + entry["title"]
        for entry in doc.get("toc", [])[:400]
        if isinstance(entry, dict)
        and type(entry.get("level")) is int
        and 0 <= entry["level"] <= 5
        and isinstance(entry.get("title"), str)
    )
    stats = doc.get("stats", {})
    count = stats.get("code_blocks")

    def cycle_blocks(indices):
        index = 0

        def jump():
            nonlocal index
            shell.activate_mode("Formatted")
            navigate(indices[index])
            index = (index + 1) % len(indices)

        return jump

    actions = []
    if type(count) is int and 0 < count <= 2_097_152:
        actions.append(("Next Code Block", cycle_blocks(range(count))))
    if outline:
        actions.append(
            ("Copy Outline", lambda: window._copy_text(outline, "Outline copied"))
        )
    if actions:
        shell.inspector.section("Markdown")
        shell.inspector.file_actions(actions)
    languages = stats.get("code_languages")
    if type(count) is not int or not isinstance(languages, dict):
        return

    rows = []
    for label, indices in languages.items():
        if len(rows) == 17:
            break
        if (isinstance(label, str) and 0 < len(label) <= 40
                and isinstance(indices, list) and indices
                and all(type(i) is int and 0 <= i < count for i in indices)):
            rows.append((None, label, str(len(indices)), cycle_blocks(indices)))
    if rows:
        shell.inspector.section("Code Languages", hint="Jump to the next block in a language")
        shell.inspector.items(rows)


def _rules():
    from pathlib import Path

    from PySide6.QtCore import QSettings

    from qv.desktop.config import CONFIG_DIR

    return QSettings(str(Path(CONFIG_DIR) / "languages.ini"), QSettings.IniFormat)


def language_rule(path):
    from pathlib import Path

    path = Path(path)
    rules = _rules()
    for scope, key in (("name", path.name), ("extension", path.suffix.lower())):
        alias = rules.value(f"{scope}/{key}") if key else None
        if isinstance(alias, str) and 0 < len(alias) <= 64:
            return alias, scope
    return None, "automatic"


def open_as(window, language, scope):
    from pathlib import Path

    from qv.app.window import SETTINGS

    path = Path(window.current_path)
    if scope != "once" and SETTINGS["privacy_mode"] != "on":
        rules = _rules()
        key = (
            f"name/{path.name}"
            if scope == "name"
            else f"extension/{path.suffix.lower()}"
        )
        if language:
            rules.setValue(key, language)
        else:
            rules.remove(key)
        rules.sync()
        if rules.status() != rules.Status.NoError:
            window.notify("Could not save the language choice.", "error")
            return
    window.show_text(str(path), language=language if scope == "once" else None)


def choose_language(window):
    from pathlib import Path

    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QDialogButtonBox, QFormLayout

    from qv.app.window import SETTINGS
    from qv.preview.views import ThemedDialog

    try:
        from pygments.lexers import get_all_lexers
    except ImportError:
        window.notify("Install Pygments to choose a language.", "error")
        return
    dialog = ThemedDialog(window, "Open As")
    form = QFormLayout(dialog)
    languages = QComboBox()
    languages.addItem("Automatic", "")
    for name, aliases, *_ in sorted(get_all_lexers(plugins=False)):
        if aliases:
            languages.addItem(name, aliases[0])
    languages.setEditable(True)
    languages.setInsertPolicy(QComboBox.NoInsert)
    languages.completer().setFilterMode(Qt.MatchContains)
    scopes = QComboBox()
    scopes.addItem("This Preview", "once")
    if SETTINGS["privacy_mode"] != "on":
        path = Path(window.current_path)
        scopes.addItem(path.name, "name")
        if path.suffix:
            scopes.addItem("*" + path.suffix.lower(), "extension")
    form.addRow("&Language", languages)
    form.addRow("&Apply To", scopes)
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    form.addRow(buttons)
    languages.lineEdit().selectAll()
    path = window.current_path
    if dialog.exec() and path == window.current_path:
        index = languages.findText(languages.currentText(), Qt.MatchFixedString)
        if index >= 0:
            open_as(window, languages.itemData(index), scopes.currentData())
        else:
            window.notify("Choose a language from the list.", "error")
    dialog.deleteLater()


def timestamp(text, duration):
    import re

    if not re.fullmatch(
        r"(?:[0-9]{1,5}:){0,2}[0-9]{1,7}(?:\.[0-9]{1,3})?", text.strip()
    ):
        return None
    parts = [float(n) for n in text.split(":")]
    if any(n >= 60 for n in parts[1:]):
        return None
    ms = round(1000 * sum(n * 60**i for i, n in enumerate(reversed(parts))))
    return ms if ms <= duration else None


def go_to(window):
    from PySide6.QtWidgets import QSpinBox, QStackedWidget

    from qv.media import inspector

    edit = window._code_view
    controls = window._media_controls
    if edit is not None:
        line, ok = PromptDialog.get_int(
            window,
            "Go to Line",
            "Line",
            edit.textCursor().blockNumber() + 1,
            1,
            edit.blockCount(),
        )
        if ok and edit is window._code_view:
            body = window._shell.body()
            if isinstance(body, QStackedWidget) and body.currentWidget() is not edit:
                window._shell.activate_mode(
                    "Source" if body.indexOf(edit) else "Formatted"
                )
            edit.go_to_line(line)
    elif window._page_scroll and window._pdf_labels:
        scroll = window._page_scroll
        page, ok = PromptDialog.get_int(
            window, "Go to Page", "Page", 1, 1, len(window._pdf_labels)
        )
        if ok and scroll is window._page_scroll:
            if window.current_kind == "pdf" and window._shell:
                window._shell.activate_mode("Pages")
            window.scroll_to_page(page - 1)
    elif controls and controls.get("seek"):
        value, ok = PromptDialog.get_text(window, "Go to Time", "Seconds or HH:MM:SS")
        if ok and controls is window._media_controls:
            position = timestamp(value, controls["state"]["duration"])
            if position is not None:
                inspector.seek(window, position)
            else:
                window.notify("Enter a time within this file.", "error")
    elif window._shell:
        for picker in window._shell.findChildren(QSpinBox):
            if picker.accessibleName() == "Page":
                picker.setFocus()
                picker.selectAll()
                return


_POSITION_LIMIT = 40


def _position_file():
    import os
    from pathlib import Path

    state = os.environ.get("XDG_STATE_HOME")
    base = (
        Path(state)
        if state and os.path.isabs(state)
        else Path.home() / ".local" / "state"
    )
    return base / "quickview" / "positions.json"


def _saved_positions():
    import json
    import re

    try:
        with _position_file().open("rb") as stream:
            records = json.loads(stream.read(8192))
    except (OSError, ValueError, RecursionError):
        return {}
    if not isinstance(records, dict) or len(records) > _POSITION_LIMIT:
        return {}
    return {
        key: value
        for key, value in records.items()
        if re.fullmatch("[0-9a-f]{64}", key)
        and type(value) is int
        and 0 <= value <= 2**31 - 1
    }


def _record(positions, key, value):
    positions.pop(key, None)
    positions[key] = value
    if len(positions) > _POSITION_LIMIT:
        del positions[next(iter(positions))]


def track_position(window, view, path, mode):
    import hashlib
    import os

    from PySide6.QtCore import QTimer

    from qv.app.window import SETTINGS

    if (
        SETTINGS.get("reading_position") not in ("on", "persist")
        or SETTINGS["privacy_mode"] == "on"
        or window._snapshot
        or window._scratch_path
        or path in window._member_of
    ):
        return
    try:
        st = os.stat(path)
    except OSError:
        return
    identity = (mode, st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)
    key = hashlib.sha256(repr(identity).encode()).hexdigest()
    bar = view.verticalScrollBar()
    persist = SETTINGS["reading_position"] == "persist"
    window._reading = key, bar, persist
    saved = window._positions.get(key)
    if saved is None and persist:
        saved = _saved_positions().get(key)
    if saved:
        QTimer.singleShot(0, bar, lambda: bar.setValue(saved))


def remember_position(window):
    from qv.app.window import SETTINGS

    reading = getattr(window, "_reading", None)
    window._reading = None
    if SETTINGS["privacy_mode"] == "on" or SETTINGS.get("reading_position") not in (
        "on",
        "persist",
    ):
        window._positions.clear()
    elif reading:
        key, bar, persist = reading
        _record(window._positions, key, bar.value())
        if persist and SETTINGS["reading_position"] == "persist":
            import json

            from qv.desktop.integrations import atomic_write

            positions = _saved_positions()
            _record(positions, key, bar.value())
            try:
                atomic_write(_position_file(), json.dumps(positions))
            except OSError:
                pass  # Session resume still works on a read-only home.


def syntax_style(settings, dark):
    style = settings.get("code_dark" if dark else "code_light", "auto")
    if style != "auto":
        return style
    if not dark and settings["code_style"] == "one-dark":
        return "xcode"  # the default style is drawn for dark panels; one the user picked is kept
    return settings["code_style"]


def profiles(raw):
    import json
    import re

    from qv.desktop import config

    if not isinstance(raw, str) or len(raw) > 16384:
        return {}
    try:
        profiles = json.loads(raw)
    except (ValueError, RecursionError):
        return {}
    if not isinstance(profiles, dict):
        return {}
    clean = {}
    for language, values in profiles.items():
        if not isinstance(values, dict) or not 0 < len(language) <= 96:
            continue
        overrides = {}
        for key, value in values.items():
            if (
                key == "code_style"
                and isinstance(value, str)
                and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value)
                or key == "code_weight"
                and value in config._CHOICES["code_weight"]
            ):
                overrides[key] = value
            elif (
                key in ("code_size", "code_indent", "code_spacing")
                and type(value) is int
            ):
                low, high = config._SETTINGS[key][-2:]
                if low <= value <= high:
                    overrides[key] = value
        if overrides:
            clean[language] = overrides
    return clean


def reading_options(settings):
    from qv.desktop import config

    return {
        k: settings[k]
        for k, rule in config._SETTINGS.items()
        if rule[0] == "markdown" and k in settings
    }
