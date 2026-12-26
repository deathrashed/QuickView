"""Search, grouping and inspector facets for document tables.

Everything derives from the rows the worker already returned, so no extra file
access happens here. Environment values are never searched or summarised.
"""

import re
from collections import Counter

from PySide6.QtWidgets import QComboBox, QLineEdit

KINDS = ("Environment", "Compose", "Lockfile", "BibTeX", "Gettext")
RECORDS = {
    "XLIFF": ("Translation", "Copy Target", 2),
    "RSS": ("Entry", "Copy Link", 3),
    "Atom": ("Entry", "Copy Link", 3),
    "OPML": ("Subscription", "Copy Feed URL", 2),
    "Evernote": ("Note", "Copy Title", 0),
    "DBF": ("Record", "Copy Record", None),
    "OFX": ("Transaction", "Copy Transaction", None),
    "QFX": ("Transaction", "Copy Transaction", None),
}
_TITLES = {
    "OFX": "Transaction Types",
    "QFX": "Transaction Types",
    "Environment": "Groups",
    "Compose": "Images",
    "Lockfile": "Sources",
    "BibTeX": "Decades",
    "Gettext": "Status",
}
_HINTS = {
    "XLIFF": "Search Translations",
    "RSS": "Search Entries", "Atom": "Search Entries", "OPML": "Search Outlines",
    "Evernote": "Search Notes", "DBF": "Search Records",
    "OFX": "Search Transactions", "QFX": "Search Transactions",
    "Environment": "Search Keys",
    "Compose": "Search Services",
    "Lockfile": "Search Packages",
    "BibTeX": "Search References",
    "Gettext": "Search Messages",
}
_STATUS = ("Translated", "Fuzzy", "Incomplete", "Missing")


def _items(text):
    return [part for part in text.split(", ") if part]


def group(kind, row):
    if kind == "Environment":
        head = re.split(r"[_.]", row[0], maxsplit=1)
        return head[0].upper() if len(head) > 1 and head[0] else "General"
    if kind == "Compose":
        image = row[1]
        if not image:
            return "No Image"
        if image == "Local Build":
            return image
        name, _, tag = image.rpartition(":")
        return name if name and "/" not in tag else image
    if kind == "Lockfile":
        return row[2] or "Local"
    if kind == "BibTeX":
        year = re.match(r"\d{4}", row[3])
        return f"{year[0][:3]}0s" if year else "Undated"
    return row[1]


def matches(kind, row, query):
    query = query.casefold()
    # Environment values stay out of search so a query can never confirm a secret.
    cells = row[:1] if kind == "Environment" else row
    return any(query in cell.casefold() for cell in cells)


def _top(counter, limit=5, minimum=1):
    return [(k, str(n)) for k, n in counter.most_common(limit) if n >= minimum]


def summary(kind, rows):
    counts = Counter(group(kind, row) for row in rows)
    if kind == "Gettext":
        groups = [(s, counts[s]) for s in _STATUS if counts[s]]
    elif kind == "BibTeX":
        groups = sorted(counts.items(), key=lambda g: (g[0] == "Undated", g[0]))
    else:
        groups = counts.most_common()
    facts, lists = [], {}
    if kind == "Environment":
        names = Counter(row[0] for row in rows)
        dupes = [(k, f"{n}×") for k, n in names.items() if n > 1]
        facts = [("Variables", str(len(rows))), ("Duplicate Keys", str(len(dupes)))]
        if dupes:
            lists["Duplicates"] = dupes[:8]
    elif kind == "Compose":
        ports = [p for row in rows for p in _items(row[2])]
        published = sum(":" in p and bool(p.split(":")[0]) for p in ports)
        facts = [("Services", str(len(rows))), ("Published Ports", str(published))]
        lists["Most Depended On"] = _top(Counter(d for r in rows for d in _items(r[3])))
        lists["Networks"] = _top(Counter(n for r in rows for n in _items(r[4])))
    elif kind == "Lockfile":
        versions = {}
        for name, version, *_ in rows:
            versions.setdefault(name, set()).add(version)
        many = sorted(((k, len(v)) for k, v in versions.items() if len(v) > 1), key=lambda i: -i[1])
        facts = [("Packages", str(len(versions))), ("Direct", str(sum(r[3] == "Direct" for r in rows)))]
        if many:
            lists["Multiple Versions"] = [(k, str(n)) for k, n in many[:8]]
    elif kind == "BibTeX":
        authors = Counter(a.strip() for r in rows if r[2] != "—" for a in r[2].split(" and "))
        facts = [
            ("References", str(len(rows))),
            ("Missing Author", str(sum(r[2] == "—" for r in rows))),
            ("Missing Year", str(sum(r[3] == "—" for r in rows))),
        ]
        if top := _top(authors, minimum=2):
            lists["Frequent Authors"] = top
    elif kind == "Gettext" and (contexts := _top(Counter(r[3] for r in rows if r[3]))):
        lists["Contexts"] = contexts
    return {"groups": groups, "facts": facts, "lists": lists}


def selection(window, insp, kind, table, headers):
    title, action, column = RECORDS[kind]
    insp.section(title)
    fields = [insp.kv(name[:28], "—") for name in headers[:6]]

    def current():
        row = table.currentRow()
        if row < 0 or table.isRowHidden(row):
            return []
        return [table.item(row, i).text() for i in range(table.columnCount())]

    def payload():
        cells = current()
        if column is None:
            return "\t".join(cells)
        return cells[column] if cells and not cells[column].endswith("…") else ""

    button = insp.file_actions([(action, lambda: window._copy_text(payload(), "Copied"))])[action]

    def refresh(*_):
        cells = current()
        for i, field in enumerate(fields):
            field.setText(cells[i] if cells and cells[i] else "—")
        button.setEnabled(bool(payload()))

    table.currentCellChanged.connect(refresh)
    table.model().layoutChanged.connect(refresh)
    table.setCurrentCell(0, 0)
    refresh()


def attach(window, shell, kind, table, rows):
    from qv.preview import cards, views

    info = summary(kind, rows) if kind in _TITLES else {"groups": [], "facts": [], "lists": {}}
    search = QLineEdit(objectName="facetSearch", placeholderText=_HINTS[kind])
    search.setAccessibleName(_HINTS[kind])
    search.setClearButtonEnabled(True)
    views.set_theme_style(search, """
        QLineEdit { background: $btn; color: $text; placeholder-text-color: $text_faint;
                    border: 1px solid $input_border; border-radius: $radius_btn; padding: 1px 8px;
                    min-height: 20px; max-height: 26px; font-size: 12px; }
        QLineEdit:focus { border-color: $ring; }
    """, shell.theme)
    search.setMinimumWidth(150)
    search.focusInEvent = window._wrap_focus(search.focusInEvent, False)
    search.focusOutEvent = window._wrap_focus(search.focusOutEvent, True)
    groups = info["groups"]
    choice = None
    if groups:
        choice = QComboBox(objectName="facetGroup")
        choice.setAccessibleName(_TITLES[kind])
        choice.setMaximumWidth(164)
        choice.addItems(["All", *(name for name, _ in groups)])
    # Items move with Qt's sort order, unlike indexes in the worker response.
    row_items = [(table.item(i, 0), row) for i, row in enumerate(rows)]

    def apply(*_):
        query = search.text().strip()
        wanted = choice.currentText() if choice and choice.currentIndex() else None
        shown = 0
        first = -1
        for item, row in row_items:
            keep = (not query or matches(kind, row, query)) and (
                wanted is None or group(kind, row) == wanted
            )
            table.setRowHidden(item.row(), not keep)
            if keep and first < 0:
                first = item.row()
            shown += keep
        if (kind == "Environment" or kind in RECORDS) and (
            table.currentRow() < 0 or table.isRowHidden(table.currentRow())
        ):
            table.setCurrentCell(first, 0)
        filtered = shown != len(rows)
        shell.status.set_parts([f"{shown:,} of {len(rows):,} shown"] if filtered else [])

    search.textChanged.connect(apply)
    table.model().layoutChanged.connect(apply)
    shell.bar.add_control(search)
    if choice:
        choice.currentIndexChanged.connect(apply)
        shell.bar.add_control(choice)

    insp = shell.inspector
    if info["facts"]:
        insp.section(kind)
        for key, value in info["facts"]:
            insp.kv(key, value)
    if kind == "Environment":
        cards.environment(window, insp, rows)
    if len(groups) > 1:
        count = f"{len(groups):,}"
        if len(groups) > 8:
            count = f"8 of {count}"
        insp.section(_TITLES[kind], count, hint="Click a group to filter the table")
        if len(groups) > 8:
            peak = max(n for _, n in groups)
            for index, (name, n) in enumerate(groups[:8], 1):
                row, _ = insp.meter_row(name, f"{n:,}", n / peak,
                                        action=lambda i=index: choice.setCurrentIndex(i))
                insp._add(row)
        else:
            indexes = {name: i for i, (name, _) in enumerate(groups, 1)}
            insp.stack(
                [(n, c, f"{c:,}", views.CHART_COLOURS[i]) for i, (n, c) in enumerate(groups)],
                on_select=lambda name: choice.setCurrentIndex(indexes[name]),
            )
    for title, items in info["lists"].items():
        insp.section(title, hint="Click an entry to search for it")
        insp.items([(None, name, value, lambda name=name: search.setText(name)) for name, value in items])
    return search, choice
