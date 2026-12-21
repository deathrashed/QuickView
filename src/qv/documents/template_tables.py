"""Bounded, offline table previews for the isolated document worker."""

import html
import io
import os
import re
import struct
import zipfile
from xml.etree import ElementTree as ET

KINDS = {
    ".xlz": "XLIFF",
    ".rss": "RSS",
    ".atom": "Atom",
    ".opml": "OPML",
    ".enex": "Evernote",
    ".ofx": "OFX",
    ".qfx": "QFX",
    ".dbf": "DBF",
}


_LIMIT = 1000


def _table(headers, records, label, **counts):
    rows = []
    clipped = False
    for row in records:
        if len(rows) == _LIMIT:
            clipped = True
            break
        clipped |= any(len(cell) > 512 for cell in row)
        rows.append([cell[:511] + "…" if len(cell) > 512 else cell for cell in row])
    doc = {
        "headers": headers,
        "rows": rows,
        "stats": [[label, len(rows)], *map(list, counts.items())],
    }
    if clipped:
        doc["notice"] = "Preview limited to 1,000 rows and 512 characters per cell."
    return doc


def _feeds(root, atom):
    def entries():
        for entry in root.iter("entry" if atom else "item"):
            link = entry.findtext("link")
            if atom:
                link = next(
                    (
                        node.get("href")
                        for node in entry.findall("link")
                        if node.get("rel", "alternate") == "alternate"
                    ),
                    "",
                )
            yield [
                entry.findtext("title") or "",
                entry.findtext("published")
                or entry.findtext("pubDate")
                or entry.findtext("updated")
                or entry.findtext("date")
                or "",
                entry.findtext("author/name")
                or entry.findtext("author")
                or entry.findtext("creator")
                or "",
                link or "",
            ]

    doc = _table(["Title", "Date", "Author", "Link"], entries(), "Entries")
    doc["stats"].append(["Links", sum(bool(row[3]) for row in doc["rows"])])
    return doc


def _outlines(root):
    stack = [(node, 1) for node in reversed(root.findall("body/outline"))]
    while stack:
        node, depth = stack.pop()
        yield [
            node.get("text") or node.get("title", ""),
            str(depth),
            node.get("xmlUrl", ""),
            node.get("htmlUrl", ""),
        ]
        stack.extend((child, depth + 1) for child in reversed(node.findall("outline")))


def _translations(root):
    def rows():
        for unit in root.iter("trans-unit"):
            source = unit.find("source")
            target = unit.find("target")
            text = "".join(target.itertext()).strip() if target is not None else ""
            state = target.get("state") if target is not None else None
            yield [
                unit.get("id", ""),
                "".join(source.itertext()) if source is not None else "",
                text,
                state or ("Translated" if text else "Untranslated"),
            ]

    doc = _table(["ID", "Source", "Target", "Status"], rows(), "Units")
    units = list(root.iter("trans-unit"))
    translated = sum(
        any(part.strip() for part in target.itertext())
        for unit in units
        if (target := unit.find("target")) is not None
    )
    doc["stats"] = [["Units", len(units)], ["Translated", translated]]
    return doc


def _xlz(raw):
    from qv.documents.template_packages import _member

    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            names = [
                n for n in archive.namelist() if n.lower().endswith((".xlf", ".xliff"))
            ]
            if not names:
                raise ValueError("Missing XLIFF document")
            data = _member(archive, names[0], 4 << 20)
    except zipfile.BadZipFile as exc:
        raise ValueError("Invalid XLZ archive") from exc
    doc = _xml(data.decode("utf-8-sig"), ".xlz")
    if len(names) > 1:
        doc["notice"] = (
            "Showing the first XLIFF document. " + doc.get("notice", "")
        ).strip()
    return doc


def _xml(source, ext):
    # ENEX often references a DTD. ElementTree ignores external DTDs.
    if "<!ENTITY" in source or "\0" in source or source.count("<") > 100000:
        raise ValueError("Unsupported XML declaration or document size")
    try:
        root = ET.fromstring(source)
    except ET.ParseError as exc:
        raise ValueError("Invalid preview XML") from exc
    for node in root.iter():
        node.tag = node.tag.rsplit("}", 1)[-1]
    roots = {
        ".xlz": ("xliff",),
        ".rss": ("rss", "RDF"),
        ".atom": ("feed",),
        ".opml": ("opml",),
        ".enex": ("en-export",),
    }
    if root.tag not in roots[ext]:
        raise ValueError("Unexpected XML document type")
    if ext == ".xlz":
        return _translations(root)
    if ext == ".opml":
        doc = _table(
            ["Title", "Level", "Feed URL", "Website"], _outlines(root), "Outlines"
        )
        doc["stats"].append(["Subscriptions", sum(bool(row[2]) for row in doc["rows"])])
        return doc
    if ext == ".enex":
        notes = (
            [
                note.findtext("title") or "",
                note.findtext("created") or "",
                note.findtext("updated") or "",
                ", ".join(tag.text or "" for tag in note.findall("tag")),
                str(len(note.findall("resource"))),
            ]
            for note in root.findall("note")
        )
        doc = _table(
            ["Title", "Created", "Updated", "Tags", "Attachments"], notes, "Notes"
        )
        doc["stats"].append(["Attachments", sum(int(row[4]) for row in doc["rows"])])
        return doc
    return _feeds(root, ext == ".atom")


def _transactions(source):
    # OFX 1.x SGML omits closing tags on leaf fields.
    fields = None
    for match in re.finditer(r"<(/?[A-Z]+)>([^<]*)", source, re.IGNORECASE):
        tag = match[1].upper()
        if tag == "STMTTRN":
            fields = {}
        elif fields is not None:
            if tag == "/STMTTRN":
                date = fields.get("DTPOSTED", "")
                if re.match(r"^[0-9]{8}", date):
                    date = f"{date[:4]}-{date[4:6]}-{date[6:8]}"
                yield [
                    date,
                    *(
                        fields.get(key, "")
                        for key in ("TRNTYPE", "NAME", "TRNAMT", "MEMO")
                    ),
                ]
                fields = None
            elif tag in ("DTPOSTED", "TRNTYPE", "NAME", "TRNAMT", "MEMO"):
                fields[tag] = html.unescape(match[2].strip())


def _dbf(fd):
    header = os.pread(fd, 32, 0)
    if len(header) != 32 or header[0] not in (3, 4, 0x83, 0x8B, 0xF5):
        raise ValueError("Unsupported DBF header")
    count, start, width = struct.unpack_from("<IHH", header, 4)
    if (
        not 65 <= start <= 33 + 128 * 32
        or start % 32 != 1
        or start + count * width > os.fstat(fd).st_size
    ):
        raise ValueError("Invalid DBF record layout")
    descriptors = os.pread(fd, start - 32, 32)
    if len(descriptors) != start - 32 or descriptors[-1:] != b"\r":
        raise ValueError("Invalid DBF field list")
    encoding = {1: "cp437", 2: "cp850", 3: "cp1252", 0x57: "cp1252"}.get(
        header[29], "utf-8"
    )
    headers, fields = [], []
    offset = 1
    for i in range(0, start - 33, 32):
        size = descriptors[i + 16]
        if not size:
            raise ValueError("Invalid DBF field width")
        headers.append(
            descriptors[i : i + 11].split(b"\0", 1)[0].decode(encoding, "replace")
        )
        fields.append((chr(descriptors[i + 11]), slice(offset, offset + size)))
        offset += size
    if offset != width:
        raise ValueError("Invalid DBF record width")

    scanned = min(count, _LIMIT, (4 << 20) // width)

    def records():
        for index in range(scanned):
            record = os.pread(fd, width, start + index * width)
            if len(record) != width or record[:1] not in (b" ", b"\0", b"*"):
                raise ValueError("Invalid DBF record")
            if record[:1] != b"*":
                yield [
                    record[part].decode(encoding, "replace").strip(" \0")
                    if kind in "CNFDL"
                    else "—"
                    for kind, part in fields
                ]

    doc = _table(headers, records(), "Rows", Fields=len(headers), Records=count)
    types = {"C": "Text", "N": "Number", "F": "Float", "D": "Date", "L": "Logical", "M": "Memo"}
    doc["schema"] = [
        [name, types.get(kind, "Unsupported"), str(span.stop - span.start)]
        for name, (kind, span) in zip(headers, fields)
    ]
    if count > scanned or any(kind not in "CNFDL" for kind, _ in fields):
        doc["notice"] = (
            f"Active rows from the first {scanned:,} records. Memo and unsupported fields are omitted."
        )
    return doc


def decode(fd, ext):
    from qv.documents.extra_readers import _read

    if ext == ".dbf":
        doc = _dbf(fd)
    else:
        raw = _read(fd, 4 << 20)
        if ext == ".xlz":
            doc = _xlz(raw)
        elif ext in (".ofx", ".qfx"):
            encoding = "cp1252" if b"CHARSET:1252" in raw[:1024] else "utf-8-sig"
            source = raw.decode(encoding, "replace")
            if not re.search(r"<OFX>", source, re.IGNORECASE) or not re.search(
                r"</OFX>", source, re.IGNORECASE
            ):
                raise ValueError("Invalid OFX statement")
            doc = _table(
                ["Date", "Type", "Name", "Amount", "Memo"],
                _transactions(source),
                "Transactions",
            )
            doc["stats"].append(
                ["Types", len({row[1] for row in doc["rows"] if row[1]})]
            )
        else:
            doc = _xml(raw.decode("utf-8-sig"), ext)
    return {"kind": KINDS[ext], **doc}
