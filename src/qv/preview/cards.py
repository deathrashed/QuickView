"""Type-specific sidebar cards, so a contact does not look like a calendar event."""

import re
import zlib
from datetime import datetime
from email.utils import parseaddr, parsedate_to_datetime

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout

ACCENTS = ("#F76707", "#12B886", "#1EACF8", "#A88BFA", "#E64980", "#FAB005")


def _label(text, style):
    label = QLabel(text)
    label.setTextFormat(Qt.PlainText)
    label.setWordWrap(True)
    label.setStyleSheet(style + "; background: transparent")
    return label


def hero(inspector, badge, title, lines, *, round_badge):
    """A badge beside a title: a dated tile for events, round initials for people."""
    colours = inspector.theme
    accent = ACCENTS[zlib.crc32(title.encode()) % len(ACCENTS)]
    box = QFrame()
    row = QHBoxLayout(box)
    row.setContentsMargins(0, 2, 0, 6)
    row.setSpacing(10)
    mark = QLabel(badge)
    mark.setTextFormat(Qt.PlainText)
    mark.setStyleSheet(f"background: {accent}; color: #141414; font-weight: bold; font-size: 14px; "
                       f"border-radius: {22 if round_badge else 8}px")
    mark.setObjectName("cardBadge")
    mark.setAlignment(Qt.AlignCenter)
    mark.setFixedSize(44, 44)
    row.addWidget(mark, 0, Qt.AlignTop)
    text = QVBoxLayout()
    text.setSpacing(1)
    text.addWidget(_label(title, f"color: {colours['text']}; font-weight: bold; font-size: 13px"))
    for line in filter(None, lines):
        text.addWidget(_label(line, f"color: {colours['text_soft']}; font-size: 11px"))
    row.addLayout(text, 1)
    inspector._add(box)


def copy(window, text, what):
    """A button that copies and says so, like every other copy in the sidebar."""
    return lambda: window._copy_text(text, what + " copied")


def mailto(address):
    return lambda: QDesktopServices.openUrl(QUrl("mailto:" + address))


def initials(name):
    words = [w for w in name.replace(",", " ").split() if w[0].isalnum()]
    return "".join(w[0] for w in (words[:1] + words[1:][-1:])).upper() or "?"


def _moment(value):
    """A card date as written by mail_preview, with whatever zone follows it."""
    for size, fmt in ((16, "%Y-%m-%d %H:%M"), (10, "%Y-%m-%d")):
        try:
            return datetime.strptime(value[:size], fmt), size == 16, value[size:].strip()
        except ValueError:
            pass
    return None, False, ""


def _long_date(when):
    return f"{when.day} {when:%B %Y}"


def event(window, inspector, title, fields):
    start, timed, zone = _moment(fields.get("Starts", ""))
    if start is None:
        return False
    end, _, _ = _moment(fields.get("Ends", ""))
    hours = f"{start:%H:%M}" if timed else "All day"
    if timed and end and end.date() == start.date():
        hours += f" – {end:%H:%M}"
    if zone:
        hours += " " + zone
    place = fields.get("Location", "")
    hero(inspector, f"{start:%b}".upper() + f"\n{start.day}", title,
         [f"{start:%A} {hours}", place], round_badge=False)
    details = "\n".join(filter(None, [title, f"{start:%A} {_long_date(start)}, {hours}", place]))
    actions = [("Copy Event", copy(window, details, "Event"))]
    if place:
        actions.append(("Copy Location", copy(window, place, "Location")))
    inspector.file_actions(actions)
    return True


def contact(window, inspector, title, fields):
    hero(inspector, initials(title), title,
         [fields.get("Title", ""), fields.get("Organisation", "")], round_badge=True)
    email, phone = fields.get("Email", ""), fields.get("Phone", "")
    actions = []
    if email:
        actions += [("Copy Email", copy(window, email, "Email")), ("Write Email", mailto(email))]
    if phone:
        actions.append(("Copy Phone", copy(window, phone, "Phone")))
    if actions:
        inspector.file_actions(actions)
    return True


def message(window, inspector, fields, body):
    name, address = parseaddr(fields.get("From", ""))
    if not (name or address):
        return False
    try:
        sent = parsedate_to_datetime(fields.get("Date", ""))
        sent = f"{_long_date(sent)}, {sent:%H:%M}"
    except (ValueError, TypeError):
        sent = fields.get("Date", "")
    hero(inspector, initials(name or address), name or address,
         [address if name else "", sent], round_badge=True)
    actions = [("Copy Body", copy(window, body, "Message"))]
    if "@" in address:
        actions = [("Copy Sender", copy(window, address, "Address")), ("Reply", mailto(address))] + actions
    inspector.file_actions(actions)
    return True


# Fields each card already shows, so the list below it does not repeat them.
SHOWN = {
    "Event": {"Event", "Starts", "Ends", "Location"},
    "Contact": {"Name", "Title", "Organisation"},
    "Message": {"From", "Date"},
}


def show(window, inspector, kind, item):
    """Draw the card for one entry and return the field rows still to be listed."""
    fields = {}
    for key, value in item["fields"]:
        fields.setdefault(key, value)
    drawn = (message(window, inspector, fields, item["body"]) if kind == "Message"
             else {"Event": event, "Contact": contact}[kind](window, inspector, item["title"], fields))
    return [(k, v) for k, v in item["fields"] if not (drawn and k in SHOWN[kind])]


def _file_name(path):
    return path.split("\t")[0].removeprefix("a/").removeprefix("b/")


def patch(window, inspector, rows):
    """Split the parsed hunks by file. A header row is the only one without line numbers."""
    files, added = {}, []
    counts = None
    for old, before, new, after in rows:
        if not old and not new:
            name = after if after not in ("", "/dev/null") else before
            counts = files.setdefault(_file_name(name), [0, 0])
            continue
        if counts is None or before == after and old and new:
            continue
        if new:
            counts[0] += 1
            added.append(after)
        if old:
            counts[1] += 1
    plus = sum(c[0] for c in files.values())
    inspector.ratio("Added", "Removed", plus, plus + sum(c[1] for c in files.values()))
    top = max((sum(c) for c in files.values()), default=0) or 1
    for name, (more, less) in list(files.items())[:20]:
        row, _ = inspector.meter_row(name, f"+{more} −{less}", (more + less) / top)
        inspector._add(row)
    if files:
        inspector.file_actions([
            ("Copy Changed Files", copy(window, "\n".join(files), "File names")),
            ("Copy Added Lines", copy(window, "\n".join(added), "Added lines")),
        ])


def route(window, inspector, rows):
    facts = dict((k, v) for k, v in rows if k != "Waypoint")
    if "Distance" in facts:
        inspector.big(facts["Distance"], f"{facts.get('Points', '?')} points")
    if "Ascent" in facts:
        climb, drop = (int(facts[k].split()[0]) for k in ("Ascent", "Descent"))
        inspector.ratio("Climb", "Descent", climb, climb + drop)
    summary = "\n".join(f"{k}: {v}" for k, v in rows)
    inspector.file_actions([("Copy Summary", copy(window, summary, "Summary"))])


def environment(window, inspector, rows):
    """Names only. Values stay wherever the preview left them, masked."""
    keys = list(dict.fromkeys(row[0] for row in rows))
    inspector.file_actions([
        ("Copy Keys", copy(window, "\n".join(keys), "Names")),
        ("Copy Example", copy(window, "".join(k + "=\n" for k in keys), "Example")),
    ])


_CUE = re.compile(r"(?:(\d+):)?(\d\d):(\d\d)[,.](\d{3})\s*-->\s*(?:(\d+):)?(\d\d):(\d\d)[,.](\d{3})[^\n]*\n")


def _seconds(h, m, s, ms):
    return int(h or 0) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000


def subtitles(window, inspector, text):
    """SRT and WebVTT cues: how many, how much of the running time they cover."""
    text = text.replace("\r\n", "\n").lstrip("\ufeff")
    cues = []
    for match in _CUE.finditer(text):
        body = text[match.end():].split("\n\n", 1)[0].strip("\n")
        cues.append((_seconds(*match.groups()[:4]), _seconds(*match.groups()[4:]), body))
    if not cues:
        return
    end = max(c[1] for c in cues)
    spoken = min(sum(max(0, b - a) for a, b, _ in cues), end)
    inspector.section("Subtitles")
    inspector.big(f"{len(cues)} cues", f"{int(end) // 60}:{int(end) % 60:02d} long")
    inspector.ratio("On screen", "Silent", round(spoken), round(end))
    dialogue = "\n".join(re.sub(r"<[^>]*>|\{[^}]*\}", "", body) for _, _, body in cues)
    vtt = text if text.startswith("WEBVTT") else "WEBVTT\n\n" + re.sub(
        r"(\d\d:\d\d),(\d{3})", r"\1.\2", text)
    inspector.file_actions([
        ("Copy Dialogue", copy(window, dialogue, "Dialogue")),
        ("Copy as WebVTT", copy(window, vtt, "WebVTT")),
    ])
