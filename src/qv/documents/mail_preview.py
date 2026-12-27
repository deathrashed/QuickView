"""Read local mail, contacts and calendars without an account or a web renderer."""

import json
import os
import re
from datetime import datetime
from email import policy
from email.parser import BytesParser
from html.parser import HTMLParser
from itertools import islice
from string import Template


MAX_BYTES = 16 << 20
MAX_ITEMS = 50
MAX_TEXT = 65536


class _PlainHTML(HTMLParser):
    """Retain readable text only. Never resolve links, images or MIME references."""

    def __init__(self):
        super().__init__()
        self.hidden = 0
        self.text = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head"):
            self.hidden += 1
        if not self.hidden and tag in ("br", "p", "li", "div", "tr", "h1", "h2"):
            self.text.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head") and self.hidden:
            self.hidden -= 1

    def handle_data(self, data):
        if not self.hidden:
            self.text.append(data)


def _parts(data, ext):
    """Read a complete EML or the first complete messages in a mailbox."""
    if ext == ".emlx":
        end = data.find(b"\n", 0, 32)
        count = data[:end].strip()
        if end < 1 or not count.isdigit() or not 0 < int(count) <= min(MAX_BYTES, len(data) - end - 1):
            raise ValueError("Invalid EMLX message length.")
        data = data[end + 1:end + 1 + int(count)]
    if ext == ".mbx" and not data.startswith(b"From "):
        raise ValueError("Expected an mbox mailbox.")
    if ext not in (".mbox", ".mbx"):
        if len(data) > MAX_BYTES:
            raise ValueError("Message exceeds 16 MiB.")
        yield data
        return
    start = None
    for boundary in re.finditer(br"(?m)^From [^\r\n]+\r?\n", data):
        if start is not None:
            yield data[start:boundary.start()]
        start = boundary.end()
    if len(data) <= MAX_BYTES:
        yield data[start or 0:]


def _attachments(msg):
    for part in islice(msg.walk(), 256):
        if part.is_multipart() or not (part.is_attachment() or part.get_filename()):
            continue
        name = (part.get_filename() or "").replace("\\", "/").split("/")[-1]
        name = "".join(c for c in name if c.isprintable()).lstrip(". ").strip()
        yield name[:180] or "Attachment", part


def attachment(data, ext, index, part):
    raw = next(islice(_parts(data, ext), index, index + 1))
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    _, selected = next(islice(_attachments(msg), part, part + 1))
    return selected.get_payload(decode=True)


def _message(raw):
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    part = msg.get_body(preferencelist=("plain", "html"))
    body = ""
    if part is not None and not part.get_filename():
        raw_body = part.get_payload(decode=True) or b""
        payload = raw_body[:MAX_TEXT]
        try:
            body = payload.decode(part.get_content_charset() or "utf-8", "replace")
        except (LookupError, UnicodeError):
            body = payload.decode("utf-8", "replace")
        if part.get_content_type() == "text/html":
            parser = _PlainHTML()
            parser.feed(body)
            parser.close()
            body = "".join(parser.text).strip()
        if len(raw_body) > MAX_TEXT:
            body += "\n\n[Message truncated]"
    attachments = [{"name": name, "type": p.get_content_type()[:100],
                    "size": len(p.get_payload(decode=True) or b"")}
                   for name, p in _attachments(msg)]
    fields = [(key, str(msg[key])[:1024]) for key in ("From", "To", "Cc", "Date") if msg[key]]
    headers = "\n".join(f"{k}: {v}" for k, v in islice(msg.items(), 128))
    return {"title": str(msg.get("Subject") or "No Subject")[:256], "fields": fields,
            "body": body or "No message text", "source": headers[:MAX_TEXT],
            "attachments": attachments}


_CARD_FIELDS = {
    "FN": "Name", "N": "Name", "TEL": "Phone", "EMAIL": "Email", "ADR": "Address",
    "ORG": "Organisation", "TITLE": "Title", "URL": "Website", "BDAY": "Birthday",
    "NOTE": "Notes", "SUMMARY": "Event", "LOCATION": "Location", "DTSTART": "Starts",
    "DTEND": "Ends", "DESCRIPTION": "Description", "ORGANIZER": "Organiser",
    "ATTENDEE": "Guest", "STATUS": "Status", "RRULE": "Recurrence",
}


def _cards(data, ext):
    block = "VEVENT" if ext in (".ics", ".vcs") else "VCARD"
    source = data[:MAX_BYTES].decode("utf-8-sig", "replace")
    for raw in source.split("BEGIN:" + block, MAX_ITEMS + 1)[1:MAX_ITEMS + 1]:
        raw, end, _ = raw.partition("END:" + block)
        if not end:
            continue
        fields = []
        title = None
        for line in re.sub(r"\r?\n[ \t]", "", raw).splitlines():
            key, _, value = line.partition(":")
            key, _, params = key.partition(";")
            key = key.split(".")[-1].upper()
            if key not in _CARD_FIELDS or not value or len(fields) >= 128:
                continue
            value = re.sub(r"\\([nN,;\\])", lambda m: "\n" if m[1] in "nN" else m[1], value[:4096])
            if key in ("DTSTART", "DTEND"):
                zone = re.search(r"TZID=([^;]+)", params)
                try:
                    # Compact iCalendar dates aren't accepted by fromisoformat on 3.10.
                    fmt = "%Y%m%dT%H%M%S" if "T" in value else "%Y%m%d"
                    date = datetime.strptime(value.removesuffix("Z"), fmt)
                    value = date.strftime("%Y-%m-%d %H:%M" if "T" in value else "%Y-%m-%d")
                    if line.endswith("Z"):
                        value += " UTC"
                    elif zone:
                        value += " " + zone[1][:64]
                except ValueError:
                    pass
            if key in ("N", "ADR", "ORG"):
                value = ", ".join(filter(None, value.split(";")))
            if key in ("FN", "SUMMARY"):
                title = value
            fields.append((_CARD_FIELDS[key], value))
        if fields:
            yield {"title": (title or fields[0][1])[:256], "fields": fields[:8],
                   "body": "\n\n".join(f"{k}\n{v}" for k, v in fields if v != title)[:MAX_TEXT],
                   "source": ("BEGIN:" + block + raw + end)[:MAX_TEXT], "attachments": []}


def decode(data, ext):
    if ext in (".ics", ".vcs", ".vcf", ".vcard"):
        return list(_cards(data, ext))
    return [_message(raw) for raw in islice(_parts(data, ext), MAX_ITEMS)]


def render(src, job):
    """Called by workers/preview.py. Never place attachment data in a preview response."""
    data = bytes(src.read(MAX_BYTES + 1))
    ext = job["ext"]
    if job["op"] == "mail_attachment":
        result = attachment(data, ext, job["index"], job["part"])
        if not result:
            raise ValueError("Empty attachment")
        return result
    return json.dumps(decode(data, ext), ensure_ascii=False).encode("utf-8", "replace")


def show(window, path):
    from qv.desktop import settings_ui, theme
    from qv.preview import action_ui, cards, file_tools, views
    from qv.preview.views import human_size
    from PySide6.QtCore import QSize, Qt
    from PySide6.QtGui import QTextCharFormat, QTextCursor
    from PySide6.QtWidgets import (
        QComboBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPlainTextEdit,
        QSizePolicy, QVBoxLayout, QWidget,
    )

    ext = os.path.splitext(path)[1].lower()
    first = {".ics": "Event", ".vcs": "Event", ".vcf": "Contact", ".vcard": "Contact"}.get(ext, "Message")
    modes = (first, "Headers", "Attachments") if first == "Message" else (first, "Source")
    shell = window._make_shell(window._file_icon(path), modes, first)
    box = QWidget()
    layout = QVBoxLayout(box)
    layout.setContentsMargins(20, 16, 20, 16)
    nav = QWidget()
    nav_row = QHBoxLayout(nav)
    nav_row.setContentsMargins(0, 0, 0, 4)
    nav_row.setSpacing(6)
    views.set_theme_style(nav, Template(settings_ui.BUTTON_STYLE + """
        QPushButton[variant="secondary"] { min-height: 0; padding: 0; }
    """), window.theme)
    prev_btn = action_ui.FramedButton(radius=5)
    prev_btn.setProperty("variant", "secondary")
    prev_btn.setAccessibleName("Previous Entry")
    prev_btn.setToolTip("Previous Entry")
    prev_btn.setIcon(theme.icon("chevron-left", window.theme["text"]))
    prev_btn.setIconSize(QSize(15, 15))
    prev_btn.setFixedSize(26, 26)
    selector = QComboBox()
    selector.setAccessibleName(first)
    selector.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    next_btn = action_ui.FramedButton(radius=5)
    next_btn.setProperty("variant", "secondary")
    next_btn.setAccessibleName("Next Entry")
    next_btn.setToolTip("Next Entry")
    next_btn.setIcon(theme.icon("chevron-right", window.theme["text"]))
    next_btn.setIconSize(QSize(15, 15))
    next_btn.setFixedSize(26, 26)
    nav_row.addWidget(prev_btn)
    nav_row.addWidget(selector, 1)
    nav_row.addWidget(next_btn)
    title = QLabel("Reading…")
    title.setTextFormat(Qt.PlainText)
    title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    title.setWordWrap(True)
    title.setMaximumHeight(75)
    views.set_theme_style(title, Template("QLabel { color: $text_bright; font-size: 16px; font-weight: 600; }"),
                          window.theme)
    body = QPlainTextEdit()
    body.setReadOnly(True)
    body.setFrameShape(QPlainTextEdit.NoFrame)
    files = QListWidget()
    views.set_theme_style(files, Template("""
        QListWidget { background: $surface; color: $text; border: 1px solid $border; border-radius: $radius_btn; }
        QListWidget::item { padding: 8px; }
        QListWidget::item:selected { background: $tint; color: $text_bright; }
    """), window.theme)
    save = action_ui.button("Save Attachment", window.theme, "arrow-down-to-line")
    save.setProperty("variant", "default")
    save.setIcon(theme.icon("arrow-down-to-line", window.theme["on_active"]))
    views.set_theme_style(save, Template(settings_ui.BUTTON_STYLE), window.theme)
    for widget in (nav, title, body, files, save):
        layout.addWidget(widget)
        widget.setVisible(widget in (title, body))
    shell.set_body(box)
    window._path_actions(shell.inspector, path)
    items = []
    mode = first

    def step(delta):
        idx = selector.currentIndex() + delta
        if 0 <= idx < selector.count():
            selector.setCurrentIndex(idx)

    prev_btn.clicked.connect(lambda: step(-1))
    next_btn.clicked.connect(lambda: step(1))

    def set_text(item):
        family = "sans-serif" if mode == first else "monospace"
        views.set_theme_style(body, Template(f"""
            QPlainTextEdit {{ background: $bg; color: $text; padding: 0; font-family: {family}; font-size: 13px; }}
        """), window.theme)
        if mode != first:
            body.setPlainText("No attachments" if mode == "Attachments" else item["source"])
            return
        body.setPlainText(item["body"])
        if first != "Message":
            # Format labels without handing contact data to an HTML renderer.
            label = QTextCharFormat()
            label.setFontWeight(600)
            block = body.document().firstBlock()
            while block.isValid():
                if block.text() and (not block.previous().isValid() or not block.previous().text()):
                    cursor = QTextCursor(block)
                    cursor.select(QTextCursor.BlockUnderCursor)
                    cursor.setCharFormat(label)
                block = block.next()

    def display():
        if not items:
            return
        row = max(selector.currentIndex(), 0)
        prev_btn.setEnabled(row > 0)
        next_btn.setEnabled(row + 1 < len(items))
        item = items[row]
        title.setText(item["title"])
        parts = item["attachments"]
        attachments = mode == "Attachments"
        files.setVisible(attachments and bool(parts))
        save.setVisible(attachments and bool(parts))
        body.setVisible(not attachments or not parts)
        set_text(item)
        files.clear()
        for part in parts:
            entry = QListWidgetItem(
                window._file_icon(part["name"]),
                f"{part['name']}   ·   {part['type']}   ·   {human_size(part['size'])}",
                files,
            )
            entry.setToolTip(f"{part['name']} ({part['type']}, {human_size(part['size'])})")
        if parts:
            files.setCurrentRow(0)
        shell.bar.set_stats([("Format", ext[1:].upper()), (first, f"{row + 1} / {len(items)}"),
                             ("Attachments", len(parts) if first == "Message" else None)])
        insp = shell.inspector
        insp.clear()
        if item["fields"] or len(items) > 1:
            insp.section(first)
            if len(items) > 1:
                insp.kv("Entry", f"{row + 1} of {len(items)}")
            for key, value in cards.show(window, insp, first, item):
                insp.kv(key, value)
        if first == "Message" and parts:
            def open_attachment(index):
                shell.activate_mode("Attachments")
                if 0 <= index < files.count():
                    files.setCurrentRow(index)

            insp.section("Attachments", str(len(parts)))
            insp.items([
                (window._file_icon(part["name"]), part["name"], human_size(part["size"]),
                 lambda idx=i: open_attachment(idx))
                for i, part in enumerate(parts[:20])
            ])
        window._path_actions(insp, path)

    def change(value):
        nonlocal mode
        mode = value
        display()

    def receive(payload):
        items.extend(json.loads(payload))
        if len(items) > 1:
            selector.blockSignals(True)
            selector.addItems([f"{i + 1}   {item['title']}" for i, item in enumerate(items)])
            selector.blockSignals(False)
            nav.show()
        display()
        try:
            over_limit = os.path.getsize(path) > MAX_BYTES
        except OSError:
            over_limit = False
        if len(items) == MAX_ITEMS or over_limit:
            shell.banner.show_message("Showing the first available entries only.")

    def request(options, callback):
        def done(ok, error):
            save.setEnabled(True)
            if not items:
                title.setText("Preview Unavailable")
                body.setPlainText("No readable entries found within the 16 MiB preview limit."
                                  if ok else "Could not read this file. The preview limit is 16 MiB.")
            elif not ok:
                shell.banner.show_message("Could not read this attachment.", "warn")

        window.render_request.start(path, {"ext": ext, **options}, callback, done)

    def extract():
        index, part = max(selector.currentIndex(), 0), files.currentRow()
        if part < 0 or window._render_job is not None:
            return
        save.setEnabled(False)
        name = items[index]["attachments"][part]["name"]

        def save_selected(data):
            if selector.currentIndex() in (-1, index) and files.currentRow() == part and mode == "Attachments":
                file_tools.save_copy(window, path, name, data)

        request({"op": "mail_attachment", "index": index, "part": part}, save_selected)

    save.clicked.connect(extract)
    selector.currentIndexChanged.connect(display)
    shell.mode_changed.connect(change)
    request({"op": "mail"}, receive)
