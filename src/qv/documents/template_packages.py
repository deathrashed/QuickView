"""Read flat and packaged document previews without extracting files."""

import io
import os
import plistlib
import stat
import zipfile
import zlib
from collections import Counter
from xml.etree import ElementTree as ET
from xml.parsers.expat import ExpatError

from qv.media.score_formats import _png, _xml

IWORK = {".pages": "Pages", ".numbers": "Numbers", ".key": "Keynote"}
FLAT = {
    ".fodp": "Flat OpenDocument Presentation",
    ".fodt": "Flat OpenDocument Text",
    ".fods": "Flat OpenDocument Spreadsheet",
}
KINDS = {
    **FLAT,
    **IWORK,
    ".odg": "OpenDocument Drawing",
    ".odf": "OpenDocument Formula",
    ".sxi": "OpenOffice Impress",
    ".sxd": "OpenOffice Draw",
    ".sxw": "OpenOffice Writer",
    ".sxc": "OpenOffice Calc",
    ".stw": "OpenOffice Writer Template",
    ".idml": "InDesign",
    ".thmx": "Office Theme",
}


def _member(archive, name, limit=8 << 20):
    try:
        info = archive.getinfo(name)
        if info.file_size <= limit and info.compress_type in (
            zipfile.ZIP_STORED,
            zipfile.ZIP_DEFLATED,
        ):
            return archive.read(info)
    except (KeyError, RuntimeError, zipfile.BadZipFile, EOFError, zlib.error):
        pass
    return b""


def _document(data):
    root = _xml(data)
    for node in root.iter():
        if node.tag == "binary-data":
            node.text = None
        node.attrib = {k.rsplit("}", 1)[-1]: v for k, v in node.items()}
    return root


def _tree(archive, name):
    try:
        return _document(_member(archive, name))
    except (ET.ParseError, ValueError, LookupError):
        return ET.Element("empty")


def _thumbnail(archive, facts):
    from PIL import Image

    for name in (
        "preview.jpg",
        "preview-web.jpg",
        "QuickLook/Thumbnail.jpg",
        "Thumbnails/thumbnail.png",
        "docProps/thumbnail.jpeg",
        "theme/theme/themeThumbnail.jpeg",
    ):
        if data := _member(archive, name):
            try:
                with Image.open(io.BytesIO(data), formats=("PNG", "JPEG")) as image:
                    if image.width * image.height > 12_000_000:
                        continue
                    size = f"{image.width} × {image.height} px"
                    image.thumbnail((1500, 1500))
                    png = _png(image.convert("RGBA"))
                    facts["Preview"] = size
                    return png
            except (OSError, ValueError, Image.DecompressionBombError):
                continue


def _iwork(archive, ext, names, facts):
    if ext == ".key":
        facts["Slides"] = sum(
            n.startswith("Index/Slide-") and n.endswith(".iwa") for n in names
        )
    if ext == ".numbers":
        facts["Table Tiles"] = sum(
            n.startswith("Index/Tables/Tile") and n.endswith(".iwa") for n in names
        )
    if not (
        facts.get("Slides") or facts.get("Table Tiles") or "Index/Document.iwa" in names
    ):
        raise ValueError("Missing iWork document index.")
    facts["Resources"] = sum(n.startswith("Data/") for n in names)
    data = _member(archive, "Metadata/Properties.plist", 128 << 10)
    if data:
        try:
            props = plistlib.loads(data)
            if isinstance(props, dict):
                if isinstance(
                    version := props.get("fileFormatVersion"), (str, int, float)
                ):
                    facts["Format Version"] = version
                if isinstance(props.get("isMultiPage"), bool):
                    facts["Multiple Pages"] = "Yes" if props["isMultiPage"] else "No"
        except (ValueError, plistlib.InvalidFileException, RecursionError, ExpatError):
            pass


def _sheet_text(tables):
    lines = []
    for table in tables[:12]:
        lines.append(table.get("name", ""))
        for row in table.findall("table-row")[:100]:
            cells = []
            for cell in row[:40]:
                text = " ".join("".join(p.itertext()) for p in cell.findall("p"))
                cells.append(text or cell.get("value", ""))
            if any(cells):
                lines.append("\t".join(cells))
    return "\n".join(lines)


def _office(content, meta, styles, ext, facts):
    body = content.find("body")
    if body is not None:
        content = body
    if ext in (".sxi", ".sxd", ".odg", ".fodp"):
        pages = content.findall(".//page")
        facts["Slides" if ext in (".sxi", ".fodp") else "Pages"] = len(pages)
        if ext == ".fodp" and pages:
            master = pages[0].get("master-page-name")
            layout = next(
                (
                    m.get("page-layout-name")
                    for m in styles.iter("master-page")
                    if m.get("name") == master
                ),
                None,
            )
            styles = next(
                (p for p in styles.iter("page-layout") if p.get("name") == layout),
                styles,
            )
    if ext in (".sxc", ".fods"):
        tables = (
            content.findall("spreadsheet/table")
            if ext == ".fods"
            else content.findall(".//table")
        )
        facts["Sheets"] = len(tables)
        facts["Sheet Names"] = ", ".join(t.get("name", "") for t in tables[:12])
    stats = meta.find(".//document-statistic")
    if stats is not None:
        for key in ("page", "word", "paragraph", "cell", "object", "image", "table"):
            value = stats.get(key + "-count")
            if value and value != "0":
                facts.setdefault(key.title() + "s", value)
    for node in styles.iter():
        if node.get("page-width") and node.get("page-height"):
            facts["Page Size"] = f"{node.get('page-width')} × {node.get('page-height')}"
            break
    facts["Title"] = meta.findtext(".//title")
    facts["Application"] = meta.findtext(".//generator")
    if ext == ".fods":
        return _sheet_text(tables)
    paragraphs = []
    stack = [content]
    while stack:
        node = stack.pop()
        if node.tag in ("p", "h", "annotation"):
            paragraphs.append("".join(node.itertext()))
        else:
            stack.extend(reversed(node))
    return "\n".join(paragraphs)


def _indesign(archive, names, facts):
    prefs = _tree(archive, "Resources/Preferences.xml").find(".//DocumentPreference")
    if prefs is None and "designmap.xml" not in names:
        raise ValueError("Missing InDesign document map or preferences.")
    if prefs is not None:
        facts["Pages"] = prefs.get("PagesPerDocument")
        try:
            width, height = (
                float(prefs.get("PageWidth", "")),
                float(prefs.get("PageHeight", "")),
            )
            facts["Page Size"] = f"{width:g} × {height:g} pt"
        except ValueError:
            pass
    stories = [
        n for n in names if n.startswith("Stories/Story_") and n.endswith(".xml")
    ]
    facts["Spreads"] = sum(
        n.startswith("Spreads/Spread_") and n.endswith(".xml") for n in names
    )
    facts["Stories"] = len(stories)
    if stories:
        return "\n".join(
            n.text for n in _tree(archive, stories[0]).iter("Content") if n.text
        )


def _theme(archive, names, facts):
    theme = _tree(archive, "theme/theme/theme1.xml")
    if theme.tag != "theme":
        raise ValueError("Missing Office theme definition.")
    facts["Layouts"] = sum(
        n.startswith("theme/slideLayouts/slideLayout") and n.endswith(".xml")
        for n in names
    )
    facts["Theme"] = theme.get("name")
    for tag, label in (("majorFont", "Heading Font"), ("minorFont", "Body Font")):
        font = theme.find(f".//{tag}/latin")
        if font is not None:
            facts[label] = font.get("typeface")


def _office_content(archive, ext):
    root = _tree(archive, "content.xml")
    expected = {
        ".odg": "drawing",
        ".sxd": "drawing",
        ".odf": "math",
        ".sxi": "presentation",
        ".sxc": "spreadsheet",
        ".sxw": "text",
        ".stw": "text",
    }[ext]
    if root.get("class"):
        matches = root.get("class") == expected
    elif expected == "math":
        matches = root.tag == "math"
    elif root.find("body") is not None:
        matches = root.find("body/" + expected) is not None
    else:
        matches = (expected == "text" and root.find(".//p") is not None) or (
            expected == "spreadsheet" and root.find(".//table") is not None
        )
    if not matches:
        raise ValueError("Missing or mismatched OpenOffice document content.")
    return root


def _resources(archive, names):
    counts = Counter(names)
    resources = []
    for entry in archive.infolist():
        name = entry.filename
        if (
            entry.is_dir()
            or entry.flag_bits & 1
            or stat.S_IFMT(entry.external_attr >> 16) not in (0, stat.S_IFREG)
            or counts[name] != 1
            or name != entry.orig_filename
            or len(name) > 512
            or name.count("/") >= 12
            or "\\" in name
            or ":" in name
            or not name.isprintable()
            or any(part in ("", ".", "..") for part in name.split("/"))
        ):
            continue
        resources.append([name, entry.file_size])
        if len(resources) == 500:
            break
    return resources


def _package(fd, ext, facts, doc):
    source = None
    with os.fdopen(os.dup(fd), "rb") as stream, zipfile.ZipFile(stream) as archive:
        if len(archive.infolist()) > 20000:
            raise ValueError("Too many files in document package.")
        names = [entry.filename for entry in archive.infolist() if not entry.is_dir()]
        if ext in IWORK:
            _iwork(archive, ext, names, facts)
        elif ext == ".idml":
            source = _indesign(archive, names, facts)
        elif ext == ".thmx":
            _theme(archive, names, facts)
        else:
            source = _office(
                _office_content(archive, ext),
                _tree(archive, "meta.xml"),
                _tree(archive, "styles.xml"),
                ext,
                facts,
            )
        doc["resources"] = _resources(archive, names)
        if image := _thumbnail(archive, facts):
            doc["image_b64"] = image
    facts["Package Files"] = len(names)
    return source


def decode(fd, ext):
    facts = {}
    doc = {"kind": KINDS[ext], "headers": ["Property", "Value"]}
    if ext in FLAT:
        limit = 8 << 20
        data = os.pread(fd, limit + 1, 0)
        if len(data) > limit:
            raise ValueError("Flat OpenDocument exceeds the 8 MiB preview limit.")
        root = _document(data)
        source = _office(root, root, root, ext, facts)
        facts["Storage"] = "Flat XML"
    else:
        source = _package(fd, ext, facts, doc)
    if source and source.strip():
        doc.update(
            source=source.strip()[:240000],
            source_title="First Story" if ext == ".idml" else "Text",
        )
    doc["rows"] = [
        [label, str(value)[:240]]
        for label, value in facts.items()
        if value or value == 0
    ]
    doc["stats"] = [row for row in doc["rows"] if len(row[1]) <= 24][:3]
    return doc
