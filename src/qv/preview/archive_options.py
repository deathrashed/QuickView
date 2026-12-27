"""Archive display options never change the member passed to the worker."""

import re
from pathlib import Path

from PySide6.QtWidgets import QComboBox

from qv.preview.dialogs import PromptDialog
from qv.preview.navigation import FileFilters

VOLUME = re.compile(r"(?i)(?:\.(?:7z|zip|tar)\.\d{3,5}|\.part\d{1,5}\.rar|\.[zr]\d\d)$")


def volume_notice(path):
    name = Path(path).name
    match = VOLUME.search(name)
    if not match:
        return ""
    suffix = match.group()
    digits = re.search(r"\d+(?=\.rar$|$)", suffix, re.IGNORECASE)
    first = "0" if suffix.lower().startswith(".r") else "1"
    part = (
        suffix[: digits.start()]
        + first.zfill(len(digits.group()))
        + suffix[digits.end() :]
    )
    first_name = name[: match.start()] + part
    if suffix.lower().startswith(".r"):
        first_name = name[: match.start()] + ".rar"
    elif re.fullmatch(r"\.z\d{2}", suffix, re.IGNORECASE):
        first_name = name[: match.start()] + ".zip"
    missing = not Path(path).with_name(first_name).is_file()
    return (
        "Split archive. "
        + (f"Missing {first_name}. " if missing else "")
        + "Quick View reads only this volume. Join the parts in an archive manager to preview all files."
    )


def controls(window, listing, kinds):
    data = window._archive_data
    rows = data["rows"]
    encoding = QComboBox()
    encoding.setObjectName("archiveEncoding")
    encoding.setAccessibleName("Filename Encoding")
    encoding.addItem("Automatic Encoding", "")
    for label, code in (
        ("Western", "cp1252"),
        ("Cyrillic", "cp866"),
        ("Japanese", "cp932"),
        ("Chinese", "gbk"),
        ("Korean", "cp949"),
        ("UTF-8", "utf-8"),
    ):
        encoding.addItem(label, code)
    legacy = set(listing.get("legacy_names", ()))

    def apply():
        if window._archive_data is not data:
            return
        code = encoding.currentData()
        query = filters.name.text().casefold()
        labels = {}
        filtered = []
        for name, size, directory, packed, encrypted in rows:
            if filters.types and (directory or kinds[name] not in filters.types):
                continue
            label = name
            if code and name in legacy:
                try:
                    label = name.encode("cp437").decode(code)
                except UnicodeError:
                    pass
            if query and query not in label.casefold():
                continue
            labels[name] = label
            filtered.append((name, size, directory, packed, encrypted))
        data["filtered"] = filtered
        data["labels"] = labels
        window._set_archive_mode(window._shell.current_mode)

    filters = FileFilters(window, set(kinds.values()), apply)
    if listing.get("tool") == "zipfile":
        grid = filters.layout()
        grid.addWidget(encoding, grid.rowCount(), 0, 1, 2)
        encoding.currentIndexChanged.connect(apply)
    else:
        encoding.setParent(filters)
        encoding.hide()
    return filters


def unlock_listing(window, path, mime):
    job = {}
    if ask_password(window, job) and window.current_path == path:
        window.clear_content()
        window.show_archive(path, mime, job["password"])


def ask_password(window, job):
    data = window._archive_data
    path = window.current_path
    password, accepted = PromptDialog.get_text(
        window, "Encrypted File", "Archive Password", password=True
    )
    if (
        not accepted
        or not password
        or window._archive_data is not data
        or window.current_path != path
    ):
        return False
    if len(password.encode()) > 1024 or any(char in password for char in "\n\r\0"):
        window.notify("Use a single-line password up to 1,024 bytes.", "failure")
        return False
    job["password"] = password
    return True
