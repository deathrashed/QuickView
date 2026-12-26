#!/usr/bin/env python3
# QuickView — a Quick Look style file previewer for KDE Plasma.
# Copyright (C) 2026 Mustapha Alioglou
#
# This program is free software: you can redistribute it and/or modify it
# under the terms of the GNU General Public License as published by the
# Free Software Foundation, either version 3 of the License, or (at your
# option) any later version. This program is distributed WITHOUT ANY
# WARRANTY; see the LICENSE file, or <https://www.gnu.org/licenses/>.
"""Quick View — a macOS Quick Look style previewer for KDE.

Usage: quickview <file> [file ...]
       quickview --setup        configure file managers and shortcuts
       quickview --settings     open Quick View Settings
       quickview --scratchpad   open or resume your notes
       quickview --daemon       run resident (systemd user service does this)
       quickview --clear-cache  empty the disk preview cache

Keys:
  Space / Esc / Q   close the preview
  Left / Right      previous / next file (the selection if several files
                    were passed, otherwise siblings in the same folder);
                    Up / Down instead when navigation_keys = up-down
  Enter             open the file in its default application

A second invocation while a preview is open is forwarded to the running
instance: same file toggles the window closed (like Quick Look), a
different file switches the preview.
"""

import base64
import collections
import faulthandler
import html
import json
import logging
import logging.handlers
import os
import re
import shutil
import stat
import struct
import subprocess
import sys
import time
from collections import OrderedDict
from string import Template

from qv.app import preview_cache
from qv.preview import layout as preview_layout
from qv.app.media_session import MEDIA_SLOTS as MEDIA_SLOTS, MediaSession
from qv.app.preview_cache import JPEG_MAGIC as JPEG_MAGIC, PNG_MAGIC as PNG_MAGIC, is_cache_blob, png_size
from qv.app.worker_pool import (
    APP_DIR, CHECKOUT, MAX_FRAME_BYTES, SandboxJob, WorkerPool, find_bwrap, sandbox_flags,
    JOB_TIMEOUT_MS as JOB_TIMEOUT_MS, MEDIA_HELPER as MEDIA_HELPER,
    WORKER_HELPER as WORKER_HELPER, WORKER_SPARES as WORKER_SPARES, Worker as Worker,
    build_media_worker_command as build_media_worker_command,
    build_worker_command as build_worker_command,
)
from qv.desktop.dolphin_follow import restore_accessibility
from qv.desktop import config
from qv.artcraft import craft
from qv.artcraft import ui as craft_ui
from qv.ipc import protocol as ipc
from qv.desktop import keycaps, theme
from qv.preview import views
from qv.preview.controls import MatchOverlay, SeekSlider, TitleBar
from qv.preview import navigation, developer, gallery
from qv.preview import plugins
from qv.preview import session
from qv.preview import engines
from qv.documents import extra_formats
from qv.documents import binary_headers, readers, template_packages
from qv.preview import archive_options, cards, file_tools, gauges
from qv.images import tools as image_tools
from qv.media import tools as media_tools
from qv.media import inspector as media_inspector

# What the daemon asks the renderers: which engine the workers will use for
# office documents, for the cache key, and the bounds a workbook is held to.
# Qt image plugins and external parsers remain lazy inside the worker.
from qv.rendering.renderers import (
    SHEET_MAX_CELL_CHARS, SHEET_MAX_COLS, SHEET_MAX_ROWS, SHEET_MAX_SHEETS,
    office_suite,
)

from PySide6.QtCore import (
    Qt, QUrl, QEvent, QPoint, QRect, QSize, QObject, QFileSystemWatcher,
    QThreadPool, QTimer, QFileInfo, QMimeDatabase, QStandardPaths, QSignalBlocker, Signal,
)
from PySide6.QtGui import (
    QFont, QGuiApplication, QIcon, QImage, QKeySequence, QRegion,
    QPainter, QPixmap, QShortcut, QColor, QDesktopServices,
    QTextCharFormat, QTextCursor,
)
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (
    QAbstractButton, QAbstractItemView, QApplication, QCheckBox, QFileIconProvider, QFrame, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMenu, QPlainTextEdit, QPushButton,
    QScrollArea, QSizePolicy, QSlider, QStackedLayout, QStyle,
    QTableWidget, QTableWidgetItem,
    QTabWidget, QTreeWidget, QTreeWidgetItem, QTreeWidgetItemIterator, QVBoxLayout, QWidget,
    QGraphicsDropShadowEffect, QListWidget, QListWidgetItem, QStackedWidget,
)

SOCKET_PATH = ipc.socket_path()

# Listed by container, not by application: a preview of any of these is a
# listing of what is inside, never an extraction.
ARCHIVE_MIMES = (
    "application/zip", "application/vnd.rar", "application/x-7z-compressed",
    "application/x-compressed-tar", "application/x-tar", "application/gzip",
    "application/x-xz-compressed-tar", "application/x-bzip-compressed-tar",
    "application/vnd.debian.binary-package", "application/x-cd-image",
)
ARCHIVE_EXTENSIONS = {".zipx", ".zip", ".rar", ".7z", ".tar", ".tgz", ".txz", ".tbz2",
                      ".xpi", ".oex", ".crx", ".safarixtz", ".wacz", ".cpio", ".a", ".ar", ".z", ".cab",
                      ".tbz", ".gz", ".bz2", ".xz", ".jar", ".war", ".apk", ".aab", ".ipa"}
# OOXML and ODF documents: zip containers full of XML. Shown as pages —
# laid out by LibreOffice in the jail when the system has it, and otherwise
# with the standard library alone. A slide deck is absolutely positioned
# graphics that only an office suite can lay out, so without one it shows
# the thumbnail the deck embeds, with its text a button away.
OFFICE_MIMES = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.oasis.opendocument.text",
    "application/vnd.oasis.opendocument.spreadsheet",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/vnd.openxmlformats-officedocument.presentationml.slideshow",
    "application/vnd.oasis.opendocument.presentation",
)
# Legacy binary readers run only when an external reader is enabled.
LEGACY_READERS = {".doc": "catdoc", ".xls": "xls2csv", ".xlt": "xls2csv", ".ppt": "catppt",
                  ".pot": "catppt", ".pps": "catppt"}
SLIDE_EXTENSIONS = {".ppt", ".pptx", ".ppsx", ".pot", ".pps", ".deckcraft", ".odp",
                    ".pptm", ".ppsm", ".potx", ".potm"}
SUITE_ONLY_MIMES = (
    "application/msword",
    "application/vnd.ms-excel",
    "application/vnd.ms-powerpoint",
    "application/rtf",
    "text/rtf",
)

# Markdown gets both views: rendered pages (Qt's own Markdown parser, run
# in the jail like every other one) and the highlighted source, with the
# titlebar button flipping between them the way it does for HTML.
MARKDOWN_MIMES = ("text/markdown", "text/x-markdown")
JSON_TREE_MAX_NODES = 20000  # renderers.JSON_MAX_NODES; not imported here
JSON_EXTENSIONS = {".json", ".jsonl", ".ndjson", ".json5", ".jsonc", ".geojson", ".har", ".webmanifest", ".topojson", ".xcstrings"}
DELIMITED_EXTENSIONS = {".csv", ".tsv", ".tab", ".psv", ".ssv"}
DELIMITED_MIMES = ("text/csv", "text/tab-separated-values")
MARKDOWN_EXTENSIONS = {".md", ".markdown", ".mdown", ".mkd", ".mkdn",
                       ".rmd", ".qmd", ".mdx", ".mdc", ".apib"}

# Spreadsheets take a different route from the rest of OFFICE_MIMES: a
# workbook is a grid, so it gets a real table with a tab per sheet instead of
# being poured into page images. A file that will not parse as one falls back
# to the office page view, which is why these stay in OFFICE_MIMES too.
SPREADSHEET_MIMES = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.ms-excel.sheet.macroEnabled.12",
    "application/vnd.oasis.opendocument.spreadsheet",
)
SPREADSHEET_EXTENSIONS = {".xlsx", ".xlsm", ".xltx", ".xltm", ".ods", ".xlsb"}
# Legacy workbooks require a converter or a text-only reader.
LEGACY_SPREADSHEET_MIMES = ("application/vnd.ms-excel",)

# A book is a zip of XHTML with a reading order, which the office page
# pipeline can lay out — see renderers.epub_pages. What it gets on top of a
# document is a table of contents, and the sidebar that lists it.
EPUB_MIMES = ("application/epub+zip",)
EPUB_EXTENSIONS = {".epub", ".ibooks"}
# The chapter sidebar, in pixels. The panel grows by this much when the
# sidebar opens rather than squeezing the pages, which are already rendered
# at a fixed width and would only start scrolling sideways.
TOC_WIDTH = 260

# Painting formats Qt cannot read, which renderers.decode_image falls back
# to its own readers for once Qt reports no handler — see _decode_native.
# The extensions are listed because their MIME types are not all image/*
# (a .kra is application/x-krita, a .psb is usually nothing at all), so
# without this they would land on the metadata card rather than in the
# branch that can read them.
DESIGN_PACKAGES = {".sketch", ".procreate", ".dwf", ".dwfx"}
EMBEDDED_PREVIEWS = DESIGN_PACKAGES | {".dwg", ".x3f"}
LAYERED_EXTENSIONS = {".psd", ".psb", ".kra", ".ora", ".qoi"} | EMBEDDED_PREVIEWS
AI_EXTENSIONS = {".ai"}

TEXT_EXTENSIONS = {
    ".txt", ".md", ".rst", ".log", ".ini", ".cfg", ".conf", ".toml",
    ".yaml", ".yml", ".json", ".xml", ".html", ".htm", ".css", ".js",
    ".ts", ".py", ".r", ".sh", ".bash", ".zsh", ".c", ".h", ".cpp",
    ".hpp", ".rs", ".go", ".java", ".kt", ".rb", ".pl", ".lua", ".sql",
    ".csv", ".tsv", ".tex", ".bib", ".desktop", ".service", ".env",
    ".jsonc", ".json5", ".properties", ".profile", ".swift", ".m", ".mm",
    ".cc", ".cxx", ".hh", ".cs", ".kts", ".pyi", ".pyw", ".rake", ".gemspec",
    ".mjs", ".cjs", ".jsx", ".tsx", ".cts", ".php", ".ksh", ".fish", ".command",
    ".scss", ".sass", ".less", ".mk", ".make", ".dockerfile", ".cmake",
    ".gitignore", ".editorconfig", ".gitattributes", ".xcconfig",
    ".strings", ".crash", ".diff", ".patch",
    ".tfvars", ".hcl", ".tf", ".csproj", ".opml", ".otio", ".code-workspace",
    ".glsl", ".metal", ".svelte", ".zig", ".nix", ".proto", ".graphql", ".scad",
}


DOLPHIN_HELPER = os.path.join(APP_DIR, "desktop/dolphin_follow.py")
CACHE_DIR = os.path.join(
    os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")),
    "quickview", "previews",
)
# Every cache key carries this. Entries are keyed on the source file's
# path, mtime, size and the box it was fitted to — nothing about *how* it
# was rendered — so without a version, changing a renderer would leave the
# old output being served for ever. Bump it whenever a change alters the
# bytes a preview produces. This replaces bumping variant strings by hand,
# which is what the PDF path's "v2" used to be.
CACHE_VERSION = 3

DATA_DIR = os.path.join(
    os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share")),
    "quickview",
)
LOG_FILE = os.path.join(DATA_DIR, "quickview.log")
LOG_MAX_BYTES = 5 * 1024 * 1024

# Playback speeds offered by the speed button, slowest first. The worker
# clamps whatever it is sent; this is only the menu.
PLAYBACK_RATES = (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0)
# Leave room for the widest speed label, 0.25×.
MEDIA_BUTTON_W = 68
MEDIA_BUTTON_H = 28
# The worker caps frames too, but it is the untrusted side of the socket:
# 512 screen-sized pixmaps is gigabytes of daemon memory, so the frames a
# preview will actually hold are bounded here as well.
# Formats show_file() treats as animations by default: a still WebP would
# otherwise pay a decode round trip to learn it has one frame.
ANIM_MIMES = ("image/gif", "image/apng")
ANIM_MAX_FRAMES = 512
ANIM_MAX_PIXMAP_BYTES = 256 * 1024 * 1024

log = logging.getLogger("quickview")


def setup_logging():
    os.makedirs(DATA_DIR, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    file_h = logging.handlers.RotatingFileHandler(
        LOG_FILE, maxBytes=LOG_MAX_BYTES, backupCount=1
    )
    file_h.setFormatter(fmt)
    err_h = logging.StreamHandler()
    err_h.setFormatter(fmt)
    log.addHandler(file_h)
    log.addHandler(err_h)
    # Native crashes (a segfault inside a Qt decoder, etc.) can't be caught
    # by Python's exception machinery — faulthandler dumps a traceback to
    # crash.log on SIGSEGV/SIGABRT/SIGBUS/SIGFPE/SIGILL before exiting.
    crash_fh = open(os.path.join(DATA_DIR, "crash.log"), "a")
    faulthandler.enable(file=crash_fh, all_threads=True)
    sys.excepthook = lambda *exc: log.critical(
        "unhandled exception", exc_info=exc
    )


# The panel's own stylesheet. A Template rather than a literal so both
# themes can fill it — see theme.py for the tokens.
PANEL_STYLE = Template("""
        #panel {
            background-color: $bg;
            border-radius: $radius_panel;
            border: 1px solid $border;
        }
        #titleLabel {
            color: $text; font-size: 13px; font-weight: 600;
        }
        #closeBtn {
            background-color: $close_bg; color: $text_soft;
            border: none; border-radius: $radius_close;
            font-size: 11px; font-weight: bold;
        }
        #closeBtn:hover {
            background-color: $close_hover; color: $close_hover_text;
        }
        #openBtn {
            background-color: $btn; color: $text;
            border: 1px solid transparent; border-radius: $radius_btn; padding: 3px 13px;
            font-size: 12px;
        }
        #openBtn:hover { background-color: $btn_hover; }
        /* A button nobody named still belongs to the panel, not the desktop theme. */
        QPushButton {
            background-color: $btn; color: $text;
            border: 1px solid transparent; border-radius: $radius_btn; padding: 3px 8px;
            font-size: 12px;
        }
        QPushButton:hover { background-color: $btn_hover; }
        QPushButton:disabled { color: $text_faint; }
        QPushButton:focus { border: 1px solid $ring; }
        /* No dropdown arrow on the speed button: the label already says
           what it is set to, and the arrow only steals room from it. */
        #openBtn::menu-indicator { image: none; width: 0; }
        #tocBtn {
            background-color: $btn; color: $text_soft;
            border: 1px solid transparent; border-radius: $radius_btn;
            font-size: 12px; font-weight: bold;
        }
        #tocBtn[flat="true"] { background-color: transparent; }
        #tocBtn:hover { background-color: $btn_hover; }
        #tocBtn:checked, #tocBtn:pressed { background-color: $sel_tree; color: $sel_text; }
        #closeBtn:focus, #openBtn:focus, #tocBtn:focus { border: 1px solid $ring; }
        /* The speed menu is a popup window, so it takes the desktop
           theme rather than the panel unless it is styled here. */
        QMenu {
            background-color: $surface; color: $text;
            border: 1px solid $border; border-radius: 10px;
            padding: 6px;
        }
        QMenu::item { padding: 6px 28px 6px 10px; border-radius: 6px; }
        QMenu::item:selected { background-color: $tint; color: $text_bright; }
        QMenu::indicator { width: 12px; height: 12px; left: 6px; }
        QMenu::separator {
            height: 1px; background: $border; margin: 4px 8px;
        }
        QTabWidget::pane { border: none; border-top: 1px solid $line; }
        QTabBar::tab {
            background: $bg_alt; color: $tab_text; padding: 6px 14px 4px;
            border: none; border-bottom: 2px solid transparent;
        }
        QTabBar::tab:hover { background: $surface; color: $text; }
        QTabBar::tab:selected { background: $tab_sel; color: $tab_sel_text; border-bottom-color: $ring; }
        QTabBar::tab:disabled { color: $text_muted; }
        QTabBar::tab:focus { border-bottom-color: $text_dim; }
        QSpinBox { background: $btn; color: $text; border: 1px solid $line; padding: 4px; }
        QTextBrowser { background: $bg; color: $text; border: none; padding: 10px; }
        QPlainTextEdit {
            background-color: $bg; color: $text_dim;
            border: none; padding: 8px 14px;
            font-family: monospace;
        }
        QLabel { color: $text_dim; }
        QDialog { background: $bg; color: $text; }
        QDialog QLineEdit, QDialog QComboBox, QDialog QPushButton {
            background: $btn; color: $text; border: 1px solid $line;
            border-radius: $radius_btn; padding: 5px 9px;
        }
        QDialog QPushButton:hover, QDialog QComboBox:hover { background: $btn_hover; }
        QDialog QPushButton:focus, QDialog QLineEdit:focus, QDialog QComboBox:focus { border-color: $text_dim; }
        QDialog QPushButton#saveCopies:enabled { background: $active; color: $on_active; }
        QDialog QPushButton:disabled { color: $text_faint; }
        QDialog QListWidget::item { padding: 5px 9px; }
""" + keycaps.STYLE + theme.DESTRUCTIVE + theme.SCROLLBARS.template + """
        QHeaderView { background-color: $bg; border: none; }
        QHeaderView::section {
            background-color: $bg; color: $text_faint; border: none;
            border-bottom: 1px solid $line; padding: 5px 8px;
            font-size: 11px; font-weight: 600;
        }
        QHeaderView::section:hover { background: $surface; color: $text; }
        QHeaderView::up-arrow { image: url("@sort@/chevron-up.svg"); width: 14px; height: 14px; }
        QHeaderView::down-arrow { image: url("@sort@/chevron-down.svg"); width: 14px; height: 14px; }
        QTableCornerButton::section { background: $bg; border: none; border-bottom: 1px solid $line; }
        QTableView[showGrid="false"]::item { border: none; border-bottom: 1px solid $line; }
        QTableView::item:hover:!selected { background: $tree_hover; color: $text; }
        QTableView::item:selected { background: $sel_table; color: $sel_text; }
        QTreeView, QListView, QTableView {
            background-color: $bg; color: $tree_text; border: none;
            outline: none; font-size: 12px;
        }
        QTreeView::item { padding: 3px 2px; }
        QTreeView::item:hover, QListView::item:hover {
            background-color: $tree_hover;
        }
        QTreeView::item:selected, QListView::item:selected {
            background-color: $sel_tree; color: $sel_text;
        }
        QToolTip {
            background-color: $surface; color: $text;
            border: 1px solid $border; padding: 4px 6px;
        }
        QSlider::groove:horizontal {
            height: 4px; background: $slider_groove; border-radius: 2px;
        }
        QSlider::sub-page:horizontal { background: $ring; border-radius: 2px; }
        QSlider::handle:horizontal {
            width: 10px; margin: -4px 0; border-radius: 6px;
            background: $slider_handle; border: 1px solid $bg;
        }
        QSlider::handle:horizontal:hover { background: $active; border-color: $on_active; }
        QSlider::handle:horizontal:focus { background: $bg; border: 2px solid $text_bright; width: 8px; }
        QSlider::sub-page:horizontal:disabled { background: $slider_groove; }
        QSlider::handle:horizontal:disabled { background: $scroll_handle; border-color: $bg; }
    """.replace("@sort@", (theme.ARTWORK / "qtshadcn").as_posix()))


def image_from_raw(data: bytes, header: dict) -> QImage:
    """Rebuild a QImage from the worker's raw ARGB32 frame.

    The geometry is worker-supplied, and the worker is the process that
    just parsed a hostile file, so it is checked against the buffer before
    Qt is pointed at it: an overlarge stride or a short frame would have
    QImage read past the end of the allocation. Returns a null QImage when
    anything does not line up, which the caller already treats as a failed
    render.
    """
    try:
        w = int(header.get("w", 0))
        h = int(header.get("h", 0))
        stride = int(header.get("stride", 0))
    except (TypeError, ValueError):
        return QImage()
    if header.get("fmt") != "argb32":
        return QImage()
    if w <= 0 or h <= 0 or stride < w * 4:
        return QImage()
    if len(data) < stride * h:
        return QImage()
    # .copy() because the QImage above only borrows `data`, which is a
    # Python object free to be collected the moment this returns.
    return QImage(data, w, h, stride, QImage.Format.Format_ARGB32).copy()


# Decoded pixmaps stay in QuickView._mem_cache. Disk operations use the
# current runtime limits, which can change while the window is open.
def cache_key(
    path: str, st: os.stat_result, max_w: int, max_h: int, variant: str = ""
) -> str:
    return preview_cache.cache_key(path, st, max_w, max_h, variant, version=CACHE_VERSION)


def cache_read_head(key: str, n: int = 24) -> bytes | None:
    """The first n bytes of a cached file — enough for a PNG's IHDR."""
    return cache_read(key, n)


def cache_read(key: str, head: int | None = None) -> bytes | None:
    return preview_cache.read(CACHE_DIR, key, min(MAX_FRAME_BYTES, CACHE_CAP_BYTES), head)


def cache_remove(key: str):
    preview_cache.remove(CACHE_DIR, key)


def apply_settings(values):
    global SETTINGS, TEXT_PREVIEW_LIMIT, PDF_MAX_PAGES, OFFICE_ENGINE, BOOK_THEME, CODE_STYLE
    global CACHE_CAP_BYTES, MEM_CACHE_BYTES, _PRUNE_EVERY_BYTES, _unpruned_bytes
    SETTINGS = values = config.runtime_settings(values)
    log.disabled = values["privacy_mode"] == "on"
    views.SIDE_WIDTH = values["sidebar_width"]
    TEXT_PREVIEW_LIMIT = values["text_limit_kb"] * 1024
    PDF_MAX_PAGES = values["pdf_max_pages"]
    OFFICE_ENGINE = values["office_engine"]
    BOOK_THEME = values["book_theme"]
    CODE_STYLE = values["code_style"]
    CACHE_CAP_BYTES = values["disk_cache_mb"] * 1024 * 1024
    MEM_CACHE_BYTES = values["memory_cache_mb"] * 1024 * 1024
    if values["preview_cache"] == "off":
        CACHE_CAP_BYTES = MEM_CACHE_BYTES = 0
    # Prune on the first write, then amortize directory scans over new bytes.
    _PRUNE_EVERY_BYTES = CACHE_CAP_BYTES // 8
    _unpruned_bytes = _PRUNE_EVERY_BYTES
    log.setLevel(values["log_level"].upper())


apply_settings(config.load())


def cache_write(key: str, png: bytes):
    global _unpruned_bytes
    if not preview_cache.write(CACHE_DIR, key, png, min(CACHE_CAP_BYTES, MAX_FRAME_BYTES)):
        return
    _unpruned_bytes += len(png)
    # Reset the counter only after a successful prune — zeroing it before a
    # prune that fails would suppress the next attempt until another
    # _PRUNE_EVERY_BYTES of writes accumulates, leaving an over-cap cache
    # in place for hours on a cache-hit-heavy workload.
    if _unpruned_bytes >= _PRUNE_EVERY_BYTES and prune_cache():
        _unpruned_bytes = 0


def prune_cache() -> bool:
    return preview_cache.prune(CACHE_DIR, CACHE_CAP_BYTES)


def clear_cache():
    preview_cache.clear(CACHE_DIR)


class FileReader(QObject):
    """Reads a bounded slice of a file on a pool thread.

    Only used for the text preview, which parses nothing — but a file on a
    stalled network mount blocks just as hard as a hostile parser, and the
    daemon's socket has to keep answering.

    Deliberately not a QRunnable: the pool touches a runnable again *after*
    run() returns (to check autoDelete), so a reader whose last reference
    was dropped by the daemon in the meantime would be a use-after-free.
    Handing the pool a bound method instead leaves the lifetime to Python —
    the pool's own wrapper holds this object until run() has finished.
    """

    done = Signal(bytes, str)

    def __init__(self, path: str, limit: int):
        super().__init__()
        self._path = path
        self._limit = limit

    def run(self):
        try:
            with open(self._path, "rb") as fh:
                self.done.emit(fh.read(self._limit), "")
        except OSError as exc:
            self.done.emit(b"", str(exc))


FOLDER_AGE_BANDS = ("Last 24 Hours", "1–7 Days", "7–30 Days", "Over 30 Days")


class FolderScanner(QObject):
    """Totals for a folder tree, on a pool thread.

    A directory walk parses nothing, but a big tree (or a stalled mount)
    takes seconds, and the listing is on screen long before then: this
    fills in the size and the breakdown when it is done. It stops at a
    budget of entries and time, and says so, rather than walking a whole
    disk because someone pressed Space on /.
    """

    done = Signal(dict)
    MAX_ENTRIES = 60000
    MAX_SECONDS = 2.5

    def __init__(self, path: str):
        super().__init__()
        self._path = path
        self.show_hidden = SETTINGS["show_hidden"] == "on"
        self.cancelled = False

    def run(self):
        import heapq
        import time

        start = time.monotonic()
        total = files = folders = seen = 0
        by_cat = {}
        nested_types = {}
        extensions = {}
        ranked = []
        source_ranked = []
        now = time.time()
        ages = [0, 0, 0, 0]
        age_sizes = [0, 0, 0, 0]
        activity = [0] * 84  # files changed on each of the last 84 days, today first
        changed = [0] * 84  # and their bytes
        empty = allocated = 0
        unreadable, broken = 0, []
        complete = True
        sizes = {}
        project = {}
        levels = {}
        folder_totals = {self._path: [0, 0, 0, set()]}
        file_facets = {}
        stack = [(self._path, None, None, ())]
        while stack and not self.cancelled:
            folder, top, group, parents = stack.pop()
            try:
                it = os.scandir(folder)
            except OSError:
                unreadable += 1
                complete = False
                continue
            with it:
                for entry in it:
                    if self.cancelled:
                        return
                    if not self.show_hidden and entry.name.startswith("."):
                        continue  # the listing leaves them out too
                    seen += 1
                    if seen > self.MAX_ENTRIES or (
                        seen % 512 == 0
                        and time.monotonic() - start > self.MAX_SECONDS
                    ):
                        complete = False
                        stack = []
                        break
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            folders += 1
                            folder_totals[entry.path] = [0, 0, 0, set()]
                            stack.append((entry.path, top or entry.name,
                                          group or extra_formats.PROJECT_DIRS.get(entry.name),
                                          parents + (entry.name,) if len(parents) < 6 else parents))
                            continue
                        if entry.is_symlink() and not os.path.exists(entry.path):
                            broken.append(entry.path)  # missing target, or a loop
                        if not entry.is_file(follow_symlinks=False):
                            continue
                        st = entry.stat(follow_symlinks=False)
                    except OSError:
                        complete = False
                        continue
                    files += 1
                    total += st.st_size
                    allocated += st.st_blocks * 512
                    empty += st.st_size == 0
                    days = (now - st.st_mtime) / 86400
                    band = 0 if days < 1 else 1 if days < 7 else 2 if days < 30 else 3
                    ages[band] += 1
                    if 0 <= days < len(activity):
                        activity[int(days)] += 1
                        changed[int(days)] += st.st_size
                    age_sizes[band] += st.st_size
                    if group:
                        project[group] = project.get(group, 0) + st.st_size
                    suffix = os.path.splitext(entry.name)[1].casefold() or "No Extension"
                    size, count = extensions.get(suffix, (0, 0))
                    extensions[suffix] = (size + st.st_size, count + 1)
                    key = top or entry.name
                    sizes[key] = sizes.get(key, 0) + st.st_size
                    parts = parents + (entry.name,)
                    for depth in range(1, min(6, len(parts))):
                        children = levels.setdefault(parts[:depth], {})
                        name = parts[depth]
                        children[name] = children.get(name, 0) + st.st_size
                    cat = views.category_of(entry.name)
                    if cat == "Other":
                        cat = views.category_of(entry.name, _guess_mime(entry.name))
                    facet = FOLDER_AGE_BANDS[band], cat
                    file_facets[entry.path] = facet
                    tally = folder_totals[folder]
                    tally[0] += st.st_size
                    tally[1] += 1
                    tally[3].add(facet)
                    if top:
                        nested_types.setdefault(top, set()).add(cat)
                    size, count = by_cat.get(cat, (0, 0))
                    by_cat[cat] = (size + st.st_size, count + 1)
                    for heap in ((ranked,) if group else (ranked, source_ranked)):
                        push = heapq.heappush if len(heap) < 5 else heapq.heappushpop
                        push(heap, (st.st_size, entry.path))
        if self.cancelled:
            return

        for folder, (size, count, subfolders, facets) in reversed(folder_totals.items()):
            if folder != self._path:
                parent = folder_totals[os.path.dirname(folder)]
                parent[0] += size
                parent[1] += count
                parent[2] += subfolders + 1
                parent[3].update(facets)

        self.done.emit({
            "path": self._path, "total": total, "files": files,
            "nested_types": nested_types,
            "folders": folders, "complete": complete, "by_cat": by_cat, "sizes": sizes, "levels": levels,
            "extensions": extensions, "project": project,
            "largest": sorted(ranked, reverse=True),
            "source_rankings": {"largest": sorted(source_ranked, reverse=True)},
            "unreadable": unreadable, "broken_links": len(broken), "broken": broken[:5],
            "allocated": allocated, "empty": empty, "ages": ages, "age_sizes": age_sizes, "activity": activity, "changed": changed,
            "folder_totals": folder_totals, "file_facets": file_facets,
        })


_MIME_BY_EXT = QMimeDatabase()


def _siblings(path):
    """One order for local arrows, image prefetch and the filmstrip."""
    from qv.desktop.dolphin_follow import siblings
    return siblings(path, SETTINGS["show_hidden"] == "on")


def _guess_mime(name: str) -> str:
    """A mime type from the name alone — no read of the file's contents."""
    return _MIME_BY_EXT.mimeTypeForFile(
        name, QMimeDatabase.MatchMode.MatchExtension).name()


def friendly_time(ts: float) -> str:
    import datetime as _dt

    when = _dt.datetime.fromtimestamp(ts)
    now = _dt.datetime.now()
    clock = when.strftime("%-I:%M %p")
    if when.date() == now.date():
        return f"Today, {clock}"
    if (now.date() - when.date()).days == 1:
        return f"Yesterday, {clock}"
    if when.year == now.year:
        return when.strftime("%b %-d, ") + clock
    return when.strftime("%b %-d, %Y")


class PreviewRequest:
    """One replaceable worker stream, independent of widget swaps."""

    def __init__(self, window, *, optional=False):
        self.window = window
        self.optional = optional
        self.current = None
        self._discard = None

    def _release(self):
        self.current = None
        self._discard = None

    def cancel(self):
        task = self.current
        if task is not None:
            self._discard()
            self._release()
            task.cancel()

    def start_image(self, path, request, cache_key, on_image, on_failure):
        """Show raw pixels immediately, then let only the cache outlive the view."""
        frames = 0
        blob = None

        def frame(data):
            nonlocal frames, blob, on_image, on_failure
            frames += 1
            if frames == 2:
                blob = data
            if frames != 1:
                return
            header = self.current.header
            image = image_from_raw(data, header)
            if image.isNull():
                return  # done reports the failure
            # Painting can clear the panel or start a replacement request.
            log.debug("rendered: %s", path)
            display = on_image
            on_image = on_failure = None
            self._release()
            display(image, header.get("orig"))

        def done(ok, error):
            if on_failure is not None:
                log.warning("render failed: %s (%s)", path, error[:500])
                on_failure()
            elif cache_key is not None:
                # Even a truncated stream can have a valid image signature.
                if ok and blob and is_cache_blob(blob):
                    cache_write(cache_key, blob)
                else:
                    log.warning("not cached: %s (ok=%s frames=%d error=%s)",
                                path, ok, frames, error[:200])

        self.start(path, request, frame, done)

    def start(self, path, request, on_frame, on_done=None):
        self.cancel()

        def discard():
            nonlocal on_frame, on_done
            on_frame = on_done = None

        def relevant():
            return not self.optional or path == self.window.current_path

        def frame(data):
            if on_frame is not None and relevant():
                on_frame(data)

        def done(ok, error):
            if self._discard is discard:
                self._release()
                if not ok and not self.optional and not request.get("hover"):
                    self.window._preview_error = str(error)[:500]
            callback = on_done
            discard()
            if callback is not None and relevant():
                callback(ok, error)

        self._discard = discard
        self.current = SandboxJob(self.window.pool, path, request, frame, done, self.window)


human_size = views.human_size


class QuickView(QWidget):
    def __init__(self, primary=None):
        super().__init__()
        self._primary = primary
        self._windows = primary._windows if primary else set()
        self._history = primary._history if primary else []
        self._live = session.LivePreview(self)
        self._editor = None
        self._scratch_path = None
        self._snapshot = None
        self._presentation = False
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Dialog
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("Quick View")

        # Resolved first: the titlebar's layout and every stylesheet below
        # read from it. QApplication.palette() is the running desktop's,
        # which is what "breeze" follows — so this has to happen after the
        # application exists, not at import time with the rest of SETTINGS.
        self._applied_settings = SETTINGS
        self.theme_name = SETTINGS["panel_theme"]
        self._system_icons = primary._system_icons if primary else QIcon.themeName()
        # kdeglobals stands in for the desktop only when no platform theme
        # gave Qt a palette; otherwise it would override Kvantum or qt6ct.
        self._read_kdeglobals = (self.theme_name == "breeze"
                                 and not theme.qt_follows_desktop())
        self._resolve_theme()
        self.mime_db = QMimeDatabase()
        self.icon_provider = QFileIconProvider()
        self.current_path = None
        self._positions = {}
        self.selection = []
        self.sel_index = 0
        self.anim_timer = None
        self.media = None
        self._mem_cache = primary._mem_cache if primary else OrderedDict()
        self.pool = primary.pool if primary else WorkerPool()
        self._action_job = None
        self.render_request = PreviewRequest(self)
        self._prefetch_job = None
        self._prefetch_queue = []  # (path, key, max_w, max_h)
        self._pdf_gen = None  # token invalidating in-flight page appends
        self._pdf_labels = []  # one placeholder per page of the open PDF
        self._pdf_overlays = []  # a MatchOverlay per page, for find results
        self._find_bar = None    # the Ctrl+F row, while the preview has one
        self._find_scroll = None  # the page column's QScrollArea, 
        self._find_path = None   # the document find is currently bound to
        self._find_op = None     # which search op that document needs
        self._find_hits = []     # page rectangles
        self._find_of = None     # the query _find_hits belongs to
        self._find_capped = False  # there were more hits than are kept
        self._find_loose = False  # hits came from the spaces-ignored pass
        self._find_at = -1       # index into _find_hits
        self._find_page_w = 0    # pixel width the hits were computed for
        self._page_scale = 1.0   # device pixel ratio the page images are for
        self._find_request = PreviewRequest(self, optional=True)
        self._text_readers = set()  # readers still on a pool thread
        self._source_kinds = set()
        self._showing_source = False
        self._unreadable = False  # a file of a known type that would not open
        self._office_text = False   # office mode: thumbnail vs. extracted text
        self._office_doc = None     # (path, thumbnail, text) for this preview
        self._toc_entries = []   # chapters/bookmarks of the open document
        self._toc_sidebar = None  # the tree widget, while one is showing
        self._toc_body = None     # layout it lives in, for a late arrival
        self._toc_open = False    # sidebar shown? remembered across files
        self._toc_request = PreviewRequest(self, optional=True)
        self._page_scroll = None  # the page column, for scroll-to-page
        self._page_size = None    # panel size without the sidebar
        self._web_profile = None  # lazy; one hardened profile for all pages
        self.current_kind = None  # which viewer is showing (see classify)
        self._outcome = engines.PreviewOutcome()
        self._member_of = {}      # extracted path -> (archive, member, siblings)
        self._member_dir = None   # private tmpfs dir holding those copies
        self._kept_members = set()
        self._archive_tree = None  # the listing, while an archive shows
        self._archive_return = None  # (archive path, member) to go back to
        self._word_wrap = SETTINGS["code_wrap"] == "on"
        self._side_open = SETTINGS["inspector_open"] == "on"
        self._panel_sizes = {}
        self._side_widths = {}
        self._focus_mode = False
        self._preferred_view = None
        self._folder_mode = SETTINGS["folder_mode"].title()
        self._folder_zoom = SETTINGS["folder_zoom"]
        self._folder_back = []  # folders opened on the way to this preview
        self._folder_select = None
        self._folder_view = None  # the grid/list, while a folder shows
        self._folder_scan = None  # FolderScanner in flight
        self._thumb_job = None    # folder thumbnails in flight
        self._probe_request = PreviewRequest(self, optional=True)
        self._code_view = None
        self._shell = None        # views.Shell of the current rich view
        self._lock_panel_size = False  # keep current panel size across navigation/mode switches
        self._toc_in_shell = False  # contents live in the shell's sidebar

        self.panel = QFrame(self)
        self.panel.setObjectName("panel")
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(40)
        shadow.setOffset(0, 8)
        shadow.setColor(QColor(0, 0, 0, 160))
        self.panel.setGraphicsEffect(shadow)

        # Room left around the panel for the drop shadow; the panel is
        # placed inside the overlay by _place_panel(), not by a layout.
        self._margins = (24, 24, 24, 32)  # left, top, right, bottom
        self._panel_size = QSize(520 + 48, 320 + 56 + 40)
        self._fullscreen = False
        self._panel_pos = None  # None = centred; a point once dragged
        self._overlay_handle = None
        self._overlay_screen = None
        self._overlay_fit_timer = QTimer(self)
        self._overlay_fit_timer.setSingleShot(True)
        self._overlay_fit_timer.timeout.connect(self._fit_after_screen_change)
        self._placement_pending = False
        self._placement_generation = 0
        self._placement_frame_generation = None
        self._placement_finish_generation = None
        self._pending_preview = None
        self._pending_options = {}
        self._placement_frame_timer = QTimer(self)
        self._placement_frame_timer.setSingleShot(True)
        self._placement_frame_timer.timeout.connect(self._request_placement_frame)
        self._placement_finish_timer = QTimer(self)
        self._placement_finish_timer.setSingleShot(True)
        self._placement_finish_timer.timeout.connect(self._finish_placement)
        self._placement_fallback_timer = QTimer(self)
        self._placement_fallback_timer.setSingleShot(True)
        self._placement_fallback_timer.timeout.connect(self._reveal_without_ack)

        self.titlebar = TitleBar(self)
        self.toast = views.Toast(self.panel)
        self.content = QStackedLayout()
        self.content.setContentsMargins(0, 0, 0, 0)

        panel_lay = QVBoxLayout(self.panel)
        panel_lay.setContentsMargins(1, 0, 1, 1)
        panel_lay.setSpacing(0)
        panel_lay.addWidget(self.titlebar)
        panel_lay.addLayout(self.content, 1)

        self.grip = preview_layout.PanelGrip(self)
        self._style_panel()

        # Kept in a list because every one of them is a *single* key, and a
        # QShortcut outranks the key events of a focused child widget: with
        # the find field open, typing a space or a "q" would dismiss the
        # preview and the arrows would switch files. _set_nav_shortcuts()
        # turns them off for exactly as long as that field has focus.
        self._has_dolphin = False
        self._told_no_access = False
        self._dolphin = None
        self._dolphin_active = False
        self._pending_arrows = None
        self._blur_timer = QTimer(self, singleShot=True, interval=250)
        self._blur_timer.timeout.connect(self._check_focus)
        self._vertical_keys = [
            QShortcut(QKeySequence(key), self, activated=lambda d=delta: self.step_sibling(d, vertical=True))
            for key, delta in ((Qt.Key_Up, -1), (Qt.Key_Down, 1))
        ]
        self._keys = {
            key: QShortcut(QKeySequence(SETTINGS[key]), self, activated=callback)
            for key, callback in (
                ("find_key", self.open_find), ("fullscreen_key", self.toggle_fullscreen),
                ("source_key", self._toggle_source_if_any),
                ("scratchpad_key", self.open_scratchpad),
                ("pin_key", lambda: self.set_pinned(not self._pinned)),
            )
        }
        self._nav_shortcuts = [
            QShortcut(QKeySequence(keys), self, activated=fn)
            for keys, fn in (
                (Qt.Key_Space, lambda: self._activate_button_or_preview(Qt.Key_Space)),
                (Qt.Key_Escape, self._escape),
                (Qt.Key_Q, lambda: self.dismiss("q")),
                (Qt.Key_Left, lambda: self.step_sibling(-1)),
                (Qt.Key_Right, lambda: self.step_sibling(+1)),
                (Qt.Key_Return, self._activate_button_or_preview),
                (Qt.Key_Enter, self._activate_button_or_preview),
                (Qt.Key_Backspace, self.go_back),
            )
        ]
        self._page_keys = [sc for sc in self._nav_shortcuts
                           if sc.key() in (QKeySequence(Qt.Key_Left), QKeySequence(Qt.Key_Right))]
        self._goto_key = QShortcut(QKeySequence(config.secondary_key(SETTINGS, "Ctrl+G")), self, activated=lambda: developer.go_to(self))
        self._actions_key = QShortcut(QKeySequence(config.secondary_key(SETTINGS, "Ctrl+K")), self, activated=self.show_actions)
        self._menu_key = QShortcut(QKeySequence(Qt.Key_Menu), self, activated=self.show_options_menu)

        QShortcut(
            QKeySequence(Qt.CTRL | Qt.Key_Q), self,
            activated=self._quit,
        )
        # With a desktop plugin, a scheme change reaches the window as an
        # ApplicationPaletteChange (see event()); only kdeglobals needs a watch.
        self._scheme_watcher = None
        if self._read_kdeglobals:
            self._watch_colour_scheme()

    def _desktop_palette(self):
        palette = QApplication.palette()
        if self._read_kdeglobals:
            palette = theme.desktop_palette(palette)
        return palette

    def _watch_colour_scheme(self):
        # Watch the directory too: KDE commonly replaces kdeglobals with a
        # rename, which removes a watch on the old file's inode.
        self._scheme_path = theme.kdeglobals_path()
        self._scheme_watcher = QFileSystemWatcher(self)
        self._scheme_timer = QTimer(self)
        self._scheme_timer.setSingleShot(True)
        self._scheme_timer.setInterval(100)
        self._scheme_timer.timeout.connect(self._scheme_file_settled)
        self._scheme_watcher.fileChanged.connect(self._schedule_theme_refresh)
        self._scheme_watcher.directoryChanged.connect(self._schedule_theme_refresh)
        self._watch_scheme_paths()
        self._scheme_sig = self._scheme_stat()
        self._refresh_theme()

    def _watch_scheme_paths(self):
        # Re-added after kdeglobals is replaced, since the watch went with
        # the old file. Called only when the file moved, not per preview, so
        # a watch the system refuses is not retried on every Space.
        watched = self._scheme_watcher.files() + self._scheme_watcher.directories()
        for path in (os.path.dirname(self._scheme_path), self._scheme_path):
            if os.path.exists(path) and path not in watched:
                self._scheme_watcher.addPath(path)

    def _schedule_theme_refresh(self, _path):
        # Not restarted while pending: another app saving in ~/.config more
        # often than every 100 ms would otherwise hold the refresh off.
        if not self._scheme_timer.isActive():
            self._scheme_timer.start()

    def _scheme_stat(self):
        try:
            st = os.stat(self._scheme_path)
        except OSError:
            return None
        return (st.st_ino, st.st_mtime_ns, st.st_size)

    def _scheme_file_settled(self):
        # The directory watch fires whenever any app saves its settings in
        # ~/.config. Re-read kdeglobals only when it is the file that moved:
        # a replacement changes the inode, an edit the mtime or size. Only
        # this path checks; a palette change or a new preview still refreshes.
        sig = self._scheme_stat()
        if sig == self._scheme_sig:
            return
        self._scheme_sig = sig
        self._watch_scheme_paths()
        self._refresh_theme()

    def _set_theme_style(self, widget, template):
        # Retain the template on the widget so open previews can be repainted
        # without replacing content or losing the selection/scroll position.
        views.set_theme_style(widget, template, self.theme)

    def _refresh_theme(self):
        if self.theme_name != "breeze":
            return
        previous = self.theme
        self._resolve_theme()
        values = self.theme
        if values == previous:
            return
        self.titlebar.place_controls()
        self._style_panel()
        for widget in self.findChildren(QWidget):
            if isinstance(widget, views.SectionTabs):
                widget.refresh_icon(values)
            elif isinstance(widget, views.ThemedDialog):
                widget.apply_theme(values)
            elif isinstance(widget, views.Shell):
                widget.theme = values
                widget.setStyleSheet(theme.interface_style(views.STYLE.substitute(values), SETTINGS))
            template = widget.property("quickviewThemeStyle")
            if template:
                widget.setStyleSheet(Template(template).substitute(values))
        if self._toc_sidebar is not None:
            tree = self._toc_sidebar.findChild(QTreeWidget)
            if tree is not None:
                def repaint_numbers(item):
                    item.setForeground(1, QColor(values["text_muted"]))
                    for i in range(item.childCount()):
                        repaint_numbers(item.child(i))
                repaint_numbers(tree.invisibleRootItem())
        for table in self.findChildren(QTableWidget):
            if table.property("quickviewHeaderRow"):
                for col in range(table.columnCount()):
                    item = table.item(0, col)
                    if item is not None:
                        item.setForeground(QColor(values["text_bright"]))
                        item.setBackground(QColor(values["surface_head"]))

    def _escape(self):
        peek = self.panel.findChild(navigation.FolderPeek) if self.current_kind == "folder" else None
        if peek and peek.isVisible():
            peek.reset()
        elif self._presentation:
            self.toggle_presentation()
        else:
            self.dismiss("escape")

    def create_tray(self):
        from qv.desktop.tray import Tray
        self.tray = Tray(self, SETTINGS["show_in"])
        return self.tray

    def open_scratchpad(self):
        from qv.app.scratchpad import Scratchpad
        owner = self._primary or self
        pad = getattr(owner, 'scratchpad', None)
        if pad is None:
            pad = owner.scratchpad = self._child_window()
            editor = Scratchpad()
            pad.current_path = pad._scratch_path = str(editor.path)
            pad.current_kind = 'text'
            pad.selection = [pad.current_path]
            pad.setWindowTitle('Scratchpad — Quick View')
            pad.set_title('Scratchpad')
            pad._size_for_text()
            pad.fit_overlay()
            pad._start_editor(editor)
        elif not pad._editor:
            pad._edit_inline()
        if pad.isMinimized():
            pad.showNormal()
        else:
            pad.show()
        pad.raise_()
        pad.activateWindow()
        if pad._editor:
            pad._editor.setFocus()

    def _quit(self):
        for window in [self._primary or self, *self._windows]:
            if window._editor and not window._editor.confirm_close():
                window.raise_()
                return
        QApplication.instance().quit()

    def _child_window(self):
        window = QuickView(self._primary or self)
        self._windows.add(window)
        if hasattr(window._primary, "tray"):
            window._primary.tray.watch(window)
        window.set_pinned(True)
        return window

    def new_window(self, path=None):
        window = self._child_window()
        window._snapshot = self._snapshot
        window.show_files([path or self.current_path])
        window.move_panel(self.panel.pos() + QPoint(32, 32))
        return window

    def _edit_inline(self):
        from qv.preview.inline_edit import InlineEditor
        from qv.app.scratchpad import Scratchpad
        try:
            if self.current_path == self._scratch_path:
                editor = Scratchpad()
            else:
                editor = InlineEditor(self.current_path, TEXT_PREVIEW_LIMIT, temporary=self._snapshot is not None)
        except (OSError, ValueError) as exc:
            self.notify(str(exc), "error")
            return
        self._start_editor(editor)

    def _start_editor(self, editor):
        from qv.preview.inline_edit import DraftHighlighter
        if self._scratch_path:
            QApplication.instance().aboutToQuit.connect(editor.flush)
        if self._presentation:
            self.toggle_presentation()
        self._live.watch()
        self.toast.hide()
        self._resume_follow = self._dolphin is not None
        self._stop_follow()
        self.clear_content()
        self._editor = editor
        self.panel.setStyleSheet(f"#panel {{ border: 2px solid {theme.AMBER}; }}")
        self._set_nav_shortcuts(False)
        for key in (*self._keys.values(), self._menu_key, self._actions_key, self._goto_key):
            key.setEnabled(False)
        for button in self.titlebar.findChildren(QPushButton):
            if button not in (self.titlebar.close_btn, self.titlebar.pin_btn):
                button.hide()
        self.content.addWidget(editor)
        editor.highlighter = DraftHighlighter(editor.editor, self, self._text_request(self.current_path))
        editor.feedback.connect(self.notify)
        editor.finished.connect(self._finish_edit)
        editor.setFocus()

    def _finish_edit(self):
        saved = self._editor.saved_path
        self._leave_editor()
        if saved and saved != self.current_path:
            self.show_files([saved])
            self.notify("Copy saved")
        else:
            if self._resume_follow:
                self.preview_request([self.current_path])
            else:
                self.show_file(self.current_path)
            if saved:
                self.notify("File saved")

    def _leave_editor(self):
        self._editor.highlighter.stop()
        self._editor = None
        self.panel.setStyleSheet("")
        for key in (*self._keys.values(), self._menu_key, self._actions_key, self._goto_key):
            key.setEnabled(True)
        self.titlebar.open_btn.show()
        self.titlebar.menu_btn.show()

    def _tab_stops(self):
        """Tab order as the screen reads: title bar, header, file, sidebar, path."""
        shell = self._shell
        rows = [self.titlebar]
        if shell is not None:
            rows += [shell.bar, shell.banner, None, shell.divider, shell._side, shell.status,
                     getattr(shell, "path_bar", None)]
        else:
            rows.append(None)
        body = rows.index(None, 1)
        across = {i for i, row in enumerate(rows) if row is not None and row is not getattr(shell, "_side", None)}
        stops, widget = [], self.nextInFocusChain()
        while widget is not None and widget is not self:
            if (widget.focusPolicy() & Qt.TabFocus == Qt.TabFocus and widget.focusProxy() is None
                    and widget.isEnabled() and widget.isVisibleTo(self) and widget.window() is self):
                place = next((i for i, row in enumerate(rows) if row is not None and
                              (row is widget or row.isAncestorOf(widget))), body)
                x = widget.mapTo(self, QPoint()).x() if place in across else 0
                stops.append((place, x, len(stops), widget))
            widget = widget.nextInFocusChain()
        return [stop[-1] for stop in sorted(stops, key=lambda stop: stop[:3])]

    def focusNextPrevChild(self, forward):
        stops = self._tab_stops()
        if not stops:
            return super().focusNextPrevChild(forward)
        here = self.focusWidget()
        if here in stops:
            target = stops[(stops.index(here) + (1 if forward else -1)) % len(stops)]
        else:
            target = stops[0 if forward else -1]
        target.setFocus(Qt.TabFocusReason if forward else Qt.BacktabFocusReason)
        self.focusWidget().installEventFilter(self)
        return True

    def eventFilter(self, obj, event):
        if obj is self._overlay_handle:
            if (event.type() == QEvent.Expose and self._placement_pending
                    and obj.isExposed()):
                self.update()  # Paint a transparent frame, not a timed guess.
            elif event.type() == QEvent.UpdateRequest:
                generation = self._placement_frame_generation
                self._placement_frame_generation = None
                if self._placement_pending and generation == self._placement_generation:
                    # Deliver pending output/configure events before deciding
                    # whether the acknowledged frame still matches placement.
                    self._placement_finish_generation = generation
                    self._placement_finish_timer.start(0)
                elif self._placement_pending and generation is not None:
                    self.update()  # An old frame cannot release a new preview.
        # Clicking the already focused control doesn't cause a Qt focus change.
        if event.type() == QEvent.MouseButtonPress:
            self.setAttribute(Qt.WA_KeyboardFocusChange, False)
        if event.type() in (QEvent.FocusOut, QEvent.MouseButtonPress):
            obj.removeEventFilter(self)
        return super().eventFilter(obj, event)

    def _activate_button_or_preview(self, key=Qt.Key_Return):
        # Automatic and mouse focus must keep the normal preview shortcuts.
        button = self.focusWidget()
        if self.testAttribute(Qt.WA_KeyboardFocusChange) and isinstance(button, (QPushButton, QCheckBox)):
            button.click()
        elif key == Qt.Key_Space:
            self.dismiss("space")
        else:
            self.open_externally()

    def watch_settings(self):
        from PySide6.QtCore import QFileSystemWatcher
        from qv.desktop.preview_bus import Preview
        from qv.desktop import integrations

        self._preview_bus = Preview(self)

        def changed():
            self._pending_settings = config.load(config.CONFIG_FILE)
            if hasattr(self, "tray"):
                self.tray.apply_mode(self._pending_settings["show_in"])
            if self._pending_settings["privacy_mode"] == "on" and SETTINGS["privacy_mode"] != "on":
                apply_settings(dict(SETTINGS, privacy_mode="on"))
                self._history.clear()
                self._positions.clear()
                if server := getattr(self._code_view, "server", None):
                    server.stop()
                self._mem_cache.clear()
            try:
                choices = integrations.state()
                self._has_dolphin = "Dolphin" in choices["managers"]
                native = choices["managers"] if choices["shortcut"] == "Space" else []
                if self._preview_bus.registered or set(native) & integrations.PREVIEWERS.keys():
                    self._preview_bus.configure(native)
            except (ImportError, OSError, ValueError, KeyError, TypeError) as exc:
                log.warning("Native preview shortcuts unavailable: %s", exc)

        self._watcher = QFileSystemWatcher([os.path.dirname(config.CONFIG_FILE)], self)
        self._watcher.directoryChanged.connect(changed)
        changed()

    def _style_panel(self):
        self.panel.graphicsEffect().setEnabled(SETTINGS["panel_shadow"] == "on")
        self.setWindowOpacity(1 if SETTINGS["high_contrast"] == "on" else SETTINGS["opacity"]/100)
        self.setFont(theme.interface_font(SETTINGS))
        self.setStyleSheet(theme.interface_style(PANEL_STYLE.substitute(self.theme), SETTINGS))

    def _resolve_theme(self):
        self.theme = preview_layout.palette(self, SETTINGS)
        self._code_colours_cache = None
        self.theme["radius_panel"] = f"{SETTINGS['corner_radius']}px"
        icons = SETTINGS["icon_theme"]
        if icons != "system":
            QIcon.setThemeName(icons)
        elif QIcon.themeName() != self._system_icons:
            QIcon.setThemeName(self._system_icons)

    def _apply_pending_settings(self):
        self._preview_error = ""
        values = getattr(self._primary or self, "_pending_settings", None)
        if not values:
            return
        values = config.runtime_settings(values)
        old = self._applied_settings
        if values == old and values == SETTINGS:
            return
        self._applied_settings = values
        if values["preview_history"] == "off":
            self._history.clear()
        # Finish the previous render with its own page layout and cache keys.
        if values["preview_cache"] == "off" or values["memory_cache_mb"] < SETTINGS["memory_cache_mb"]:
            self._mem_cache.clear()
        if values["folder_mode"] != old["folder_mode"]:
            self._folder_mode = values["folder_mode"].title()
        if values["folder_zoom"] != old["folder_zoom"]:
            self._folder_zoom = values["folder_zoom"]
        if values["code_wrap"] != old["code_wrap"]:
            self._word_wrap = values["code_wrap"] == "on"
        if values["image_filmstrip"] != old["image_filmstrip"]:
            self.__dict__.pop("_filmstrip", None)
        if values["inspector_open"] != old["inspector_open"]:
            self._side_open = values["inspector_open"] == "on"
        if values["remember_layout"] == "off" or values["sidebar_width"] != old["sidebar_width"]:
            self._panel_sizes.clear()
            self._side_widths.clear()
        if values["position"] == "centre":
            self._panel_pos = None
        self._goto_key.setKey(QKeySequence(config.secondary_key(values, "Ctrl+G")))
        self._actions_key.setKey(QKeySequence(config.secondary_key(values, "Ctrl+K")))
        for name, shortcut in self._keys.items():
            shortcut.setKey(QKeySequence(values[name]))
        apply_settings(values)
        self._code_colours_cache = None
        if any(old[key] != values[key] for key in (
                "panel_theme", "accent", "corner_radius", "icon_theme", "global_font", "density",
                "ui_scale", "panel_shadow", "opacity", "high_contrast", "format_accents", "large_controls")):
            # Qt can keep the initial child styles if replaced before the first show.
            self.ensurePolished()
            self.theme_name = values["panel_theme"]
            self._resolve_theme()
            self.titlebar.place_controls()
            self._style_panel()

    def dismiss(self, reason: str = "request"):
        """Hide the preview but keep the process resident for instant reuse."""
        if self._editor:
            if QApplication.activeModalWidget() or not self._editor.confirm_close():
                return
            self._leave_editor()
        self._live.watch()
        self.toast.hide()
        if self._presentation:
            self.toggle_presentation()
        self._stop_follow()
        self._blur_timer.stop()
        if self.isVisible():
            log.debug("dismissed (%s)", reason)
        self._lock_panel_size = False
        self._folder_back.clear()
        self._folder_select = None
        if self._fullscreen:
            self.toggle_fullscreen()
        self._office_doc = None
        if self._prefetch_job is not None:
            self._prefetch_job.cancel()
            self._prefetch_job = None
        self.clear_content()
        self._drop_members()
        self.hide()
        self._placement_generation += 1
        self._placement_frame_timer.stop()
        self._placement_finish_timer.stop()
        self._placement_fallback_timer.stop()
        self._placement_frame_generation = None
        self._placement_finish_generation = None
        self._pending_preview = None
        self._placement_pending = False
        self.panel.show()
        if QGuiApplication.platformName().startswith("wayland"):
            # Deferred: dismiss() can run inside this window's own event
            # (the close button's click), and destroying it there crashes.
            QTimer.singleShot(0, self._drop_native_window)
        if self._primary:
            if getattr(self._primary, 'scratchpad', None) is self:
                self._primary.scratchpad = None
            if getattr(self._primary, 'clipboard_window', None) is self:
                self._primary.clipboard_window = None
            self._snapshot = None
            self._windows.discard(self)
            self.deleteLater()
        if SETTINGS["position"] == "centre":
            self._panel_pos = None

    def _drop_native_window(self):
        """Clear native output state between previews, keeping workers
        and the decoded-image cache resident."""
        if self.isVisible():
            return  # a new preview opened before this ran
        self.destroy()
        self._overlay_handle = None
        self._overlay_screen = None
        self._overlay_fit_timer.stop()

    def closeEvent(self, event):
        event.ignore()
        self.dismiss("window closed")

    def _check_focus(self):
        if self._pending_arrows is not None:
            self._blur_timer.start()
            return
        active = QApplication.activeWindow()
        if (self.isVisible() and not self.isActiveWindow() and not self._pinned
                and not self._editor and active not in self._windows and not (active and active is self._primary)
                and SETTINGS["close_on_blur"] == "on" and not self._dolphin_active
                and not QApplication.activePopupWidget() and not QApplication.activeModalWidget()
                and not (active and self.isAncestorOf(active))):
            self.dismiss("lost focus")

    def event(self, event):
        if event.type() == QEvent.WindowDeactivate and self.isVisible() and not QApplication.activeModalWidget():
            for window in [self._primary or self, *self._windows]:
                if window.isVisible():
                    window._blur_timer.start()
        elif event.type() == QEvent.WindowActivate:
            self._blur_timer.stop()
        # Handled here rather than in changeEvent() because changeEvent()
        # never sees it: QWidget.event() consumes ApplicationPaletteChange
        # itself and passes on only the widget-level PaletteChange, which
        # also arrives mid-__init__ and on every stylesheet re-polish.
        #
        # The daemon outlives any number of colour-scheme changes: there is
        # one QuickView for its whole lifetime, so a theme resolved once in
        # __init__ would keep the scheme that happened to be set at login.
        # Only breeze reads the palette, so only breeze has to be redone.
        if (event.type() == QEvent.ApplicationPaletteChange
                and getattr(self, "theme_name", None) == "breeze"
                and hasattr(self, "content")):
            self._refresh_theme()
        return super().event(event)

    # ---------------------------------------------------------------- helpers

    def screen_avail(self) -> QSize:
        screen = (self._overlay_screen or self.screen()
                  or QGuiApplication.primaryScreen())
        return screen.availableGeometry().size()

    def page_scale(self) -> float:
        """Device pixels per logical pixel, for rendering page images.

        Pages were rendered at their logical width and then stretched by
        the compositor on a scaled screen — 1.25x or 1.5x on a 4K monitor
        — which is what made them blurry next to Okular. The window's own
        ratio is asked first: under Wayland fractional scaling only the
        window knows the exact 1.25; the screen reports it rounded up.
        """
        handle = self.windowHandle()
        ratio = handle.devicePixelRatio() if handle else 0.0
        if ratio <= 0:
            screen = self.screen() or QGuiApplication.primaryScreen()
            ratio = screen.devicePixelRatio() if screen else 1.0
        return round(min(max(ratio, 1.0), 4.0), 2)

    def set_panel_size(self, w: int, h: int):
        if self._lock_panel_size:
            return
        avail = self.screen_avail()
        w = min(max(w, 480), int(avail.width() * 0.85))
        h = min(max(h, 320), int(avail.height() * 0.85))
        # Sizes the panel, not the window: the window is a full-screen
        # overlay, so a preview that grows (a PDF swapping its "Loading…"
        # card for the page column) re-centres instead of drifting away
        # from wherever the compositor first put it.
        self._panel_size = self._panel_sizes.get(self.current_kind, QSize(w + 48, h + 56 + 40))
        self._place_panel()
        # Which caller sized the panel, and against which screen. A preview
        # that opens too small is either a fallback card sized 520x320 or a
        # screen this ran before the window had one.
        log.debug(
            "panel sized %dx%d (panel %dx%d at %d,%d in overlay %dx%d, "
            "screen %dx%d)",
            w, h, self.panel.width(), self.panel.height(),
            self.panel.x(), self.panel.y(), self.width(), self.height(),
            avail.width(), avail.height(),
        )

    def fit_overlay(self, screen=None):
        """Size the overlay using local dimensions on Wayland."""
        screen = (screen or self._overlay_screen or self.screen()
                  or QGuiApplication.primaryScreen())
        area = screen.availableGeometry()
        if QGuiApplication.platformName().startswith("wayland"):
            self.resize(area.size())
            handle = self.windowHandle()
            if handle is not None and handle.size() != area.size():
                handle.resize(area.size())
        else:
            self.setGeometry(area)
        self._place_panel()

    def _schedule_overlay_fit(self, screen):
        self._overlay_screen = screen
        if (QGuiApplication.platformName().startswith("wayland")
                and self.isVisible() and not self._placement_pending and self.current_path):
            # An already open document also needs its renderer/layout to use
            # the new output, rather than just resizing its outer overlay.
            self._pending_preview = self.current_path
            self.clear_content()
        self._begin_overlay_placement()
        self._overlay_fit_timer.start(0)

    def _begin_overlay_placement(self):
        if QGuiApplication.platformName().startswith("wayland"):
            self._placement_pending = True
            self._placement_generation += 1
            self._placement_frame_timer.stop()
            self._placement_finish_timer.stop()
            self._placement_finish_generation = None
            # Keep any outstanding update's generation until it arrives:
            # QWindow coalesces requests, so an old acknowledgement must be
            # consumed before requesting the new placement frame.
            self.panel.hide()
            self._apply_mask()
            self._placement_fallback_timer.start(300)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self._placement_pending and self._placement_frame_generation is None:
            # Queue after this transparent paint is flushed. On Wayland,
            # requestUpdate is paced by that buffer's compositor callback.
            if not self._placement_frame_timer.isActive():
                self._placement_frame_timer.start(0)

    def _request_placement_frame(self):
        handle = self.windowHandle()
        if (not self._placement_pending or not self.isVisible()
                or handle is None or not handle.isExposed()
                or self._overlay_fit_timer.isActive()
                or self._placement_frame_generation is not None):
            return
        self._placement_frame_generation = self._placement_generation
        handle.requestUpdate()

    def _finish_placement(self):
        generation = self._placement_finish_generation
        self._placement_finish_generation = None
        if (not self._placement_pending or not self.isVisible()
                or generation != self._placement_generation):
            return
        handle = self.windowHandle()
        if handle is None or not handle.isExposed() or self._overlay_fit_timer.isActive():
            return
        screen = self._overlay_screen or handle.screen()
        area = screen.availableGeometry()
        if handle.size() != area.size() or self.size() != area.size():
            self.fit_overlay(screen)
            self.update()  # Confirm the corrected geometry with a fresh frame.
            return
        self._overlay_screen = screen
        path = self._pending_preview
        if path is not None:
            self._build_deferred(path)
            if (generation != self._placement_generation
                    or self._pending_preview != path or not self.isVisible()):
                if self._placement_pending and self.isVisible():
                    self.update()
                return
            self._pending_preview = None
        self._place_panel()
        self._placement_frame_timer.stop()
        self._placement_pending = False
        self.panel.show()
        self._apply_mask()

    def _build_deferred(self, path: str):
        # Runs from a timer with the window already mapped and focused: an
        # exception here would leave it invisible, so show an error card.
        try:
            self._build_preview(path, **self._pending_options)
        except Exception:
            log.exception("preview failed: %s", path)
            self.clear_content()
            self.show_message("Could not preview this file.")

    def _reveal_without_ack(self):
        # shortcut: reveals even if placement may be off; fires only when the
        # compositor never acknowledges a frame, so the preview cannot stay hidden.
        if not self._placement_pending or not self.isVisible():
            return
        log.debug("no frame acknowledgement after 300 ms; revealing anyway")
        self._placement_frame_timer.stop()
        self._placement_finish_timer.stop()
        self._placement_pending = False
        path, self._pending_preview = self._pending_preview, None
        if path is not None:
            self._build_deferred(path)
        self._place_panel()
        self.panel.show()
        self._apply_mask()

    def _fit_after_screen_change(self):
        # Qt reports the output after mapping. Remap with the final size
        # already established, so the compositor centers that size rather
        # than retaining the old output's initial placement.
        remap = (self.isVisible()
                 and QGuiApplication.platformName().startswith("wayland"))
        if remap:
            self.hide()
        self.fit_overlay()
        if remap:
            self.show()
            self.raise_()
            self.activateWindow()

    def showEvent(self, event):
        super().showEvent(event)
        handle = self.windowHandle()
        if handle is not None and handle is not self._overlay_handle:
            handle.screenChanged.connect(self._schedule_overlay_fit)
            handle.installEventFilter(self)
            self._overlay_handle = handle
        self.fit_overlay()

    @property
    def _pinned(self):
        return self.titlebar.pin_btn.isChecked()

    def set_pinned(self, pinned):
        # The overlay always stays above Dolphin. Pinning also survives switching apps.
        self.titlebar.pin_btn.setChecked(pinned)

    def toggle_focus(self):
        self._focus_mode = not self._focus_mode
        if self._shell:
            self._shell.present(self._focus_mode or self._presentation)

    def toggle_presentation(self):
        entering = not self._presentation
        self._presentation = False
        if entering != self._fullscreen:
            self.toggle_fullscreen()
        self._presentation = entering
        self.titlebar.setVisible(not entering)
        if self._shell:
            self._shell.present(entering or self._focus_mode)

    def toggle_fullscreen(self):
        if self._presentation:
            self.toggle_presentation()
            return
        self._fullscreen = not self._fullscreen
        if tools := getattr(self._shell, "image_tools", None):
            tools.photo_label.setVisible(self._fullscreen and SETTINGS["image_overlay"] == "on")
        if self._fullscreen:
            self.showFullScreen()
        else:
            self.showNormal()
            self.fit_overlay()
        self._place_panel()

    def _place_panel(self):
        """Lay the panel out inside the overlay: centred unless dragged."""
        self.grip.setVisible(not self._fullscreen)
        left, top, right, bottom = self._margins
        if self._fullscreen:
            self.panel.setGeometry(self.rect())
            self._apply_mask()
            return
        pw = min(self._panel_size.width(), self.width()) - left - right
        ph = min(self._panel_size.height(), self.height()) - top - bottom
        self.panel.resize(max(pw, 1), max(ph, 1))
        if self._panel_pos is None:
            self.center_panel()
        else:
            self.move_panel(self._panel_pos)
        self._apply_mask()

    def _apply_mask(self):
        """Take input only where the panel is.

        The overlay spans the work area so the panel can be positioned
        exactly, but it must not *behave* like a window that size: without
        this mask every click meant for Dolphin lands on the preview
        instead. Masked, the rest of the overlay is not even there as far
        as clicks are concerned — they go to whatever is underneath, as
        they did when the window was panel-sized.
        """
        handle = self.windowHandle()
        if handle is None:
            return  # not created yet; _place_panel runs again after show()
        if self._placement_pending:
            # Keep the transparent placement window from intercepting clicks.
            # An empty QRegion would instead reset the native input mask.
            handle.setMask(QRegion(QRect(-1, -1, 1, 1)))
            return
        left, top, right, bottom = self._margins
        # QWindow.setMask(), not QWidget.setMask(): the widget one clips
        # painting as well as input, so shrinking it left the previous,
        # larger panel's pixels on screen with the new panel drawn inside
        # them — a window within a window. The window one is an input hint
        # and nothing more.
        handle.setMask(
            QRegion(
                # Grown by the margins so the drop shadow stays clickable
                # rather than being cut out of the input region.
                self.panel.geometry().adjusted(-left, -top, right, bottom)
            )
        )
        self.clearMask()  # undo any widget-level mask from an older build
        self.update()     # repaint the whole overlay, stale frame included

    def center_panel(self):
        """Centre within the overlay and forget any drag.

        The compositor places the work-area-sized overlay. Wayland can
        report its global position as (0, 0), so mapping a screen's global
        centre back into the window is unreliable on secondary outputs,
        especially those to the left of or above the primary screen.
        """
        self._panel_pos = None
        target = QPoint(
            (self.width() - self.panel.width()) // 2,
            (self.height() - self.panel.height()) // 2,
        )
        self.panel.move(self._clamped(target))

    def move_panel(self, pos):
        """Move the panel within the overlay (a titlebar drag)."""
        self._panel_pos = self._clamped(pos)
        self.panel.move(self._panel_pos)

    def _clamped(self, pos) -> QPoint:
        """A panel position kept fully inside the overlay."""
        left, top, right, bottom = self._margins
        return QPoint(
            max(left, min(pos.x(), self.width() - self.panel.width() - right)),
            max(top, min(pos.y(), self.height() - self.panel.height() - bottom)),
        )

    def resizeEvent(self, event):
        # The overlay follows the screen (resolution change, another output).
        super().resizeEvent(event)
        self._place_panel()
        log.debug(
            "overlay %dx%d, panel %dx%d at %d,%d",
            self.width(), self.height(), self.panel.width(),
            self.panel.height(), self.panel.x(), self.panel.y(),
        )

    @property
    def _render_job(self):
        return self.render_request.current

    @property
    def _find_job(self):
        return self._find_request.current

    @property
    def _probe_job(self):
        return self._probe_request.current

    @property
    def _toc_job(self):
        return self._toc_request.current

    def clear_content(self):
        self._outcome = engines.PreviewOutcome()
        # Let an active cache encode finish, but forget the old neighbours.
        self._prefetch_queue.clear()
        if self._action_job:
            task, self._action_job = self._action_job, None
            task.cancel()
        self.render_request.cancel()
        self._active_reader = None
        if self._thumb_job is not None:
            self._thumb_job.cancel()
            self._thumb_job = None
        self._probe_request.cancel()
        if self._folder_scan is not None:
            self._folder_scan.cancelled = True
            self._folder_scan = None
        self._folder_sizes = self._folder_levels = None
        self._folder_scan_data = None
        self._folder_entries = None
        # A table of contents belongs to one document. Cleared here rather
        # than in _clear_widgets(), which also runs mid-render when the
        # page column replaces the loading card — and would throw away a
        # sidebar the worker has already delivered.
        self._toc_entries = []
        self._toc_request.cancel()
        if self.media is not None:
            # Killing the worker is the whole teardown: the decoder, the
            # audio stream and the frame buffer all live in that process, so
            # no late signal can reach widgets we are about to destroy.
            self.media.stop()
            self.media.deleteLater()
            self.media = None
        if self.anim_timer is not None:
            self.anim_timer.stop()
            self.anim_timer.deleteLater()
            self.anim_timer = None
        self._clear_widgets()

    def _clear_widgets(self):
        developer.remember_position(self)
        # Widgets only — no process/player teardown. The PDF path swaps its
        # "Loading…" message for the page column while its helper is still
        # streaming, so it must not go through clear_content().
        self._pdf_gen = None
        self._pdf_labels = []  # they are about to be deleted with the view
        self._pdf_overlays = []
        # The sidebar is a child of the view being torn down; the entries
        # themselves belong to the file and are cleared by clear_content().
        self._toc_sidebar = None
        self._toc_body = None
        self._archive_tree = None
        self._archive_data = None
        if preview := getattr(self._folder_view, "preview", None) or getattr(self._shell, "file_preview", None):
            preview.stop()
        self._folder_view = None
        if server := getattr(getattr(self, "_code_view", None), "server", None):
            server.stop()
        self._code_view = None
        if self._shell:
            if browse := getattr(self._shell, "browse", None):
                browse.hide()
            image_tools.clear(self._shell)
            pdf_jobs = getattr(self._shell, "pdf_jobs", None)
            while pdf_jobs:
                _, task = pdf_jobs.popitem()
                task.cancel()
            for task in getattr(self._shell, "media_jobs", {}).values():
                task.cancel()
        self._shell = None
        self._toc_in_shell = False
        self._media_controls = None
        self._page_scroll = None
        self._page_size = None
        # The find row is a child of the view being torn down, so drop every
        # reference to it rather than leaving Ctrl+F pointed at a dead widget.
        self._find_bar = None
        self._find_scroll = None
        self._find_path = None
        self._find_op = None
        self._find_hits = []
        self._find_of = None
        self._find_at = -1
        self._find_request.cancel()
        self._set_nav_shortcuts(True)
        while self.content.count():
            w = self.content.takeAt(0).widget()
            if w is not None:
                w.deleteLater()

    def open_externally(self):
        view = self._folder_view
        if (preview := getattr(view, "preview", None)) and preview.tree_has_focus():
            view = preview.tree
        if view is not None and view.isVisible():
            item = view.currentItem()
            if isinstance(view, QTreeWidget) and view.rootIsDecorated() and (
                    item is not None and item.data(0, views.DIR_ROLE)):
                item.setExpanded(not item.isExpanded())
                return
            target = self._folder_item_path(item)
            if target:
                self._open_folder_child(target)
                return
        tree = self._archive_tree
        if tree is not None and tree.isVisible():
            item = tree.currentItem()
            if item is not None and item.data(0, Qt.UserRole):
                self._open_member(item)
                return
            if item is not None and item.childCount():
                item.setExpanded(not item.isExpanded())
                return
        if self.current_path:
            if SETTINGS["open_mode"] == "choose":
                menu = self._open_with_menu(self, self.current_path)
                button = self.titlebar.open_btn
                menu.exec(button.mapToGlobal(QPoint(0, button.height())))
                menu.deleteLater()
                return
            if QDesktopServices.openUrl(
                    QUrl(self.current_path) if ipc.is_remote_url(self.current_path)
                    else QUrl.fromLocalFile(self.current_path)):
                self._keep_member(self.current_path)
                self.dismiss("opened externally")

    def step_sibling(self, delta: int, *, vertical=False):
        if self._scratch_path or self._snapshot:
            return
        if self._pending_arrows is not None:
            self._pending_arrows.append((delta, vertical))
            return
        if self._dolphin:
            directions = ("up", "down") if vertical else ("left", "right")
            direction = directions[0] if delta < 0 else directions[1]
            self._dolphin.write((direction + "\n").encode())
            return
        if self._step_member(delta):
            return
        # In a folder's grid, ← → move through the icons like Dolphin does.
        view = self._folder_view
        if isinstance(view, QListWidget) and view.isVisible() and view.count():
            row = min(max(view.currentRow() + delta, 0), view.count() - 1)
            view.setCurrentRow(row)
            return
        # With a multi-file selection, ← → page through it (like Quick Look
        # on several selected files); otherwise walk the folder's siblings.
        if len(self.selection) > 1:
            self._lock_panel_size = False
            self.sel_index = (self.sel_index + delta) % len(self.selection)
            self.show_file(self.selection[self.sel_index])
            return
        if not self.current_path:
            return
        entries, index = _siblings(self.current_path)
        if entries:
            self._open_sibling(entries[((index or 0) + delta) % len(entries)].path)

    def _open_sibling(self, target):
        if self._dolphin and os.path.dirname(target) == os.path.dirname(self.current_path):
            name = os.path.basename(target)
            self._dolphin.write((json.dumps(name) + "\n").encode())
        elif self._folder_back and self._folder_back[-1] == os.path.dirname(target):
            self._open_folder_child(target)
        else:
            self.show_files([target])

    # ---------------------------------------------------------------- preview

    def set_title(self, text: str):
        if len(self.selection) > 1:
            text = f"{text}  ·  {self.sel_index + 1}/{len(self.selection)}"
        self.titlebar.title.setText(text)

    def preview_request(self, paths):
        from PySide6.QtCore import QProcess
        if self._editor:
            self.raise_()
            return

        from qv.desktop import integrations
        settings = getattr(self, "_pending_settings", None) or SETTINGS
        follow = len(paths) == 1 and self._has_dolphin and settings["follow_dolphin"] == "on"
        origin = integrations.dolphin_windows(origin=paths[0]) if follow else None
        self.show_files(paths, activate=not (origin and settings["dolphin_navigation"] == "dolphin"))
        if not follow or SETTINGS["follow_dolphin"] != "on":
            return
        proc = self._dolphin = QProcess(self)
        self._pending_arrows = []
        self._sync_vertical_keys()

        def replay():
            arrows, self._pending_arrows = self._pending_arrows, None
            for delta, vertical in arrows or ():
                self.step_sibling(delta, vertical=vertical)

        def update():
            while self._dolphin is proc and proc.canReadLine():
                active, name, *mode = json.loads(bytes(proc.readLine()))
                if mode == ["no-access"] and not self._told_no_access:
                    self._told_no_access = True
                    self.notify("Not following Dolphin: desktop accessibility is off. "
                                "Turn it on in Settings → File Managers.", "followup")
                if mode == ["unreadable"]:
                    self.notify("Not following mouse selection in this Dolphin window. "
                                "Arrow keys still work.", "followup")
                if self._dolphin_active and not active:
                    self._blur_timer.start()
                self._dolphin_active = active
                if not proc.canReadLine():
                    self._follow_selection(name)
                    if self._pending_arrows is not None:
                        if mode == ["local"] and SETTINGS["dolphin_navigation"] == "dolphin":
                            self.activateWindow()
                        replay()

        def finished():
            if self._dolphin is proc:
                if self._dolphin_active:
                    self._blur_timer.start()
                self._dolphin = None
                self._dolphin_active = False
                self._sync_vertical_keys()
                replay()

        def noted():
            for line in bytes(proc.readAllStandardError()).decode(errors="replace").splitlines():
                if line.startswith("follow: "):
                    log.warning("Dolphin %s", line)

        proc.finished.connect(proc.deleteLater)
        proc.readyReadStandardError.connect(noted)
        proc.readyReadStandardOutput.connect(update)
        proc.finished.connect(finished)
        proc.start(sys.executable, ["-I", DOLPHIN_HELPER, self.current_path,
                                    SETTINGS["dolphin_navigation"], SETTINGS["show_hidden"], *(origin or ())])

        def timeout():
            if self._dolphin is proc and self._pending_arrows is not None:
                proc.kill()

        QTimer.singleShot(1800, proc, timeout)

    def _stop_follow(self):
        if self._dolphin is not None:
            self._dolphin.kill()
            self._dolphin = None
        self._pending_arrows = None
        self._dolphin_active = False

    def _follow_selection(self, name):
        if not name or name in (".", "..") or "/" in name or "\0" in name:
            return
        path = os.path.join(os.path.dirname(self.current_path), name)
        if path == self.current_path or not (os.path.isfile(path) or os.path.isdir(path)):
            return
        self.selection = [path]
        self.sel_index = 0
        self._lock_panel_size = True
        self.show_file(path, activate=False)

    def show_files(self, paths, index: int = 0, *, activate=True):
        if self._editor:
            self.raise_()
            return
        self._stop_follow()
        self._lock_panel_size = False
        self._folder_back.clear()
        self._folder_select = None
        # A stat, not a parse: catches a scheme change the watch missed
        # without reading kdeglobals on every file switch. A desktop plugin
        # delivers its changes as events and needs nothing here.
        if self._scheme_watcher is not None:
            self._scheme_file_settled()
        self.selection = [
            p if ipc.is_remote_url(p) else os.path.abspath(p)
            for p in resolve_remote_urls([os.fspath(p) for p in paths])
        ]
        self.sel_index = max(0, min(index, len(self.selection) - 1))
        self.setAttribute(Qt.WA_ShowWithoutActivating, not activate)
        self.show_file(self.selection[self.sel_index], compare=len(self.selection) == 2, activate=activate)

    def show_file(self, path: str, *, activate=True, **options):
        if self._editor:
            return
        path = os.fspath(path)
        if not ipc.is_remote_url(path):
            path = os.path.abspath(path)
        if (QGuiApplication.platformName().startswith("wayland")
                and (not self.isVisible() or self._placement_pending)):
            self.current_path = path  # A second invocation can still dismiss it.
            self._pending_preview, self._pending_options = path, options
            self.clear_content()
            self.set_title(os.path.basename(path) or path)
            if not self._placement_pending:
                self._begin_overlay_placement()
        else:
            self._build_preview(path, **options)
        if not self._fullscreen:
            self.fit_overlay()
        self.show()
        if activate:
            self.raise_()
            self.activateWindow()

    def _build_preview(self, path: str, *, failed_reader=None, compare=False, apply_view_rule=True,
                       reveal_har=False):
        remote = ipc.is_remote_url(path)
        if not remote:
            path = os.path.abspath(path)
        if self._scratch_path and path != self._scratch_path:
            self._scratch_path = None
            self._primary.scratchpad = None
            self.setWindowTitle('Quick View')
        if self._snapshot and path != self._snapshot.path:
            self._snapshot = None
            if getattr(self._primary, 'clipboard_window', None) is self:
                self._primary.clipboard_window = None
            self.setWindowTitle('Quick View')
        if path != self.current_path:
            self.toast.hide()
        if self._dolphin and os.path.dirname(path) != os.path.dirname(self.current_path):
            self._stop_follow()
        self.current_path = path
        self._office_doc = None
        self.clear_content()
        self._apply_pending_settings()
        protected = config.sensitive(path, SETTINGS)
        if not protected:
            log.info("preview: %s", path)

        name = os.path.basename(path) or path
        self.set_title('Scratchpad' if path == self._scratch_path else name)
        self.titlebar.mode_btn.setVisible(False)  # office thumbnails re-enable it
        self.titlebar.toc_btn.setVisible(False)   # _set_toc() re-enables

        self._drop_members(path)
        member = self._member_of.get(path)
        if member is not None:
            self.set_title(f"{os.path.basename(member[0])}  ›  {name}")
        # Opened from a folder view: back returns there for as long as the
        # preview stays among that folder's children (← → included).
        if self._folder_back and os.path.dirname(self.archive_origin(path)) != self._folder_back[-1]:
            self._folder_back.clear()
        self.titlebar.back_btn.setVisible(
            member is not None or bool(self._folder_back))

        kind, mime = self.classify(path)
        if compare and SETTINGS.get("smart_compare", "on") == "on":
            from qv.preview import comparison
            pair_kind = comparison.kind_for(self)
            if pair_kind:
                kind = "compare"
        self.current_kind = kind
        self._unreadable = False
        self.titlebar.open_btn.setVisible(kind != "missing")
        self._preferred_view = config.association(path, SETTINGS, "view_rules") if apply_view_rule else None
        if apply_view_rule:
            self._focus_mode = SETTINGS["reading_mode"] == "on" and kind in (
                "pdf", "epub", "markdown", "office", "text", "html")
        if SETTINGS["format_accents"] == "on":
            self._resolve_theme()
            self._style_panel()
        watched = self.selection if compare else [path]
        self._live.watch(watched if member is None and SETTINGS["live_reload"] == "on" else (),
                         compare=compare)
        if SETTINGS["preview_history"] == "off" or SETTINGS["privacy_mode"] == "on":
            self._history.clear()
        elif member is None and kind not in ("protected", "missing") and not self._snapshot and not self._scratch_path:
            session.remember(self._history, path)
        if failed_reader:
            self._outcome = engines.PreviewOutcome(failed=failed_reader)
        self._sync_vertical_keys()
        # This routing is the sandbox enforcement point. Every branch below
        # hands the file to a jailed worker (show_image, show_pdf,
        # show_anim, show_media) or reads plain bytes (text/fallback). The
        # one exception is HTML, which QtWebEngine parses in its own
        # Chromium renderer sandbox rather than in our jail;
        # QUICKVIEW_STRICT_SANDBOX=1 drops it to the source view (see
        # classify) for anyone who would rather not rely on that.
        self._showing_source = kind in self._source_kinds
        if kind == "json" and path.lower().endswith(".har"):
            # Never inherit a source preference for captures containing credentials.
            self._showing_source = reveal_har
            self._preferred_view = None
        elif self._preferred_view and kind in self.RENDERED_MODES:
            default = self._preferred_view.casefold()
            if default in ("source", self.RENDERED_MODES[kind].casefold()):
                self._showing_source = default == "source"
                self._preferred_view = None
        if remote:
            # Only reached when kio-fuse is missing or could not mount it;
            # the log has kio-fuse's own reason.
            self.show_message(
                f"Cannot open a network location:\n{path}\n\n"
                "The share may be unreachable, or kio-fuse is not installed."
            )
        elif kind == "protected":
            self.show_message("Contents hidden because this .key file may contain a private key."
                              if mime else "Preview hidden by Protected Files in Settings → File Rules.")
        elif kind == "compare":
            comparison.show(self, pair_kind)
        elif self._showing_source:
            self.show_text(path)
        elif kind == "missing":
            folder = os.path.dirname(path)
            self.show_message(f"{name} is no longer here.\nIt may have been moved, renamed or deleted.\n\n{folder}",
                              ("Show Folder", lambda: self.show_files([folder])) if os.path.isdir(folder) else None)
        elif kind == "link":
            shell = self._make_shell(self._file_icon(path))
            shell.bar.set_stats([("Type", "Symbolic Link")])
            message = QLabel("Preview the target to inspect its contents." if os.path.isfile(path)
                             else "Unsupported Target" if os.path.exists(path)
                             else "Target Missing\nThe link cannot be resolved.")
            message.setAlignment(Qt.AlignCenter)
            shell.set_body(message)
            self._path_actions(shell.inspector, path)
        elif kind == "extra" and extra_formats.is_environment(name):
            extra_formats.show(self, path)
        elif (not failed_reader and kind != "folder" and os.path.isfile(path)
              and not config.association(path, SETTINGS, "reader_rules")
              and (engine := craft.renderer(path, SETTINGS)) in craft.CREATIVE):
            craft_ui.show(self, path, engine)
        elif kind == "canvas":
            from qv.documents import notes_ui
            notes_ui.show_canvas(self, path)
        elif kind == "mail":
            from qv.documents import mail_preview
            mail_preview.show(self, path)
        elif kind == "extra":
            extra_formats.show(self, path)
        elif kind == "folder":
            self.show_folder(path)
        elif kind == "anim":
            self.show_anim(path)
        elif kind in ("image", "svg"):
            self.show_image(path)
        elif kind == "pdf":
            self.show_pdf(path)
        elif kind == "html":
            self.show_html(path)
        elif kind in ("video", "audio"):
            self.show_media(path, video=kind == "video")
        elif kind == "epub":
            self.show_epub(path)
        elif kind == "archive":
            self.show_archive(path, mime)
        elif kind == "sheets":
            self.show_sheets(path, mime)
        elif kind == "office":
            self.show_office(path, mime)
        elif kind == "markdown":
            self.show_markdown(path)
        elif kind in ("json", "binary", "plist"):
            self.show_json(path)
        elif kind == "csv":
            self.show_csv(path)
        elif kind == "text":
            self.show_text(path)
        else:
            if kind == "other" and (tool := LEGACY_READERS.get(os.path.splitext(path)[1].lower())):
                self._outcome.unavailable(tool, craft.renderer(path, SETTINGS))
            self.show_fallback(path, mime)

    def classify(self, path: str) -> tuple:
        """(kind, mime) for a path: which viewer it goes to.

        One place for the routing, so the options menu offers the actions
        of the view that is actually showing.
        """
        if os.path.islink(path):
            target = os.path.realpath(path)
            if config.sensitive(path, SETTINGS) or config.sensitive(target, SETTINGS):
                return "protected", ""
            if (not (os.path.isfile(path) or os.path.isdir(path))
                    or extra_formats.is_environment(os.path.basename(target))
                    or target.lower().endswith((".har", ".pub", ".key"))):
                return "link", "inode/symlink"
        if not os.path.exists(path):
            return "missing", ""
        if os.path.isdir(path):
            if (path.lower().endswith(".textbundle") and
                    SETTINGS["extra_readers"] == SETTINGS["enhanced_previews"] == "on"):
                return "extra", "inode/directory"
            return "folder", "inode/directory"
        if config.sensitive(path, SETTINGS):
            return "protected", ""
        mime_type = self.mime_db.mimeTypeForFile(path)
        mime = mime_type.name()
        ext = os.path.splitext(path)[1].lower()
        # A .key can be a private key. Only ZIP packages can be Keynote documents.
        if ext == ".key" and not self._file_prefix(path).startswith(b"PK\x03\x04"):
            return "protected", mime
        if extra_formats.is_environment(os.path.basename(path)):
            return "extra", mime
        if reader := config.association(path, SETTINGS, "reader_rules"):
            if reader != "markdown" or os.environ.get("QUICKVIEW_STRICT_SANDBOX") != "1":
                return reader, mime
            return "text", mime
        if reader := plugins.reader_for(ext):
            return reader, mime
        # Shared MIME Info also uses .mdc for camera raw images.
        if ext == ".mdc" and mime.startswith("image/") and os.path.isfile(path):
            try:
                with open(path, "rb") as stream:
                    prefix = stream.read(4096)
                if b"\x00" not in prefix and self.mime_db.mimeTypeForData(prefix).inherits("text/plain"):
                    return "markdown", mime
            except OSError:
                pass
        allow_webengine = os.environ.get("QUICKVIEW_STRICT_SANDBOX") != "1"
        if SETTINGS["notes_preview"] == SETTINGS["enhanced_previews"] == "on":
            if ext == ".canvas":
                return "canvas", mime
            if ext in (".mermaid", ".mmd"):
                return ("markdown" if allow_webengine else "text"), mime
        if (ext in (".eml", ".emlx", ".mbox", ".mbx", ".ics", ".vcs", ".vcf", ".vcard") and
                SETTINGS.get("enhanced_previews", "on") == "on"):
            return "mail", mime
        if (ext in extra_formats.DISK_IMAGES or path.lower().endswith(".tar.lz4")
                or archive_options.VOLUME.search(path)):
            return "archive", mime
        if ext in DESIGN_PACKAGES:
            return "image", mime
        if (extra_formats.detect(path, mime) and
                (ext not in readers.KINDS or SETTINGS["extra_readers"] == SETTINGS["enhanced_previews"] == "on")):
            if binary_headers.KINDS.get(ext) == "ELF":
                # A program to run gets the program screen, whatever it is called.
                if self._file_prefix(path).startswith(b"\x7fELF") and not os.access(path, os.X_OK):
                    return "extra", mime
            elif ext in (".loc", ".trk"):
                if b"<gpx" in self._file_prefix(path, 4096):
                    return "extra", mime
            else:
                return "extra", mime
        if ext in (".plist", ".entitlements", ".stringsdict"):
            return "plist", mime
        if ext in (".gguf", ".safetensors", ".npy", ".npz"):
            return "binary", mime
        if ext in (".mkv", ".mk3d", ".webm", ".mka"):
            return ("audio" if ext == ".mka" or mime.startswith("audio/") else "video"), mime
        if ext in (".srt", ".vtt", ".ssa", ".ass"):
            return "text", mime
        if mime in ANIM_MIMES:
            return "anim", mime
        if mime == "image/svg+xml" or ext == ".svg":
            return "svg", mime
        if mime.startswith("image/") or ext in LAYERED_EXTENSIONS:
            return "image", mime
        if mime == "application/pdf" or (
            ext in AI_EXTENSIONS and self.is_pdf(path)
        ):
            return "pdf", mime
        if mime == "text/html" or ext in (".html", ".htm"):
            return ("html" if allow_webengine else "text"), mime
        if mime.startswith("video/"):
            return "video", mime
        if mime.startswith("audio/"):
            return "audio", mime
        if mime in EPUB_MIMES or ext in EPUB_EXTENSIONS:
            return "epub", mime
        if mime in SPREADSHEET_MIMES or ext in SPREADSHEET_EXTENSIONS:
            return "sheets", mime
        if mime in LEGACY_SPREADSHEET_MIMES or ext in (".xls", ".xlt"):
            return ("sheets" if self._office_reader_available(path) else "other"), mime
        if mime in SUITE_ONLY_MIMES or ext in LEGACY_READERS or ext == ".rtf":
            return ("office" if self._office_reader_available(path) else "other"), mime
        if (mime in OFFICE_MIMES or ext in SLIDE_EXTENSIONS
                or ext in (".docx", ".docm", ".dotx", ".dotm", ".odt")):
            return "office", mime
        if mime in ARCHIVE_MIMES or ext in ARCHIVE_EXTENSIONS or ext == ".skill":
            return "archive", mime
        if mime in MARKDOWN_MIMES or ext in MARKDOWN_EXTENSIONS:
            return "markdown", mime
        if ext in (".yaml", ".yml", ".toml", ".xml", ".csproj", ".opml") or ext in JSON_EXTENSIONS or (
                (mime == "application/json" or mime.endswith("+json"))):
            return "json", mime
        if ext in DELIMITED_EXTENSIONS or mime in DELIMITED_MIMES:
            return "csv", mime
        if (mime.startswith("text/") or mime_type.inherits("text/plain")
                or mime == "application/x-zerosize" or ext in TEXT_EXTENSIONS):
            return "text", mime
        from qv.preview import build_inspector
        if build_inspector.kind_of(os.path.basename(path)):
            return "text", mime
        return "other", mime

    @staticmethod
    def _file_prefix(path, size=4):
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            try:
                return os.read(fd, size) if stat.S_ISREG(os.fstat(fd).st_mode) else b""
            finally:
                os.close(fd)
        except OSError:
            return b""

    def is_pdf(self, path: str) -> bool:
        """Does this file start with %PDF?

        Illustrator has written PDF-compatible .ai files by default since
        version 9 — the artwork is in there as PDF pages, which the existing
        page view renders for free. Older, PostScript-only .ai files are not,
        and get the metadata card as before. Reading four bytes is a sniff
        rather than a parse, so it does not put a decoder back in the daemon;
        QPdfDocument still runs in the jail like every other one.
        """
        return self._file_prefix(path) == b"%PDF"

    def show_message(self, text: str, action=None):
        """`action` is an optional (label, callback) for the way out."""
        label = QLabel(text)
        label.setAlignment(Qt.AlignCenter)
        label.setWordWrap(True)
        if action:
            page = QWidget()
            column = QVBoxLayout(page)
            column.addStretch()
            column.addWidget(label)
            button = QPushButton(action[0], objectName="openBtn")
            button.clicked.connect(lambda: action[1]())
            column.addWidget(button, 0, Qt.AlignHCenter)
            column.addStretch()
            self.content.addWidget(page)
        else:
            self.content.addWidget(label)
        self.set_panel_size(520, 320)

    def _show_loading(self):
        card = QWidget(objectName="previewLoading")
        layout = QVBoxLayout(card)
        layout.addStretch()
        rows = preview_layout.LoadingRows(self.theme)
        rows.setFixedWidth(260)
        layout.addWidget(rows, alignment=Qt.AlignHCenter)
        status = QHBoxLayout()
        status.addStretch()
        if SETTINGS["reduced_motion"] != "on":
            status.addWidget(preview_layout.BusyIndicator(self.theme))
        status.addWidget(QLabel("Loading preview…"))
        status.addStretch()
        layout.addLayout(status)
        layout.addStretch()
        self.content.addWidget(card)
        self.set_panel_size(520, 320)

    def image_fit_box(self) -> tuple:
        # Placement is confirmed before decoding, so use this output's
        # bounds without combining dimensions from different monitors.
        avail = self.screen_avail()
        return int(avail.width() * 0.85) - 48, int(avail.height() * 0.85) - 96

    def show_image(self, path: str):
        temporary = self._snapshot is not None
        max_w, max_h = self.image_fit_box()
        try:
            st = os.stat(path)
        except OSError as exc:
            self.show_message(str(exc))
            return
        key = cache_key(path, st, max_w, max_h)

        hit = self._mem_cache.get(key)
        if hit is not None:
            self._mem_cache.move_to_end(key)
            log.debug("memory cache hit: %s", path)
            pix, dims, _nbytes = hit
            self._display_image(path, pix, dims)
            return

        png = cache_read(key)
        if png is not None:
            img = QImage.fromData(png)
            if not img.isNull():
                log.debug("disk cache hit: %s", path)
                self._show_decoded(path, key, img)
                return
            # A bad entry would otherwise be served on every view until the
            # source file's mtime changes — drop it and fall through to a
            # fresh render.
            log.warning("dropping corrupt cache entry for %s", path)
            cache_remove(key)

        # Decode asynchronously in the jail: a slow or hostile file must not
        # freeze the event loop — keys, the close button and the daemon socket
        # stay live while the worker works.
        self.show_message("Loading preview…")
        self.set_panel_size(1060, 720)

        def fallback():
            self.clear_content()
            if self.current_kind == "svg":
                self.show_text(path, warning=("Could not render this SVG.", "Showing source"))
            elif os.path.splitext(path)[1].lower() in DESIGN_PACKAGES:
                self.current_kind = "archive"
                self.show_archive(path, self.mime_db.mimeTypeForFile(path).name())
            else:
                self.show_fallback(path, self.mime_db.mimeTypeForFile(path).name())

        self.render_request.start_image(
            path, {"op": "image", "max_w": max_w, "max_h": max_h},
            cache_key=None if temporary else key,
            on_image=lambda image, dims: self._show_decoded(path, key, image, dims),
            on_failure=fallback,
        )

    def _show_decoded(self, path: str, key: str, img: QImage, dims: str = ""):
        """Display a successfully decoded preview and remember its pixmap.

        `dims` comes from the worker's header on a fresh render; the disk
        cache-hit path passes nothing and falls back to the text chunk in
        the cached image.
        """
        dims = dims or img.text("QuickView:OrigSize") or (
            f"{img.width()}×{img.height()}"
        )
        pix = QPixmap.fromImage(img)
        nbytes = pix.width() * pix.height() * max(pix.depth(), 1) // 8
        self._mem_cache.pop(key, None)
        if not self._snapshot and nbytes <= MEM_CACHE_BYTES:
            self._mem_cache[key] = (pix, dims, nbytes)
        # The byte total is recomputed from the stored entries rather than
        # tracked in a separate counter: the cache holds a few dozen entries
        # at most, and derived state can't drift in a process that never
        # exits.
        while (
            sum(nb for *_, nb in self._mem_cache.values()) > MEM_CACHE_BYTES
            and len(self._mem_cache) > 1
        ):
            self._mem_cache.popitem(last=False)
        self._display_image(path, pix, dims)

    def _zoom_bar(self, controls, limits, initial, change, fit=None):
        slider = SeekSlider(Qt.Horizontal)
        slider.setAccessibleName("Zoom")
        slider.setToolTip("Zoom")
        slider.setRange(*limits)
        slider.setMinimumWidth(66)
        slider.setMaximumWidth(144)
        slider.setSingleStep(5)
        slider.setPageStep(25)
        value = QLabel()
        value.setMinimumWidth(40)
        value.setAlignment(Qt.AlignCenter)

        def sync(percent):
            with QSignalBlocker(slider):
                slider.setValue(percent)
            value.setText(f"{percent}%")

        sync(initial)
        slider.valueChanged.connect(sync)
        slider.valueChanged.connect(change)
        reset = QPushButton("Fit" if fit else "Reset")
        reset.clicked.connect(fit or (lambda: slider.setValue(100)))
        for widget in (slider, value, reset):
            controls.layout().addWidget(widget)
        controls.show()
        return sync

    def _display_image(self, path: str, pix: QPixmap, dims: str):
        self.clear_content()
        modes = ("Image", "Source") if self.current_kind == "svg" else ()
        if modes and SETTINGS["image_metadata"] and SETTINGS.get("enhanced_previews", "on") == "on":
            modes = ("Image", "Layers", "Source")
        tools = (self.current_kind in ("image", "svg")
                 and os.path.splitext(path)[1].lower() not in EMBEDDED_PREVIEWS)
        if tools and self.current_kind == "image" and SETTINGS.get("enhanced_previews", "on") == "on":
            modes = ("Image", "Histogram", "EXIF") if SETTINGS["image_metadata"] else ("Image", "Histogram")
            if SETTINGS.get("photo_insights", "on") == "on":
                modes += ("Channels",)
        shell = self._make_shell(self._file_icon(path), modes, "Image")
        if hasattr(shell, "path_bar") and not pix.isNull():
            shell.path_bar.current_icon.setPixmap(pix.scaled(16, 16, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        if "Source" in modes:
            shell.mode_changed.connect(lambda mode: self._set_mode(path, mode))
        view = self._image_view(shell, path, pix, dims)
        if tools:
            image_tools.attach(self, shell, view, path)
            if "Histogram" in modes:
                image_tools.photo_modes(shell, view)
            if "Layers" in modes:
                from qv.images import vector
                vector.attach(shell, view)
        if SETTINGS["image_zoom"]:
            slider = shell.zoom.findChild(QSlider)
            QTimer.singleShot(0, shell, lambda: slider.setValue(SETTINGS["image_zoom"]))

        try:
            st = os.stat(path)
            size_str = views.human_size(st.st_size)
        except OSError:
            st, size_str = None, None
        ext = os.path.splitext(path)[1].lstrip(".").upper() or "Image"
        shell.bar.set_stats([
            ("Dimensions", dims),
            ("Format", ext),
            ("Size", size_str),
        ])
        self._populate_image_inspector(path, shell, {}, dims, st)
        if "Source" not in modes and not self._lock_panel_size:
            side_w = views.SIDE_WIDTH if self._side_open else 0
            self.set_panel_size(
                max(pix.width() + 48 + side_w, 1060),
                max(pix.height() + 118, 720),
            )
        self.set_title(f"{os.path.basename(path)}  —  {dims}")
        if self.current_kind in ("image", "svg") and SETTINGS["image_metadata"]:
            self._probe_image_meta(path, shell, dims, st)
        self._prefetch_neighbors()

    def _image_view(self, shell, path, pix, dims):
        view = views.ImageView(pix, dims, self.theme)
        shell.set_body(view)
        longest = max(view.sceneRect().width(), view.sceneRect().height())
        pixels = max(pix.width(), pix.height())
        dpr = view.devicePixelRatioF()
        scale = 8 * dpr if self.current_kind == "svg" else 1
        limit = min(3072, int(longest * scale))

        def zoom(percent):
            nonlocal pixels
            view.zoom(percent)
            # One bounded upgrade per preview, never one job per slider tick.
            if (self.current_kind in ("image", "svg") and pixels < limit
                    and longest * percent * dpr / 100 > pixels):
                pixels = limit
                self._zoom_image(path, view, limit)

        sync = self._zoom_bar(shell.zoom, (1, 800), 100, zoom, view.fit)
        view.fitted.connect(sync)
        return view

    def _zoom_image(self, path, view, limit):
        def on_frame(data):
            img = image_from_raw(data, self._render_job.header)
            if not img.isNull():
                view.set_image(QPixmap.fromImage(img))

        def on_done(ok, error):
            if not ok:
                log.debug("image zoom: %s", error[:200])

        self.render_request.start(
            path,
            {"op": "image", "zoom": True, "max_w": limit, "max_h": limit},
            on_frame, on_done,
        )

    def _populate_image_inspector(self, path: str, shell, meta: dict,
                                  dims: str, st):
        import math
        if hasattr(shell, "exif"):
            image_tools.populate_exif(shell.exif, meta)
        insp = shell.inspector
        insp.clear()
        w, h = meta.get("width"), meta.get("height")
        if not (w and h) and "×" in dims:
            parts = dims.split("×")
            try:
                w, h = int(parts[0].strip()), int(parts[1].strip())
            except ValueError:
                w = h = None
        fmt = meta.get("format") or os.path.splitext(path)[1].lstrip(".").upper() or "Image"
        mp = f"{w * h / 1_000_000:.1f} MP" if w and h and w * h >= 50_000 else None
        shell.bar.set_stats([
            ("Dimensions", f"{w} × {h}" if w and h else dims),
            ("Format", fmt),
            ("Size", views.human_size(st.st_size) if st else None),
            ("Megapixels", mp),
            ("Colour", meta.get("mode")),
        ])
        embedded = os.path.splitext(path)[1].lower() in EMBEDDED_PREVIEWS
        insp.section("Embedded Preview" if embedded else "Image")
        repeats = shell.bar.metadata != "hidden"  # the header already says these two
        if not repeats:
            insp.kv("Dimensions", f"{w} × {h}" if w and h else dims)
        if w and h:
            g = math.gcd(w, h)
            rw, rh = w // g, h // g
            ratio = f"{rw}:{rh}" if rw <= 32 and rh <= 32 else f"{w / h:.2f}:1"
            insp.kv("Aspect ratio", ratio)
            image_tools.shape(insp, w, h, st.st_size if st else None)
        if not repeats:
            insp.kv("Format", fmt)
        if meta.get("mode"):
            insp.kv("Colour mode", meta["mode"])
        if "alpha" in meta:
            insp.kv("Alpha", "Yes" if meta["alpha"] else "No")
        if meta.get("frames"):
            insp.kv("Frames", f"{meta['frames']:,}")
        if meta.get("dpi"):
            insp.kv("Resolution", f"{meta['dpi']} DPI")
        if meta.get("icc"):
            insp.kv("Colour profile", meta["icc"])

        cam_fields = (
            ("camera", "Camera"), ("lens", "Lens"), ("taken", "Taken"),
            ("exposure", "Exposure"), ("aperture", "Aperture"),
            ("iso", "ISO"), ("focal", "Focal length"), ("gps", "Location"),
        )
        if any(meta.get(k) for k, _ in cam_fields):
            insp.section("Camera")
            for k, label in cam_fields:
                if meta.get(k):
                    insp.kv(label, meta[k])

        if hasattr(shell, "svg_layers") and "layers" in meta:
            from qv.images import vector
            vector.populate(shell, meta)
        elif not embedded and fmt.upper() in ("JPEG", "JPG", "PNG", "TIFF", "WEBP"):
            image_tools.print_size(self, insp, w, h)
        insp.section("File")
        if st is not None:
            insp.kv("Size", views.human_size(st.st_size))
            insp.kv("Modified", friendly_time(st.st_mtime))
        for k, label in (("software", "Software"), ("artist", "Artist"),
                         ("copyright", "Copyright")):
            if meta.get(k):
                insp.kv(label, meta[k])
        if tools := getattr(shell, "image_tools", None):
            tools.set_photo_label(meta, dims)
        image_tools.palette(insp, shell)
        if tools and "Histogram" in shell.available_modes:
            image_tools.InspectorHistogram(insp, tools.view)
        self._path_actions(insp, path)

    def _probe_image_meta(self, path: str, shell, dims: str, st):
        def on_frame(payload: bytes):
            try:
                meta = json.loads(payload)
            except ValueError:
                return
            if isinstance(meta, dict):
                self._populate_image_inspector(path, shell, meta, dims, st)

        self._probe_request.start(path, {
            "op": "imgmeta", "name": os.path.basename(path),
            "vector": hasattr(shell, "svg_layers"),
            "photo_insights": self.current_kind == "image"
            and SETTINGS.get("enhanced_previews", "on") == "on"
            and SETTINGS.get("photo_insights", "on") == "on",
        }, on_frame)

    # ------------------------------------------------------------- prefetch
    # Warm the disk cache for the files ← → would show next, so paging
    # through a folder of photos never waits on a cold decode. Same sandboxed
    # helper, same cache key — show_image() then hits the disk tier.

    def _neighbor_paths(self) -> list:
        if len(self.selection) > 1:
            n = len(self.selection)
            return [
                self.selection[(self.sel_index + d) % n] for d in (1, -1)
            ]
        if not self.current_path:
            return []
        entries, index = _siblings(self.current_path)
        if index is None:
            return []
        return [entries[(index + d) % len(entries)].path for d in (1, -1)]

    def _prefetch_neighbors(self):
        if CACHE_CAP_BYTES <= 0 or SETTINGS["preload"] == "off":
            return
        max_w, max_h = self.image_fit_box()
        queue = []
        # In a two-item selection, forward and back point to the same file.
        for p in dict.fromkeys(self._neighbor_paths()):
            if p == self.current_path or config.sensitive(p, SETTINGS) or craft.renderer(p, SETTINGS) in craft.CREATIVE:
                continue
            mime = self.mime_db.mimeTypeForFile(p).name()
            # Only what show_image() would render: animations take the
            # show_anim() path (whose frames this key is never read for)
            # and everything else has no cache tier to warm.
            if mime in ANIM_MIMES or not (
                mime.startswith("image/")
                or os.path.splitext(p)[1].lower() in LAYERED_EXTENSIONS
            ):
                continue
            try:
                st = os.stat(p)
            except OSError:
                continue
            key = cache_key(p, st, max_w, max_h)
            if key in self._mem_cache or os.path.exists(
                os.path.join(CACHE_DIR, key)
            ):
                continue
            queue.append((p, key, max_w, max_h))
        self._prefetch_queue = queue
        self._start_next_prefetch()

    def _start_next_prefetch(self):
        # One worker at a time, so speculative work never competes with a
        # render the user is actually waiting on for a whole core.
        if self._prefetch_job is not None or not self._prefetch_queue:
            return
        path, key, max_w, max_h = self._prefetch_queue.pop(0)
        got = {"blob": None}

        def on_frame(data: bytes):
            # Only the encoded frame belongs in the cache. "raw": False
            # below means that is the one frame we get, but check rather
            # than trust the frame order — this consumer never displays.
            if is_cache_blob(data):
                got["blob"] = data

        def on_done(ok: bool, _error: str):
            self._prefetch_job = None
            blob = got["blob"]
            if ok and blob:
                log.debug("prefetched: %s", path)
                cache_write(key, blob)
                # A new selection may also have queued this neighbour.
                self._prefetch_queue = [item for item in self._prefetch_queue if item[1] != key]
            self._start_next_prefetch()

        self._prefetch_job = SandboxJob(
            self.pool, path,
            # No raw frame: prefetch fills the disk cache and shows nothing,
            # so the pixels would be several megabytes copied to be dropped.
            {"op": "image", "max_w": max_w, "max_h": max_h, "raw": False},
            on_frame, on_done, self,
        )

    # ------------------------------------------------------- animation
    # QMovie decodes an untrusted GIF frame by frame for as long as the
    # window is open, so it never ran in the daemon safely. Instead the
    # jailed worker decodes every frame up front and streams them here as
    # PNGs; playback is then a timer cycling pixmaps the daemon already
    # holds — no animation parser in this process at all.

    def show_anim(self, path: str):
        max_w, max_h = self.image_fit_box()
        self.show_message("Loading preview…")
        state = {"frames": [], "bytes": 0}

        def on_frame(payload: bytes):
            if len(payload) < 4:  # the worker is untrusted: no short reads
                return
            delay = struct.unpack(">I", payload[:4])[0]
            img = QImage.fromData(payload[4:])
            if img.isNull():
                return
            pix = QPixmap.fromImage(img)
            state["bytes"] += pix.width() * pix.height() * 4
            state["frames"].append((pix, delay))
            if len(state["frames"]) == 1:
                self._begin_anim(path, state)
            if (
                len(state["frames"]) >= ANIM_MAX_FRAMES
                or state["bytes"] >= ANIM_MAX_PIXMAP_BYTES
            ):
                # Enough: play what we have rather than let a worker that
                # streams for ever fill the daemon's heap.
                log.debug(
                    "animation capped at %d frames: %s",
                    len(state["frames"]), path,
                )
                self.render_request.cancel()

        def on_done(ok: bool, error: str):
            if state["frames"]:
                return  # partial decodes still animate what arrived
            log.warning("animation decode failed: %s (%s)", path, error[:500])
            # Not an animation we can decode — a still frame is still useful.
            self.clear_content()
            self.show_image(path)

        self.render_request.start(
            path, {"op": "anim", "max_w": max_w, "max_h": max_h},
            on_frame, on_done,
        )

    def _begin_anim(self, path: str, state: dict):
        """Show frame 0 and start the cycle; later frames join as they land."""
        pix, _delay = state["frames"][0]
        self._clear_widgets()
        shell = self._make_shell(self._file_icon(path), side=False)
        shell.bar.set_stats([("Dimensions", f"{pix.width()} × {pix.height()}"),
                             ("Format", os.path.splitext(path)[1][1:].upper())])
        view = self._image_view(shell, path, pix, f"{pix.width()}×{pix.height()}")
        self.set_panel_size(max(360, pix.width() + 24), pix.height() + 52 + shell.bar.sizeHint().height())

        idx = {"i": 0}
        timer = QTimer(self)
        timer.setSingleShot(True)
        self.anim_timer = timer

        def tick():
            frames = state["frames"]
            if not frames or self.current_path != path:
                return
            idx["i"] = (idx["i"] + 1) % len(frames)
            pix, delay = frames[idx["i"]]
            view.set_image(pix)
            timer.start(delay)

        timer.timeout.connect(tick)
        timer.start(state["frames"][0][1])

    # -------------------------------------------------------------- pdf
    # PDFs render out of process like still images: pdf.py streams
    # page PNGs from inside the bubblewrap jail and the daemon shows page 1
    # the moment it arrives. Pages land in the disk cache individually, so
    # a repeat view never touches the PDF parser at all.

    def show_pdf(self, path: str):
        avail = self.screen_avail()
        page_w = max(int(avail.width() * 0.55) - 44, 400)
        self._page_scale = scale = self.page_scale()
        try:
            st = os.stat(path)
        except OSError as exc:
            self.show_message(str(exc))
            return

        engine = craft.renderer(path, SETTINGS)
        tag = craft.cache_key(path, SETTINGS) if engine == "pdfcraft" else ""

        def page_key(i: int) -> str:
            return cache_key(path, st, page_w, 0, f"pdf{i}@{scale:g}{tag}")

        # The bookmarks, for the sidebar. Cached like a page is, because
        # the alternative is a second worker on every open of every PDF —
        # and most of the cost of one is the spawn, not the parse.
        toc_key = cache_key(path, st, page_w, 0, "toc2")
        self._load_pages(path, page_key, page_w, "pdf", extra={"engine": engine}, toc_key=toc_key)

    def _load_pages(self, path, page_key, page_w, op, extra=None, toc_key=None, on_doc=None):
        self._outcome = engines.PreviewOutcome((extra or {}).get("engine"))
        # Only PDF can recover its outline independently of the page layout.
        ready = toc_key is None
        if toc_key is not None:
            raw = cache_read(toc_key)
            if raw is not None:
                try:
                    entries = json.loads(raw)
                    if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
                        raise ValueError
                    self._toc_entries = entries
                    ready = True
                except ValueError:
                    cache_remove(toc_key)
            if op == "pdf":
                if not ready:
                    self._fetch_outline(path, toc_key, page_w)
                ready, toc_key = True, None

        first = cache_read(page_key(0))
        if first is not None:
            img = QImage.fromData(first)
            try:
                total = int(img.text("QuickView:PageCount")) if not img.isNull() else 0
            except ValueError:
                total = 0
            if ready and total > 0:
                log.debug("disk cache hit (%s): %s", op, path)
                self._pdf_show_cached(path, page_key, page_w, total, img, op=op, extra=extra)
                return
            cache_remove(page_key(0))
        self._pdf_render(path, page_key, page_w, op=op, extra=extra,
                         toc_key=toc_key, on_doc=on_doc)

    def _pdf_begin_view(self, path: str, total: int, sizes: list,
                        op: str = "pdf", page_w: int = 0, meta: str = ""):
        """Swap in the page column, at its full height from the start.

        Every page gets a placeholder of its real size before any pixels
        arrive, so the scrollable range is final on the first paint. Adding
        pages as they decoded meant the range grew for a second or two, and
        a reader who scrolled in that window was clamped to a two-page
        document and left near the top of a thirty-page one — which looks
        exactly like the view scrolling itself back up.
        """
        self._clear_widgets()
        col = QWidget()
        lay = QVBoxLayout(col)
        lay.setContentsMargins(14, 14, 14, 14)
        # Markdown arrives as tiles of one continuous strip, not sheets:
        # any gap between them would cut lines of text in half visibly.
        lay.setSpacing(0 if op == "markdown" else 12)
        self._pdf_labels = []
        self._pdf_overlays = []
        # Sizes come from the page images, which are in device pixels; the
        # column is laid out in logical ones.
        ratio = self._page_scale
        for w, h in sizes:
            w, h = round(w / ratio), round(h / ratio)
            label = QLabel()
            label.setFixedSize(w, h)
            # An unfilled page, before its render arrives.
            self._set_theme_style(label, Template("background: $surface_alt;"))
            lay.addWidget(label, 0, Qt.AlignHCenter)
            self._pdf_labels.append(label)
            overlay = MatchOverlay(label)
            overlay.setGeometry(0, 0, w, h)
            self._pdf_overlays.append(overlay)
        lay.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        self._set_theme_style(scroll, Template("background: $bg;"))
        scroll.setWidget(col)
        # Wrapper so the find row can sit above the pages and scroll with
        # neither of them, and the contents sidebar beside both.
        holder = QWidget()
        hlay = QVBoxLayout(holder)
        hlay.setContentsMargins(0, 0, 0, 0)
        hlay.setSpacing(0)
        find_bar = self._build_find_bar()
        hlay.addWidget(find_bar)
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(scroll, 1)
        hlay.addLayout(body, 1)
        if op == "markdown":
            self._markdown_shell(path, holder, meta, page_w)
        elif op == "office":
            self._office_shell(path, holder, total)
        else:
            modes, fmt = (), op.upper()
            if op == "pdf" and SETTINGS["pdf_insights"] == SETTINGS["enhanced_previews"] == "on":
                modes = ("Pages", "Grid")
                if engines.executable("pdftotext"):
                    modes += ("Text",)
                modes += ("Details",)
                if engines.page_ocr_available():
                    modes += ("OCR",)
            shell = self._make_shell(self._file_icon(path), modes)
            if modes:
                from qv.documents import pdf_info
                pdf_info.attach(self, path, shell, holder, modes)
            else:
                shell.set_body(holder)
            shell.bar.set_stats([("Pages", str(total)), ("Format", fmt)])
            insp = shell.inspector
            insp.section("Document")
            insp.kv("Pages", f"{total:,}")
            insp.kv("Format", fmt)
            if self._toc_entries:
                insp.kv("Bookmarks", f"{len(self._toc_entries):,}")
            self._path_actions(insp, path)
        self._page_scroll = scroll
        developer.track_position(self, scroll, path, op)
        self._toc_body = body
        # Find works for documents whose text the jail can locate on a
        # page: a PDF through its text layer, a book through the layout it
        # was rendered from. Office documents share this view but have
        # neither, so for them the row stays hidden.
        self._find_op = {"pdf": "pdfsearch", "epub": "epubsearch"}.get(op)
        if self._find_op:
            self._find_input.textChanged.connect(self._reset_find)
            self._find_bar = find_bar
            self._find_scroll = scroll
            self._find_path = path
            self._find_page_w = page_w
        else:
            find_bar.hide()
        avail = self.screen_avail()
        self._page_size = None if op == "markdown" else (
            int(avail.width() * 0.55), int(avail.height() * 0.85)
        )
        # Built after the panel has a size so the tree is laid out once.
        self._refresh_toc()
        self.titlebar.toc_btn.setVisible(
            bool(self._toc_entries) and not self._toc_in_shell)
        self.titlebar.toc_btn.setChecked(
            self._toc_open and bool(self._toc_entries)
        )
        self._size_page_view()
        if op == "markdown":
            # Tiles of one scroll: a page count would describe nothing.
            title = os.path.basename(path)
            if total > PDF_MAX_PAGES:
                title += "  —  truncated"
            self.set_title(title)
            return lay
        pages = views.plural(total, "page")
        if total > PDF_MAX_PAGES:
            pages += f" (showing first {PDF_MAX_PAGES})"
        self.set_title(f"{os.path.basename(path)}  —  {pages}")
        return lay

    # ------------------------------------------------------------ markdown
    # Two views of the same file, on the titlebar button: rendered pages by
    # default, the highlighted source behind "Code". The render goes through
    # the page pipeline — Qt's Markdown parser runs in the jail and the
    # daemon receives page images, exactly as it does for a PDF.

    def show_markdown(self, path: str):
        if os.environ.get("QUICKVIEW_STRICT_SANDBOX") != "1":
            self._show_markdown_html(path)
            return

        avail = self.screen_avail()
        # A readable measure rather than a fraction of the screen: the page
        # sits beside the contents sidebar, in a panel that fits both.
        page_w = min(max(int(avail.width() * 0.42), 560), 900,
                     int(avail.width() * 0.92) - views.SIDE_WIDTH - 50)
        page_w = max(page_w, 320)
        self._page_scale = scale = self.page_scale()
        try:
            st = os.stat(path)
        except OSError as exc:
            self.show_message(str(exc))
            return

        # "mdc": continuous tiles with highlighted fences. The paged renders
        # cached under the old "md-" keys are a different layout entirely.
        import hashlib
        reading = developer.reading_options(SETTINGS)
        look = f"{BOOK_THEME}-{CODE_STYLE}-" + hashlib.sha256(json.dumps(reading, sort_keys=True).encode()).hexdigest()

        def page_key(i: int) -> str:
            return cache_key(path, st, page_w, 0, f"mdc-{look}{i}@{scale:g}")

        toc_key = cache_key(path, st, page_w, 0, f"mdctoc-{look}")
        extra = {"name": os.path.basename(path), "theme": BOOK_THEME,
                 "style": CODE_STYLE, "reading": reading}
        self._load_pages(path, page_key, page_w, "markdown", extra, toc_key)

    # ---------------------------------------------------------------- json
    # The jail parses (renderers.json_tree) and sends back a bounded tree
    # with its counts; this only lays it out. Source is the code view.

    def _code_colours(self) -> dict:
        """Use Fire for the dark data tree and the configured syntax style elsewhere."""
        cached = getattr(self, "_code_colours_cache", None)
        if cached is not None:
            return cached
        colours = {"string": theme.TURBO, "number": theme.AMBER,
                   "boolean": theme.ORANGE, "null": theme.SCARLET,
                   "key": self.theme["text_bright"]}
        if self.theme_name == "quicklook" and SETTINGS["high_contrast"] == "off":
            self._code_colours_cache = colours
            return colours
        try:
            from pygments.styles import get_style_by_name
            from pygments.token import Keyword, Name, Number, String

            style = get_style_by_name(CODE_STYLE)
            for name, token in (("string", String), ("number", Number),
                                ("boolean", Keyword.Constant),
                                ("null", Keyword.Constant)):
                colour = style.style_for_token(token).get("color")
                if colour:
                    colours[name] = "#" + colour
            tag = style.style_for_token(Name.Tag).get("color")
            if tag:
                colours["key"] = "#" + tag
        except Exception:
            pass
        colours = {key: theme.readable(value, self.theme) for key, value in colours.items()}
        self._code_colours_cache = colours
        return colours

    def show_json(self, path: str):
        self._show_loading()
        self._size_for_text()
        state = {"shown": False}
        suffix = os.path.splitext(path)[1].lower()

        def fallback(warning):
            self._clear_widgets()
            if suffix != ".har":
                self.show_text(path, warning=warning)
                return
            shell = self._make_shell(self._file_icon(path), ("Tree", "Source"), "Tree")
            shell.mode_changed.connect(lambda mode: self._set_mode(path, mode))
            label = QLabel("Cannot preview this HAR file. Source may contain sensitive data.")
            label.setAlignment(Qt.AlignCenter)
            label.setWordWrap(True)
            shell.set_body(label)
            self._path_actions(shell.inspector, path)

        def on_frame(payload: bytes):
            try:
                doc = json.loads(payload)
            except ValueError:
                return
            if not isinstance(doc, dict):
                return
            state["shown"] = True
            if not doc.get("valid"):
                where = ""
                if doc.get("line"):
                    where = f" at line {doc['line']}, column {doc.get('column')}"
                fmt = "TOML" if suffix == ".toml" else "YAML" if suffix in (".yaml", ".yml") else (
                    "XML" if suffix in (".xml", ".opml", ".csproj") else "JSON")
                fallback((f"Not valid {fmt}{where}: {doc.get('error', '')}", "Showing source"))
                return
            if suffix == ".har":
                doc["sensitive_source"] = True
            self._clear_widgets()
            self._show_json_tree(path, doc)

        def on_done(ok: bool, error: str):
            if not state["shown"]:
                log.debug("json tree unavailable (%s): %s", error[:200], path)
                fallback(("This file is too large or unusual for the tree view.", ""))

        self.render_request.start(
            path, {"op": "json", "name": os.path.basename(path),
                   "route_colours": SETTINGS["route_colours"]}, on_frame, on_done,
        )

    JSON_TYPE_LABEL = {"object": "Object", "array": "Array", "string": "String",
                       "number": "Number", "boolean": "Boolean", "null": "Null"}

    def _show_json_tree(self, path: str, doc: dict):
        colours = self._code_colours()
        mode = self.RENDERED_MODES[self.current_kind]
        shell = self._make_shell(self._file_icon(path), (mode, "Source"), mode)
        shell.mode_changed.connect(lambda m: self._set_mode(path, m))
        try:
            size = views.human_size(os.path.getsize(path))
        except OSError:
            size = None
        root = doc.get("tree")
        top = doc.get("top", 0)
        shell.bar.set_stats([
            ("Nodes", f"{doc.get('nodes', 0):,}"),
            ("Depth", doc.get("depth")),
            ("Top-level " + ("keys" if root and root[0] == "object" else "items"),
             f"{top:,}"),
            ("Format", doc["format"]) if doc.get("format") else ("Valid", "✓ Yes", self.theme["ok"]),
            ("Size", size),
        ])
        if doc.get("truncated"):
            shell.banner.show_message(
                f"Only the first {JSON_TREE_MAX_NODES:,} nodes are in the "
                "tree.", "info")

        tree = QTreeWidget()
        tree.setColumnCount(3)
        tree.setHeaderHidden(True)
        tree.setFrameShape(QFrame.NoFrame)
        tree.setUniformRowHeights(True)
        tree.setAnimated(False)
        tree.setIndentation(18)
        header = tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        mono = QFont("monospace")
        mono.setStyleHint(QFont.Monospace)
        mono.setPointSizeF(max(tree.font().pointSizeF() - 0.5, 8))
        bold = QFont(mono)
        bold.setBold(True)
        faint = QColor(self.theme["text_faint"])
        key_colour = QColor(colours["key"])
        levels = [QColor(colours[k]) for k in ("key", "number", "string", "boolean")] if SETTINGS["data_depth"] == "on" else []

        def scalar_text(t, value):
            if t == "string":
                return json.dumps(value, ensure_ascii=False)
            if t == "null":
                return "null"
            if t == "boolean":
                return "true" if value else "false"
            return str(value)

        matches = {}
        sibling_values = {}
        keys = []

        def add(parent, node, path_parts, level):
            t, key, value, count, children = (node + [None] * 5)[:5]
            if t not in self.JSON_TYPE_LABEL:
                return None
            label = "root" if key is None else (
                f"{key}" if isinstance(key, int) else str(key))
            item = QTreeWidgetItem(parent)
            if isinstance(key, str):
                keys.append((key.casefold(), item))
            item.setText(0, f"{label}:" if key is not None else label)
            item.setFont(0, bold)
            item.setForeground(0, levels[level % len(levels)] if levels else
                               key_colour if isinstance(key, str) else faint)
            if t in ("object", "array"):
                unit = "key" if t == "object" else "item"
                preview = ""
                if t == "object" and children:
                    preview = ", ".join(str(c[1]) for c in children[:4])
                    if count > 4:
                        preview += "…"
                elif t == "array" and children and all(
                        c[0] not in ("object", "array") for c in children[:4]):
                    preview = ", ".join(scalar_text(c[0], c[2])
                                        for c in children[:4])
                    if count > 4:
                        preview += "…"
                item.setText(1, f"{views.plural(count or 0, unit)}"
                             + (f"   {preview}" if preview else ""))
                item.setForeground(1, faint)
            else:
                text = scalar_text(t, value)
                item.setText(1, text if len(text) < 300 else text[:300] + "…")
                item.setForeground(1, QColor(colours.get(t, self.theme["text"])))
            item.setFont(1, mono)
            matches.setdefault(self.JSON_TYPE_LABEL[t], []).append(item)
            matches.setdefault(f"Level {level}" if level < 3 else "Level 3+", []).append(item)
            item.setText(2, self.JSON_TYPE_LABEL[t])
            item.setForeground(2, faint)
            item.setTextAlignment(2, Qt.AlignRight | Qt.AlignVCenter)
            here = path_parts + ([key] if key is not None else [])
            item.setData(0, Qt.UserRole, (t, here, level, count, value))
            for child in children or []:
                if isinstance(child, list):
                    if len(child) > 2 and child[0] == "number" and type(child[2]) in (int, float):
                        sibling_values.setdefault(id(item), []).append((item.childCount(), child[2]))
                    add(item, child, here, level + 1)
            return item

        top_item = add(tree, root, [], 0) if isinstance(root, list) else None
        if top_item is not None:
            if doc.get("nodes", 0) <= 400:
                tree.expandAll()
            else:
                top_item.setExpanded(True)
                for i in range(min(top_item.childCount(), 50)):
                    top_item.child(i).setExpanded(
                        top_item.child(i).childCount() <= 12)
            tree.setCurrentItem(top_item)
            if doc.get("documents", 0) > 1:
                from PySide6.QtWidgets import QComboBox
                selector = QComboBox()
                selector.setAccessibleName("YAML Document")
                selector.addItem("All Documents")
                selector.addItems([f"Document {i+1}" for i in range(top_item.childCount())])

                def choose(index):
                    for i in range(top_item.childCount()):
                        top_item.child(i).setHidden(index > 0 and i != index - 1)
                    tree.setCurrentItem(top_item.child(index - 1) if index else top_item)

                selector.currentIndexChanged.connect(choose)
                shell.bar.add_control(selector)
        from qv.preview.visuals import json_tabs
        tabs = json_tabs(tree, doc, self.theme, shell.inspector)
        shell.set_body(tabs)
        from qv.preview import data_views
        data_views.split_source(shell, doc, SETTINGS)
        self._json_tree = tree

        insp = shell.inspector
        by_type = doc.get("by_type") or {}
        by_level = doc.get("by_level") or {}

        from PySide6.QtWidgets import QTabWidget

        from qv.desktop.settings_ui import SearchCombo

        if top_item is None:
            self._path_actions(insp, path)
            return
        insp.section("Overview")
        overview = SearchCombo(objectName="overview")
        overview.setAccessibleName("Jump to Top-Level Item")
        overview.setSizeAdjustPolicy(SearchCombo.AdjustToMinimumContentsLengthWithIcon)
        overview.addItem("$  ·  Root")
        overview.addItems([top_item.child(i).text(0)[:-1] for i in range(top_item.childCount())])
        insp._add(overview)

        def reveal(item):
            if doc.get("documents", 0) > 1:
                selector.setCurrentIndex(0)
            if isinstance(tabs, QTabWidget):
                tabs.setCurrentWidget(tree)
            tree.setCurrentItem(item)
            item.setExpanded(True)
            tree.scrollToItem(item)
            tree.setFocus()

        overview.activated.connect(lambda index: reveal(top_item.child(index - 1) if index else top_item))

        if keys and not doc.get("sensitive_source"):
            search = insp._add(QLineEdit(objectName="keySearch", placeholderText="Find Key"))
            search.setAccessibleName("Find Key")
            search.setClearButtonEnabled(True)

            def find_key(step):
                query = search.text().casefold()
                if not query:
                    return
                found = [item for key, item in keys if query in key]
                if not found:
                    self.notify("No matching key in the loaded tree")
                    return
                current = tree.currentItem()
                index = found.index(current) + step if current in found else (0 if step > 0 else -1)
                reveal(found[index % len(found)])
                search.setFocus()

            search.returnPressed.connect(lambda: find_key(1))
            navigation = insp.file_actions([("Previous Key", lambda: find_key(-1)),
                                            ("Next Key", lambda: find_key(1))])
            for button in navigation.values():
                button.setEnabled(False)
                search.textChanged.connect(lambda query, b=button: b.setEnabled(bool(query)))

        def next_node(label):
            nodes = matches.get(label)
            if not nodes:
                metrics[label].setChecked(False)
                self.notify("No matching nodes in the loaded tree")
                return
            current = tree.currentItem()
            index = nodes.index(current) + 1 if current in nodes else 0
            target = nodes[index % len(nodes)]
            if target is current:
                metrics[label].setChecked(True)
            reveal(target)

        def select(item):
            if doc.get("sensitive_source") and tabs.currentWidget() is not tree:
                overview.setCurrentIndex(0)
                shell.status.set_parts(["Waterfall"])
                insp.note("Select the Tree tab to inspect raw request data.")
                return
            data = item.data(0, Qt.UserRole) if item is not None else None
            if not data:
                return
            t, parts, level, count, value = data
            selector = "$" + "".join(
                f"[{p}]" if isinstance(p, int) else (
                    f".{p}" if str(p).isidentifier() else
                    "[" + json.dumps(p, ensure_ascii=False) + "]")
                for p in parts)
            ancestors = [item]
            while ancestors[-1].parent() is not None:
                ancestors.append(ancestors[-1].parent())
            ancestors.reverse()
            overview.setCurrentIndex(top_item.indexOfChild(ancestors[1]) + 1 if parts else 0)
            labels = ["$"] + [f"[{p}]" if isinstance(p, int) else str(p) or '""' for p in parts]
            insp.node_path(labels, selector, lambda i: reveal(ancestors[i]),
                           lambda: self._copy_text(selector, "Copied"))
            insp.kv("Type", self.JSON_TYPE_LABEL.get(t, t))
            if t in ("object", "array"):
                insp.kv("Keys" if t == "object" else "Items", f"{count:,}")
            else:
                insp.kv("Value", scalar_text(t, value),
                        colours.get(t))
            insp.kv("Level", level)
            parent = item.parent()
            if parent is not None:
                size = parent.data(0, Qt.UserRole)[3] or parent.childCount()
                insp.kv("Siblings", f"{size - 1:,}")
                if t == "number" and size == parent.childCount():
                    from statistics import mean

                    index = parent.indexOfChild(item)
                    numbers = [n for i, n in sibling_values.get(id(parent), ()) if i != index]
                    if numbers:
                        insp.note(f"min {min(numbers):.5g} · avg {mean(numbers):.5g} · max {max(numbers):.5g}")
            actions = []
            if parts and isinstance(parts[-1], str):
                actions.append(("Copy Key", lambda: self._copy_text(parts[-1], "Key copied")))
            if t == "object" and item.childCount():
                label = "Copy Keys" if count == item.childCount() else "Copy Shown Keys"
                actions.append((label, lambda: self._copy_text(
                    "\n".join(item.child(i).text(0)[:-1] for i in range(item.childCount())), "Keys copied")))
            elif t not in ("object", "array"):
                text = value if t == "string" else scalar_text(t, value)
                label = "Copy Excerpt" if t == "string" and text.endswith("…") else "Copy Value"
                actions.append((label, lambda: self._copy_text(text, "Copied")))
            insp.file_actions(actions)
            for name, button in metrics.items():
                button.setChecked(name in (self.JSON_TYPE_LABEL[t], f"Level {level}" if level < 3 else "Level 3+"))
            crumbs = " › ".join(["$"] + [str(p) for p in parts])
            shell.status.set_parts([html.escape(crumbs)], [doc.get("format") or "Valid JSON"])

        refresh = insp.dynamic_section("Selection", select)
        metrics = {}
        charted = sum(by_type.values()) > 2  # a value and its holder compare nothing
        if charted:
            insp.section("Value Types", hint="Select a type to jump to the next matching node")
            metrics.update(insp.value_types(
                [(label, by_type[k]) for k, label in self.JSON_TYPE_LABEL.items() if by_type.get(k)],
                on_select=next_node))
            insp.section("Node Levels", hint="Select a depth to jump to the next matching node")
            levels = {}
            for lv, n in by_level.items():
                try:
                    lv = int(lv)
                except ValueError:
                    continue
                name = f"Level {lv}" if lv < 3 else "Level 3+"
                levels[name] = levels.get(name, 0) + n
            metrics.update(insp.bars(sorted(levels.items()), on_select=next_node, categories=True))
            for button in metrics.values():
                button.setCheckable(True)
        total = sum(by_type.values())
        details = [("Null Ratio", f"{by_type.get('null', 0) / total:.1%}")] if total else []
        self._path_actions(insp, path, details=details)

        tree.currentItemChanged.connect(lambda cur, _prev: refresh(cur))
        if doc.get("sensitive_source"):
            tabs.currentChanged.connect(lambda _: refresh(tree.currentItem()))
        refresh(tree.currentItem())
        tree.setFocus()

    # ----------------------------------------------------------------- csv
    # Delimited text as a table. The jail reads the rows and works out every
    # column's statistics (renderers.delimited_table); the header draws them.

    def show_csv(self, path: str):
        self._show_loading()
        self._size_for_text()
        state = {"shown": False}

        def on_frame(payload: bytes):
            try:
                doc = json.loads(payload)
                if not isinstance(doc["rows"], list) or not isinstance(doc["names"], list):
                    return
            except (ValueError, TypeError, KeyError):
                return
            state["shown"] = True
            self._clear_widgets()
            self._show_csv_table(path, doc)

        def on_done(ok: bool, error: str):
            if not state["shown"]:
                log.debug("csv table unavailable (%s): %s", error[:200], path)
                self._clear_widgets()
                self.show_text(path)

        self.render_request.start(
            path, {"op": "csv", "name": os.path.basename(path)},
            on_frame, on_done,
        )

    def _show_csv_table(self, path: str, doc: dict):
        names = [str(n) for n in doc.get("names") or []]
        rows = doc.get("rows") or []
        columns = [c if isinstance(c, dict) else {} for c in doc.get("columns") or []]
        numeric = [c.get("type") in ("Integer", "Decimal") for c in columns[:len(names)]]
        modes = ("Table", "Chart", "Source") if rows and any(numeric) else ("Table", "Source")
        shell = self._make_shell(self._file_icon(path), modes, "Table")
        shell.mode_changed.connect(lambda m: self._set_mode(path, m))
        try:
            size = views.human_size(os.path.getsize(path))
        except OSError:
            size = None
        total = doc.get("row_count", len(rows))
        shell.bar.set_stats([
            ("Rows", f"{total:,}"),
            ("Columns", f"{len(names):,}"),
            ("Delimiter", doc.get("delimiter")),
            ("Header", "Row 1" if doc.get("header") else "None"),
            ("Size", size),
        ])
        if doc.get("truncated"):
            shell.banner.show_message(
                f"Showing the first {len(rows):,} of {total:,} rows. Column "
                "statistics describe those rows.", "info")

        table = QTableWidget(len(rows), len(names))
        header = views.StatHeader(self.theme, names, columns, table)
        table.setHorizontalHeader(header)
        table.setHorizontalHeaderLabels(names)
        table.setFrameShape(QFrame.NoFrame)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionMode(QAbstractItemView.SingleSelection)
        table.setTabKeyNavigation(False)  # arrows move between cells; Tab leaves
        table.findChild(QAbstractButton).setAccessibleName("Row Numbers")
        table.setShowGrid(False)
        table.setWordWrap(False)
        table.verticalHeader().setDefaultSectionSize(26)
        table.verticalHeader().setMinimumWidth(36)
        table.verticalHeader().setDefaultAlignment(Qt.AlignRight | Qt.AlignVCenter)
        table.setStyleSheet(
            f"QTableWidget {{ background-color: {self.theme['bg']};"
            f" color: {self.theme['text_dim']}; border: none;"
            f" gridline-color: {self.theme['line']}; }}"
            f"QTableWidget::item {{ padding: 0 8px; }}"
            f"QHeaderView::section:vertical {{ color: {self.theme['text_muted']};"
            f" background-color: {self.theme['bg']}; border: none;"
            f" border-bottom: 1px solid {self.theme['line']};"
            f" border-right: 1px solid {self.theme['line']}; padding: 0 6px; }}"
            f"QTableCornerButton::section {{ background-color: {self.theme['bg']};"
            f" border: none; border-right: 1px solid {self.theme['line']};"
            f" border-bottom: 1px solid {self.theme['line']}; }}")
        for r, row in enumerate(rows):
            if not isinstance(row, list):
                continue
            for c in range(min(len(row), len(names))):
                item = QTableWidgetItem(str(row[c]))
                if c < len(numeric) and numeric[c]:
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                table.setItem(r, c, item)
        table.resizeColumnsToContents()
        for c in range(len(names)):
            wide = 180 if c < len(columns) and columns[c].get("type") == "Date" else 130
            table.setColumnWidth(c, min(max(table.columnWidth(c), wide), 320))
        from qv.preview import data_views
        data_views.decorate(table, columns, SETTINGS)
        shell.set_body(table)
        # Open wide enough for every column; the screen still caps it.
        wide = sum(table.columnWidth(c) for c in range(table.columnCount())) + 60 + shell.side_width
        if wide > self._panel_size.width() - 48:
            self.set_panel_size(wide, self._panel_size.height() - 96)
        data_views.split_source(shell, doc, SETTINGS)
        if "Chart" in modes:
            data_views.add_chart(shell, table, numeric)

        insp = shell.inspector

        def describe(col: int):
            if not 0 <= col < len(names):
                return
            st = columns[col] if col < len(columns) else {}
            insp.clear()
            insp.section("Column", f"{col + 1} of {len(names)}")
            insp.big(names[col], header.summary(col))
            data_views.table_controls(insp, table, col)
            if st.get("empty") and st.get("filled"):
                filled, empty = st["filled"], st["empty"]
                insp.ratio("Filled", "Empty", filled, filled + empty)
            insp.kv("Filled", f"{st.get('filled', 0):,}")
            if st.get("empty"):
                insp.kv("Empty", f"{st['empty']:,}", self.theme["warn"])
            insp.kv("Unique", f"{st.get('unique', 0):,}")
            kind = st.get("type")
            if kind in ("Integer", "Decimal"):
                insp.kv("Minimum", views.short_number(st.get("min")))
                insp.kv("Maximum", views.short_number(st.get("max")))
                insp.kv("Mean", views.short_number(st.get("mean")))
            elif kind == "Date":
                insp.kv("Earliest", views.short_date(st.get("min")))
                insp.kv("Latest", views.short_date(st.get("max")))
            elif st.get("top"):
                insp.kv("Length", f"{st.get('min_len', 0)} to "
                        f"{st.get('max_len', 0)} characters")
            data_views.column_distribution(insp, table, col, st)
            data_views.column_types(insp, table, columns[:len(names)])
            insp.section("File")
            insp.kv("Delimiter", doc.get("delimiter"))
            insp.kv("Header row", "Yes" if doc.get("header") else "No")
            insp.kv("Rows", f"{total:,}")
            self._path_actions(insp, path)

        def moved(row, col, _pr=None, _pc=None):
            if col != _pc:
                if col >= 0 and table.isColumnHidden(col):
                    table.showColumn(col)
                    table.frozen.pin(table.frozen.count)
                describe(col)
            means = []
            st = columns[col] if 0 <= col < len(columns) else {}
            if "mean" in st:
                means.append(f"Mean <b>{html.escape(views.short_number(st['mean']))}</b>")
            shell.status.set_parts(
                [f"<b>{total:,}</b> rows",
                 f"Row {row + 1:,}, <b>{html.escape(names[col])}</b>"
                 if 0 <= col < len(names) else ""], means)

        table.currentCellChanged.connect(moved)
        header.sectionClicked.connect(lambda c: table.setCurrentCell(
            max(table.currentRow(), 0), c))
        if rows and names:
            table.setCurrentCell(0, 0)
        else:
            moved(0, 0)
        table.setFocus()

    def _show_markdown_html(self, path: str):
        self._show_loading()
        self._size_for_text()
        state = {"shown": False}

        def on_frame(payload: bytes):
            try:
                doc = json.loads(payload)
                _ = doc["html"]
            except (ValueError, TypeError, KeyError):
                return
            state["shown"] = True
            self._clear_widgets()
            self._build_markdown_web(path, doc)

        def on_done(ok: bool, error: str):
            if not state["shown"]:
                log.debug("mdhtml unavailable (%s): %s", error[:200], path)
                self._clear_widgets()
                self.show_text(path)

        request = {"op": "mdhtml", "name": os.path.basename(path),
                   "reading": developer.reading_options(SETTINGS),
                   "theme": BOOK_THEME, "style": CODE_STYLE,
                   "notes": SETTINGS["notes_preview"] == SETTINGS["enhanced_previews"] == "on"}
        if (request["notes"] and SETTINGS.get("notes_links") == "on"
                and path not in self._member_of and not os.path.islink(path)):
            request["second_path"] = os.path.dirname(path)
        self.render_request.start(path, request, on_frame, on_done)

    def _markdown_stack(self, shell, path, view):
        stack = shell.markdown_stack = QStackedWidget()
        stack.addWidget(view)
        shell.set_body(stack)
        loading = QLabel("Loading preview…", alignment=Qt.AlignCenter)
        stack.addWidget(loading)
        delay = QTimer(stack, singleShot=True, interval=180)
        delay.timeout.connect(lambda: stack.setCurrentWidget(loading))

        def switch(mode):
            if self._shell is not shell or self._editor:
                return
            source = mode == "Source"
            if source == self._showing_source:
                return
            if self._find_op == "local":
                self.close_find()
            self._showing_source = source
            if source:
                self._source_kinds.add("markdown")
                if self._code_view is None:
                    delay.start()
                    self.show_text(path, stack=stack)
                    return
                stack.setCurrentWidget(self._code_view)
            else:
                self._source_kinds.discard("markdown")
                if self._code_view is None:
                    self.render_request.cancel()
                    self._active_reader = None
                delay.stop()
                stack.setCurrentWidget(view)
            if self._code_view is not None:
                self._wrap_btn.setVisible(source)
                shell.status.setVisible(source)

        stack.currentChanged.connect(delay.stop)
        shell.mode_changed.connect(switch)
        return stack

    def _build_markdown_web(self, path: str, doc: dict):
        import base64
        from qv.documents import notes_ui
        from PySide6.QtCore import Slot
        from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineScript
        from PySide6.QtWebEngineWidgets import QWebEngineView

        outer = self
        world = QWebEngineScript.ScriptWorldId.ApplicationWorld

        class MarkdownPage(QWebEnginePage):
            def load_images(self, ok):
                if ok:
                    self.runJavaScript("""
                        JSON.stringify(Array.from(new Set(Array.from(document.images, i => i.getAttribute('src'))
                            .filter(s => s && s.length <= 4096 && !s.startsWith('data:')))).slice(0,128))
                    """, world, self.read_images)

            def read_images(self, result):
                sources = json.loads(result) if result else []
                if not sources:
                    return
                remote = any(src.lower().startswith("https://") for src in sources)
                if remote and not self.toggle and SETTINGS["privacy_mode"] == "off" and not outer._snapshot:
                    self.toggle = shell.bar.add_button("Remote Images", "Load HTTPS Images from External Sites", True)
                    self.toggle.setFixedWidth(self.toggle.fontMetrics().horizontalAdvance("Remote Images") + 28)
                    self.toggle.setChecked(SETTINGS["markdown_remote"] == "on")
                    self.toggle.toggled.connect(self.reload_images)
                reader = self.reader = notes_ui.ImageReader(os.path.dirname(path), sources,
                                                            bool(self.toggle and self.toggle.isChecked()))
                self.destroyed.connect(reader.cancelled.set)
                reader.done.connect(self.display_images)
                QThreadPool.globalInstance().start(reader.run)

            reader = toggle = None

            def reload_images(self):
                if self.reader:
                    self.reader.cancelled.set()
                    self.reader = None
                self.setHtml(doc["html"], QUrl.fromLocalFile(path))

            @Slot(object)
            def display_images(self, images):
                if self.sender() is not self.reader:
                    return
                # Keep the data-only CSP and avoid setHtml's 2 MiB URL limit.
                self.runJavaScript("""
                    (() => {
                        const images = %s;
                        for (const img of Array.from(document.images)) {
                            const src = img.getAttribute('src');
                            if (Object.hasOwn(images, src)) {
                                img.removeAttribute('srcset');
                                img.src = images[src];
                            } else if (!img.src.startsWith('data:')) {
                                img.replaceWith(img.alt);
                            }
                        }
                    })()
                """ % json.dumps(images), world)

            def acceptNavigationRequest(self, url, nav_type, is_main_frame):
                if url.scheme() == "quickview-copy":
                    raw = url.toString()[len("quickview-copy:"):]
                    try:
                        code = base64.urlsafe_b64decode(raw.encode("ascii")).decode("utf-8")
                        QApplication.clipboard().setText(code)
                        outer.notify("Copied")
                    except Exception:
                        pass
                    return False
                if nav_type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked:
                    if url.scheme() == "file":
                        target = url.toLocalFile()
                        frag = url.fragment()
                        if os.path.abspath(target) == os.path.abspath(path) and frag:
                            self.runJavaScript(
                                f"document.getElementById({json.dumps(frag)})"
                                "?.scrollIntoView({behavior:'smooth',block:'start'});",
                                QWebEngineScript.ScriptWorldId.ApplicationWorld,
                            )
                            return False
                        if os.path.exists(target):
                            outer._open_folder_child(target)
                            return False
                    elif url.scheme() in ("http", "https", "mailto"):
                        QDesktopServices.openUrl(url)
                        return False
                    return False
                return True

        view = QWebEngineView()
        page = MarkdownPage(self._ensure_web_profile(), view)
        view.setPage(page)
        if path not in self._member_of and not os.path.islink(path):
            page.loadFinished.connect(page.load_images)
        view.setHtml(doc["html"], QUrl.fromLocalFile(path))
        if "notes" in doc:
            def scroll(slug):
                page.runJavaScript(
                    f"document.getElementById({json.dumps(slug)})"
                    "?.scrollIntoView({behavior:'smooth',block:'start'});",
                    QWebEngineScript.ScriptWorldId.ApplicationWorld,
                )
            notes_ui.show_note(self, path, view, doc, scroll)
            shell = self._shell
            if os.path.splitext(path)[1].lower() in MARKDOWN_EXTENSIONS:
                def code_block(index):
                    page.runJavaScript(f"""
                        (() => {{
                            const blocks = document.querySelectorAll('details.code-block');
                            const block = blocks[{index} % blocks.length];
                            if (block) {{
                                block.open = true;
                                block.scrollIntoView({{block:'start'}});
                            }}
                        }})()
                    """, world)

                developer.markdown_controls(self, shell, doc, code_block)
            self._path_actions(shell.inspector, path)
            return

        shell = self._make_shell(self._file_icon(path), ("Formatted", "Source"), "Formatted")
        self._markdown_stack(shell, path, view)

        stats = doc.get("stats") or {}
        words = stats.get("words")
        try:
            size = views.human_size(os.path.getsize(path))
        except OSError:
            size = None
        shell.bar.set_stats([
            ("Format", "Markdown"),
            ("Words", f"{words:,}" if isinstance(words, int) else None),
            ("Reading time", f"{max(1, round(words / 230))} min"
             if isinstance(words, int) else None),
            ("Images", stats.get("images")),
            ("Encoding", stats.get("encoding")),
            ("Size", size),
        ])

        toc = [e for e in doc.get("toc") or [] if isinstance(e, dict)]
        if toc:
            tree = QTreeWidget()
            tree.setHeaderHidden(True)
            tree.setColumnCount(1)
            tree.setIndentation(12)
            tree.setFocusPolicy(Qt.NoFocus)
            last = {}
            for entry in toc:
                title = str(entry.get("title", "")).strip()
                slug = str(entry.get("id", "")).strip()
                level = max(0, int(entry.get("level", 0)))
                if not title:
                    continue
                parent = next((last[d] for d in range(level - 1, -1, -1)
                               if d in last), None)
                item = QTreeWidgetItem(parent) if parent else QTreeWidgetItem(tree)
                item.setText(0, title)
                item.setToolTip(0, title)
                item.setData(0, Qt.UserRole, slug)
                last[level] = item
                for deeper in [d for d in last if d > level]:
                    del last[deeper]
            tree.expandAll()

            def jump(item, _col=0):
                slug = item.data(0, Qt.UserRole) if item is not None else ""
                if slug:
                    page.runJavaScript(
                        f"document.getElementById({json.dumps(slug)})"
                        "?.scrollIntoView({behavior:'smooth',block:'start'});",
                        QWebEngineScript.ScriptWorldId.ApplicationWorld,
                    )

            tree.itemClicked.connect(jump)
            tree.itemActivated.connect(jump)

            panel = QWidget()
            panel.setStyleSheet(self.TOC_STYLE.substitute(self.theme))
            panel.setFixedWidth(views.SIDE_WIDTH)
            lay = QVBoxLayout(panel)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(0)
            head = QLabel(f"Contents  ·  {views.plural(len(toc), 'heading')}")
            head.setObjectName("tocHead")
            head.setStyleSheet(
                f"color: {self.theme['text_soft']}; font-size: 12px;"
                " font-weight: 600; letter-spacing: 0;"
                " padding: 14px 16px 6px 16px;")
            lay.addWidget(head)
            lay.addWidget(tree, 1)
            shell.set_side(panel)
        else:
            insp = shell.inspector
            insp.section("Document")
            for key, label in (("lines", "Lines"), ("links", "Links"),
                               ("code_blocks", "Code blocks")):
                if isinstance(stats.get(key), int):
                    insp.kv(label, f"{stats[key]:,}")
            insp.note("No headings, so there is no contents list.")
            self._path_actions(insp, path)

        avail = self.screen_avail()
        self.set_panel_size(max(920, int(avail.width() * 0.58)),
                            int(avail.height() * 0.85))

    def _markdown_shell(self, path: str, holder, meta: str, page_w: int):
        try:
            stats = json.loads(meta) if meta else {}
        except ValueError:
            stats = {}
        if not isinstance(stats, dict):
            stats = {}
        shell = self._make_shell(self._file_icon(path), ("Formatted", "Source"), "Formatted")
        shell.mode_changed.connect(lambda m: self._set_mode(path, m))
        self._toc_in_shell = True
        shell.set_body(holder)
        words = stats.get("words")
        try:
            size = views.human_size(os.path.getsize(path))
        except OSError:
            size = None
        shell.bar.set_stats([
            ("Format", "Markdown"),
            ("Words", f"{words:,}" if isinstance(words, int) else None),
            ("Reading time", f"{max(1, round(words / 230))} min"
             if isinstance(words, int) else None),
            ("Images", stats.get("images")),
            ("Encoding", stats.get("encoding")),
            ("Size", size),
        ])
        images = stats.get("images") or 0
        if images:
            shell.banner.show_message(
                "Images aren't loaded. Previews never read files next to the "
                "document or connect to the internet.", "info",
                views.plural(images, "image"))
        insp = shell.inspector
        insp.section("Document")
        for key, label in (("lines", "Lines"), ("links", "Links"),
                           ("code_blocks", "Code blocks")):
            if isinstance(stats.get(key), int):
                insp.kv(label, f"{stats[key]:,}")
        insp.note("No headings, so there is no contents list.")
        self._path_actions(insp, path)
        avail = self.screen_avail()
        self.set_panel_size(page_w + 28 + 14 + views.SIDE_WIDTH + 2,
                            int(avail.height() * 0.85))

    # ---------------------------------------------------------------- epub
    # A book goes through the page pipeline PDFs and office documents use:
    # the jail lays the spine out as pages and streams them, and the header
    # of that stream carries the table of contents, which is a property of
    # the layout that produced the pages and so can only be computed there.

    def show_epub(self, path: str):
        avail = self.screen_avail()
        page_w = max(int(avail.width() * 0.55) - 44, 400)
        self._page_scale = scale = self.page_scale()
        try:
            st = os.stat(path)
        except OSError as exc:
            self.show_message(str(exc))
            return

        def page_key(i: int) -> str:
            return cache_key(path, st, page_w, 0, f"epub-{BOOK_THEME}{i}@{scale:g}")

        toc_key = cache_key(path, st, page_w, 0, "toc2")
        extra = {"name": os.path.basename(path), "theme": BOOK_THEME}
        self._load_pages(path, page_key, page_w, "epub", extra, toc_key)

    # ------------------------------------------------------------ contents
    # One sidebar for two kinds of document: a PDF's bookmarks (op
    # "pdfoutline") and a book's chapters (folded into the "epub" render's
    # header). Both arrive as [{title, level, page}] and are shown by the
    # same tree, so the reader gets the same button in the same corner
    # whichever one is open.

    TOC_STYLE = Template("""
        QWidget { background-color: $bg_alt; }
        #tocHead {
            color: $text_head; font-size: 11px; font-weight: 600;
            padding: 10px 12px 6px 12px; letter-spacing: 1px;
        }
        QTreeWidget {
            background-color: $bg_alt; color: $tree_text; border: none;
            border-right: 1px solid $line; font-size: 12px;
            outline: none; padding: 6px 0;
        }
        QTreeWidget::item { padding: 4px 2px; border-radius: 4px; }
        QTreeWidget::item:hover { background-color: $tree_hover; }
        QTreeWidget::item:selected {
            background-color: $sel_tree; color: $sel_text;
        }
        QTreeWidget::branch { background: transparent; }
    """)

    def _fetch_outline(self, path: str, toc_key: str, page_w: int):
        """Ask the jail for a PDF's bookmarks, alongside the page render.

        page_w goes with the request because a bookmark's destination comes
        back as an offset into the rendered page, which only means anything
        at the width the pages are rendered at.
        """
        blob = None

        def on_frame(payload: bytes):
            nonlocal blob
            blob = payload

        def on_done(ok: bool, error: str):
            if not ok:
                log.debug("no outline for %s (%s)", path, error[:200])
                return
            try:
                entries = json.loads(blob or b"[]")
            except ValueError:
                log.warning("outline worker sent malformed json: %s", path)
                return
            self._set_toc(path, entries, toc_key)

        self._toc_request.start(
            path,
            {"op": "pdfoutline", "page_w": page_w,
             "max_pages": PDF_MAX_PAGES},
            on_frame, on_done,
        )

    def _set_toc(self, path: str, entries: list, toc_key: str = None):
        """Adopt a table of contents, cache it, and show its button."""
        if path != self.current_path:
            return  # the reader moved on while the worker was parsing
        entries = [e for e in entries if isinstance(e, dict)]
        self._toc_entries = entries
        if toc_key:
            # Cached even when empty: that a document has no contents is
            # itself the answer, and one worth not asking for twice.
            cache_write(toc_key, json.dumps(entries).encode())
        self.titlebar.toc_btn.setVisible(bool(entries) and not self._toc_in_shell)
        self.titlebar.toc_btn.setChecked(self._toc_open and bool(entries))
        self._refresh_toc()

    def _refresh_toc(self):
        """Rebuild the sidebar for whatever is in _toc_entries."""
        if self._toc_body is None:
            return  # nothing that can hold a sidebar is showing
        if self._toc_sidebar is not None:
            self._toc_body.removeWidget(self._toc_sidebar)
            self._toc_sidebar.deleteLater()
            self._toc_sidebar = None
        if not self._toc_entries:
            return
        self._toc_sidebar = self._build_toc(self._toc_entries)
        if self._toc_in_shell and self._shell is not None:
            # Markdown: the contents are the shell's sidebar, on the right,
            # shown and hidden by the stats bar's sidebar button.
            self._toc_sidebar.setFixedWidth(views.SIDE_WIDTH)
            self._shell.set_side(self._toc_sidebar)
            return
        self._toc_body.insertWidget(0, self._toc_sidebar)
        self._toc_sidebar.setVisible(self._toc_open)
        self._size_page_view()

    def _build_toc(self, entries: list) -> QWidget:
        tree = QTreeWidget()
        tree.setHeaderHidden(True)
        tree.setColumnCount(2)
        tree.setIndentation(12)
        tree.setFocusPolicy(Qt.NoFocus)  # keys stay with the preview
        # Levels come from the document, so they can skip a step (a level-3
        # bookmark under a level-1 one) or start deep. Each entry hangs off
        # the nearest shallower one that came before it, which is what the
        # document meant however it numbered things.
        last = {}
        for entry in entries:
            title = str(entry.get("title", "")).strip()
            if not title:
                continue
            try:
                page = int(entry.get("page", 0))
                level = max(0, int(entry.get("level", 0)))
            except (TypeError, ValueError):
                continue
            parent = None
            for depth in range(level - 1, -1, -1):
                if depth in last:
                    parent = last[depth]
                    break
            item = QTreeWidgetItem(parent) if parent else QTreeWidgetItem(tree)
            item.setText(0, title)
            item.setText(1, str(page + 1))
            item.setToolTip(0, f"{title}  ·  page {page + 1}")
            item.setForeground(1, QColor(self.theme["text_muted"]))
            item.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
            try:
                offset = max(0, int(entry.get("y", 0)))
            except (TypeError, ValueError):
                offset = 0
            item.setData(0, Qt.UserRole, (page, offset))
            last[level] = item
            for deeper in [d for d in last if d > level]:
                del last[deeper]
        tree.expandAll()
        # The page-number column takes what it needs and the titles get the
        # rest. Without turning the last section's stretch off, Qt gives the
        # slack to the numbers and elides every title at half width.
        tree.header().setStretchLastSection(False)
        tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        tree.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        tree.itemClicked.connect(self._toc_clicked)
        tree.itemActivated.connect(self._toc_clicked)

        panel = QWidget()
        self._set_theme_style(panel, self.TOC_STYLE)
        panel.setFixedWidth(TOC_WIDTH)
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        head = QLabel("Contents")
        head.setObjectName("tocHead")
        if self._toc_in_shell:
            # Inside a rich view: one heading style with the inspector, and
            # no page numbers — a continuous document has no pages.
            tree.setColumnHidden(1, True)
            head.setText(f"Contents  ·  {views.plural(len(entries), 'heading')}")
            head.setStyleSheet(
                f"color: {self.theme['text_soft']}; font-size: 12px;"
                " font-weight: 600; letter-spacing: 0;"
                " padding: 14px 16px 6px 16px;")
        lay.addWidget(head)
        lay.addWidget(tree, 1)
        return panel

    def _toc_clicked(self, item, _column: int = 0):
        where = item.data(0, Qt.UserRole)
        if isinstance(where, (tuple, list)) and len(where) == 2:
            self.scroll_to_page(int(where[0]), int(where[1]))

    def toggle_toc(self):
        """The titlebar's ☰ : show or hide the chapter sidebar."""
        self._toc_open = not self._toc_open
        self.titlebar.toc_btn.setChecked(self._toc_open)
        if self._toc_sidebar is not None:
            self._toc_sidebar.setVisible(self._toc_open)
        self._size_page_view()

    def scroll_to_page(self, page: int, offset: int = 0):
        """Put a point on a page at the top of the view.

        offset is how far down that page the entry actually sits. Scrolling
        to the top of the page is not enough: a page here is routinely
        taller than the window (2326 px against 1451 on a 3072x1728 screen),
        so five sections of one chapter would all scroll to the same place
        and clicking any of them would look like nothing happening.
        """
        if self._page_scroll is None or not 0 <= page < len(self._pdf_labels):
            return
        label = self._pdf_labels[page]
        top = label.mapTo(self._page_scroll.widget(), QPoint(0, 0)).y()
        # Never past the end of the page it belongs to.
        top += max(0, min(offset, label.height() - 1))
        bar = self._page_scroll.verticalScrollBar()
        bar.setValue(max(0, top - 14))  # 14 = the column's top margin

    def _size_page_view(self):
        """Size the panel for the page column, plus the sidebar if open."""
        if self._page_size is None or self._lock_panel_size:
            return
        w, h = self._page_size
        if self._shell and self._shell.side_btn and self._side_open:
            w += views.SIDE_WIDTH
        showing = self._toc_sidebar is not None and self._toc_open
        self.set_panel_size(w + (TOC_WIDTH if showing else 0), h)

    # ------------------------------------------------------------ find
    # Ctrl+F over a PDF. The daemon owns no parser, so the query goes to a
    # jailed worker (op "pdfsearch") which answers with match rectangles
    # already in page pixels; everything here is navigation and painting.

    def _set_nav_shortcuts(self, on: bool):
        for sc in self._nav_shortcuts:
            sc.setEnabled(on)
        self._sync_vertical_keys()

    def _sync_vertical_keys(self):
        on = self._nav_shortcuts[0].isEnabled()
        updown = SETTINGS["navigation_keys"] == "up-down"
        keys = (Qt.Key_Up, Qt.Key_Down) if updown else (Qt.Key_Left, Qt.Key_Right)
        for sc, key in zip(self._page_keys, keys):
            sc.setKey(QKeySequence(key))
        interactive = self.current_kind in ("folder", "archive", "csv", "json", "sheets", "extra", "plist", "compare")
        for sc in self._vertical_keys:
            sc.setEnabled(on and not updown and (self._dolphin is not None or not interactive))

    def _search_target(self):
        if self._shell:
            if self.current_kind == "sheets":
                body = self._shell.body()
                if isinstance(body, QStackedWidget):
                    body = body.currentWidget()
                tabs = body.findChild(QTabWidget)
                if tabs:
                    return tabs.currentWidget()
            return navigation.search_target(self._shell)
        wrap = self.content.currentWidget()
        if wrap:
            tabs = wrap.findChild(QTabWidget)
            return tabs.currentWidget() if tabs else wrap.findChild(QTableWidget)

    def open_find(self):
        if self._shell and isinstance(self._shell.body(), navigation.TreeMap):
            self._show_folder_listing()
        if self._find_bar is None:
            if self._search_target() is None:
                return
            self._find_bar = self._build_find_bar()
            self._find_input.setPlaceholderText("Find in preview…")
            host = self._shell or self.content.currentWidget()
            host.layout().insertWidget(1 if self._shell else 0, self._find_bar)
            self._find_op = "local"
            self._find_input.textChanged.connect(self._find_submit)
        self._find_bar.show()
        self._find_input.setFocus()
        self._find_input.selectAll()

    def close_find(self):
        if self._find_bar is None:
            return
        self._find_bar.hide()
        self._set_nav_shortcuts(True)
        self._reset_find()

    def _reset_find(self):
        self._find_request.cancel()
        self._find_hits = []
        self._find_of = None
        self._find_at = -1
        self._paint_matches()
        self._find_label.setText("")

    def _build_find_bar(self) -> QWidget:
        from qv.preview import action_ui

        bar = QWidget()
        row = QHBoxLayout(bar)
        row.setContentsMargins(14, 8, 14, 0)
        row.setSpacing(6)
        self._find_input = QLineEdit()
        self._find_input.setClearButtonEnabled(True)
        self._find_input.setPlaceholderText("Find in document…")
        self._find_input.setAccessibleName("Find in Document")
        self._set_theme_style(self._find_input, Template(
            "QLineEdit { background:$surface_alt; color:$text;"
            " border:1px solid $input_border; border-radius:$radius_btn;"
            " padding:5px 8px; }"
            "QLineEdit:focus { border-color:$ring; }"
        ))
        # The nav shortcuts are single keys and outrank this field's own key
        # events, so they are off precisely while it holds focus.
        self._find_input.focusInEvent = self._wrap_focus(
            self._find_input.focusInEvent, False
        )
        self._find_input.focusOutEvent = self._wrap_focus(
            self._find_input.focusOutEvent, True
        )
        self._find_input.returnPressed.connect(self._find_submit)
        self._find_input.keyPressEvent = self._find_keys(
            self._find_input.keyPressEvent
        )
        self._find_label = QLabel("")
        self._set_theme_style(self._find_label, Template("color:$text_faint;"))
        prev_btn = action_ui.FramedButton(radius=4)
        next_btn = action_ui.FramedButton(radius=4)
        close_btn = action_ui.FramedButton(radius=4)
        for b, name, icon_name, fn in (
            (prev_btn, "Previous Match", "chevron-left", lambda: self._find_step(-1)),
            (next_btn, "Next Match", "chevron-right", lambda: self._find_step(+1)),
            (close_btn, "Close Find", "x", self.close_find),
        ):
            b.setAccessibleName(name)
            b.setToolTip(name)
            b.setIcon(theme.icon(icon_name, self.theme["text"]))
            b.setIconSize(QSize(14, 14))
            b.setFixedSize(26, 26)
            self._set_theme_style(b, Template(
                "QPushButton { background:$surface_alt; color:$text;"
                " border:1px solid $input_border;"
                " border-radius:$radius_btn; padding:0; }"
                "QPushButton:hover { background:$input_hover; }"
            ))
            b.setFocusPolicy(Qt.NoFocus)  # never steal focus from the field
            b.clicked.connect(fn)
        row.addWidget(self._find_input, 1)
        row.addWidget(self._find_label)
        row.addWidget(prev_btn)
        row.addWidget(next_btn)
        row.addWidget(close_btn)
        bar.hide()
        return bar

    def _find_keys(self, original):
        """Escape closes the find row; Enter steps, Shift+Enter steps back.

        Escape is handled here rather than by the window shortcut because
        that one is disabled while this field has focus — and it should be:
        the first Escape belongs to the find row, only the second to the
        preview.
        """
        def handler(event):
            if event.key() == Qt.Key_Escape:
                self.close_find()
                self.setFocus()
                return
            if event.key() in (Qt.Key_Return, Qt.Key_Enter):
                if self._find_hits and self._find_input.text() == self._find_of:
                    # Same query as the standing results: step, don't re-run.
                    self._find_step(
                        -1 if event.modifiers() & Qt.ShiftModifier else +1
                    )
                    return
                self._find_submit()
                return
            original(event)
        return handler

    def _wrap_focus(self, original, nav_on: bool):
        def handler(event):
            self._set_nav_shortcuts(nav_on)
            original(event)
        return handler

    def _find_submit(self):
        query = self._find_input.text()
        if self._find_op == "local":
            from itertools import islice
            view = self._search_target()
            self._find_of = query
            self._find_hits = list(islice(navigation.matches(view, query), 1000)) if view else []
            self._find_at = -1
            self._find_loose = False
            self._find_label.setText("No Matches" if query else "")
            if self._find_hits:
                self._find_step(1)
            return
        if not query or self._find_path is None or self._find_job is not None:
            return
        self._find_label.setText("…")
        self._find_of = query
        got = {"blob": None}

        def on_frame(data: bytes):
            got["blob"] = data

        def on_done(ok: bool, error: str):
            try:
                payload = json.loads(got["blob"]) if ok and got["blob"] else {}
            except (ValueError, TypeError):
                payload = {}
            if not ok:
                log.warning("find failed: %s (%s)", self._find_path, error[:200])
            self._find_hits = payload.get("matches", [])
            self._find_at = 0 if self._find_hits else -1
            if not self._find_hits:
                self._find_label.setText("no matches")
            else:
                self._find_scroll_to(self._find_at)
            self._paint_matches()
            self._update_find_label(
                payload.get("capped", False), payload.get("loose", False)
            )

        job = {"op": self._find_op, "query": query,
               "page_w": self._find_page_w, "max_pages": PDF_MAX_PAGES}
        if self._find_op == "epubsearch":
            # The book has to be laid out again to place a match, and a
            # different palette is a different style sheet — so the search
            # is told which one the pages on screen were rendered with.
            job["theme"] = BOOK_THEME
        self._find_request.start(self._find_path, job, on_frame, on_done)

    def _update_find_label(self, capped: bool = None, loose: bool = None):
        if not self._find_hits:
            return
        if capped is not None:
            self._find_capped = capped
        if loose is not None:
            self._find_loose = loose
        total = f"{len(self._find_hits)}{'+' if self._find_capped else ''}"
        # "≈" means the exact phrase was not in the text layer and the hits
        # come from the spaces-ignored fallback — the reader should know the
        # match is the renderer's best guess, not a literal one.
        mark = " ≈" if self._find_loose else ""
        self._find_label.setText(f"{self._find_at + 1} / {total}{mark}")

    def _find_step(self, delta: int):
        if not self._find_hits:
            return
        self._find_at = (self._find_at + delta) % len(self._find_hits)
        if self._find_op == "local":
            navigation.reveal(self._search_target(), self._find_hits[self._find_at])
            self._update_find_label(len(self._find_hits) == 1000)
            return
        self._find_scroll_to(self._find_at)
        self._paint_matches()
        self._update_find_label()

    def _find_scroll_to(self, index: int):
        if not (0 <= index < len(self._find_hits)) or self._find_scroll is None:
            return
        hit = self._find_hits[index]
        page, rects = hit.get("page", 0), hit.get("rects") or []
        if not rects or not 0 <= page < len(self._pdf_labels):
            return
        # First rectangle: a match wrapped over a line break has one per
        # line, and the reader wants to land where it starts.
        x, y, w, h = rects[0]
        label = self._pdf_labels[page]
        # Map the match into the scrolled column's coordinates, then ask for
        # it with a generous margin so it lands mid-view rather than jammed
        # against the top edge.
        col = self._find_scroll.widget()
        top_left = label.mapTo(col, QPoint(int(x), int(y)))
        self._find_scroll.ensureVisible(
            top_left.x() + int(w) // 2, top_left.y() + int(h) // 2,
            80, self._find_scroll.viewport().height() // 2,
        )

    def _paint_matches(self):
        """Push the current hits onto each page's overlay.

        One hit can be several rectangles — a phrase that wraps over a line
        break — so the overlay is told the span belonging to the current
        match rather than a single index.
        """
        per_page = {}
        current = {}
        for i, hit in enumerate(self._find_hits):
            page = hit.get("page", 0)
            rects = [tuple(int(v) for v in r) for r in hit.get("rects") or []]
            if not rects:
                continue
            start = len(per_page.setdefault(page, []))
            per_page[page].extend(rects)
            if i == self._find_at:
                current = {page: range(start, start + len(rects))}
        for page, overlay in enumerate(self._pdf_overlays):
            if overlay is None:
                continue
            overlay.set_matches(per_page.get(page, []), current.get(page))

    def _pdf_fill_page(self, i: int, img: QImage):
        """Put a decoded page into its placeholder."""
        if not 0 <= i < len(self._pdf_labels):
            return
        label = self._pdf_labels[i]
        if self.current_kind in ("pdf", "office", "sheets"):
            self._outcome.record(img.text("QuickView:Renderer"), page=True)
        # Shown at logical size with all its pixels: the ratio is the one
        # the worker actually rendered at, read off the page itself.
        try:
            ratio = float(img.text("QuickView:Scale") or 1.0)
        except ValueError:
            ratio = 1.0
        img.setDevicePixelRatio(max(ratio, 1.0))
        size = img.deviceIndependentSize().toSize()
        if label.size() != size:  # an estimate that missed
            label.setFixedSize(size)
            overlay = self._pdf_overlays[i] if i < len(self._pdf_overlays) else None
            if overlay is not None:
                overlay.setGeometry(0, 0, size.width(), size.height())
        label.setPixmap(QPixmap.fromImage(img))
        # The placeholder's template goes too, or the next scheme change
        # would paint the grey back behind a rendered page.
        label.setProperty("quickviewThemeStyle", None)
        label.setStyleSheet("")
        if self.current_kind in ("office", "pdf") and self._shell:
            grid = self._shell.findChild(QListWidget, "slideGrid")
            if grid and i < grid.count():
                grid.item(i).setIcon(QIcon(label.pixmap().scaled(
                    grid.iconSize(), Qt.KeepAspectRatio, Qt.SmoothTransformation)))

    def _pdf_show_cached(
        self, path: str, page_key, page_w: int, total: int, img0: QImage,
        op: str = "pdf", extra: dict = None
    ):
        # Fill cached pages one per event-loop turn: page 1 paints
        # immediately and a 50-page reopen never freezes input.
        count = min(total, PDF_MAX_PAGES)
        # Sizes come from the cached PNGs' headers — 24 bytes each, no
        # decode — so the column is the right height before any page is
        # decoded. A page missing from the cache falls back to page 1's
        # size; the resumed render corrects it when it lands.
        fallback = (img0.width(), img0.height())
        sizes = [fallback]
        for i in range(1, count):
            head = cache_read_head(page_key(i))
            sizes.append((head and png_size(head)) or fallback)
        lay = self._pdf_begin_view(
            path, total, sizes, op=op, page_w=page_w,
            meta=img0.text("QuickView:Stats"),
        )
        gen = object()
        self._pdf_gen = gen
        state = {"i": 0}

        def step():
            if self._pdf_gen is not gen:
                return  # the view was cleared under us
            i = state["i"]
            if i >= count:
                return
            img = (
                img0 if i == 0
                else QImage.fromData(cache_read(page_key(i)) or b"")
            )
            if img.isNull():
                # A page is missing (the pruner dropped it, or an earlier
                # render was cut short when the panel closed). Resume the
                # render at that page and keep appending to the view we
                # already built: restarting from page 0 would throw away
                # what is on screen and jump the reader back to the top.
                log.debug("pdf cache incomplete at page %d: %s", i, path)
                self._pdf_gen = None  # stop this stepper; the job takes over
                self._pdf_render(
                    path, page_key, page_w, start=i, lay=lay, op=op, extra=extra
                )
                return
            self._pdf_fill_page(i, img)
            state["i"] = i + 1
            QTimer.singleShot(0, step)

        step()

    def _pdf_render(self, path: str, page_key, page_w: int, start: int = 0,
                    lay=None, op: str = "pdf", extra: dict = None,
                    on_doc=None, toc_key: str = None):
        """Render pages start.. into the view, streaming from the jail.

        With lay given the pages append to an existing page column (a
        resumed partial cache); otherwise the column is created when the
        first page arrives.
        """
        if lay is None:
            self._clear_widgets()
            self._show_loading()
            self._pdf_labels = []
        # got: frames received, which is what fixes a page's number;
        # shown: pages actually on screen. They differ when a page fails to
        # decode, and the page number must not slide down to fill that gap —
        # caching the next page under the failed page's key would put every
        # later page one position too low, and a cache that wrong looks
        # complete on the next open.
        state = {"got": 0, "shown": 0, "lay": lay}

        def on_frame(png: bytes):
            if on_doc is not None and self._render_job.header.get("kind") == "doc":
                # Not page images: a thumbnail-and-text payload, which is
                # what a slide deck answers with.
                if on_doc(png):
                    state["shown"] += 1
                return
            page = start + state["got"]
            state["got"] += 1
            img = QImage.fromData(png)
            if img.isNull():
                # Left uncached, so the next open resumes the render here.
                log.warning("pdf page %d decode failed: %s", page, path)
                return
            if state["lay"] is None:
                try:
                    total = int(img.text("QuickView:PageCount"))
                except ValueError:
                    # No usable tEXt chunk — fall back to what the worker
                    # said it would stream.
                    total = self._render_job.header.get("count", page + 1)
                # Page 1's size stands in for the rest until they arrive:
                # pages of one document almost always match, and any that
                # does not is corrected as it lands. What matters is that
                # the column is its full height before the reader scrolls.
                count = min(total, PDF_MAX_PAGES)
                log.debug("pdf first page: %s", path)
                # A book's chapters ride on the render's header: they come
                # out of the same layout pass that produced these pages, so
                # they are here before the view that shows them is built.
                header_toc = self._render_job.header.get("toc")
                if header_toc is not None:
                    self._set_toc(path, header_toc, toc_key)
                state["lay"] = self._pdf_begin_view(
                    path, total, [(img.width(), img.height())] * count,
                    op=op, page_w=page_w, meta=img.text("QuickView:Stats"),
                )
            cache_write(page_key(page), png)
            self._pdf_fill_page(page, img)
            state["shown"] += 1

        def on_done(ok: bool, error: str):
            if state["shown"] == 0 and start == 0:
                log.warning("%s render failed: %s (%s)", op, path, error[:500])
                self._clear_widgets()
                self.show_fallback(
                    path, self.mime_db.mimeTypeForFile(path).name()
                )
            elif not ok:
                # Keep the pages that made it; just note the truncation.
                log.warning("pdf render truncated: %s (%s)", path, error[:500])

        job = {"op": op, "page_w": page_w, "max_pages": PDF_MAX_PAGES,
               "start": start, "scale": self._page_scale}
        if extra:
            job.update(extra)
        self.render_request.start(path, job, on_frame, on_done)

    # ------------------------------------------------------------ media
    # Audio and video are decoded by workers/media.py inside the jail, which
    # also owns the audio clock (so Qt keeps doing A/V sync in there). What
    # arrives here is finished RGB frames in shared memory plus position
    # updates — the daemon runs no demuxer and no codec.

    def show_media(self, path: str, video: bool):

        autoplay = SETTINGS.get("media_autoplay", "on") == "on"
        loop = SETTINGS.get("media_loop") == "on"
        controls = QHBoxLayout()
        controls.setContentsMargins(14, 0, 14, 0)
        slider = SeekSlider(Qt.Horizontal)
        slider.setRange(0, 0)
        time_lbl = QLabel("0:00 / 0:00")
        wrap = media_tools.VideoPanel(controls, slider, time_lbl) if video else QWidget()
        lay = QVBoxLayout(wrap)
        lay.setContentsMargins(0, 0, 0, 8)
        lay.setSpacing(6)

        avail = self.screen_avail()
        if video:
            surface = QLabel()
            surface.setAlignment(Qt.AlignCenter)
            surface.setStyleSheet("background: black;")
            surface.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
            captions = QVBoxLayout(surface)
            captions.addStretch()
            subtitle = QLabel()
            subtitle.setObjectName("subtitle")
            subtitle.setTextFormat(Qt.PlainText)
            subtitle.setAlignment(Qt.AlignCenter)
            subtitle.setWordWrap(True)
            subtitle.setStyleSheet(media_tools.subtitle_style(
                SETTINGS["subtitle_size"], SETTINGS["subtitle_colour"], SETTINGS["subtitle_opacity"]))
            subtitle.hide()
            captions.addWidget(subtitle)
            lay.addWidget(surface, 1)
            max_w = int(avail.width() * 0.6)
            max_h = int(avail.height() * 0.65)
        else:
            surface = None
            audio_box, art, audio_title, audio_sub = media_tools.audio_cover(
                theme.icon("music", self.theme["ring"]).pixmap(96, 96), SETTINGS["artwork_blur"], self.theme)
            art.setVisible(SETTINGS.get("media_artwork", "on") == "on")
            audio_title.setText(os.path.basename(path))
            abox = audio_box.layout()
            lay.addWidget(audio_box, 1)
            # Audio still needs a frame budget for cover art the decoder may
            # emit; keep it small.
            max_w, max_h = 640, 640

        def set_icon(button, label, name):
            button.setIcon(theme.icon(name, self.theme["text_bright"]))
            button.setToolTip(label)
            button.setAccessibleName(label)

        play_btn, loop_btn, mute_btn = QPushButton(), QPushButton(), QPushButton()
        for button in (play_btn, loop_btn, mute_btn):
            button.setObjectName("tocBtn")
            button.setFlat(True)
            button.setFixedSize(36, MEDIA_BUTTON_H)
            button.setIconSize(QSize(18, 18))
        loop_btn.setCheckable(True)
        loop_btn.setChecked(loop)
        set_icon(loop_btn, "Loop", "repeat")

        def show_play_state(playing):
            if playing:
                set_icon(play_btn, "Pause", "pause")
            else:
                set_icon(play_btn, "Play", "play")

        def show_mute_state(muted):
            if muted:
                set_icon(mute_btn, "Unmute", "volume-x")
            else:
                set_icon(mute_btn, "Mute", "volume-2")

        show_play_state(autoplay)
        show_mute_state(False)
        speed_btn = QPushButton("1×")
        speed_btn.setObjectName("openBtn")
        speed_btn.setToolTip("Playback Speed")
        speed_btn.setFixedSize(MEDIA_BUTTON_W, MEDIA_BUTTON_H)
        speed_menu = QMenu(speed_btn)
        speed_btn.setMenu(speed_menu)
        controls.addWidget(play_btn)
        controls.addWidget(slider, 1)
        controls.addWidget(time_lbl)
        controls.addStretch(0)
        controls.addWidget(loop_btn)
        controls.addWidget(speed_btn)
        controls.addWidget(mute_btn)
        lay.addLayout(controls)
        slider.setAccessibleName("Seek")
        command = media_tools.command(find_bwrap(), sandbox_flags)
        timeline_enabled = SETTINGS["video_thumbnails" if video else "audio_waveform"] == "on"
        timeline = (media_tools.Timeline(path, slider, lay, video, self.theme, command)
                    if command and timeline_enabled else None)

        # Playing and the track list share the frame: a stack rather than
        # swapping widgets, so playback carries on behind the list.
        stack = QStackedWidget()
        stack.addWidget(wrap)
        tracks = QLabel("Reading streams…")
        tracks.setAlignment(Qt.AlignCenter)
        stack.addWidget(tracks)
        modes = ("Play", "Streams")
        if command and SETTINGS.get("enhanced_previews", "on") == "on":
            modes += ("Storyboard" if video else "Spectrogram",)
        insights = SETTINGS.get("enhanced_previews") == "on" and SETTINGS.get("media_insights", "on") == "on"
        cue_mode = "Transcript" if video else "Lyrics"
        if insights:
            modes += (cue_mode,)
        shell = self._make_shell(self._file_icon(path), modes, "Play")
        analysis = None
        if "Storyboard" in modes or "Spectrogram" in modes:
            analysis = media_tools.Analysis(path, command, slider, video, shell,
                                            SETTINGS["storyboard_columns"], SETTINGS["storyboard_interval"])
            stack.addWidget(analysis)
        if insights and not video:
            shell.audio_cues = media_tools.CuePoints(slider, self.theme)
            shell.audio_cues.attach(shell.inspector)
            for view in (timeline, analysis):
                if view:
                    view.cues = shell.audio_cues
                    shell.audio_cues.changed.connect(view.update)
        if insights:
            shell.cues = media_inspector.Cues(self)
            shell.set_mode_visible(cue_mode, False)
            stack.addWidget(shell.cues)
        shell.set_body(stack)
        shell.mode_changed.connect(lambda m: stack.setCurrentIndex(modes.index(m)))
        self._media_stack = stack
        try:
            size = views.human_size(os.path.getsize(path))
        except OSError:
            size = None
        shell.bar.set_stats([("Size", size)])
        if not video:
            self.set_panel_size(1060, 720)

        def fmt(ms):
            s = max(int(ms), 0) // 1000
            return f"{s // 60}:{s % 60:02d}"

        def fit_time_lbl():
            # The readout follows the handle during a drag, so a clip
            # crossing 9:59 into 10:00 would widen the label, shrink the
            # slider next to it and move the value out from under the
            # cursor. Widened once per duration instead — the position
            # never formats longer than the duration does — which happens
            # before playback starts and never mid-drag. Measured after
            # the panel stylesheet is on, unlike the buttons above.
            longest = f"{fmt(state['duration'])} / {fmt(state['duration'])}"
            time_lbl.setFixedWidth(
                time_lbl.fontMetrics().horizontalAdvance(longest) + 4
            )

        state = {"duration": 0, "playing": autoplay, "rate": 1.0,
                 "muted": False, "loop": loop, "position": 0}
        fit_time_lbl()

        def on_frame(img: QImage):
            if surface is None:
                if not img.isNull():
                    art.setPixmap(QPixmap.fromImage(img))
                return
            pix = QPixmap.fromImage(img)
            if pix.width() > surface.width() or pix.height() > surface.height():
                pix = pix.scaled(
                    surface.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation
                )
            surface.setPixmap(pix)

        def on_meta(msg):
            state["duration"] = msg.get("duration", 0)
            slider.setRange(0, state["duration"])
            fit_time_lbl()
            time_lbl.setText(f"{fmt(slider.value())} / {fmt(state['duration'])}")

        def on_subtitle(msg):
            if video:
                text = str(msg.get("text", ""))[:2048]
                subtitle.setText(text)
                subtitle.setVisible(bool(text))

        clip_end = None

        def on_position(msg):
            nonlocal clip_end
            p = msg.get("position", 0)
            if clip_end is not None and p >= clip_end:
                p = clip_end
                clip_end = None
                self.media.send({"t": "pause"})
                state["playing"] = False
                show_play_state(False)
            if slider.isSliderDown():
                # Mid-drag: the player is still reporting where it was, and
                # writing that back would drag the handle out from under the
                # cursor until the seek lands. The readout still follows the
                # handle, so the drag shows where it is going to land.
                p = slider.value()
            else:
                slider.blockSignals(True)
                slider.setValue(p)
                slider.blockSignals(False)
            state["position"] = p
            if insights:
                shell.cues.sync(p)
            time_lbl.setText(f"{fmt(p)} / {fmt(state['duration'])}")
            if timeline is not None and not video:
                timeline.update()
            if analysis is not None and not video:
                analysis.update()

        def on_eof(_msg=None):
            nonlocal clip_end
            if clip_end is not None:
                clip_end = None
            elif state["loop"]:
                self.media.send({"t": "seek", "position": 0})
                self.media.send({"t": "play"})
                state["playing"] = True
                show_play_state(True)
                return
            state["playing"] = False
            show_play_state(False)

        def on_error(msg):
            error = msg if isinstance(msg, str) else msg.get("error", "failed")
            log.warning("media playback failed: %s (%s)", path, error[:500])
            if self.current_path != path:
                return
            self.clear_content()
            self.show_fallback(path, self.mime_db.mimeTypeForFile(path).name())

        self.media = MediaSession(
            self, path, max_w, max_h,
            {
                "frame": on_frame, "meta": on_meta, "position": on_position,
                "eof": on_eof, "error": on_error, "subtitle": on_subtitle,
            },
        )

        def toggle():
            nonlocal clip_end
            clip_end = None
            state["playing"] = not state["playing"]
            self.media.send({"t": "play" if state["playing"] else "pause"})
            show_play_state(state["playing"])

        def set_rate(rate: float):
            state["rate"] = rate
            # %g so 1.0 reads as "1×" and 1.25 keeps its decimals.
            speed_btn.setText(f"{rate:g}×")
            for act in speed_menu.actions():
                act.setChecked(act.data() == rate)
            self.media.send({"t": "rate", "rate": rate})

        for rate in PLAYBACK_RATES:
            action = speed_menu.addAction(f"{rate:g}×")
            action.setCheckable(True)
            action.setChecked(rate == 1.0)
            action.setData(rate)
            action.triggered.connect(
                lambda _checked=False, r=rate: set_rate(r)
            )

        def toggle_mute():
            state["muted"] = not state["muted"]
            show_mute_state(state["muted"])
            self.media.send({"t": "mute", "muted": state["muted"]})

        def toggle_loop():
            state["loop"] = not state["loop"]
            loop_btn.setChecked(state["loop"])

        play_btn.clicked.connect(toggle)
        loop_btn.clicked.connect(lambda: toggle_loop())
        mute_btn.clicked.connect(toggle_mute)

        def seek(p):
            nonlocal clip_end
            clip_end = None
            on_position({"position": p})
            self.media.send({"t": "seek", "position": p})

        def play_clip(start, end):
            nonlocal clip_end
            seek(start)
            clip_end = end
            self.media.send({"t": "play"})
            state["playing"] = True
            show_play_state(True)

        if command and not video:
            clip = media_tools.ClipRange(self, path, command, slider, controls, lay, play_clip)
            if hasattr(shell, "audio_cues"):
                shell.audio_cues.clip = clip
            if timeline:
                timeline.clip = clip
                for field in (clip.start, clip.end):
                    field.timeChanged.connect(lambda: timeline.update())

        slider.valueChanged.connect(seek)
        self._media_controls = {
            "toggle": toggle, "toggle_mute": toggle_mute,
            "toggle_loop": toggle_loop, "set_rate": set_rate,
            "state": state, "info": None, "command": command,
            "buttons": controls, "icon": set_icon, "seek": seek, "subtitle": subtitle if video else None,
            "art_layout": abox if not video else None, "art": art if not video else None,
            "set_audio_labels": (
                None if video else (audio_title, audio_sub)),
        }
        self._probe_media(path, shell, stack)

    # ---------------------------------------------------------------- text
    # Text goes through the jail like everything else, for one reason: the
    # highlighter. Pygments lexers are regexes, and a file written to make
    # one backtrack would wedge whichever process runs it — which must not
    # be the one holding the window and the IPC socket. The worker sends
    # back the text plus colour spans; the daemon paints ranges and parses
    # nothing. If the sandbox is unavailable, show_text_direct() below reads
    # the bytes here instead, unhighlighted.

    LANGUAGE_NAMES = {"und": "", "zxx": "None", "mul": "Multiple"}

    def _language(self, code):
        if not code:
            return ""
        code = str(code)
        if code in self.LANGUAGE_NAMES:
            return self.LANGUAGE_NAMES[code]
        from PySide6.QtCore import QLocale
        try:
            lang = QLocale.codeToLanguage(code, QLocale.LanguageCodeType.ISO639)
            if lang != QLocale.Language.AnyLanguage:
                return QLocale.languageToString(lang)
        except (AttributeError, TypeError):
            pass
        return code

    @staticmethod
    def _short_codec(name):
        name = str(name or "")
        return name.split(" / ")[0].split(" (")[0] or "Unknown"

    @staticmethod
    def _clock(seconds):
        if not isinstance(seconds, (int, float)) or seconds < 0:
            return ""
        seconds = int(seconds)
        h, rest = divmod(seconds, 3600)
        m, sec = divmod(rest, 60)
        return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"

    def _probe_media(self, path: str, shell, stack):
        """Tracks and container facts, from ffprobe in the jail."""
        def on_frame(payload: bytes):
            try:
                info = json.loads(payload)
            except ValueError:
                return
            if isinstance(info, dict):
                self._show_media_info(path, shell, stack, info)

        def on_done(ok: bool, error: str):
            if not ok:
                log.debug("probe failed (%s): %s", error[:200], path)
                widget = stack.widget(1)
                if isinstance(widget, QLabel):
                    widget.setText("Stream details are not available "
                                   "for this file.")
                    self._path_actions(shell.inspector, path)

        self._probe_request.start(
            path, {"op": "probe", "name": os.path.basename(path)}, on_frame, on_done,
        )

    def _track_details(self, st: dict) -> str:
        bits = []
        if st.get("type") == "video":
            if st.get("width") and st.get("height"):
                bits.append(f"{st['width']} × {st['height']}")
            if st.get("fps"):
                bits.append(f"{st['fps']:g} fps")
            if st.get("color_transfer") in ("smpte2084", "arib-std-b67"):
                bits.append("HDR (PQ)" if st["color_transfer"] == "smpte2084"
                            else "HDR (HLG)")
            if st.get("bits") and str(st["bits"]).isdigit() and int(st["bits"]) > 8:
                bits.append(f"{st['bits']}-bit")
        elif st.get("type") == "audio":
            layout = st.get("layout") or (f"{st['channels']} ch"
                                          if st.get("channels") else "")
            if layout:
                bits.append({"stereo": "Stereo", "mono": "Mono",
                             "5.1(side)": "5.1", "7.1(wide)": "7.1"}.get(
                                 layout, layout))
            try:
                bits.append(f"{int(st['sample_rate']) / 1000:g} kHz")
            except (TypeError, ValueError, KeyError):
                pass
        if st.get("title"):
            bits.append(st["title"])
        return "  ·  ".join(bits)

    def _show_media_info(self, path: str, shell, stack, info: dict):
        streams = [s for s in info.get("streams") or [] if isinstance(s, dict)]
        chapters = [c for c in info.get("chapters") or [] if isinstance(c, dict)]
        attachments = [s for s in streams if s.get("type") == "attachment"
                       or s.get("attached_pic")]
        tracks = [s for s in streams if s not in attachments]
        cover_only = len(attachments) == 1 and attachments[0].get("attached_pic")
        duration = info.get("duration")
        try:
            size = views.human_size(os.path.getsize(path))
        except OSError:
            size = None
        container = self._short_codec(info["format"]) if info.get("format") else None
        video = next((s for s in tracks if s.get("type") == "video"), {})
        shell.bar.set_stats([
            ("Duration", self._clock(duration) or None),
            ("Resolution", f"{video['width']} × {video['height']}"
             if video.get("width") and video.get("height") else None),
            ("Frame Rate", f"{video['fps']:g} fps" if video.get("fps") else None),
            ("Streams", len(tracks) if len(tracks) > 1 else None),
            ("Chapters", len(chapters) if chapters else None),
            ("Format", container),
            ("Size", size),
        ])
        if self._media_controls is not None:
            self._media_controls["info"] = info
            labels = self._media_controls.get("set_audio_labels")
            if labels is not None:
                title_lbl, sub_lbl = labels
                if info.get("title"):
                    title_lbl.setText(info["title"])
                sub = "  ·  ".join(
                    x for x in (info.get("artist"), info.get("album")) if x)
                sub_lbl.setText(sub)

        tree = QTreeWidget()
        tree.setColumnCount(5)
        tree.setHeaderLabels(["#", "Codec", "Language", "Details", ""])
        tree.setFrameShape(QFrame.NoFrame)
        tree.setRootIsDecorated(False)
        tree.setUniformRowHeights(True)
        header = tree.header()
        header.setStretchLastSection(False)
        for col, mode in ((0, QHeaderView.ResizeToContents),
                          (1, QHeaderView.ResizeToContents),
                          (2, QHeaderView.ResizeToContents),
                          (3, QHeaderView.Stretch),
                          (4, QHeaderView.ResizeToContents)):
            header.setSectionResizeMode(col, mode)
        groups = (("video", "Video"), ("audio", "Audio"),
                  ("subtitle", "Subtitles"), ("data", "Data"))
        bold = QFont(tree.font())
        bold.setBold(True)
        first_track = None
        number = 0
        for kind, title in groups:
            members = [s for s in tracks if s.get("type") == kind]
            if not members:
                continue
            head = QTreeWidgetItem(tree, [f"{title}  {len(members)}"])
            head.setFirstColumnSpanned(True)
            head.setFont(0, bold)
            head.setFlags(Qt.ItemIsEnabled)
            head.setForeground(0, QColor(self.theme["text_bright"]))
            for st in members:
                number += 1
                flags = [name for key, name in (
                    ("default", "Default"), ("forced", "Forced"),
                    ("hearing_impaired", "SDH"), ("commentary", "Commentary"))
                    if st.get(key)]
                item = QTreeWidgetItem(tree, [
                    str(number), self._short_codec(st.get("codec")),
                    self._language(st.get("language")),
                    self._track_details(st), "  ".join(flags)])
                item.setFont(1, bold)
                item.setForeground(2, QColor(self.theme["text_dim"]))
                item.setForeground(3, QColor(self.theme["text_faint"]))
                item.setForeground(4, QColor(self.theme["text_muted"]))
                item.setData(0, Qt.UserRole, (number, st))
                first_track = first_track or item
        inspecting = stack.currentIndex() == 1
        old = stack.widget(1)
        # Keep the on-demand analysis page hidden while replacing Streams.
        panel = tree
        if hasattr(shell, "cues"):
            panel = media_inspector.configure(self, shell, tree, self._media_controls, info, video, tracks,
                                              attachments, SETTINGS)
        stack.insertWidget(1, panel)
        if inspecting:
            stack.setCurrentWidget(panel)
        stack.removeWidget(old)
        old.deleteLater()

        insp = shell.inspector

        def describe(item):
            data = item.data(0, Qt.UserRole) if item is not None else None
            insp.clear()
            meta_fields = (
                ("title", "Title"), ("artist", "Artist"),
                ("album", "Album"), ("album_artist", "Album Artist"),
                ("track", "Track"), ("disc", "Disc"),
                ("date", "Date"), ("genre", "Genre"),
                ("composer", "Composer"), ("publisher", "Label"),
                ("bpm", "BPM"), ("key", "Key"), ("replaygain", "ReplayGain"),
                ("comment", "Comment"),
            )
            if any(info.get(k) for k, _ in meta_fields):
                insp.section("Metadata")
                for key, label in meta_fields:
                    if key == "album_artist" and info.get(key) == info.get("artist"):
                        continue
                    if info.get(key):
                        insp.kv(label, info[key])
            if hasattr(shell, "audio_cues"):
                shell.audio_cues.attach(insp)
            if data:
                n, st = data
                stream_type = st["type"].title()
                insp.section(stream_type, f"Stream {n}" if len(tracks) > 1 else "")
                codec = self._short_codec(st.get("codec"))
                insp.kv("Codec", codec)
                if st.get("codec_id") and st["codec_id"].lower() != codec.lower().replace(".", ""):
                    insp.kv("Codec ID", st["codec_id"])
                if st.get("profile"):
                    insp.kv("Profile", st["profile"])
                if st.get("title"):
                    insp.kv("Name", st["title"])
                if language := self._language(st.get("language")):
                    insp.kv("Language", language)
                if st.get("width"):
                    insp.kv("Resolution", f"{st['width']} × {st['height']}")
                if st.get("fps"):
                    insp.kv("Frame Rate", f"{st['fps']:g} fps")
                if hasattr(shell, "cues") and st.get("type") == "video":
                    transfer = st.get("color_transfer")
                    if transfer:
                        insp.kv("Transfer", {"smpte2084": "HDR (PQ)", "arib-std-b67": "HDR (HLG)"}.get(transfer, transfer))
                    for key, label in (("color_primaries", "Primaries"), ("color_space", "Colour Space"), ("bits", "Bit Depth")):
                        if st.get(key):
                            insp.kv(label, st[key])
                if st.get("pix_fmt"):
                    insp.kv("Pixel Format", st["pix_fmt"])
                if st.get("layout") or st.get("channels"):
                    insp.kv("Channels", st.get("layout") or st.get("channels"))
                if st.get("sample_rate"):
                    try:
                        insp.kv("Sample Rate",
                                f"{int(st['sample_rate']) / 1000:g} kHz")
                    except ValueError:
                        pass
                if st.get("bit_rate") and str(st["bit_rate"]).isdigit():
                    insp.kv("Bit Rate", f"{int(st['bit_rate']) // 1000:,} kb/s")
                if st["type"] == "audio":
                    media_inspector.audio_details(self, insp, st, chapters)
            insp.section("Container")
            insp.kv("Format", info.get("format") or "—")
            if duration:
                insp.kv("Duration", self._clock(duration))
            if info.get("bit_rate") and str(info["bit_rate"]).isdigit():
                insp.kv("Bit Rate", f"{int(info['bit_rate']) // 1000:,} kb/s")
            if info.get("encoder"):
                insp.kv("Encoder", info["encoder"])
            if cover_only:
                insp.kv("Cover Art", attachments[0].get("codec") or "Embedded")
            if chapters:
                insp.section("Chapters", str(len(chapters)))
                insp.symbols([
                    ("§", c.get("title") or f"Chapter {i + 1}",
                     self._clock(c.get("start")), 0,
                     (lambda t=c["start"]: media_inspector.seek(self, int(t * 1000)))
                     if hasattr(shell, "cues") and isinstance(c.get("start"), (int, float))
                     and 0 <= c["start"] < 2_147_483 else None)
                    for i, c in enumerate(chapters[:60])])
            if attachments and not cover_only:
                insp.section("Attachments", str(len(attachments)))
                insp.items([(self._file_icon(a.get("filename") or "file"),
                             a.get("filename") or a.get("codec") or "cover",
                             a.get("mimetype") or "", None)
                            for a in attachments[:20]])
            self._path_actions(insp, path)
            if data:
                shell.status.set_parts(
                    [stream_type,
                     html.escape(self._short_codec(st.get("codec"))),
                     html.escape(self._language(st.get("language")))],
                    [views.plural(len(attachments), "attachment")
                     if attachments and not cover_only else ""])

        tree.currentItemChanged.connect(lambda cur, _p: describe(cur))
        if first_track is not None:
            tree.setCurrentItem(first_track)
        else:
            describe(None)

    def _copy_media_meta(self, info: dict):
        lines = []
        for key, label in (
            ("title", "Title"), ("artist", "Artist"), ("album", "Album"),
            ("track", "Track"), ("date", "Date"), ("genre", "Genre"),
            ("format", "Format"),
        ):
            if info.get(key):
                lines.append(f"{label}: {info[key]}")
        if info.get("duration"):
            lines.append(f"Duration: {self._clock(info['duration'])}")
        QApplication.clipboard().setText("\n".join(lines))
        self.notify("Metadata copied")

    RENDERED_MODES = {"canvas": "Canvas", "plist": "Formatted", "binary": "Formatted", "markdown": "Formatted", "html": "Rendered",
                      "json": "Tree", "csv": "Table", "svg": "Image"}

    def _rendered_mode(self):
        # Only offer a retry for specialist readers that fell back to text.
        if self.current_kind == "extra" and self._showing_source:
            return "Formatted"
        return self.RENDERED_MODES.get(self.current_kind)

    def show_text(self, path: str, *, warning=None, log_page=None, language=None, stack=None):
        from qv.preview import build_inspector, launch

        build_identity = None
        if build_inspector.kind_of(os.path.basename(path)) == "Makefile":
            build_identity = launch._identity(self, path)
        # Falling back to source must not change the preference for the next file.
        self._showing_source = True
        if stack is None:
            # Size before mapping. Wayland can retain the loading card's smaller size.
            self._show_loading()
            self._size_for_text()
        state = {"shown": False}

        def on_frame(payload: bytes):
            try:
                doc = json.loads(payload)
                if not isinstance(doc, dict):
                    return
                spans = doc.get("spans") or []
                styles = doc.get("styles") or []
                if (not isinstance(spans, list) or not isinstance(styles, list)
                        or not all(isinstance(colour, str) for colour in styles)):
                    return
                if state["shown"]:
                    if state.get("recolour") and doc.get("engine") in ("Pygments", "Shiki"):
                        state.pop("recolour")(doc["engine"], spans, styles)
                        if doc["engine"] == "Shiki" and isinstance(request.get("shiki_theme"), dict):
                            from qv.desktop.code_themes import editor_style
                            edit = self._code_view
                            edit.setStyleSheet(edit.styleSheet() + editor_style(request["shiki_theme"]))
                            edit.theme = dict(edit.theme, tree_hover="#18808080")
                            edit._mark_line()
                    return
                text = doc["text"]
                if not isinstance(text, str) or not isinstance(doc.get("engine", ""), str):
                    return
            except (ValueError, TypeError, KeyError):
                log.warning("text worker sent a malformed payload: %s", path)
                return
            if stack is None:
                self._clear_widgets()
            if request.get("language"):
                doc["match"] = f"Open As ({scope})"
            recolour = self._show_text_widget(text, spans, styles, path=path, info=doc,
                                              warning=warning, source_stack=stack, build_identity=build_identity)
            if doc.get("engine") == "pending":
                state["recolour"] = recolour
            state["shown"] = True

        def on_done(ok: bool, error: str):
            if state.get("recolour"):
                state.pop("recolour")(None, [], [])
            if not state["shown"]:
                log.debug(
                    "text worker unavailable (%s) — reading in-process", error[:200]
                )
                if self.current_kind == "binary":
                    self._clear_widgets()
                    self.show_message("Could not read the binary header.")
                else:
                    self.show_text_direct(path, warning=warning, stack=stack)

        request = self._text_request(path)
        if self.current_kind == "text":
            if language is None and SETTINGS["privacy_mode"] != "on":
                language, scope = developer.language_rule(path)
            else:
                scope = "once"
            if language:
                request["language"] = language
        if self.current_kind == "text" and path.lower().endswith(".log"):
            if log_page is None:
                log_page = {} if SETTINGS.get("log_latest", "on") == "on" else {"start": 0}
            request["log_page"] = log_page
        if (self.current_kind == "text" and SETTINGS["code_insights"] == "on"
                and SETTINGS["enhanced_previews"] == "on"):
            request["structure"] = True
        self.render_request.start(path, request, on_frame, on_done)

    def _text_request(self, path):
        request = {"op": "text", "name": os.path.basename(path),
                   "limit": TEXT_PREVIEW_LIMIT,
                   "style": developer.syntax_style(SETTINGS, QColor(self.theme["bg"]).lightness() < 128)}
        rules = developer.profiles(SETTINGS.get("code_profiles"))
        if rules:
            request["styles"] = {name: rule["code_style"] for name, rule in rules.items() if "code_style" in rule}
        if SETTINGS["highlighter"] == "shiki":
            from qv.desktop.code_themes import syntax
            request["shiki_theme"] = syntax(SETTINGS["shiki_theme"], SETTINGS["panel_theme"],
                                            QColor(self.theme["bg"]).lightness() < 128)
        return request

    def show_text_direct(self, path: str, *, warning=None, stack=None):
        """The unhighlighted fallback: read the bytes here, off the event
        loop. No parser is involved (plain bytes, capped at 1 MiB), but a
        file on a stalled NFS or FUSE mount would freeze the window and the
        daemon socket with it."""

        def show(data: bytes, error: str):
            if self._active_reader is not reader:
                return
            self._active_reader = None
            if error:
                self._clear_widgets()
                self.show_message(error)
                return
            truncated = len(data) > TEXT_PREVIEW_LIMIT
            encoding = "utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
            text = data[:TEXT_PREVIEW_LIMIT].decode(encoding, errors="replace")
            if stack is None:
                self._clear_widgets()
            self._show_text_widget(text, path=path, warning=warning, source_stack=stack,
                                   info={"truncated": truncated})

        # Every in-flight reader is held, not just the newest: previewing a
        # second file while the first is still blocked on a stalled mount
        # used to drop the only reference to a running reader.
        self._active_reader = reader = FileReader(path, TEXT_PREVIEW_LIMIT + 1)
        reader.done.connect(show)
        reader.done.connect(lambda *_: self._text_readers.discard(reader))
        self._text_readers.add(reader)
        QThreadPool.globalInstance().start(reader.run)

    def _size_for_text(self):
        avail = self.screen_avail()
        self.set_panel_size(int(avail.width() * 0.5), int(avail.height() * 0.75))

    def _show_text_widget(self, text: str, spans=(), styles=(), path=None,
                          info=None, warning=None, source_stack=None, build_identity=None):
        if path is None:
            # Text that is not a file of its own (an office document's
            # extracted words): the plain view, no stats to show.
            edit = QPlainTextEdit()
            edit.setReadOnly(True)
            edit.setPlainText(text)
            edit.setFrameShape(QFrame.NoFrame)
            if not self._word_wrap:
                edit.setLineWrapMode(QPlainTextEdit.NoWrap)
            (self._shell.set_body if self._shell else self.content.addWidget)(edit)
            self._size_for_text()
            return
        from qv.documents import source_info
        info = info or {}
        private_key = info.get("private_key") is True or source_info.has_private_key(text)
        if private_key or str(path).lower().endswith(".pub"):
            key = {} if private_key else source_info.public_key(text)
            if key and not info.get("truncated"):
                return developer.public_key_card(self, path, key)
            elif private_key:
                text = "Private key contents hidden."
            else:
                text = "Unrecognised SSH public key.\nFile contents hidden."
            info = {}
            spans = styles = ()
        stats = info.get("stats") or {}
        rendered = self._rendered_mode()
        cues = info.get("cues") or []
        formatted = not rendered and bool(cues or info.get("lexer") or (spans and styles))
        modes = (rendered or "Formatted", "Source") if rendered or cues else ()
        self._showing_source = not formatted
        folds = source_info.validate(info, text.count("\n") + 1)
        report = None
        if (self.current_kind == "text" and not private_key and not cues and source_stack is None
                and SETTINGS["code_insights"] == SETTINGS["enhanced_previews"] == "on"):
            from qv.preview import build_inspector
            if build_inspector.kind_of(os.path.basename(path)):
                report = build_inspector.analyze(os.path.basename(path), text)
        has_report = bool(report and report["outline"])
        structure = formatted and not cues and any(
            info[k] for k in ("symbols", "imports", "tasks", "colours"))
        root = None
        if structure:
            modes += ("Structure",)
        if has_report:
            report_mode = "Overview" if structure else "Structure"
            modes += (report_mode,)
        if (formatted and not cues and self.current_kind == "text"
                and SETTINGS["project_preview"] == SETTINGS["enhanced_previews"] == "on"):
            from qv.documents import project_view
            root = project_view.root_for(path)
            if root:
                modes += ("Changes",)
        source_mode = "Formatted" if formatted else "Source"
        if structure or root or has_report:
            modes = (source_mode, *modes)
        shell = self._shell if source_stack is not None else self._make_shell(
            self._file_icon(path), modes, "Formatted" if formatted else "Source")
        if rendered and source_stack is None:
            shell.mode_changed.connect(lambda m: self._set_mode(path, m))
        rules = developer.profiles(SETTINGS.get("code_profiles"))
        lexer = info.get("lexer")
        options = rules.get(lexer, {}) if isinstance(lexer, str) else {}
        edit = views.CodeView(self.theme, {**SETTINGS, **options})
        edit.setPlainText(text)
        edit.folds = folds
        if SETTINGS.get("code_sticky", "on") == "on":
            edit.pin_scope(info["outline"])
        if not info.get("log_page") and not cues:
            developer.track_position(self, edit, path, "source")
        if not self._word_wrap:
            edit.setLineWrapMode(QPlainTextEdit.NoWrap)
        if spans and styles:
            self._paint_spans(edit, spans, styles)
        if source_stack is not None:
            source_stack.addWidget(edit)
        elif cues:
            stack = QStackedWidget()
            table = QTreeWidget()
            table.setHeaderLabels(["Start", "End", "Dialogue"])
            table.setRootIsDecorated(False)
            table.setWordWrap(True)
            table.setFrameShape(QFrame.NoFrame)
            for cue in cues[:5000]:
                table.addTopLevelItem(QTreeWidgetItem(cue))
            table.setIndentation(0)
            for column in (0, 1):
                table.setColumnWidth(column, table.fontMetrics().horizontalAdvance("00:00:00,000") + 28)
            from qv.preview.visuals import cue_timeline
            timeline, cue_panel = cue_timeline(table, shell, SETTINGS)
            stack.addWidget(cue_panel)
            stack.addWidget(edit)
            shell.set_body(stack)
        elif structure or root or has_report:
            stack = QStackedWidget()
            stack.addWidget(edit)
            shell.set_body(stack)
            panels = {}
            if structure:
                tree = source_info.structure(info)
                panels["Structure"] = stack.addWidget(tree)

                def jump(item):
                    line = item.data(0, Qt.UserRole)
                    if line:
                        go_to_symbol(line)
                        edit.setFocus()

                tree.itemActivated.connect(jump)
        else:
            shell.set_body(edit)
        self._code_view = edit
        edit.language = info.get("lexer")
        edit.private_key = private_key
        edit.truncated = bool(info.get("truncated"))
        edit.match_rule = info.get("match")
        edit.setContextMenuPolicy(Qt.NoContextMenu)
        if self.current_kind == "text" and not private_key:
            from qv.preview.launch import script
            script(self, shell, path, text)
        wrap = shell.bar.add_button("", "Wrap Long Lines", checkable=True, first=True)
        wrap.setIcon(theme.icon("wrap-text", self.theme["text"]))
        wrap.setChecked(self._word_wrap)
        wrap.toggled.connect(lambda on: on != self._word_wrap and self._toggle_wrap())
        self._wrap_btn = wrap
        if source_stack is not None:
            source_stack.setCurrentWidget(edit)

            def position():
                cursor = edit.textCursor()
                shell.status.set_parts(
                    [f"Line <b>{cursor.blockNumber() + 1:,}</b>, column {cursor.positionInBlock() + 1}"],
                    ["Truncated" if edit.truncated else ""],
                )

            edit.cursorPositionChanged.connect(position)
            position()
            return lambda engine, ranges, palette: self._paint_spans(edit, ranges, palette)
        if formatted or has_report:
            wrap.setVisible(not cues)

            def change_style(mode):
                if structure or root or has_report:
                    if root:
                        shell.bar._icon.setPixmap(project_view.git_icon().pixmap(22)
                                                  if mode == "Changes" else self._file_icon(path).pixmap(18))
                    if mode == "Changes" and mode not in panels:
                        code = edit if SETTINGS.get("code_gutter_changes", "on") == "on" else None
                        panels[mode] = stack.addWidget(project_view.revision(
                            root, os.path.relpath(path, root), self.theme, code))
                        if code is not None:
                            def jump_change(direction):
                                shell.activate_mode("Formatted")
                                edit.jump_change(direction)
                            shell.inspector.section("Git Changes")
                            shell.inspector.file_actions([
                                ("Previous Change", lambda: jump_change(-1)),
                                ("Next Change", lambda: jump_change(1)),
                            ], None)
                    if has_report and mode == report_mode and mode not in panels:
                        from qv.preview import structure_pages
                        panels[mode] = stack.addWidget(structure_pages.page(self, shell, report, go_to_symbol))
                    stack.setCurrentIndex(panels.get(mode, 0))
                    wrap.setVisible(stack.currentWidget() is edit)
                    shell.status.setVisible(stack.currentWidget() is edit)
                    if stack.currentWidget() is not edit:
                        return
                self._showing_source = mode == "Source"
                if cues:
                    stack.setCurrentWidget(edit if self._showing_source else cue_panel)
                    timeline.setVisible(not self._showing_source)
                    wrap.setVisible(self._showing_source)
                    shell.status.setVisible(self._showing_source)
                where()

            shell.mode_changed.connect(change_style)

        try:
            st = os.stat(path)
        except OSError:
            st = None
        language = info.get("lexer") or self.mime_db.mimeTypeForFile(
            path).comment()
        reading = info.get("reading")
        if isinstance(reading, dict):
            language = "Git Ignore" if "Rules" in reading else "Licence" if "Licence" in reading else "Plain Text"
        lines = stats.get("lines", text.count("\n") + 1)
        shell.bar.set_stats([
            ("Format" if reading else "Language", language),
            ("Cues", len(cues) or None),
            ("Lines", f"{lines:,}"),
            ("Encoding", stats.get("encoding")),
            ("Line Endings", stats.get("endings")),
            ("Size", views.human_size(st.st_size) if st else None),
        ])
        if warning:
            message, note = warning
            shell.banner.show_message(message, "warn", note)
        elif len(cues) > 5000:
            shell.banner.show_message("Only the first 5,000 cues are shown.", "info")
        elif info.get("log_page") and not text and st and st.st_size:
            shell.banner.show_message("No matching records on this page.", "info")
        elif not text and st and st.st_size == 0:
            shell.banner.show_message("This file is empty.", "info", "0 bytes")
        elif info.get("truncated"):
            shell.banner.show_message(
                f"Only the first {views.human_size(info.get('limit', TEXT_PREVIEW_LIMIT))} is "
                "shown. Open the file to see the rest.", "info")

        def go_to_symbol(line):
            if (structure or root or has_report) and stack.currentWidget() is not edit:
                shell.activate_mode(source_mode)
                edit.setFocus()
            edit.go_to_line(line)

        insp = shell.inspector
        developer.reading_controls(self, shell, edit, info, go_to_symbol)
        build_kind = None
        if report:
            shell.build_identity = build_identity or ()
            build_kind = build_inspector.attach(self, shell, path, text, go_to_symbol, report=report)
        if str(path).lower().endswith((".srt", ".vtt")):
            cards.subtitles(self, insp, text)
        if info.get("log_page"):
            from qv.preview.developer import log_controls
            log_controls(self, shell, edit, path, info["log_page"])
        outline = info["outline"]
        facts = info.get("facts")
        facts = facts if isinstance(facts, dict) else {}

        def summary():
            targets = info.get("fact_lines")
            for key in ("Classes", "Functions", "Imports", "Entry Point", "Interpreter"):
                if type(facts.get(key)) not in (int, str):
                    continue
                value = str(facts[key])[:256]
                line = targets.get(key) if isinstance(targets, dict) else None
                if type(line) is int and 1 <= line <= edit.blockCount():
                    insp.items([(None, key, value, lambda n=line: go_to_symbol(n))])
                else:
                    insp.kv(key, value)
            if "Interpreter" in facts and st:
                insp.kv("Executable", "Yes" if os.access(path, os.X_OK) else "No")
            functions = [(line, name.partition("(")[0]) for kind, name, line, _ in outline
                         if kind in ("F", "f")]
            if functions and not build_kind and len(functions) == facts.get("Functions"):
                def next_function():
                    current = edit.textCursor().blockNumber() + 1
                    go_to_symbol(next((n for n, _ in functions if n > current), functions[0][0]))

                names = "\n".join(name for _, name in functions)
                insp.file_actions([("Next Function", next_function),
                                   ("Copy Functions", lambda: self._copy_text(names, "Names copied"))])

        def open_group(group):
            shell.activate_mode("Structure")
            group.setExpanded(True)
            tree.setCurrentItem(group.child(0))
            tree.scrollToItem(group)
            tree.setFocus()

        def groups():
            icons = {"Symbols": "blocks", "Imports": "package", "Tasks": "circle-check", "Colours": "palette"}
            for i in range(tree.topLevelItemCount()):
                group = tree.topLevelItem(i)
                title = group.text(0)
                icon = theme.icon(icons[title], self.theme["text_soft"])
                group.setIcon(0, icon)
                # The facts and the outline already count these.
                if title in facts or (title == "Symbols" and outline):
                    continue
                insp.items([(icon, title, f"{group.childCount():,}", lambda g=group: open_group(g))])

        def symbols():
            levels = sorted({o[3] for o in outline if isinstance(o[3], int)})
            insp.symbols([
                (str(kind)[:1], str(name), line,
                 levels.index(indent) if indent in levels else 0,
                 (lambda n=line: go_to_symbol(n)))
                for kind, name, line, indent in outline[:400]
            ])

        def code_summary():
            summary()
            if structure:
                groups()
            elif not facts:
                for key in ("symbols", "imports", "tasks"):
                    if info[key]:
                        insp.kv(key.title(), len(info[key]))

        has_outline = bool(outline) and not info.get("reading") and not build_kind
        sections = has_outline and all(row[0] == "§" for row in outline)
        has_summary = bool(facts or info["imports"] or info["tasks"] or info["colours"]
                           or info["symbols"] and not has_outline)
        if has_summary and has_outline and not sections:
            insp.section("Code")
            insp.overview({"Summary": code_summary, "Outline": symbols}, "Code View", measure=False)
        else:
            if has_summary:
                insp.section("Script" if facts else "Structure" if structure else "Code",
                             hint="Browse a group, then press Enter to jump to a line" if structure else "")
                code_summary()
            if has_outline:
                insp.section("Sections" if sections else "Outline",
                             views.plural(len(outline), "section" if sections else "symbol"))
                symbols()
        if len(outline) >= 2 and not sections and not build_kind:
            rows = sorted((line, str(name), indent) for _, name, line, indent in outline)
            last = len(text.splitlines()) + 1
            sizes = []
            for i, (line, name, indent) in enumerate(rows):
                if i + 1 < len(rows) and rows[i + 1][2] > indent:
                    continue  # it holds other symbols: they are drawn, not it
                end = next((n for n, _, depth in rows[i + 1:] if depth <= indent), last)
                sizes.append((name, end - line, views.plural(end - line, "line")))
            if len(sizes) >= 2:
                insp.ranked(sizes, "symbolSizes", "Longest Symbols", "Lines each symbol takes")
        if build_kind == "Dockerfile":
            words = collections.Counter(
                word.upper() for word in re.findall(r"(?m)(?<!\\\n)^[ \t]*([A-Za-z]+)[ \t]", text))
            if words:
                insp.section("Instruction Mix")
                insp.stack([(word, count, f"{count:,}", views.CHART_COLOURS[i % len(views.CHART_COLOURS)])
                            for i, (word, count) in enumerate(words.most_common(8))], ring=False)
                mix = insp._section_layout.itemAt(insp._section_layout.count() - 1).widget()
                mix.setObjectName("instructionMix")
                mix.setAccessibleName(" · ".join(f"{word} {count}" for word, count in words.most_common(8)))
        if info["colours"] and str(path).lower().endswith(".css"):
            palette = "\n".join(dict.fromkeys(row[1] for row in info["colours"]))
            insp.file_actions([("Copy Colours", lambda: self._copy_text(palette, "Colours copied"))])
        insp.section("File")
        if stats.get("indent"):
            insp.kv("Indentation", stats["indent"])
        if stats.get("longest") is not None:
            insp.kv("Longest line", f"{stats['longest']:,} columns")
            insp._add(gauges.Gauge(stats["longest"], (80, 120), insp.theme,
                                   f"Longest line {stats['longest']:,} columns, marks at 80 and 120"))
        if stats.get("blank_lines") is not None:
            blank, comments = stats["blank_lines"], stats.get("comment_lines") or 0
            mix = insp.stack([("Text" if reading or info.get("log_page") else "Code", max(0, lines - blank - comments), f"{max(0, lines - blank - comments):,}",
                               views.palette.BLAZE),
                              ("Comments", comments, f"{comments:,}", views.palette.AMBER),
                              ("Blank", blank, f"{blank:,}", insp.theme["text_faint"])], ring=False)
            if mix:  # an empty file has no lines to share out
                mix.setObjectName("lineMix")
        if stats.get("words") is not None:
            insp.kv("Words", f"{stats['words']:,}")
        if st is not None:
            insp.kv("Modified", friendly_time(st.st_mtime))
        self._path_actions(insp, path)

        outcome = self._outcome
        engine_label = {"Shiki": "Shiki", "Pygments": "Pygments", "pending": "Highlighting…"}

        def where():
            outcome.highlighter = engine_label.get(info.get("engine")) if rendered or not self._showing_source else None
            cursor = edit.textCursor()
            crumb = ""
            if structure:
                line = cursor.blockNumber()+1
                parents = [r[1] for r in outline if r[2] <= line <= edit.folds.get(r[2],r[2])]
                crumb = html.escape(" › ".join(parents[-2:])[:52])
            shell.status.set_parts(
                [f"Line <b>{cursor.blockNumber() + 1:,}</b>, "
                 f"column {cursor.positionInBlock() + 1}", crumb],
                [outcome.highlighter, language or ""])

        edit.cursorPositionChanged.connect(where)
        where()
        if cues:
            shell.status.hide()
            table.setFocus()
        else:
            edit.setFocus()

        def recolour(engine, ranges, palette):
            # Only the colours arrive late. Preserve selection, scroll and Source mode.
            nonlocal spans, styles
            spans, styles = ranges, palette
            info["engine"] = engine
            if rendered or not self._showing_source:
                self._paint_spans(edit, spans, styles)
            where()

        return recolour

    @staticmethod
    def _span_formats(doc, spans, styles):
        """Validate worker colours before applying them to a preview or draft.

        The offsets come from a worker and are applied to a document this
        process built, so they are checked rather than trusted: a bad index
        or a range past the end is skipped, not clamped into something that
        paints the wrong text.
        """
        if not isinstance(spans, list) or not isinstance(styles, list):
            return
        formats = []
        for colour in styles:
            if not isinstance(colour, str):
                return
            fmt = QTextCharFormat()
            fmt.setForeground(QColor(colour))
            formats.append(fmt)
        end = doc.characterCount() - 1
        for span in spans:
            try:
                start, length, index = span
            except (TypeError, ValueError):
                continue
            if not (isinstance(index, int) and isinstance(start, int) and isinstance(length, int)):
                continue
            if not 0 <= index < len(formats):
                continue
            if not 0 <= start < end or length <= 0 or start + length > end:
                continue
            yield start, length, formats[index]

    @staticmethod
    def _paint_spans(edit, spans, styles):
        doc = edit.document()
        cursor = QTextCursor(doc)
        cursor.beginEditBlock()
        for start, length, fmt in QuickView._span_formats(doc, spans, styles):
            cursor.setPosition(start)
            cursor.setPosition(start + length, QTextCursor.KeepAnchor)
            cursor.setCharFormat(fmt)
        cursor.endEditBlock()

    # -------------------------------------------------------------- html
    # Rendered with QtWebEngine, hardened for untrusted files: JavaScript
    # and plugins off, every request outside file:/data: blocked before it
    # leaves the process (no phoning home), and an off-the-record profile
    # so nothing persists. Chromium's own multi-process sandbox still wraps
    # the renderer. The titlebar button flips to the plain source view;
    # QUICKVIEW_STRICT_SANDBOX=1 skips rendering entirely (code view only).

    def show_html(self, path: str):
        shell = self._make_shell(self._file_icon(path), ("Rendered", "Source"), "Rendered")
        shell.mode_changed.connect(lambda mode: self._set_mode(path, mode))
        try:
            size = views.human_size(os.path.getsize(path))
        except OSError:
            size = None
        shell.bar.set_stats([("Format", "HTML"), ("Size", size)])
        shell.set_body(self._web_view(path))
        self._path_actions(shell.inspector, path)
        avail = self.screen_avail()
        self.set_panel_size(int(avail.width() * 0.75), int(avail.height() * 0.8))  # the page and its sidebar

    def _set_mode(self, path, mode):
        if path == self.current_path and (mode == "Source") != self._showing_source:
            self.toggle_mode()

    def toggle_mode(self):
        path = self.current_path
        if not path or self._editor:
            return
        if hasattr(self._shell, "markdown_stack"):
            self._shell.activate_mode("Formatted" if self._showing_source else "Source")
            return
        reveal_har = False
        if self.current_kind == "json" and path.lower().endswith(".har"):
            reveal_har = not self._showing_source
        elif self.current_kind == "office":
            self._office_text = not self._office_text
            cached = self._office_doc
            if cached and cached[0] == path:
                self._render_office(*cached)
                return
        elif self._showing_source:
            self._source_kinds.discard(self.current_kind)
        else:
            self._source_kinds.add(self.current_kind)
        self._lock_panel_size = True
        previous = self._shell
        if previous:
            self.content.removeWidget(previous)
        self.show_file(path, activate=False, apply_view_rule=False, reveal_har=reveal_har)
        if not previous:
            return
        card = self.content.currentWidget()
        if not card or card.objectName() != "previewLoading":
            previous.deleteLater()
            return
        previous.setEnabled(False)
        self.content.addWidget(previous)
        self.content.setCurrentWidget(previous)
        QTimer.singleShot(180, previous, previous.deleteLater)

    def _ensure_web_profile(self):
        from PySide6.QtWebEngineCore import (
            QWebEngineProfile, QWebEngineSettings,
            QWebEngineUrlRequestInterceptor,
        )

        class LocalOnlyInterceptor(QWebEngineUrlRequestInterceptor):
            def interceptRequest(self, info):
                if info.requestUrl().scheme() not in ("file", "data"):
                    info.block(True)

        if self._web_profile is None:
            # One off-the-record profile for the daemon's lifetime, parented
            # to the window: pages (parented to their view) can never
            # outlive it, which a per-view profile can't guarantee — Qt
            # destroys siblings in creation order and warns "Expect
            # troubles!" when the profile goes first.
            self._web_profile = QWebEngineProfile(self)
            self._web_interceptor = LocalOnlyInterceptor(self._web_profile)
            self._web_profile.setUrlRequestInterceptor(self._web_interceptor)
            settings = self._web_profile.settings()
            for attr in (
                QWebEngineSettings.WebAttribute.JavascriptEnabled,
                QWebEngineSettings.WebAttribute.PluginsEnabled,
                QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls,
            ):
                settings.setAttribute(attr, False)
        return self._web_profile

    def _web_view(self, path: str):
        from PySide6.QtWebEngineCore import QWebEnginePage
        from PySide6.QtWebEngineWidgets import QWebEngineView

        view = QWebEngineView()
        page = QWebEnginePage(self._ensure_web_profile(), view)
        view.setPage(page)
        view.load(QUrl.fromLocalFile(path))
        return view

    # ------------------------------------------------------------- shells
    # The rich views (folder, archive, source, data) share one frame from
    # views.py: stats along the top, the view, an inspector on the right
    # that stays open or closed across files, a status line at the bottom.

    def _make_shell(self, icon: str, modes=(), mode=None, side=True):
        shell = views.Shell(self.theme, icon, modes, mode, side=side,
                            side_open=self._side_open, preferences=SETTINGS)
        kind = self.current_kind
        if shell.side_btn:
            shell.side_btn.toggled.connect(
                lambda on: None if shell.narrow else setattr(self, "_side_open", on))
        if SETTINGS["remember_layout"] == "on":
            shell.set_side_width(self._side_widths.get(kind, views.SIDE_WIDTH))
            shell.side_resized.connect(lambda width: self._side_widths.update({kind: width}))
        self._shell = shell
        navigation.breadcrumbs(self, shell, self.current_path)
        shell.status.installEventFilter(self.toast)
        if hasattr(shell, "path_bar"):
            shell.path_bar.installEventFilter(self.toast)
        if self._presentation or self._focus_mode:
            shell.present(True)
        if self._preferred_view:
            requested, self._preferred_view = self._preferred_view.casefold(), None
            def choose():
                if self._shell is shell:
                    for label in shell.available_modes:
                        if label.casefold() == requested and label != shell.current_mode:
                            shell.activate_mode(label)
                            break
            QTimer.singleShot(0, shell, choose)
        self.content.addWidget(shell)
        avail = self.screen_avail()
        self.set_panel_size(max(900, int(avail.width() * 0.6)),
                            max(600, int(avail.height() * 0.78)))
        return shell

    def _file_icon(self, name: str, is_dir: bool = False) -> QIcon:
        if is_dir:
            return QIcon.fromTheme("folder", self.style().standardIcon(QStyle.SP_DirIcon))
        mime = self.mime_db.mimeTypeForFile(name, QMimeDatabase.MatchExtension)
        icon = theme.file_icon(name, mime.name()) or QIcon.fromTheme(mime.iconName())
        if icon.isNull():
            icon = QIcon.fromTheme(mime.genericIconName())
        if icon.isNull():
            icon = QIcon.fromTheme("text-x-generic", self.style().standardIcon(QStyle.SP_FileIcon))
        return icon

    # ------------------------------------------------------------- folders

    FOLDER_MAX_LISTED = 5000

    @staticmethod
    def _list_folder(path, *, nested=False, hidden_files=None):
        from qv.preview.listing import matcher

        entries, hidden = [], 0
        hide, pinned = matcher(SETTINGS["folder_hide"]), matcher(SETTINGS["folder_pin"])
        folders_first = SETTINGS["folders_first"] == "on"
        if hidden_files is None:
            hidden_files = SETTINGS["show_hidden"] == "on"
        with os.scandir(path) as it:
            for entry in it:
                if not hidden_files and entry.name.startswith(".") or hide(entry.name):
                    hidden += 1
                    continue
                try:
                    # Resolve top-level aliases, but never expand links recursively.
                    st = entry.stat(follow_symlinks=not nested)
                    is_dir = stat.S_ISDIR(st.st_mode)
                    entries.append((entry.name, is_dir, None if is_dir else st.st_size, st.st_mtime))
                except OSError:
                    entries.append((entry.name, False, None, 0))
                if nested and len(entries) >= 500:
                    break

        order = SETTINGS["folder_sort"]
        def sort_key(e):
            key = {"name": views.natural(e[0]), "modified": -e[3], "size": -(e[2] or 0),
                   "kind": os.path.splitext(e[0])[1].lower()}[order]
            return not pinned(e[0]), folders_first and not e[1], key, views.natural(e[0])
        entries.sort(key=sort_key)
        return entries, hidden

    def show_folder(self, path: str):
        try:
            entries, hidden = self._list_folder(path)
        except OSError as exc:
            self.show_message(str(exc))
            return
        listed = entries[:self.FOLDER_MAX_LISTED]
        folders = sum(1 for e in entries if e[1])

        kinds = {}
        for name, is_dir, _size, _mtime in entries:
            ext = os.path.splitext(name)[1].lstrip(".").upper()
            if not is_dir and ext and len(ext) <= 5:
                kinds[ext] = kinds.get(ext, 0) + 1
        top_kinds = ", ".join(k for k, _n in sorted(
            kinds.items(), key=lambda kv: -kv[1])[:3])
        try:
            modified = friendly_time(os.stat(path).st_mtime)
        except OSError:
            modified = ""

        if SETTINGS["folder_remember"] == "on":
            self._folder_mode, self._folder_zoom = gallery.layout(path, SETTINGS)
        enabled = {mode for mode in gallery.MODES if SETTINGS["folder_view_" + mode.lower()] == "on"}
        chart_modes = [mode for mode in gallery.LEVEL_VIEWS if mode in enabled]
        chart_mode = next(iter(chart_modes), None)
        if self._folder_mode in gallery.LEVEL_VIEWS and chart_modes:
            if self._folder_mode in chart_modes:
                chart_mode = self._folder_mode
            self._folder_mode = "Sunburst"
        if chart_modes:
            enabled.add("Sunburst")
            enabled.discard("Icicle")
        modes = tuple(mode for mode in gallery.MODES if mode in enabled) or ("Grid",)
        if self._folder_mode != "Auto" and self._folder_mode not in modes:
            default = SETTINGS["folder_mode"].title()
            if default in gallery.LEVEL_VIEWS and chart_modes:
                if default in chart_modes:
                    chart_mode = default
                default = "Sunburst"
            self._folder_mode = default if default == "Auto" or default in modes else modes[0]
        mode = self._folder_mode
        photos = [name for name, directory, *_ in listed
                  if not directory and _guess_mime(name).startswith("image/")
                  and not config.sensitive(name, SETTINGS)]
        if mode == "Auto":
            files = sum(not entry[1] for entry in listed)
            mode = "Grid" if len(photos) * 2 > files else "List"
            if mode not in modes:
                mode = modes[0]
        shell = self._make_shell(self._file_icon(path, True), modes, mode)
        if extra_formats._repository_root(path):
            extra_formats.repository_toggle(self, shell, path)
        stats = [("Items", f"{len(entries):,}"), ("Folders", f"{folders:,}"),
                 ("Size", "…"), ("Kinds", top_kinds or "—"),
                 ("Modified", modified)]
        shell.bar.set_stats(stats)
        shell.mode_changed.connect(lambda m: self._set_folder_mode(path, m))

        status_left = [f"<b>{len(entries):,}</b> items",
                       views.plural(folders, "folder")]
        if hidden:
            status_left.append(f"{views.plural(hidden, 'hidden item')} not listed")
        if len(entries) > len(listed):
            status_left.append(f"first {len(listed):,} listed")
        self._folder_entries = (path, listed, stats, status_left)
        self._folder_status = (status_left, [])
        self._show_folder_status()
        self._zoom_bar(shell.zoom, (50, 200), self._folder_zoom, self._zoom_folder)
        gallery.controls(self, shell, SETTINGS, photos, chart_modes, chart_mode)

        from qv.preview import history

        self._folder_memory = history.visit(path, entries, SETTINGS)

        def filter_folder():
            if self._shell is shell:
                mode = shell.current_mode
                if mode in ("Treemap", "Sunburst"):
                    self._show_folder_listing()
                else:
                    self._set_folder_mode(path, mode)

        shell.file_types = {name: views.category_of(name, _guess_mime(name), directory)
                            for name, directory, *_ in listed}
        shell.nested_types = {}
        shell.filters = navigation.FileFilters(self, set(shell.file_types.values()), filter_folder)
        shell.filters.deep.setVisible(True)
        shell.set_pills(navigation.FilterPills(shell.filters, self.theme))
        if listed:
            self._add_browse(shell.filters)
        else:
            shell.filters.hide()
        self._build_folder_body(path)
        self._folder_inspector(path, None)

        scanner = FolderScanner(path)
        scanner.done.connect(self._folder_scanned)
        self._folder_scan = scanner
        QThreadPool.globalInstance().start(scanner.run)

    def _show_folder_listing(self):
        modes = self._shell.available_modes
        for mode in ("List", *modes):
            if mode in modes and mode not in ("Treemap", "Sunburst"):
                self._shell.activate_mode(mode)
                return
        self.notify("Enable a folder listing in Settings to search files.")

    def _add_browse(self, filters):
        key = config.secondary_key(SETTINGS, "Ctrl+B") if self.isWindow() else ""
        self._shell.browse = navigation.BrowsePopup(self._shell, filters, key)

    def _set_folder_mode(self, path: str, mode: str):
        self._folder_mode = mode
        if self.current_path == path and self._shell is not None:
            self._shell.set_mode(mode)
            if self._folder_view is not None:
                self._folder_select = self._folder_item_path(self._folder_view.currentItem())
            self._build_folder_body(path)

    def _build_folder_body(self, path: str):
        if preview := getattr(self._folder_view, "preview", None) or getattr(self._shell, "file_preview", None):
            preview.stop()
        _p, listed, _stats, _left = self._folder_entries
        shell = self._shell
        if self._thumb_job is not None:
            self._thumb_job.cancel()
            self._thumb_job = None
        if self._find_op == "local":
            self.close_find()
        if shell._side is not shell.inspector:
            legend = shell._side
            shell.set_side(shell.inspector)
            legend.deleteLater()
        hierarchical = shell.current_mode == "Sunburst"
        chart = hierarchical or shell.current_mode == "Treemap"
        shell.zoom.setVisible(not chart)
        if hierarchical:
            from qv.preview.sunburst import Sunburst
            view = Sunburst(lambda name: self._open_folder_child(os.path.join(path, name)),
                            self.theme, icicle=shell.chart_layout.currentText() == "Linear")
            shell.set_side(view.legend)
            if self._folder_sizes is not None:
                view.set_sizes(self._folder_sizes, self._folder_levels)
        elif chart:
            view = navigation.TreeMap(lambda name: self._open_folder_child(os.path.join(path, name)), self.theme)
            if self._folder_sizes is not None:
                view.set_sizes(self._folder_sizes)
        else:
            view = self._folder_items(path, self._filtered_folder_entries())
        if shell.current_mode == "Filmstrip":
            body = QWidget()
            layout = QVBoxLayout(body)
            layout.setContentsMargins(0, 0, 0, 0)
            from qv.preview.filmstrip import FilmPreview
            preview = view.preview = FilmPreview(self, view)
            layout.addWidget(preview, 1)
            layout.addWidget(view)
            shell.set_body(body)
        else:
            shell.set_body(view)
            if not chart and SETTINGS["folder_preview"] == "on":
                navigation.FolderPeek(view, PreviewRequest(self), SETTINGS["media_artwork"] == "on", shell)
            elif not hierarchical and SETTINGS["hover_previews"] == "on":
                navigation.FolderPeek(view, PreviewRequest(self), SETTINGS["media_artwork"] == "on")
        if chart:
            self._folder_view = None
            return
        if view.currentItem() is None and (
            view.topLevelItemCount() if isinstance(view, QTreeWidget)
            else view.count()
        ):
            view.setCurrentItem(view.topLevelItem(0) if isinstance(
                view, QTreeWidget) else view.item(0))
        self._folder_view = view
        if not listed:
            hidden = next((part for part in _left if "hidden" in part), "")
            note = QLabel("\n".join(filter(None, ("This folder is empty.", hidden))), objectName="emptyFolder")
            note.setAlignment(Qt.AlignCenter)
            note.setAttribute(Qt.WA_TransparentForMouseEvents)
            note.setStyleSheet(f"color: {self.theme['text_faint']}; font-size: 14px; background: transparent;")
            QVBoxLayout(view.viewport()).addWidget(note)
        view.setSelectionMode(QAbstractItemView.ExtendedSelection)
        view.itemSelectionChanged.connect(self._show_folder_status)
        self._zoom_folder(self._folder_zoom)
        view.setFocus()

    def _filtered_folder_entries(self):
        path, listed, _stats, _left = self._folder_entries
        shell = self._shell
        query = shell.filters.name.text().casefold()
        types, suffixes = shell.filters.types, shell.filters.suffixes
        if suffixes or query and shell.filters.deep.isChecked():
            from qv.preview import listing

            def of_type(name, is_dir):
                suffix = os.path.splitext(name)[1].casefold() or "No Extension"
                return not suffixes or not is_dir and suffix in suffixes

            listed = listing.search(path, query, self.show_hidden_files(),
                                    listing.matcher(SETTINGS["folder_hide"]), of_type)
            for name, directory, *_ in listed:
                shell.file_types[name] = views.category_of(name, _guess_mime(name), directory)
        if query or types:
            listed = [entry for entry in listed if query in entry[0].casefold()
                      and (not types or shell.file_types[entry[0]] in types
                           or not types.isdisjoint(shell.nested_types.get(entry[0], ())))]
        if shell.filters.ages:
            listed = [entry for entry in listed if self._matches_folder_age(path, entry)]
        for key, (low, high) in shell.filters.ranges.items():
            column = {"Size": 2, "Date": 3}[key]
            listed = [entry for entry in listed
                      if not entry[1] and entry[column] is not None and low <= entry[column] <= high]
        return listed

    def _range_sliders(self, insp, listed):
        """Drag to keep only the files of a size or date."""
        def stamp(value):
            return time.strftime("%d %b %Y", time.localtime(value))

        kinds = {}
        for key, column, shown in (("Size", 2, views.human_size), ("Date", 3, stamp)):
            values = sorted({entry[column] for entry in listed if not entry[1] and entry[column] is not None})
            if len(values) > 2:  # two files need no slider
                kinds[key] = (values, shown)
        if not kinds:
            return
        insp.section("Range", hint="Drag to filter the files in this folder")
        filters = self._shell.filters

        def draw(key):
            values, shown = kinds[key]
            slider = None

            def changed(picked):
                label = f"{shown(picked[0])} – {shown(picked[1])}" if picked else ""
                focused = slider.hasFocus()
                filters.set_range(key, picked, label)
                if focused:  # rebuilding the listing takes the keyboard
                    slider.setFocus()

            slider = gauges.RangeSlider(values, shown, self.theme, changed, filters.ranges.get(key))
            filters.changed.connect(lambda s=slider: self._sync_range(s, key, filters))
            insp._add(slider)

        insp.breakdown("Range By", tuple(kinds), draw)

    @staticmethod
    def _sync_range(slider, key, filters):
        import shiboken6

        if shiboken6.isValid(slider) and key not in filters.ranges:
            slider.reset()

    def _folder_trend(self, insp, path, scan):
        total, changed = scan["total"], scan["changed"]
        week = sum(changed[:7])
        insp.section("Size Over Time", hint="By each file's modified date, over twelve weeks")
        points = [total - sum(changed[:days]) for days in range(len(changed) - 1, -1, -1)]
        label = f"{views.human_size(total)}, {views.human_size(week)} changed this week"
        insp.note(label)
        insp._add(gauges.Trend(points, self.theme, label))
        try:
            disk = shutil.disk_usage(path)
        except OSError:
            return
        for name, part, colour in (("Disk Used", disk.used / disk.total if disk.total else 0, theme.SCARLET),
                                   ("This Folder", min(1, total / disk.used) if disk.used else 0, theme.ORANGE),
                                   ("This Week", week / total if total else 0, theme.AMBER)):
            insp._add(insp.meter_row(name, f"{part:.0%}", part, colour=colour)[0])

    def _matches_folder_age(self, folder, entry):
        scan = self._folder_scan_data
        filters = self._shell.filters
        full = os.path.join(folder, entry[0])
        if entry[1]:
            totals = scan["folder_totals"].get(full)
            facets = totals[3] if totals else ()
        else:
            facet = scan["file_facets"].get(full)
            facets = (facet,) if facet else ()
        return any(age in filters.ages and (not filters.types or kind in filters.types)
                   for age, kind in facets)

    def _folder_items(self, path, listed, *, nested_tree=False):
        # Resolve theme icons and translated labels once per MIME type in this view.
        types = {}

        def file_info(name, is_dir):
            if not is_dir and name.lower().endswith((".zsh", ".fish", ".bash")):
                language = name.rsplit(".", 1)[1].title()
                return self._file_icon("script.sh"), language + " Script", False
            mime = None if is_dir else self.mime_db.mimeTypeForFile(name, QMimeDatabase.MatchExtension)
            key = "inode/directory" if is_dir else mime.name()
            cache_key = (key, None if is_dir else theme.file_icon(name, key))
            if cache_key not in types:
                types[cache_key] = (self._file_icon(name, is_dir), "Folder" if is_dir else mime.comment(),
                              key.startswith("image/"))
            return types[cache_key]

        def repository(folder):
            return (SETTINGS["project_preview"] == "on" and not config.sensitive(folder, SETTINGS)
                    and not os.path.islink(folder) and extra_formats._repository_root(folder))

        back = None
        if not nested_tree:
            back, self._folder_select = self._folder_select, None
        if nested_tree or self._shell.current_mode in ("List", "Tree"):
            is_tree = nested_tree or self._shell.current_mode == "Tree"
            show_totals = is_tree and not nested_tree
            view = views.FolderTree()
            columns = ["Name", "Size", "Kind", "Modified"]
            if show_totals:
                columns.append("Items")
            view.setColumnCount(len(columns))
            view.setItemDelegateForColumn(1, views.SizeBarDelegate(self.theme, view))
            view.setProperty("foldersFirst", SETTINGS["folders_first"] == "on")
            view.setHeaderLabels(columns)
            view.folder_totals = show_totals
            view.setRootIsDecorated(is_tree)
            view.setUniformRowHeights(True)
            view.setAnimated(False)
            view.setFrameShape(QFrame.NoFrame)
            header = view.header()
            header.setStretchLastSection(False)
            header.setSectionResizeMode(0, QHeaderView.Stretch)
            for col in range(1, len(columns)):
                header.setSectionResizeMode(col, QHeaderView.ResizeToContents)

            from qv.preview.listing import matcher

            pinned = matcher(SETTINGS["folder_pin"])

            def add_entries(parent, base_path, items_list):
                for name, is_dir, size, mtime in items_list:
                    icon, kind, _ = file_info(name, is_dir)
                    item = views.SortItem(parent, [
                        name, views.human_size(size) if size is not None else "",
                        kind, friendly_time(mtime) if mtime else ""])
                    item.setData(0, views.DIR_ROLE, is_dir)
                    item.setData(0, views.PIN_ROLE, pinned(os.path.basename(name)))
                    item.setData(1, views.SORT_ROLE, size or 0)
                    item.setData(2, views.SORT_ROLE, kind.lower())
                    item.setData(3, views.SORT_ROLE, mtime or 0)
                    item.setIcon(0, icon)
                    full = os.path.join(base_path, name)
                    if is_dir and repository(full):
                        from qv.documents.project_view import git_icon
                        item.setIcon(2, git_icon())
                        item.setText(2, "Git Repository")
                    item.setData(0, Qt.UserRole, full)
                    if show_totals and is_dir:
                        self._set_folder_row_total(item)
                    if name.startswith(".") and SETTINGS["dim_hidden"] == "on":
                        item.setForeground(0, QColor(self.theme["text_faint"]))
                    item.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
                    item.setForeground(2, QColor(self.theme["text_faint"]))
                    item.setForeground(3, QColor(self._age_tint(mtime)))
                    if is_tree and is_dir:
                        placeholder = QTreeWidgetItem(item, [""])
                        placeholder.setData(0, Qt.UserRole, None)
                    if parent is view and full == back:
                        view.setCurrentItem(item)

            add_entries(view, path, listed)
            if is_tree:
                def expand_dir(item):
                    if item.childCount() != 1 or item.child(0).data(0, Qt.UserRole) is not None:
                        return
                    item.takeChild(0)
                    subpath = item.data(0, Qt.UserRole)
                    if not subpath or not os.path.isdir(subpath):
                        return
                    try:
                        sub_entries, _ = self._list_folder(subpath, nested=True)
                    except OSError:
                        return
                    filters = getattr(self._shell, "filters", None)
                    selected = filters.types if filters else ()
                    if selected:
                        sub_entries = [entry for entry in sub_entries if entry[1]
                                       or views.category_of(entry[0], _guess_mime(entry[0])) in selected]
                    if filters and filters.ages:
                        sub_entries = [entry for entry in sub_entries if self._matches_folder_age(subpath, entry)]
                    add_entries(item, subpath, sub_entries)
                    self._set_size_bars(item)

                view.itemExpanded.connect(expand_dir)

            self._set_size_bars(view.invisibleRootItem())
            column = ("name", "size", "kind", "modified").index(SETTINGS["folder_sort"])
            order = Qt.DescendingOrder if column in (1, 3) else Qt.AscendingOrder
            remembered = None if nested_tree else gallery.sort_memory(self.current_path, SETTINGS)
            if remembered:
                column, order = remembered[0], Qt.SortOrder(remembered[1])
            header.setSortIndicator(column, order)
            if not nested_tree:
                folder = self.current_path
                header.sortIndicatorChanged.connect(lambda c, o: gallery.sort_memory(
                    folder, SETTINGS, (c, o.value)))
            if column == 0 and order == Qt.AscendingOrder:
                # Already sorted by name. Defer Qt's per-item comparisons to the first click.
                header.setSectionsClickable(True)
                header.setSortIndicatorShown(True)
                header.sortIndicatorChanged.connect(lambda: view.setSortingEnabled(True), Qt.SingleShotConnection)
            else:
                view.setSortingEnabled(True)
            view.itemDoubleClicked.connect(
                lambda item, _c: (
                    None if (is_tree and item.data(0, views.DIR_ROLE))
                    else self._open_folder_child(item.data(0, Qt.UserRole))))
        else:
            view = gallery.Gallery(self._shell.current_mode, self.theme, SETTINGS)
            view.setStyleSheet(
                "QListView { padding: 8px; }"
                "QListView::item { border-radius: 8px; }")
            view.setFrameShape(QFrame.NoFrame)
            view.setTextElideMode(Qt.ElideMiddle)
            images = []
            for name, is_dir, size, mtime in listed:
                icon, _, image = file_info(name, is_dir)
                item = QListWidgetItem(icon, name)
                if name.startswith(".") and SETTINGS["dim_hidden"] == "on":
                    item.setForeground(QColor(self.theme["text_faint"]))
                item.setData(Qt.UserRole, os.path.join(path, name))
                details = ""
                if view.labels == "size" and size is not None:
                    details = views.human_size(size)
                elif view.labels == "modified" and mtime:
                    details = friendly_time(mtime)
                view.describe(item, name, details, is_dir)
                if is_dir and repository(item.data(Qt.UserRole)):
                    item.setData(gallery.BADGE, "Git")
                    item.setData(Qt.AccessibleDescriptionRole, "Git Repository")
                view.addItem(item)
                if item.data(Qt.UserRole) == back:
                    view.setCurrentItem(item)
                if (image or (is_dir and view.covers)) and not config.sensitive(name, SETTINGS):
                    images.append((name, item))
            gallery.git_badges(view, path, SETTINGS)
            view.itemDoubleClicked.connect(
                lambda item: self._open_folder_child(item.data(Qt.UserRole)))
            view.images = images[:SETTINGS["thumbnail_limit"]]
            view.thumb_size = 0
        return view

    def _zoom_folder(self, percent):
        self._folder_zoom = percent
        view = self._folder_view
        if isinstance(view, QListWidget):
            if view.strip:
                percent = self._shell.strip_zoom
            side = round(112 * percent / 100)
            view.zoom(side)
            # Load each thumbnail batch at most twice, even during a drag.
            size = 224 if percent > 100 else 112
            if view.images and size > view.thumb_size:
                if self._thumb_job is not None:
                    self._thumb_job.cancel()
                    self._thumb_job = None
                view.thumb_size = size
                self._load_folder_thumbs(self.current_path, view)
        else:
            side = round(16 * percent / 100)
            view.setIconSize(QSize(side, side))
            font = max(10, round(12 * percent / 100))
            view.setStyleSheet(f"QTreeView {{ font-size: {font}px; }}")
            if isinstance(view, views.FolderTree):
                view.fit_columns()
        if view.currentItem() is not None:
            view.scrollToItem(view.currentItem())

    def _folder_item_path(self, item):
        if item is None:
            return None
        if isinstance(item, QTreeWidgetItem):
            return item.data(0, Qt.UserRole)
        return item.data(Qt.UserRole)

    def _open_recent(self, folder):
        self._folder_back.append(self.current_path)
        self._lock_panel_size = True
        self.selection, self.sel_index = [folder], 0
        self.show_file(folder)

    def _open_folder_child(self, target):
        if not target:
            return
        folder = os.path.dirname(target)
        if not self._folder_back or self._folder_back[-1] != folder:
            self._folder_back.append(folder)
        self._lock_panel_size = True
        self.selection = [target]
        self.sel_index = 0
        self.show_file(target)

    def _thumb_icon(self, img: QImage, side: int) -> QIcon:
        """A thumbnail centred on a square, rounded canvas."""
        dpr = min(self.devicePixelRatioF() or 1.0, 256 / side)
        canvas = QPixmap(int(side * dpr), int(side * dpr))
        canvas.setDevicePixelRatio(dpr)
        canvas.fill(Qt.transparent)
        pix = QPixmap.fromImage(img).scaled(
            int(side * dpr), int(side * dpr), Qt.KeepAspectRatio,
            Qt.SmoothTransformation)
        pix.setDevicePixelRatio(dpr)
        w, h = pix.width() / dpr, pix.height() / dpr
        painter = QPainter(canvas)
        painter.setRenderHint(QPainter.Antialiasing)
        from PySide6.QtGui import QPainterPath
        clip = QPainterPath()
        x, y = (side - w) / 2, (side - h) / 2
        clip.addRoundedRect(x, y, w, h, 6, 6)
        painter.setClipPath(clip)
        painter.drawPixmap(int(x), int(y), pix)
        painter.end()
        return QIcon(canvas)

    def _load_folder_thumbs(self, path: str, view):
        """Cached thumbnails at once; the rest from one jailed batch."""
        side = view.thumb_size
        size = min(256, int(side * max(self.devicePixelRatioF(), 1.0)))
        missing = []
        for name, item in view.images:
            full = os.path.join(path, name)
            try:
                st = os.lstat(full)
                if stat.S_ISLNK(st.st_mode):
                    continue
                # A folder's mtime does not track edits to existing children.
                key = None if stat.S_ISDIR(st.st_mode) else cache_key(
                    full, st, size, size, "thumb" + str(SETTINGS["thumbnail_quality"]))
            except OSError:
                continue
            data = cache_read(key) if key else None
            img = QImage.fromData(data) if data else QImage()
            if not img.isNull():
                view.thumbnail(self, item, img)
            else:
                missing.append((name, item, key))
        if not missing:
            return
        state = {"i": 0, "job": None}

        def on_frame(payload: bytes):
            if self._thumb_job is not state["job"] or self._folder_view is not view:
                return
            i = state["i"]
            state["i"] += 1
            if i >= len(missing) or payload == b"\0":
                return
            _name, item, key = missing[i]
            img = QImage.fromData(payload)
            if img.isNull():
                return
            if key:
                cache_write(key, payload)
            view.thumbnail(self, item, img)

        def on_done(ok: bool, error: str):
            if self._thumb_job is state["job"]:
                self._thumb_job = None
            if not ok:
                log.debug("folder thumbnails: %s", error[:200])

        state["job"] = self._thumb_job = SandboxJob(
            self.pool, path,
            {"op": "thumbs", "names": [m[0] for m in missing], "size": size,
             "quality": SETTINGS["thumbnail_quality"], "covers": view.covers},
            on_frame, on_done, self,
        )

    @staticmethod
    def show_hidden_files():
        return SETTINGS["show_hidden"] == "on"

    def _age_tint(self, mtime):
        """The age chips' colours, so a date reads the same in both places."""
        days = (time.time() - mtime) / 86400
        if not mtime or days >= 30:
            return self.theme["text_faint"]
        # Brightest is newest. No red: a fresh file is not a problem.
        return theme.AMBER if days < 1 else theme.ORANGE if days < 7 else theme.BLAZE

    @staticmethod
    def _set_size_bars(parent):
        """Each row's bar is its share of the largest sibling."""
        rows = [parent.child(i) for i in range(parent.childCount())]
        sizes = [row.data(1, views.SORT_ROLE) or 0 for row in rows]
        top = max(sizes, default=0) or 1
        for row, size in zip(rows, sizes):
            if row.text(1):
                row.setData(1, views.FRACTION_ROLE, size / top)

    def _set_folder_row_total(self, item):
        scan = self._folder_scan_data
        if scan is None:
            return
        totals = scan.get("folder_totals", {}).get(item.data(0, Qt.UserRole))
        if totals is None:
            return
        size, files, folders, _ = totals
        prefix = "" if scan["complete"] else "≥ "
        detail = f"{views.plural(files, 'file')} · {views.plural(folders, 'folder')}"
        if prefix:
            detail = f"Partial Scan · {detail}"
        for column, label, value in ((1, views.human_size(size), size), (4, f"{files + folders:,}", files + folders)):
            item.setText(column, prefix + label)
            item.setData(column, views.SORT_ROLE, value)
            item.setTextAlignment(column, Qt.AlignRight | Qt.AlignVCenter)
            item.setToolTip(column, detail)

    def _folder_scanned(self, result: dict):
        if (self._folder_scan is None or self.sender() is not self._folder_scan
                or result.get("path") != self.current_path or self._shell is None):
            return
        self._folder_scan = None
        self._folder_scan_data = result
        self._folder_sizes = result.get("sizes", {})
        self._folder_levels = result.get("levels", {})
        if self._shell.current_mode == "Sunburst":
            self._shell.body().set_sizes(self._folder_sizes, self._folder_levels)
        elif isinstance(self._shell.body(), navigation.TreeMap):
            self._shell.body().set_sizes(self._folder_sizes)
        elif result["folders"] and getattr(self._folder_view, "folder_totals", False):
            view = self._folder_view
            sorting = view.isSortingEnabled()
            if sorting:
                view.setSortingEnabled(False)
            iterator = QTreeWidgetItemIterator(view)
            while item := iterator.value():
                if item.data(0, views.DIR_ROLE):
                    self._set_folder_row_total(item)
                iterator += 1
            self._set_size_bars(view.invisibleRootItem())
            iterator = QTreeWidgetItemIterator(view)
            while item := iterator.value():
                self._set_size_bars(item)
                iterator += 1
            if sorting:
                view.setSortingEnabled(True)
        path, _listed, stats, left = self._folder_entries
        size = views.human_size(result["total"])
        if not result["complete"]:
            size = "over " + size
        stats = [(c, size if c == "Size" else v) for c, v in stats]
        self._shell.bar.set_stats(stats)
        right = [f"<b>{size}</b> in total" if result["complete"] else f"Partial Scan · <b>{size}</b>"]
        if result["folders"]:
            right.insert(0, f"{views.plural(result['files'], 'file')} in "
                         f"{views.plural(result['folders'], 'folder')}")
        self._folder_status = (left, right)
        self._show_folder_status()
        self._shell.nested_types = result.get("nested_types", {})
        self._shell.filters.add_types(result["by_cat"])
        self._shell.filters.add_ages(band for band, count in zip(FOLDER_AGE_BANDS, result.get("ages", ())) if count)
        self._folder_inspector(path, result)
        if self._shell.filters.types and self._shell.nested_types and self._folder_view:
            self._shell.filters.refresh()

    def _show_folder_status(self):
        """The folder's own counts, or the totals of a multiple selection."""
        if self._shell is None or self._folder_entries is None:
            return
        left, right = self._folder_status
        view = self._folder_view
        chosen = view.selectedItems() if isinstance(view, (QTreeWidget, QListWidget)) else []
        if len(chosen) > 1:
            size, times = 0, []
            totals = (self._folder_scan_data or {}).get("folder_totals", {})
            for item in chosen:
                full = self._folder_item_path(item)
                try:
                    st = os.stat(full)
                except OSError:
                    continue
                times.append(st.st_mtime)
                size += totals.get(full, (0,))[0] if stat.S_ISDIR(st.st_mode) else st.st_size
            left = [f"<b>{len(chosen):,}</b> selected", views.human_size(size)]
            if times:
                left.append(f"{friendly_time(min(times))} – {friendly_time(max(times))}")
        try:
            right = [*right, f"{views.human_size(shutil.disk_usage(self._folder_entries[0]).free)} free"]
        except OSError:
            pass
        self._shell.status.set_parts(left, right)

    def _select_rows(self, rule):
        view = self._folder_view
        if not isinstance(view, (QTreeWidget, QListWidget)):
            return
        folder = self._folder_entries[0]
        wanted = {os.path.join(folder, e[0]) for e in self._filtered_folder_entries() if rule(e)}
        items = ([view.topLevelItem(i) for i in range(view.topLevelItemCount())]
                 if isinstance(view, QTreeWidget) else [view.item(i) for i in range(view.count())])
        view.blockSignals(True)
        for item in items:
            item.setSelected(self._folder_item_path(item) in wanted)
        view.blockSignals(False)
        view.viewport().update()
        self._show_folder_status()

    def _folder_inspector(self, path: str, scan):
        insp = self._shell.inspector
        insp.clear()
        _p, listed, _stats, _left = self._folder_entries
        def opener(full):
            # A file deeper down opens with back pointing at its own folder.
            return lambda: self._open_folder_child(full)

        if scan and (scan.get("unreadable") or scan.get("broken_links") or not scan["complete"]):
            insp.section("Warnings")
            if scan.get("unreadable"):
                insp.kv("Unreadable Folders", f"{scan['unreadable']:,}")
            if scan.get("broken_links"):
                insp.kv("Broken Links", f"{scan['broken_links']:,}")
                insp.items([(None, os.path.relpath(full, path), "", opener(full)) for full in scan["broken"]])
            if not scan["complete"]:
                insp.note("Totals are partial: the scan did not read everything.")
        if scan is None:
            insp.section("Contents", "counting…")
            by_cat = {}
            for name, is_dir, size, _m in listed:
                cat = self._shell.file_types[name]
                s, n = by_cat.get(cat, (0, 0))
                by_cat[cat] = (s + (size or 0), n + 1)
        else:
            insp.section("Contents", hint="Compare categories by size or count and filter the listing")
            by_cat = scan["by_cat"]
        def contents(metric):
            if by_cat:
                insp.contents(by_cat, self._shell.filters.chips, ("Size", "Count"), metric)
            else:
                insp.note("This folder is empty.")

        pages = {"Kind": contents}
        if scan and scan.get("folder_totals"):
            inside = sorted(((folder, tally[0]) for folder, tally in scan["folder_totals"].items()
                             if os.path.dirname(folder) == scan["path"] and folder != scan["path"]),
                            key=lambda pair: -pair[1])[:8]
            if inside:
                def by_folder(metric):
                    counts = scan["folder_totals"]
                    rows = [(os.path.basename(folder), size if metric == "Size" else counts[folder][1],
                             views.human_size(size) if metric == "Size" else views.plural(counts[folder][1], "file"))
                            for folder, size in inside]
                    rest = scan["total" if metric == "Size" else "files"] - sum(row[1] for row in rows)
                    if rest > 0:
                        rows.append(("Elsewhere", rest, views.human_size(rest) if metric == "Size"
                                     else views.plural(rest, "file")))
                    paths = {os.path.basename(folder): folder for folder, _ in inside}
                    insp.stack([(*row, views.mark(views.CATEGORIES[i % len(views.CATEGORIES)][1], self.theme)) for i, row in enumerate(rows)],
                               on_select=lambda name: self._open_folder_child(paths.get(name)),
                               by_count=metric == "Count")

                pages["Folder"] = by_folder
        if scan and any(scan.get("ages", ())):
            counts, sizes = scan["ages"], scan["age_sizes"]
            colours = (theme.AMBER, theme.ORANGE, theme.BLAZE, self.theme["text_muted"])

            def age_bars(metric):
                amounts = sizes if metric == "Size" else counts
                insp.stack([(f"{name}  ·  {count:,}", amount,
                             views.human_size(size) if metric == "Size" else views.plural(count, "file"), colour)
                            for name, colour, count, size, amount in zip(FOLDER_AGE_BANDS, colours, counts, sizes, amounts)
                            if count], self._shell.filters.age_chips, by_count=metric == "Count")
                insp._section_layout.addWidget(gauges.Activity(scan["activity"], self.theme))

            pages["Age"] = age_bars
        if scan and scan.get("extensions"):
            def extensions(metric):
                col = int(metric == "Count")
                types = sorted(scan["extensions"].items(), key=lambda pair: -pair[1][col])
                rows = [(f"{suffix}  ·  {count:,}", (size, count)[col],
                         views.plural(count, "file") if col else views.human_size(size))
                        for suffix, (size, count) in types[:7]]
                rest = sum(pair[1][col] for pair in types[7:])
                if rest:
                    rows.append(("Other", rest, views.plural(rest, "file") if col else views.human_size(rest)))
                filters = self._shell.filters
                filters.add_suffixes(suffix for suffix, _ in types[:7])
                insp.stack([(*row, views.mark(views.CATEGORIES[i % len(views.CATEGORIES)][1], self.theme)) for i, row in enumerate(rows)],
                           filters.suffix_chips, by_count=bool(col))

            pages["Type"] = extensions
        insp.overview(pages)
        self._range_sliders(insp, listed)
        if scan and scan.get("files"):
            self._folder_trend(insp, path, scan)

        if scan and scan.get("files"):
            insp.kv("Average Size", views.human_size(scan["total"] / scan["files"]))
            if scan.get("empty"):
                insp.kv("Empty Files", f"{scan['empty']:,}")

        if scan is None:
            insp._add(gauges.LoadingDots(f"Counting {len(listed):,} items and what is inside them…", self.theme,
                                         SETTINGS["reduced_motion"] != "on"))
            insp._add(preview_layout.LoadingRows(self.theme))
        if scan and scan.get("project"):
            insp.section("Project Storage", hint="Storage grouped by directory name")
            insp.items([(None, group, views.human_size(size), None)
                        for group, size in sorted(scan["project"].items(), key=lambda row: -row[1])])
        if scan and scan["largest"]:
            insp.section("Largest Files")

            def ranks(scope):
                data = scan["source_rankings"] if scope == "Project Files" else scan
                entries = data["largest"]
                peak = entries[0][0] or 1
                rows = [((self._file_icon(full), os.path.relpath(full, path), views.human_size(size), opener(full)),
                         (size / peak, self.theme["text_muted"])) for size, full in entries]
                insp.ranking(rows)

            if scan.get("project") and scan.get("source_rankings", {}).get("largest"):
                insp.breakdown("Ranked Files", ("Project Files", "All Files"), ranks)
            else:
                ranks("All Files")
        _, changes = self._folder_memory
        if changes and any(changes.values()):
            insp.section("Since Last Visit")
            for label, names in changes.items():
                if not names:
                    continue
                insp.kv(label, f"{len(names):,}")
                insp.items([(None, name, "", None if label == "Removed" else opener(os.path.join(path, name)))
                            for name in names[:5]])
        from qv.preview import launch
        clone, install = launch.project_actions(self, self._shell, path)
        self._path_actions(insp, path, scan, clone=clone)
        if install:
            target, command = install
            launch.install_controls(self, self._shell, target, command, command)

    # ------------------------------------------------------------ archives
    # The worker lists headers and small manifests for recognised packages.
    # ZIP and tar go through
    # the standard library; rar, 7z and the rest through bsdtar/7z/unrar,
    # which read the archive from /dev/fd — the jail has the descriptor and
    # no filesystem to find a path in.

    def show_archive(self, path: str, mime: str, password=None):
        self._show_loading()
        state = {"shown": False}

        def on_frame(payload: bytes):
            try:
                listing = json.loads(payload)
                entries = listing["entries"]
            except (ValueError, TypeError, KeyError):
                log.warning("archive worker sent a malformed listing: %s", path)
                return
            self._clear_widgets()
            self._show_archive_widget(path, listing, entries)
            state["shown"] = True

        def on_done(ok: bool, error: str):
            if not state["shown"]:
                self._clear_widgets()
                if notice := archive_options.volume_notice(path):
                    self.show_message(notice)
                    return
                log.debug("no listing for %s (%s)", path, error[:200])
                self.show_fallback(path, mime)

        self.render_request.start(
            path, {"op": "archive", "name": os.path.basename(path), "password": password},
            on_frame, on_done,
        )

    ARCHIVE_RATIO_WARN = 100        # expanded : packed, per member
    ARCHIVE_RATIO_MIN_SIZE = 1 << 20  # ...and only past a size worth noting

    def _show_archive_widget(self, path: str, listing: dict, entries: list):
        """Stats, a tree (or flat list) of members, and an inspector."""
        rows = []
        for entry in entries:
            if not isinstance(entry, (list, tuple)) or not entry:
                continue
            name = entry[0]
            if not isinstance(name, str) or not name.strip("/"):
                continue
            size = entry[1] if len(entry) > 1 and isinstance(entry[1], int) else None
            is_dir = bool(entry[2]) if len(entry) > 2 else name.endswith("/")
            packed = entry[3] if len(entry) > 3 and isinstance(entry[3], int) else None
            enc = bool(entry[4]) if len(entry) > 4 else False
            rows.append((name, size, is_dir, packed, enc))
        try:
            archive_size = os.path.getsize(path)
        except OSError:
            archive_size = 0
        solid = bool(listing.get("solid"))
        has_packed = not solid and any(
            r[3] is not None for r in rows if not r[2])
        files = [r for r in rows if not r[2]]
        total = listing.get("total") or sum(r[1] or 0 for r in files)
        known_size = any(r[1] is not None for r in files) or not files
        exact = listing.get("count_exact", True)
        encrypted = sum(1 for r in files if r[4])
        unusual = []
        if has_packed:
            for name, size, _d, packed, _e in files:
                if (size and packed and size >= self.ARCHIVE_RATIO_MIN_SIZE
                        and size / packed >= self.ARCHIVE_RATIO_WARN):
                    unusual.append((name, size, packed))
        unusual.sort(key=lambda u: -u[1] / u[2])
        self._archive_data = {
            "path": path, "rows": rows, "has_packed": has_packed,
            "folders": views.archive_folders(rows),
            "unusual": {u[0] for u in unusual},
            "encrypted": {r[0] for r in files if r[4]},
        }

        mime = self.mime_db.mimeTypeForFile(path)
        icon = theme.file_icon(path, mime.name()) or QIcon.fromTheme(mime.iconName())
        if icon.isNull():
            icon = QIcon.fromTheme("package-x-generic", self._file_icon(path))
        shell = self._make_shell(icon, () if listing.get("locked") else ("Tree", "Flat List"),
                                 getattr(self, "_archive_mode", "Tree"))
        if self._archive_data["folders"] is None:
            shell.set_mode_enabled("Tree", False)
            shell.banner.show_message("Too many nested folders for Tree. Showing the flat list.")
        count = listing.get("count", len(rows))
        fmt = listing.get("format") or os.path.splitext(path)[1].lstrip(".").upper()
        shell.bar.set_stats([
            ("Items", f"{count:,}" if exact else f"{count:,}+"),
            ("Packed", views.human_size(archive_size)),
            ("Expanded", (None if not known_size else views.human_size(total) if exact
                          else "over " + views.human_size(total))),
            ("Encrypted", views.plural(encrypted, "entry") if encrypted else None,
             self.theme["warn"]),
            ("Format", fmt),
        ])
        if unusual:
            name, size, packed = unusual[0]
            shell.banner.show_message(
                f"{os.path.basename(name)} expands to {views.human_size(size)} "
                f"from {views.human_size(packed)} ({size / packed:,.0f} : 1). "
                "Files like this can fill a disk when extracted. "
                "Quick View does not extract the archive automatically.",
                "warn", f"{len(unusual) - 1} more" if len(unusual) > 1 else "")
        elif total and archive_size and total / archive_size >= self.ARCHIVE_RATIO_WARN \
                and total >= 100 * self.ARCHIVE_RATIO_MIN_SIZE:
            shell.banner.show_message(
                f"This archive expands to {views.human_size(total)} from "
                f"{views.human_size(archive_size)} "
                f"({total / archive_size:,.0f} : 1). Quick View does not extract the archive automatically.",
                "warn")
        shell.mode_changed.connect(self._set_archive_mode)

        left = [f"<b>{count:,}</b> items"]
        if encrypted:
            left.append(f"{encrypted:,} encrypted")
        if unusual:
            left.append(views.plural(len(unusual), "unusual ratio"))
        if listing.get("truncated"):
            left.append(f"first {len(rows):,} listed")
        right = [f"<b>{views.human_size(total)}</b> expanded"] if known_size else []
        saved = None
        if archive_size and total:
            right.append(f"{views.human_size(archive_size)} packed")
            if exact and not listing.get("truncated") and all(r[1] is not None for r in files):
                saved = max(0.0, 1 - archive_size / total) * 100
                right.append(f"<b>{saved:.1f}%</b> saved")
        shell.status.set_parts(left, right)

        insp = shell.inspector
        if notice := archive_options.volume_notice(path):
            insp.note(notice)
        if listing.get("locked"):
            shell.banner.show_message("This archive is locked. Unlock it to read the file list.")
            unlock = shell.bar.add_button("Unlock", "Unlock Archive")
            unlock.clicked.connect(lambda: archive_options.unlock_listing(self, path, mime.name()))
            return
        kinds = {r[0]: views.category_of(r[0], _guess_mime(r[0])) for r in files}
        if files and shutil.which("ark") and "Extract To…" not in SETTINGS["disabled_actions"].split("|"):
            extract = shell.bar.add_button("Extract…", "Extract To…")
            extract.setIcon(theme.icon("archive", self.theme["text"]))
            extract.setFixedWidth(extract.fontMetrics().horizontalAdvance(extract.text()) + 45)
            extract.clicked.connect(lambda: self._launch(["ark", "--dialog", "%f"], path))
        filters = archive_options.controls(self, listing, kinds)
        self._add_browse(filters)

        def select_member(member):
            if filters.types or filters.name.text():
                filters.reset()
            for item in self._iter_tree(self._archive_tree):
                if item.data(0, Qt.UserRole) == member:
                    self._archive_tree.setCurrentItem(item)
                    self._archive_tree.scrollToItem(item)
                    self._archive_tree.setFocus()
                    return item

        if manifest := listing.get("manifest"):
            insp.section(manifest["title"])
            for key, value in manifest["facts"][:6]:
                insp.kv(key, value)
            if manifest["member"] in kinds:
                insp.file_actions([
                    ("Select Manifest", lambda: select_member(manifest["member"])),
                    ("Preview Manifest", lambda: self._open_member(select_member(manifest["member"]))),
                ])
        insp.section("Expanded Size")
        sub = f"from {views.human_size(archive_size)} packed"
        if saved is not None:
            sub += f", {saved:.1f}% saved"
        insp.big(views.human_size(total) if known_size else "Unknown", sub, saved=saved or None)
        if files:
            metrics = ["Count"]
            if all(row[1] is not None for row in files):
                metrics.insert(0, "Expanded")
            if has_packed and all(row[3] is not None for row in files):
                metrics.insert(0, "Packed")
            by_cat = {}
            for name, size, _d, packed, _e in files:
                amounts = by_cat.setdefault(kinds[name], [0] * len(metrics))
                for i, metric in enumerate(metrics):
                    amounts[i] += {"Packed": packed, "Expanded": size, "Count": 1}[metric]
            insp.section("Contents", "listed" if listing.get("truncated") else "",
                         hint="Compare categories and filter the listing")
            insp.contents(by_cat, filters.chips, metrics)

            def selection(item):
                if item is None:
                    insp.note("No matching entries.")
                    return
                member = item.data(0, Qt.UserRole)
                insp.kv("Path" if member else "Folder", member or item.text(0))
                if item.text(1):
                    insp.kv("Expanded", item.text(1))
                if item.text(2):
                    insp.kv("Packed", item.text(2))
                if member:
                    insp.kv("Type", kinds[member])
                    if member in self._archive_data["encrypted"]:
                        insp.kv("Encrypted", "Yes", self.theme["warn"])
                    insp.file_actions([
                        ("Copy Entry Path", lambda: self._copy_text(member, "Path copied")),
                        ("Preview Entry", lambda: self._open_member(item)),
                    ])
                else:
                    insp.kv("Items", f"{item.childCount():,}")

            self._archive_data["selection_changed"] = insp.dynamic_section("Selected Entry", selection)
        largest = sorted((row for row in files if row[1]), key=lambda row: -row[1])[:5]
        if largest:
            insp.section("Largest Files", "listed" if listing.get("truncated") else "expanded")
            ranked = []
            for name, size, _, packed, _enc in largest:
                ratio = f"  ·  {size / packed:.1f}×" if has_packed and packed else ""
                ranked.append((self._file_icon(name), name, views.human_size(size) + ratio,
                               lambda member=name: select_member(member)))
            insp.items(ranked)
        insp.section("Archive")
        if total and archive_size:
            insp.kv("Ratio", f"{'' if exact else '≥ '}{total/archive_size:.2f} : 1")
        insp.kv("Format", ", ".join(x for x in (fmt, listing.get("method")) if x))
        if solid:
            insp.kv("Solid", "Yes")
        if "zip64" in listing:
            insp.kv("ZIP64", "Yes" if listing["zip64"] else "No")
        insp.kv("Entries", f"{count:,}" if exact else f"{count:,}+")
        insp.kv("Files", f"{len(files):,}")
        if encrypted:
            insp.kv("Encrypted", f"{encrypted:,}", self.theme["warn"])
        if listing.get("comment"):
            insp.kv("Comment", listing["comment"].strip())
        insp.kv("Read with", listing.get("tool") or "—")
        insp.card("Double-click or press Enter on a file to preview it. "
                  "It opens in a private temporary copy. "
                  "Nothing is extracted next to the archive.")
        self._path_actions(insp, path)
        self._build_archive_body()

    def _set_archive_mode(self, mode: str):
        self._archive_mode = mode
        data = getattr(self, "_archive_data", None)
        if data and data["path"] == self.current_path and self._shell is not None:
            self.close_find()
            item = self._archive_tree.currentItem()
            if item and (member := item.data(0, Qt.UserRole)):
                self._archive_return = (self.current_path, member)
            self._build_archive_body()

    def _build_archive_body(self):
        data = self._archive_data
        path, rows, has_packed = data["path"], data.get("filtered", data["rows"]), data["has_packed"]
        flat = self._shell.current_mode == "Flat List"
        tree = views.FolderTree(priority=(1, 2, 3) if has_packed else (1,))
        tree.setColumnCount(4)
        tree.setHeaderLabels(["Name", "Size", "Packed", "Saved"])
        tree.setFrameShape(QFrame.NoFrame)
        tree.setUniformRowHeights(True)
        tree.setAnimated(False)
        tree.setRootIsDecorated(not flat)
        tree.setItemDelegateForColumn(3, views.MeterDelegate(self.theme, tree))
        header = tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.Fixed)
        header.resizeSection(3, 170)
        if not has_packed:
            tree.setColumnHidden(2, True)
            tree.setColumnHidden(3, True)

        folder_icon = self._file_icon(path, True)
        icons = {}
        lock = QIcon.fromTheme("object-locked")
        SIZE, PACKED = Qt.UserRole + 3, Qt.UserRole + 4
        nodes = {}

        def folder(parts: tuple):
            if not parts or flat:
                return tree.invisibleRootItem()
            node = nodes.get(parts)
            if node is None:
                node = views.SortItem(folder(parts[:-1]), [parts[-1]])
                node.setIcon(0, folder_icon)
                node.setData(0, views.DIR_ROLE, True)
                node.setData(0, SIZE, 0)
                node.setData(0, PACKED, 0)
                nodes[parts] = node
            return node

        for name, size, is_dir, packed, enc in rows:
            label = data.get("labels", {}).get(name, name)
            parts = (label,) if flat else tuple(p for p in label.split("/") if p not in ("", "."))
            if not parts:
                continue
            if is_dir:
                if not flat:
                    folder(parts)
                continue
            if not flat and parts in data["folders"]:
                continue
            item = views.SortItem(folder(parts[:-1]), [parts[-1]])
            item.setData(0, Qt.UserRole, name)
            item.setData(0, SIZE, size or 0)
            item.setData(0, PACKED, packed if packed is not None else (size or 0))
            key = self.mime_db.mimeTypeForFile(parts[-1], QMimeDatabase.MatchExtension).name()
            if key not in icons:
                icons[key] = self._file_icon(parts[-1])
            item.setIcon(0, lock if enc and not lock.isNull() else icons[key])
            if enc:
                item.setToolTip(0, "Encrypted")
                item.setForeground(0, QColor(self.theme["warn"]))
            if size is None:
                item.setData(0, SIZE, None)

        unusual = data["unusual"]

        def fill(item) -> tuple:
            if item.childCount():
                size = packed = 0
                known = True
                for i in range(item.childCount()):
                    s_, p_, k_ = fill(item.child(i))
                    size += s_
                    packed += p_
                    known = known and k_
                item.setData(0, SIZE, size)
                item.setData(0, PACKED, packed)
                item.setToolTip(0, f"{item.childCount()} items")
            size = item.data(0, SIZE)
            packed = item.data(0, PACKED)
            known = size is not None
            item.setData(1, views.SORT_ROLE, size or 0)
            item.setData(2, views.SORT_ROLE, packed or 0)
            if size:
                item.setData(3, views.SORT_ROLE, 1 - (packed or 0) / size)
            item.setText(1, views.human_size(size) if known else "")
            item.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
            if has_packed and known:
                item.setText(2, views.human_size(packed))
                item.setTextAlignment(2, Qt.AlignRight | Qt.AlignVCenter)
                item.setForeground(2, QColor(self.theme["text_faint"]))
                if size:
                    saved = 1 - packed / size
                    name = item.data(0, Qt.UserRole)
                    if name in unusual:
                        item.setText(3, f"{size / max(packed, 1):,.0f} : 1")
                        item.setData(3, views.WARN_ROLE, True)
                        item.setData(3, views.FRACTION_ROLE, 1.0)
                        for col in (0, 1):
                            item.setForeground(col, QColor(self.theme["warn"]))
                    elif saved <= 0 and not item.childCount():
                        item.setText(3, "Stored")
                        item.setData(3, views.FRACTION_ROLE, 0.0)
                    else:
                        pct = max(saved, 0) * 100
                        item.setText(3, f"{pct:.1f}%" if 99 < pct < 100 else f"{pct:.0f}%")
                        item.setData(3, views.FRACTION_ROLE, max(saved, 0))
            return size or 0, packed or 0, known

        root = tree.invisibleRootItem()
        for i in range(root.childCount()):
            fill(root.child(i))
        header.setSortIndicator(0, Qt.AscendingOrder)
        tree.setSortingEnabled(True)
        if len(rows) <= 200 and not flat:
            tree.expandAll()
        # Enter reaches open_externally (a window shortcut outranks the
        # tree); a double-click arrives here. Folders expand on their own.
        tree.itemDoubleClicked.connect(lambda item, _col: self._open_member(item))
        if tree.topLevelItemCount():
            tree.setCurrentItem(tree.topLevelItem(0))
        self._shell.set_body(tree)
        self._archive_tree = tree
        # Back from a member lands on the entry it was opened from.
        back = self._archive_return
        self._archive_return = None
        if back and back[0] == path:
            for item in self._iter_tree(tree):
                if item.data(0, Qt.UserRole) == back[1]:
                    tree.setCurrentItem(item)
                    tree.scrollToItem(item)
                    break
        if refresh := data.get("selection_changed"):
            tree.currentItemChanged.connect(lambda item, _: refresh(item))
            refresh(tree.currentItem())
        tree.setFocus()

    @staticmethod
    def _iter_tree(tree):
        stack = [tree.invisibleRootItem()]
        while stack:
            node = stack.pop()
            for i in range(node.childCount()):
                child = node.child(i)
                yield child
                stack.append(child)

    # ------------------------------------------------------------- options
    # The titlebar's ⋯ menu. Built fresh on every open from what is showing
    # (current_kind), so it never offers an action the view cannot do.

    def contextMenuEvent(self, event):
        from qv.preview import action_ui
        if self._editor:
            return super().contextMenuEvent(event)
        pos = event.globalPos()
        event.accept()
        view = self._folder_view or self._archive_tree
        if view and view.isVisible():
            item = view.itemAt(view.viewport().mapFromGlobal(pos))
            if item:
                view.setCurrentItem(item)
                if view is self._folder_view and (path := self._folder_item_path(item)):
                    menu = QMenu(self)
                    menu.addAction("Preview", lambda: self._open_folder_child(path))
                    menu.addAction("New Window", lambda: self.new_window(path))
                    menu.addMenu(self._open_with_menu(menu, path))
                    menu.addSeparator()
                    menu.addAction("Copy File", lambda: self._copy_file(path))
                    menu.addAction("Copy Path", lambda: self._copy_path(path))
                    if self._can_create_symlink(path):
                        menu.addAction("Create Symlink…", lambda: file_tools.create_symlink(self, path))
                    action_ui.decorate(menu, self.theme)
                    menu.exec(pos)
                    menu.deleteLater()
                    return
        self.show_options_menu(pos)

    def show_actions(self):
        if self.current_path and self.current_kind and not self._editor:
            from qv.preview.quick_actions import ActionSearch
            ActionSearch(self).open()

    def show_options_menu(self, pos=None):
        path = self.current_path
        if not path or self.current_kind is None or self._editor:
            return
        kind = self.current_kind
        menu = QMenu(self)
        add = menu.addAction

        # The view's own actions first.
        if isinstance(pos, QPoint) and self._code_view and self._code_view.isVisible():
            if self._code_view.textCursor().hasSelection():
                add("Copy", self._code_view.copy)
            add("Select All", self._code_view.selectAll)
            menu.addSeparator()
        if self._rendered_mode() or (kind == "text" and self._shell and "Source" in self._shell.available_modes):
            add("Show Rendered" if self._showing_source else "Show Source",
                self._toggle_source_if_any).setShortcut(
                    self._keys["source_key"].key())
        if kind == "office" and self._office_doc and self._office_doc[0] == path:
            add("Show Pages" if self._office_text else "Show Text",
                self.toggle_mode)
        if self._shell:
            if self._code_view or self._media_controls or self._page_scroll:
                add("Go To", lambda: developer.go_to(self)).setShortcut(self._goto_key.key())
            focus = add("Focus Mode", self.toggle_focus)
            focus.setCheckable(True)
            focus.setChecked(self._focus_mode)
        full = add("Fullscreen", self.toggle_fullscreen)
        full.setCheckable(True)
        full.setChecked(self._fullscreen)
        full.setShortcut(self._keys["fullscreen_key"].key())
        pin = add("Pin Window")
        pin.setShortcut(self._keys["pin_key"].key())
        pin.setCheckable(True)
        pin.setChecked(self._pinned)
        pin.toggled.connect(self.set_pinned)
        presentation = add("Presentation", self.toggle_presentation)
        presentation.setCheckable(True)
        presentation.setChecked(self._presentation)
        if path not in self._member_of:
            add("New Window", lambda: self.new_window())
            add("Reload", self._live.reload)
        if self._history:
            session.history_menu(menu, self)
        if (self._find_bar is not None or self._search_target() is not None
                or (self._shell and isinstance(self._shell.body(), navigation.TreeMap))):
            add("Find…", self.open_find).setShortcut(
                self._keys["find_key"].key())
        if self._toc_entries:
            toc = add("Contents Sidebar", self.toggle_toc)
            toc.setCheckable(True)
            toc.setChecked(self.titlebar.toc_btn.isChecked())
        edit = self._text_view()
        if edit is not None:
            wrap = add("Wrap Long Lines", self._toggle_wrap)
            wrap.setCheckable(True)
            wrap.setChecked(self._word_wrap)
        if isinstance(edit, views.CodeView):
            map_action = add("Minimap")
            map_action.setCheckable(True)
            map_action.setChecked(not edit.minimap.isHidden())
            map_action.toggled.connect(edit.show_minimap)
        if kind == "archive":
            tree = self._archive_tree
            item = tree.currentItem() if tree is not None else None
            if item is not None and item.data(0, Qt.UserRole):
                add(f"Preview “{item.text(0)}”",
                    lambda: self._open_member(item))
            if tree is not None:
                add("Expand All", tree.expandAll)
                add("Collapse All", tree.collapseAll)
        if kind in ("video", "audio") and getattr(self, "_media_controls", None):
            mc = self._media_controls
            st_m = mc["state"]
            add("Pause" if st_m["playing"] else "Play", mc["toggle"])
            loop_act = add("Loop", mc["toggle_loop"])
            loop_act.setCheckable(True)
            loop_act.setChecked(st_m["loop"])
            mute_act = add("Unmute" if st_m["muted"] else "Mute",
                           mc["toggle_mute"])
            mute_act.setCheckable(True)
            mute_act.setChecked(st_m["muted"])
            spd = menu.addMenu("Playback Speed")
            for rate in PLAYBACK_RATES:
                r_act = spd.addAction(f"{rate:g}×")
                r_act.setCheckable(True)
                r_act.setChecked(st_m["rate"] == rate)
                r_act.triggered.connect(
                    lambda _=False, r=rate: mc["set_rate"](r))
        if self._member_of.get(path):
            add("Back To Archive", self.back_to_archive).setShortcut(
                QKeySequence(Qt.Key_Backspace))
        if not menu.isEmpty():
            menu.addSeparator()

        # Things to do with the file.
        if kind != "missing":
            add("Open", self.open_externally).setShortcut(QKeySequence(Qt.Key_Return))
            menu.addMenu(self._open_with_menu(menu, path))
            for group in self._file_actions(path):
                if group:
                    menu.addSeparator()
                    for label, callback in group:
                        add(label, callback)
        add("Copy Path", lambda: self._copy_path(path))
        from qv.preview import history
        if folders := history.recent(path, SETTINGS):
            recent = menu.addMenu("Recent Folders")
            for folder in folders:
                recent.addAction(os.path.basename(folder) or folder,
                                 lambda folder=folder: self._open_recent(folder))
        menu.addSeparator()
        add("Quick Actions", self.show_actions).setShortcut(self._actions_key.key())
        add("Preview Details", self._show_preview_details)
        add("Scratchpad", self.open_scratchpad).setShortcut(self._keys["scratchpad_key"].key())
        add("Quick View Settings…", self.open_settings)
        from qv.preview import action_ui
        action_ui.decorate(menu, self.theme)
        keycaps.decorate_menu(menu)
        btn = self.titlebar.menu_btn
        if not isinstance(pos, QPoint):
            pos = btn.mapToGlobal(QPoint(btn.width() - menu.sizeHint().width(), btn.height() + 4))
        menu.exec(pos)

        menu.deleteLater()

    def _show_preview_details(self):
        from qv.app import settings
        settings.show_diagnostics(self, self.current_path, SETTINGS)

    def _open_with_menu(self, parent, path):
        menu = QMenu("Open With", parent)
        menu.setIcon(theme.icon("app-window", self.theme["text"]))

        def populate():
            if not menu.isEmpty():
                return
            for name, icon, argv in self._apps_for(path):
                action = menu.addAction(QIcon.fromTheme(icon), name)
                action.triggered.connect(lambda _=False, a=argv: self._launch(a, path))
            if menu.isEmpty():
                menu.addAction("No Applications Found").setEnabled(False)

        menu.aboutToShow.connect(populate)
        return menu

    def _path_actions(self, insp, path, scan=None, *, details=(), clone=None):
        from qv.preview import properties
        properties.show(self, insp, path, scan, details=details)
        groups = [[("Open With", None)], *self._file_actions(path)]
        if clone:
            groups.append([("Clone Repository…", clone)])
        if self.current_kind == "folder" and SETTINGS["action_order"] == "default":
            by_label = dict(item for group in groups[2:] for item in group)
            if "Copy Listing" in by_label:
                pairs = [("Copy Listing", "Copy File"), ("Create Archive", "Find Duplicates"),
                         ("Copy Tree", "Export Listing…")]
                if "Repository" in by_label:
                    pairs.insert(0, ("Repository", "Clone Repository…"))
                paired = [[(name, by_label.pop(name)) for name in pair if name in by_label] for pair in pairs]
                remaining = [[item for item in group if item[0] in by_label] for group in groups[2:]]
                groups = [*groups[:2], *paired, *remaining]
        actions = file_tools.sidebar([item for group in groups for item in group], SETTINGS)
        insp.section("Actions", hint="Use Tab to focus an action and Enter to run it.")
        sections = {label: i for i, group in enumerate(groups) for label, _ in group}
        insp.file_actions(actions, lambda parent: self._open_with_menu(parent, path),
                          groups=sections if SETTINGS["action_order"] == "default" else None)

    def _can_create_symlink(self, path):
        return (not self._snapshot and not self._scratch_path and path not in self._member_of
                and not os.path.islink(path) and (os.path.isfile(path) or os.path.isdir(path))
                and not config.sensitive(path, SETTINGS))

    def _file_actions(self, path):
        # What would open the contents cannot work on a file that would not open.
        kind = "other" if self._unreadable else self.current_kind
        groups = [[]]

        def add(label, callback):
            groups[-1].append((label, callback))

        if (kind in ("image", "compare") and 1 < len(self.selection) <= 500 and
                all(not config.sensitive(name, SETTINGS) and _guess_mime(name).startswith("image/")
                    for name in self.selection)):
            from qv.preview.quick_actions import batch_images
            add("Batch Convert", lambda: batch_images(self))
        if len(self.selection) == 2 and kind not in ("compare", "link", "protected") and SETTINGS.get("smart_compare", "on") == "on":
            from qv.preview import comparison
            if comparison.kind_for(self):
                add("Compare", lambda: self.show_file(path, compare=True))
        if kind in ("audio", "video") and self._media_controls:
            info = self._media_controls.get("info")
            if info:
                add("Copy Metadata", lambda: self._copy_media_meta(info))
        if kind == "folder" and path.lower().endswith(".app"):
            for relative in ("Contents/Info.plist", "Info.plist"):
                info_path = os.path.join(path, relative)
                if os.path.isfile(info_path) and os.path.realpath(info_path).startswith(os.path.realpath(path) + os.sep):
                    add("Bundle Info", lambda: self._open_folder_child(info_path))
                    break
        is_member = path in self._member_of
        real = self.archive_origin(path)
        ext = os.path.splitext(path)[1].lower()
        text_file = kind in ("text", "markdown", "html", "json", "csv", "svg") or (
            kind == "extra" and ext in (".tex", ".rst", ".crash", ".ips", ".diff", ".patch", ".gpx", ".kml", ".tcx"))
        if (kind == "text" and ext == ".pub") or getattr(self._code_view, "private_key", False):
            text_file = False
        if text_file and not is_member:
            if not os.path.islink(path) and os.path.isfile(path) and os.access(path, os.W_OK):
                add("Edit Inline", self._edit_inline)
            editor = self._text_editor()
            # One Edit: where the preview edits the file itself, Open With still reaches any editor.
            if editor and not any(label == "Edit Inline" for group in groups for label, _ in group):
                add("Edit Text",
                    lambda: self._launch([editor, "%f"], path))
        if (kind in ("image", "archive") and ext in DESIGN_PACKAGES
                and SETTINGS["extra_readers"] == SETTINGS["enhanced_previews"] == "on"):
            def details():
                self.current_kind = "extra"
                extra_formats.show(self, path)
            add("Package Details", details)
        if kind in ("image", "extra") and (ext in DESIGN_PACKAGES | {".textpack", ".kmz", ".xlz"}
                or ext in template_packages.KINDS and ext not in template_packages.FLAT):
            def browse():
                self.clear_content()
                self.current_kind = "archive"
                self.show_archive(path, self.mime_db.mimeTypeForFile(path).name())
            add("Browse Archive", browse)
        if kind == "archive" and shutil.which("ark"):
            folder = os.path.dirname(real)
            add("Extract Here", lambda: self._launch(
                ["ark", "--batch", "--autosubfolder",
                 "--destination", folder, "%f"], path))
            add("Extract To…", lambda: self._launch(
                ["ark", "--dialog", "%f"], path))
        image = kind in ("image", "svg") and os.path.splitext(path)[1].lower() not in EMBEDDED_PREVIEWS
        if (image and not is_member
                and shutil.which("plasma-apply-wallpaperimage")):
            add("Set Wallpaper", lambda: self._launch(
                ["plasma-apply-wallpaperimage", "%f"], path, dismiss=False,
                note="Wallpaper set"))
        if image:
            add("Copy Image", lambda: self._copy_image(path))
            add("Copy File", lambda: self._copy_file(path))
            groups.append(image_tools.actions(self, path))
        if kind in ("audio", "video"):
            groups.append(media_tools.actions(self, path))
        if kind in ("folder", "extra"):
            groups.append(extra_formats.actions(self, path))
        if not is_member and not self._unreadable and kind not in ("missing", "folder", "link", "protected"):
            groups.append(craft_ui.actions(self, path, SETTINGS))
        if kind not in ("link", "protected"):
            groups.append(file_tools.actions(self, path))
        groups.append([])

        if text_file:
            add("Copy Contents", lambda: self._copy_contents(path))
        if not image:
            add("Copy File", lambda: self._copy_file(path))
        if kind not in ("protected", "missing", "link") and self._can_create_symlink(path):
            add("Create Symlink…", lambda: file_tools.create_symlink(self, path))
        groups.append([])

        if (kind == "text" and text_file and self._code_view and os.path.basename(path).lower() != ".env"
                and not os.path.basename(path).lower().startswith(".env.")):
            add("Open As", lambda: developer.choose_language(self))
            if (SETTINGS["privacy_mode"] != "on" and not getattr(self._code_view, "truncated", True)
                    and not is_member and ext in (".py", ".rs", ".go", ".c", ".cpp", ".cc", ".h", ".hpp")):
                from qv.preview import language_server
                name = "Stop Language Server" if getattr(self._code_view, "server", None) else "Language Server"
                add(name, lambda: language_server.start(self))
        if shutil.which("dolphin"):
            add("Show Location", lambda: self._launch(
                ["dolphin", "--select", "%f"], real))
        elif kind != "folder":
            add("Show Location", lambda: QDesktopServices.openUrl(
                QUrl.fromLocalFile(os.path.dirname(real))))
        terminal = next((t for t in ("konsole", "ghostty", "kitty")
                         if shutil.which(t)), None)
        if terminal:
            here = real if os.path.isdir(real) else os.path.dirname(real)
            argv = {"konsole": ["konsole", "--workdir", here],
                    "ghostty": ["ghostty", f"--working-directory={here}"],
                    "kitty": ["kitty", "--directory", here]}[terminal]
            add("Terminal", lambda: self._launch(argv, real))

        return groups

    def open_settings(self):
        self.dismiss("settings")
        subprocess.Popen([os.path.join(CHECKOUT, "bin", "quickview"), "--settings"])

    def _toggle_source_if_any(self):
        if preview := getattr(self._folder_view, "preview", None) or getattr(self._shell, "file_preview", None):
            return preview._toggle_source_if_any()
        if self.current_kind == "extra" and self._shell and hasattr(self._shell, "source_tab"):
            tabs = self._shell.body()
            tabs.setCurrentIndex(0 if tabs.currentIndex() == self._shell.source_tab else self._shell.source_tab)
            return
        if self.current_kind == "text" and self._shell and "Source" in self._shell.available_modes:
            mode = "Formatted" if self._showing_source else "Source"
            self._shell.activate_mode(mode)
        elif self._rendered_mode():
            self.toggle_mode()

    def _text_view(self):
        view = getattr(self, "_code_view", None)
        if view is not None and self._shell is not None and view.isVisible():
            return view
        widget = self.content.currentWidget()
        return widget if isinstance(widget, QPlainTextEdit) and (
            self.current_kind in ("text", "markdown", "html", "json", "csv", "svg")
        ) else None

    def _toggle_wrap(self):
        self._word_wrap = not self._word_wrap
        btn = getattr(self, "_wrap_btn", None)
        if btn is not None and self._shell is not None:
            try:
                btn.setChecked(self._word_wrap)
            except RuntimeError:
                pass  # the shell it belonged to is gone
        edit = self._text_view()
        if edit is not None:
            edit.setLineWrapMode(
                QPlainTextEdit.WidgetWidth if self._word_wrap
                else QPlainTextEdit.NoWrap
            )

    def notify(self, note, outcome="success"):
        self.toast.display(note, outcome, self.theme)

    def _launch(self, argv: list, path: str, dismiss: bool = True,
                note: str = None):
        """Start an external program detached, %f standing for the file."""
        from PySide6.QtCore import QProcess

        args = [path if a == "%f" else a for a in argv]
        ok, _pid = QProcess.startDetached(args[0], args[1:],
                                          os.path.dirname(path) or "/")
        if not ok:
            self.notify(f"Could not start {args[0]}", "failure")
            return
        if "%f" in argv:
            self._keep_member(path)
        if note:
            self.notify(note)
        if dismiss:
            self.dismiss(f"launched {os.path.basename(args[0])}")

    def _copy_text(self, text: str, note: str):
        QApplication.clipboard().setText(text)
        self.notify(note)

    def _copy_path(self, path: str):
        self._keep_member(path)
        self._copy_text(path, "Path copied")

    def _copy_file(self, path: str):
        """The file itself, the way a file manager copies it: paste into
        Dolphin to get a copy, into a chat to attach it."""
        from PySide6.QtCore import QMimeData

        self._keep_member(path)
        data = QMimeData()
        url = QUrl.fromLocalFile(path)
        data.setUrls([url])
        data.setData("x-special/gnome-copied-files",
                     b"copy\n" + url.toEncoded())
        QApplication.clipboard().setMimeData(data)
        self.notify("File copied")

    def _copy_image(self, path: str):
        """The image's own bytes under its own type, plus the file URL.

        No decode here: the daemon does not parse image formats (that is
        the jail's job), and apps that take a paste read PNG/JPEG bytes
        themselves.
        """
        from PySide6.QtCore import QMimeData

        mime = self.mime_db.mimeTypeForFile(path).name()
        try:
            if os.path.getsize(path) > 64 * 1024 * 1024:
                raise OSError("too large to copy as an image")
            with open(path, "rb") as fh:
                payload = fh.read()
        except OSError as exc:
            self.notify(str(exc), "error")
            return
        data = QMimeData()
        data.setData(mime, payload)
        self._keep_member(path)
        data.setUrls([QUrl.fromLocalFile(path)])
        QApplication.clipboard().setMimeData(data)
        self.notify("Image copied")

    def _copy_contents(self, path: str):
        try:
            with open(path, "rb") as fh:
                data = fh.read(TEXT_PREVIEW_LIMIT + 1)
        except OSError as exc:
            self.notify(str(exc), "error")
            return
        if len(data) > TEXT_PREVIEW_LIMIT:
            self.notify("Too large to copy", "error")
            return
        QApplication.clipboard().setText(data.decode("utf-8", errors="replace"))
        self.notify("Contents copied")

    @staticmethod
    def _text_editor():
        for name in (os.environ.get("QUICKVIEW_EDITOR"), "kate", "kwrite",
                     "code", "zeditor", "zed", "gnome-text-editor"):
            if name and shutil.which(name):
                return name
        return None

    def _apps_for(self, path: str) -> list:
        """[(name, icon, argv)] of installed apps that open this type.

        Read from the desktop entries directly — a few hundred small files,
        read only when the menu opens. The default application is first.
        """
        import configparser
        import shlex

        mime = self.mime_db.mimeTypeForFile(path)
        wanted = [mime.name()] + list(mime.allAncestors())
        if os.path.isdir(path):
            wanted = ["inode/directory"]
        dirs = QStandardPaths.standardLocations(
            QStandardPaths.ApplicationsLocation
        ) + ["/var/lib/flatpak/exports/share/applications",
             os.path.expanduser("~/.local/share/flatpak/exports/share/applications")]
        default = None
        try:
            out = subprocess.run(
                ["xdg-mime", "query", "default", mime.name()],
                capture_output=True, text=True, timeout=2,
            ).stdout.strip()
            default = out or None
        except (OSError, subprocess.SubprocessError):
            pass
        seen, found = set(), []
        for folder in dirs:
            try:
                names = sorted(os.listdir(folder))
            except OSError:
                continue
            for desktop in names:
                if not desktop.endswith(".desktop") or desktop in seen:
                    continue
                seen.add(desktop)
                parser = configparser.RawConfigParser(strict=False,
                                                      interpolation=None)
                try:
                    parser.read(os.path.join(folder, desktop), encoding="utf-8")
                    entry = parser["Desktop Entry"]
                except (configparser.Error, KeyError, UnicodeDecodeError, OSError):
                    continue
                if desktop == "quickview-open.desktop" or entry.get("Hidden") == "true":
                    continue
                if entry.get("Terminal") == "true":
                    continue
                types = [t for t in entry.get("MimeType", "").split(";") if t]
                rank = next((i for i, t in enumerate(wanted) if t in types), None)
                # KDE registers separate NoDisplay handlers for individual formats.
                if entry.get("NoDisplay") == "true" and rank != 0:
                    continue
                if rank is None and desktop in ("com.microsoft.VSCode.desktop", "code.desktop") and "text/plain" in wanted:
                    rank = len(wanted)
                if rank is None:
                    continue
                exec_line = entry.get("Exec", "")
                try:
                    words = shlex.split(exec_line)
                except ValueError:
                    continue
                argv = []
                for word in words:
                    if word in ("%f", "%F", "%u", "%U"):
                        argv.append("%f")
                    elif word in ("%i", "%c", "%k"):
                        continue
                    else:
                        argv.append(word.replace("%%", "%"))
                if not argv or not shutil.which(argv[0]) or (entry.get("TryExec") and not shutil.which(entry["TryExec"])):
                    continue
                if entry.get("NoDisplay") == "true" and "%f" not in argv:
                    continue
                program = os.path.basename(argv[0])
                if program in craft.NAMES and not craft.enabled(program, SETTINGS, "open"):
                    continue
                if "%f" not in argv:
                    argv.append("%f")
                name = entry.get("Name", desktop[:-8])
                first = 0 if desktop == default else 1
                found.append(((first, rank, name.lower()), name,
                              entry.get("Icon", ""), argv))
        app = craft.APPS.get(os.path.splitext(path)[1].lower())
        if (app and os.path.isfile(path) and craft.enabled(app, SETTINGS, "open")
                and not any(os.path.basename(entry[3][0]) == app for entry in found)):
            found.append(((1, 0, craft.NAMES[app].lower()), craft.NAMES[app], app,
                          [craft.executable(app, False), "%f"]))
        found.sort(key=lambda f: f[0])
        handlers = {}
        for _key, name, icon, argv in found:
            handlers.setdefault((name, tuple(argv)), (name, icon, argv))
        return list(handlers.values())[:25]

    # ---------------------------------------------------- archive members
    # Previewing a file inside an archive: the jail reads that one member
    # (renderers.read_archive_member) and hands back bytes; the daemon puts
    # them in a private directory on tmpfs and previews that copy like any
    # other file. Nothing is ever written next to the archive, and the copy
    # goes as soon as it leaves the current archive chain.

    def _open_member(self, item):
        member = item.data(0, Qt.UserRole) if item is not None else None
        archive = self.current_path
        if not member or not archive or self.current_kind != "archive":
            return
        # Tree order, so ← → inside a member walk the archive like a folder.
        encrypted = self._archive_data["encrypted"]
        files = {name: name in encrypted for item in self._iter_tree_ordered(self._archive_tree)
                 if (name := item.data(0, Qt.UserRole))}
        self._extract_member(archive, member, files)

    def _step_member(self, delta: int) -> bool:
        origin = self._member_of.get(self.current_path or "")
        if origin is None:
            return False
        archive, member, files = origin
        if member not in files:
            return False
        names = list(files)
        nxt = names[(names.index(member) + delta) % len(names)]
        self._extract_member(archive, nxt, files)
        return True

    @staticmethod
    def _iter_tree_ordered(tree):
        """Depth-first in display order (the sorted, expanded order)."""
        def walk(node):
            for i in range(node.childCount()):
                child = node.child(i)
                yield child
                yield from walk(child)
        yield from walk(tree.invisibleRootItem())

    def _extract_member(self, archive: str, member: str, files: dict[str, bool]):
        job = {"op": "member", "member": member, "name": os.path.basename(archive)}
        if files[member] and not archive_options.ask_password(self, job):
            return
        self.set_title(f"{os.path.basename(archive)}  ›  "
                       f"{os.path.basename(member)}  (extracting…)")
        chunks = []

        def on_done(ok: bool, error: str):
            if not ok:
                log.warning("member %s of %s: %s", member, archive, error[:300])
                self.set_title(f"{os.path.basename(archive)}  —  "
                               f"could not extract {os.path.basename(member)}")
                return
            target = self._write_member(member, b"".join(chunks))
            if target is None:
                self.set_title(f"{os.path.basename(archive)}  —  "
                               "could not write the extracted file")
                return
            self._member_of[target] = (archive, member, files)
            self._lock_panel_size = True
            self.selection = [target]
            self.sel_index = 0
            self.show_file(target)

        self.render_request.start(
            archive, job,
            chunks.append, on_done,
        )

    def _write_member(self, member: str, data: bytes):
        import tempfile

        if self._member_dir is None:
            base = QStandardPaths.writableLocation(
                QStandardPaths.RuntimeLocation
            ) or None
            try:
                self._member_dir = tempfile.mkdtemp(prefix="quickview-", dir=base)
            except OSError as exc:
                log.warning("no directory for archive members: %s", exc)
                return None
        # The member's own name, minus any path: "../../x" must land here.
        name = os.path.basename(member.rstrip("/")) or "member"
        name = name.replace("\0", "") or "member"
        sub = None
        try:
            sub = tempfile.mkdtemp(dir=self._member_dir)
            target = os.path.join(sub, name)
            fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
        except OSError as exc:
            if sub is not None:
                shutil.rmtree(sub, ignore_errors=True)
            log.warning("writing archive member %s: %s", name, exc)
            return None
        return target

    def _keep_member(self, path: str):
        """Hand an extracted copy to another program for good.

        The app it was opened in, or the paste it was copied for, reads it
        after the preview has moved on — which is exactly when the copy
        would be deleted. It is left in the runtime directory instead,
        which is tmpfs and goes at logout.
        """
        if self._snapshot and self._snapshot.path == path:
            self._snapshot.cleanup.detach()
        if path in self._member_of:
            self._kept_members.add(path)

    def _release_member(self, path):
        del self._member_of[path]
        if path in self._kept_members:
            self._kept_members.remove(path)
        else:
            try:
                os.unlink(path)
                os.rmdir(os.path.dirname(path))
            except OSError:
                pass  # Leave any files saved alongside the preview alone.

    def _archive_chain(self, path):
        chain = [path]
        while path in self._member_of:
            path = self._member_of[path][0]
            chain.append(path)
        return chain

    def archive_origin(self, path):
        """Resolve a preview copy to its outermost archive on disk."""
        return self._archive_chain(path)[-1]

    def _drop_members(self, current=None):
        """Keep only the current copy and the archives needed for Back."""
        if self._archive_return and self._archive_return[0] != current:
            self._archive_return = None
        for target in self._member_of.keys() - self._archive_chain(current):
            self._release_member(target)
        if not self._member_of and self._member_dir is not None:
            try:
                os.rmdir(self._member_dir)
            except OSError:
                pass  # a kept copy is still in there
            else:
                self._member_dir = None

    def go_back(self):
        if self._member_of.get(self.current_path or ""):
            self.back_to_archive()
            return
        folder = self._folder_back[-1] if self._folder_back else None
        if folder and os.path.isdir(folder):
            self._folder_select = self.current_path
            self._folder_back.pop()
            self._lock_panel_size = True
            self.selection = [folder]
            self.sel_index = 0
            self.show_file(folder)

    def back_to_archive(self):
        origin = self._member_of.get(self.current_path or "")
        if origin is None:
            return
        archive, member, _ = origin
        self._archive_return = (archive, member)
        self._lock_panel_size = True
        self.selection = [archive]
        self.sel_index = 0
        self.show_file(archive)

    # -------------------------------------------------------------- office
    # Office parsers run in the jail. Routing only checks reader availability.

    @staticmethod
    def _office_reader_available(path):
        engine = craft.renderer(path, SETTINGS)
        if OFFICE_ENGINE == "builtin" or engine == "builtin":
            return False
        reader = LEGACY_READERS.get(os.path.splitext(path)[1].lower())
        return bool(engine in craft.OFFICE or office_suite()
                    or (reader and os.access("/usr/bin/" + reader, os.X_OK)))

    @staticmethod
    def _office_cache_key(path):
        # Craft can fall back to LibreOffice or Qt. Installing a suite later
        # should invalidate those fallback pages and converted spreadsheets.
        return craft.cache_key(path, SETTINGS) + ("-lo" if office_suite() else "-qt")

    def _office_shell(self, path, holder, total, table=False, sheets=None):
        ext = os.path.splitext(path)[1].lower()
        engine = craft.renderer(path, SETTINGS)
        sheet = self.current_kind == "sheets" or table
        deck = ext in SLIDE_EXTENSIONS
        if sheet:
            primary = "Table" if table else "Formatted"
            modes = ["Table"]
            if not table or engine == "gridcraft" or (engine == "libreoffice" and office_suite()):
                modes.append("Formatted")
            if ext in (".xlsx", ".xlsm", ".xltx", ".xltm") or (engine == "gridcraft" and ext in (".xls", ".xlt", ".xlsb")):
                modes.extend(["Formulas", "Charts"])
        elif deck:
            primary = "Slides"
            modes = ["Slides", "Grid"]
            if engine == "deckcraft":
                modes.append("Notes")
        else:
            primary = "Pages"
            modes = ["Pages"]
            if ext not in (".doc", ".rtf") or engine == "wordcraft":
                modes.extend(["Outline", "Text"])
        if SETTINGS.get("enhanced_previews") == "off":
            modes = [primary]
        shell = self._make_shell(self._file_icon(path), modes if len(modes) > 1 else (), primary)
        shell.bar.set_stats([("Sheets" if table else "Slides" if deck else "Pages", str(total)),
                             ("Format", ext[1:].upper())])
        insp = shell.inspector
        insp.section("Workbook" if sheet else "Presentation" if deck else "Document")
        insp.kv("Format", ext[1:].upper())
        insp.kv("Sheets" if table else "Slides" if deck else "Pages", f"{total:,}")
        if sheets:
            tabs = holder.findChild(QTabWidget)
            insp.section("Sheets", str(len(sheets)))

            def choose_sheet(index):
                if shell.current_mode != primary:
                    shell.activate_mode(primary)
                tabs.setCurrentIndex(index)
                buttons[index].setChecked(True)

            buttons = insp.items([
                (None, s.get("name") or f"Sheet {i + 1}",
                 f"{len(s['rows']):,} × {s.get('cols', 0)}",
                 (lambda idx=i: choose_sheet(idx)) if tabs else None)
                for i, s in enumerate(sheets[:40])
            ])
            if tabs:
                for i, button in enumerate(buttons):
                    button.setCheckable(True)
                    button.setChecked(i == tabs.currentIndex())
                    tabs.currentChanged.connect(lambda index, b=button, n=i: b.setChecked(index == n))
        self._path_actions(insp, path)
        if not shell.available_modes:
            shell.set_body(holder)
            return
        stack = QStackedWidget()
        stack.addWidget(holder)
        shell.set_body(stack)
        details = QPlainTextEdit()
        details.setReadOnly(True)
        details.setStyleSheet("background:{bg};color:{text};border:none;padding:14px;"
                             .format(**self.theme))
        stack.addWidget(details)
        info = {}
        active = primary

        def display():
            text = info.get(active)
            details.setPlainText(text if isinstance(text, str) and text else
                                 "No " + active.lower() + " available.")

        def frame(payload):
            if self._shell is not shell:
                return
            try:
                data = json.loads(payload)
            except (ValueError, RecursionError):
                return
            if isinstance(data, dict):
                info.update(data)
            display()

        def done(ok, error):
            if self._shell is shell:
                display()

        def switch(mode):
            nonlocal active
            self.close_find()
            active = mode
            if mode == primary:
                stack.setCurrentWidget(holder)
            elif mode in ("Formatted", "Table"):
                self.clear_content()
                mime = self.mime_db.mimeTypeForFile(path).name()
                (self.show_office if mode == "Formatted" else self.show_sheets)(path, mime)
            elif mode == "Grid":
                stack.setCurrentWidget(grid)
            else:
                stack.setCurrentWidget(details)
                if info:
                    display()
                elif self._toc_job is None:
                    details.setPlainText("Loading…")
                    job = {"op": "officeinfo", "engine": engine}
                    self._toc_request.start(path, job, frame, done)

        if deck:
            grid = QListWidget()
            grid.setObjectName("slideGrid")
            grid.setViewMode(QListWidget.IconMode)
            grid.setMovement(QListWidget.Static)
            grid.setResizeMode(QListWidget.Adjust)
            grid.setIconSize(QSize(196, 120))
            grid.setGridSize(QSize(216, 164))
            for i in range(len(self._pdf_labels)):
                grid.addItem(f"Slide {i + 1}")
            stack.addWidget(grid)

            def jump(item):
                shell.activate_mode(primary)
                self.scroll_to_page(grid.row(item))

            grid.itemActivated.connect(jump)
        shell.mode_changed.connect(switch)

    def show_office(self, path: str, mime: str):
        # Laid out as pages, cached page by page, and shown by the same code
        # that shows a PDF — a document with pages gets the page view. A
        # slide deck with no converter to lay it out gets the thumbnail it
        # embeds plus its text instead.
        avail = self.screen_avail()
        page_w = max(int(avail.width() * 0.55) - 44, 400)
        self._page_scale = scale = self.page_scale()
        try:
            st = os.stat(path)
        except OSError as exc:
            self.show_message(str(exc))
            return

        # The engine is part of the key: pages laid out by the built-in
        # converter must not outlive a LibreOffice install, or a change of
        # office_engine, or vice versa.
        engine = self._office_cache_key(path)

        def page_key(i: int) -> str:
            return cache_key(path, st, page_w, 0, f"off{engine}{i}@{scale:g}")

        def on_doc(payload: bytes) -> bool:
            try:
                doc = json.loads(payload)
                if not isinstance(doc, dict):
                    raise ValueError
                text = doc.get("text", "")
                image = doc.get("image_b64")
                if (not isinstance(text, str) or
                        not isinstance(doc.get("truncated", False), bool) or
                        (image is not None and not isinstance(image, str))):
                    raise ValueError
            except (ValueError, RecursionError):
                log.warning("office worker sent a malformed payload: %s", path)
                return False
            img = QImage()
            if image:
                try:
                    img = image_from_raw(base64.b64decode(image, validate=True), doc)
                except (ValueError, OverflowError):
                    log.warning("invalid Office thumbnail encoding: %s", path)
            if text and doc.get("truncated"):
                text += "\n\n[... truncated ...]"
            if not img.isNull():
                max_w, max_h = self.image_fit_box()
                # Embedded thumbnails are small — 256x144 for a PowerPoint
                # deck — and a slide shown at that size reads as a mistake.
                # Enlarge to fill the panel, but never past 3x, beyond which
                # it stops looking like a slide and starts looking like mush.
                scale = min(
                    max_w / img.width(), max_h / img.height(), 3.0
                )
                if scale > 1.0 or img.width() > max_w or img.height() > max_h:
                    img = img.scaled(
                        int(img.width() * min(scale, 3.0)),
                        int(img.height() * min(scale, 3.0)),
                        Qt.KeepAspectRatio, Qt.SmoothTransformation,
                    )
            if img.isNull() and not text:
                return False
            if text and not img.isNull():
                self._office_doc = (path, img, text)
            self._render_office(path, img, text)
            return True

        extra = {"name": os.path.basename(path), "limit": TEXT_PREVIEW_LIMIT,
                 "engine": craft.renderer(path, SETTINGS)}
        self._load_pages(path, page_key, page_w, "office", extra, on_doc=on_doc)

    def _render_office(self, path: str, img: QImage, text: str):
        """Show the cached payload in whichever mode is selected."""
        self._outcome.record("extract")
        btn = self.titlebar.mode_btn
        btn.setVisible(bool(text) and not img.isNull())
        if not img.isNull() and (not self._office_text or not text):
            btn.setText("Text")
            self._display_image(
                path, QPixmap.fromImage(img), f"{img.width()}×{img.height()}"
            )
            return
        btn.setText("Preview")
        self._clear_widgets()
        shell = self._make_shell(self._file_icon(path))
        fmt = os.path.splitext(path)[1][1:].upper()
        shell.bar.set_stats([("Format", fmt)])
        shell.inspector.section("Document")
        shell.inspector.kv("Format", fmt)
        self._path_actions(shell.inspector, path)
        self._show_text_widget(text)
        self.set_title(os.path.basename(path))

    # -------------------------------------------------------- spreadsheets
    # A workbook shown as what it is: a grid per sheet, with the sheet tabs
    # along the bottom the way the authoring application draws them. The
    # cells are parsed in the jail and arrive as text, so nothing here
    # evaluates a formula or touches the file.

    SHEET_CELL_MAX_W = 300
    SHEET_STYLE = Template("""
        QTableWidget {
            background-color: $bg; alternate-background-color: $bg_alt;
            color: $text_dim; gridline-color: $line; border: none;
            font-size: 12px;
        }
        QTableWidget::item { padding: 2px 6px; }
        QTableWidget::item:selected {
            background-color: $sel_table; color: $sel_text;
        }
        QHeaderView { background-color: $surface; }
        QHeaderView::section {
            background-color: $surface; color: $text_faint; border: none;
            border-right: 1px solid $line;
            border-bottom: 1px solid $line;
            padding: 3px 6px; font-size: 11px;
        }
        QTableCornerButton::section {
            background-color: $surface; border: none;
            border-right: 1px solid $line;
            border-bottom: 1px solid $line;
        }
        QTabWidget::pane { border: none; }
        QTabBar { qproperty-drawBase: 0; }
        QTabBar::tab {
            background-color: $surface; color: $tab_text;
            border: 1px solid $line; border-top: none;
            border-bottom-left-radius: $radius_btn;
            border-bottom-right-radius: $radius_btn;
            padding: 4px 14px; margin-right: 3px; font-size: 12px;
        }
        QTabBar::tab:selected {
            background-color: $tab_sel; color: $tab_sel_text;
            border-bottom: 2px solid $ring; padding-bottom: 3px;
        }
        QTabBar::tab:hover:!selected { background-color: $line; }
    """)

    def show_sheets(self, path: str, mime: str):
        engine = craft.renderer(path, SETTINGS)
        self._outcome = engines.PreviewOutcome(engine)
        # A legacy workbook needs conversion or extraction, so its
        # grid is kept on disk like a rendered page; a current one parses
        # in milliseconds and is not worth the space.
        key = None
        if mime in LEGACY_SPREADSHEET_MIMES or path.lower().endswith((".xls", ".xlt", ".xlsb")):
            try:
                key = cache_key(path, os.stat(path), 0, 0, "sheets-" + self._office_cache_key(path))
            except OSError:
                pass
        cached = cache_read(key) if key else None
        if cached is not None:
            if self._show_workbook(path, cached):
                log.debug("disk cache hit (sheets): %s", path)
                return
            cache_remove(key)

        self.show_message("Loading preview…")
        state = {"shown": False}

        def on_frame(payload: bytes):
            if self._show_workbook(path, payload):
                state["shown"] = True
                if key:
                    cache_write(key, payload)

        def on_done(ok: bool, error: str):
            if not state["shown"]:
                # Encrypted, corrupt, or a shape this parser does not know.
                # The office path can still lay it out, or show its thumbnail.
                log.debug("no grid for %s (%s)", path, error[:200])
                self._clear_widgets()
                if mime in OFFICE_MIMES or (
                    mime in SUITE_ONLY_MIMES and self._office_reader_available(path)
                ):
                    self.show_office(path, mime)
                else:
                    self.show_fallback(path, mime)

        self.render_request.start(
            path,
            {"op": "sheets", "name": os.path.basename(path), "engine": engine},
            on_frame, on_done,
        )

    def _show_workbook(self, path: str, payload: bytes) -> bool:
        """Show a workbook payload as tabs; False when it is not one.

        The payload is either a worker's answer or a disk cache entry, and
        the cache directory is writable by anything running as this user,
        so both are checked for shape before a widget is built from them.
        """
        try:
            book = json.loads(payload)
        except ValueError:
            book = None
        if not valid_workbook(book):
            log.warning("malformed workbook for %s", path)
            return False
        sheets = [s for s in book["sheets"] if s["rows"]]
        if not sheets:
            return False  # on_done falls back to the page view
        self._outcome.record(book.get("renderer"))
        self._clear_widgets()
        self._show_sheets_widget(sheets, book.get("clipped", False), path)
        return True

    def _show_sheets_widget(self, sheets: list, clipped: bool, path=None):
        wrap = QWidget()
        lay = QVBoxLayout(wrap)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self._set_theme_style(wrap, self.SHEET_STYLE)

        status = QLabel()
        self._set_theme_style(status, Template(
            "color:$text_status; font-size:11px; padding:5px 12px;"
            "background-color:$bg;"
        ))

        widths = []
        if len(sheets) == 1:
            table, width = self._sheet_table(sheets[0])
            widths.append(width)
            lay.addWidget(table, 1)
        else:
            tabs = views.PreviewTabs(self.theme)
            # Tabs at the bottom, as a spreadsheet draws them.
            tabs.setTabPosition(QTabWidget.South)
            tabs.setDocumentMode(True)
            for sheet in sheets:
                table, width = self._sheet_table(sheet)
                widths.append(width)
                tabs.addTab(table, sheet.get("name") or "Sheet")
            # The line under the tabs describes the sheet being looked at,
            # not the first one in the book.
            tabs.currentChanged.connect(
                lambda index: status.setText(
                    self._sheet_summary(sheets, clipped, index)
                )
            )
            tabs.currentChanged.connect(lambda: self.close_find())
            lay.addWidget(tabs, 1)

        status.setText(self._sheet_summary(sheets, clipped, 0))
        lay.addWidget(status)

        if path:
            self._office_shell(path, wrap, len(sheets), table=True, sheets=sheets)
            return
        self.content.addWidget(wrap)
        rows = max(len(sheet["rows"]) for sheet in sheets)
        self.set_panel_size(
            min(max(widths) + 24, 1400),
            min(rows * 24 + 96, 900),
        )

    @staticmethod
    def _sheet_summary(sheets: list, clipped: bool, index: int = 0) -> str:
        sheet = sheets[index] if 0 <= index < len(sheets) else sheets[0]
        parts = []
        if len(sheets) > 1:
            parts.append(f"{len(sheets)} sheets")
        parts.append(
            "%d rows × %d columns" % (len(sheet["rows"]), sheet.get("cols", 0))
        )
        if clipped or sheet.get("clipped"):
            parts.append("preview truncated")
        return "  ·  ".join(parts)

    def _sheet_table(self, sheet: dict):
        """One sheet as a table, plus the width it would like to be.

        Columns keep their spreadsheet letters and rows their real numbers,
        so a cell in the preview is the same cell the user would find in
        Excel — the trimmed-away empty margin included.
        """
        rows = sheet["rows"]
        cols = sheet.get("cols") or (len(rows[0]) if rows else 0)
        align = sheet.get("align") or []
        first_col = int(sheet.get("first_col", 0))
        first_row = int(sheet.get("first_row", 1))

        table = QTableWidget(len(rows), cols)
        table.setHorizontalHeaderLabels(
            [self._column_letters(first_col + c) for c in range(cols)]
        )
        table.setVerticalHeaderLabels(
            [str(first_row + r) for r in range(len(rows))]
        )
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionMode(QAbstractItemView.SingleSelection)
        table.setTabKeyNavigation(False)  # arrows move between cells; Tab leaves
        table.findChild(QAbstractButton).setAccessibleName("Row Numbers")
        table.setAlternatingRowColors(True)
        table.setShowGrid(True)
        table.setWordWrap(False)
        table.setFrameShape(QFrame.NoFrame)
        table.verticalHeader().setDefaultSectionSize(24)

        header_row = self._looks_like_header(rows)
        table.setProperty("quickviewHeaderRow", header_row)
        bold = QFont()
        bold.setBold(True)
        for r, row in enumerate(rows):
            for c in range(cols):
                text = row[c] if c < len(row) else ""
                item = QTableWidgetItem(text)
                if r == 0 and header_row:
                    item.setFont(bold)
                    item.setForeground(QColor(self.theme["text_bright"]))
                    item.setBackground(QColor(self.theme["surface_head"]))
                    item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                elif (align[c] if c < len(align) else "l") == "r":
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                else:
                    item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                table.setItem(r, c, item)

        table.resizeColumnsToContents()
        width = table.verticalHeader().width() + 2
        for c in range(cols):
            # Wide enough to read, never so wide that one paragraph-sized
            # cell pushes every other column off the panel.
            size = min(max(table.columnWidth(c) + 12, 64), self.SHEET_CELL_MAX_W)
            table.setColumnWidth(c, size)
            width += size
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        return table, width

    @staticmethod
    def _looks_like_header(rows: list) -> bool:
        """Row one is a header when it is full of text and there is data
        under it — the shape almost every real workbook has."""
        if len(rows) < 2:
            return False
        first = [cell for cell in rows[0] if cell]
        if len(first) < max(1, len(rows[0]) // 2):
            return False
        return not any(
            cell.replace(".", "", 1).replace("-", "", 1).isdigit()
            for cell in first
        )

    @staticmethod
    def _column_letters(index: int) -> str:
        """0 -> "A", 26 -> "AA"."""
        letters = ""
        index += 1
        while index > 0:
            index, rest = divmod(index - 1, 26)
            letters = chr(65 + rest) + letters
        return letters

    @staticmethod
    def _hex_text(data):
        lines = []
        for offset in range(0, len(data), 16):
            chunk = data[offset:offset + 16]
            chars = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
            lines.append(f"{offset:08x}  {chunk.hex(' '):47}   {chars}")
        return "\n".join(lines)

    def _byte_sample(self, shell, data):
        insp = shell.inspector
        insp.section("Byte Sample", human_size(len(data)), hint="Statistics for the displayed bytes")
        printable = sum(32 <= b < 127 or b in (9, 10, 13) for b in data)
        insp.ratio("ASCII Text", "Other", printable, len(data))
        insp.kv("Distinct Bytes", f"{len(set(data))} of 256")
        insp.kv("Zero Bytes", f"{data.count(0):,}")
        counts = [0] * 32
        for byte, count in collections.Counter(data).items():
            counts[byte // 8] += count
        insp._add(gauges.Histogram(counts, 0, 255, insp.theme))
        insp.file_actions([("Copy Hex", lambda: self._copy_text(data.hex(" "), "Sample copied"))])

    def show_fallback(self, path: str, mime: str):
        self._outcome.record("properties")
        # A known type only lands here when its reader could not open the file.
        noun = {"image": "image", "svg": "image", "anim": "animation", "pdf": "PDF", "epub": "book",
                "office": "document", "sheets": "spreadsheet", "archive": "archive",
                "video": "video", "audio": "audio file"}.get(self.current_kind)
        from qv.preview.properties import sample
        data = sample(path) if self.current_kind not in ("protected", "missing") else None
        info = QFileInfo(path)
        modes = ()
        if data:
            try:
                text = data.decode("utf-8")
                readable = "\0" not in text and sum(c.isprintable() or c.isspace() for c in text) >= len(text)*.94
            except UnicodeDecodeError:
                readable = False
            self._unreadable = bool(noun)
            modes = ("Text", "Hex") if readable and not noun else ("Overview", "Hex", "Text")
        shell = self._make_shell(self._file_icon(path), modes)
        shell.bar.set_stats([("Size", human_size(info.size())), ("Type", mime)])
        if self._unreadable:
            shell.banner.show_message(
                f"This {noun} could not be read. It may be damaged or use an unsupported format.", "warn")
        if data:
            from PySide6.QtWidgets import QPlainTextEdit
            from PySide6.QtGui import QFontDatabase
            body = QPlainTextEdit()
            body.setReadOnly(True)
            body.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
            if "Overview" in modes:
                from qv.preview.launch import binary_page, program
                pages = QStackedWidget()
                pages.addWidget(binary_page(shell, self._file_icon(path), path, mime, data, damaged=self._unreadable))
                pages.addWidget(body)
                shell.set_body(pages)
                program(self, shell, path, data)
            else:
                shell.set_body(body)

            def display(mode):
                if "Overview" in modes:
                    pages.setCurrentIndex(0 if mode == "Overview" else 1)
                if mode == "Text":
                    body.setPlainText(data.decode("utf-8", "replace").replace("\0", "·"))
                else:
                    body.setPlainText(self._hex_text(data))
            shell.mode_changed.connect(display)
            display(modes[0])
            shell.status.set_parts([f"Showing {len(data):,} of {info.size():,} bytes"])
            self._byte_sample(shell, data)
        else:
            body = QLabel("Empty File" if data == b"" else "Contents unavailable")
            body.setAlignment(Qt.AlignCenter)
            shell.set_body(body)
        self._path_actions(shell.inspector, path)
        self.set_panel_size(1000, 640)


def valid_workbook(book) -> bool:
    """Is this the shape renderers.read_workbook returns, within its bounds?

    The table is sized from these numbers, so a payload claiming a billion
    columns must be refused here rather than handed to QTableWidget.
    """
    def count(value, low, high):
        return isinstance(value, int) and not isinstance(value, bool) and (
            low <= value <= high)

    if not isinstance(book, dict) or not isinstance(book.get("sheets"), list):
        return False
    if len(book["sheets"]) > SHEET_MAX_SHEETS:
        return False
    for sheet in book["sheets"]:
        if not isinstance(sheet, dict):
            return False
        rows = sheet.get("rows")
        if not isinstance(rows, list) or len(rows) > SHEET_MAX_ROWS:
            return False
        for row in rows:
            if not isinstance(row, list) or len(row) > SHEET_MAX_COLS:
                return False
            if not all(isinstance(cell, str) and len(cell) <= SHEET_MAX_CELL_CHARS
                       for cell in row):
                return False
        align = sheet.get("align", [])
        if not isinstance(align, list) or not all(isinstance(a, str) for a in align):
            return False
        if not (count(sheet.get("cols", 0), 0, SHEET_MAX_COLS)
                and count(sheet.get("first_col", 0), 0, 16383)
                and count(sheet.get("first_row", 1), 0, 1048576)
                and isinstance(sheet.get("name", ""), str)):
            return False
    return True


def resolve_remote_urls(paths: list) -> list:
    """Map smb://, sftp://… URLs to local paths through kio-fuse.

    The service menu asks KIO for local files (%F), so Dolphin normally
    does this itself; this covers a stale service menu from an older
    install and `quickview smb://…` from a terminal. A URL kio-fuse cannot
    mount is left as is, and show_file() explains why it cannot open.
    """
    if not any(ipc.is_remote_url(p) for p in paths):
        return paths
    from PySide6.QtDBus import QDBusConnection, QDBusInterface

    vfs = QDBusInterface(
        "org.kde.KIOFuse", "/org/kde/KIOFuse", "org.kde.KIOFuse.VFS",
        QDBusConnection.sessionBus(),
    )
    # The call blocks the UI, and a host that drops packets would otherwise
    # hold it for D-Bus's 25 s default.
    vfs.setTimeout(10000)
    out = []
    for p in paths:
        if ipc.is_remote_url(p) and vfs.isValid():
            reply = vfs.call("mountUrl", p)
            args = reply.arguments()
            if args and isinstance(args[0], str) and args[0].startswith("/"):
                p = args[0]
            else:
                log.warning("kio-fuse could not mount %s: %s",
                            p, reply.errorMessage())
        out.append(p)
    return out


def connect_to_daemon() -> QLocalSocket | None:
    sock = QLocalSocket()
    sock.connectToServer(SOCKET_PATH)
    if not sock.waitForConnected(300):
        return None
    return sock


def forward_to_running_instance(request: bytes) -> bool:
    sock = connect_to_daemon()
    if sock is None:
        return False
    sock.write(request)
    sock.flush()
    sock.waitForBytesWritten(500)
    sock.disconnectFromServer()
    return True


def daemon_already_running() -> bool:
    sock = connect_to_daemon()
    if sock is None:
        return False
    sock.disconnectFromServer()
    return True


def main():
    args = sys.argv[1:]
    if "--clear-cache" in args:
        clear_cache()
        return 0
    daemon = "--daemon" in args
    args = [a for a in args if a != "--daemon"]

    scratchpad = args == ["--scratchpad"]
    paths = [] if scratchpad else [ipc.normalize_arg(raw) for raw in args]
    if not paths and not daemon and not scratchpad:
        print(__doc__)
        return 1

    # Fail with a clear message instead of letting QApplication abort —
    # e.g. the systemd unit started before the session env was imported,
    # or `systemctl --user start` from an SSH login. RestartSec in the
    # unit paces the retries so this can't trip the start limit.
    if not (
        os.environ.get("DISPLAY")
        or os.environ.get("WAYLAND_DISPLAY")
        or os.environ.get("QT_QPA_PLATFORM")
    ):
        print(
            "quickview: no DISPLAY or WAYLAND_DISPLAY — graphical session "
            "not up yet?",
            file=sys.stderr,
        )
        return 1

    # QtWebEngine (HTML previews) is imported lazily on first use, which Qt
    # only allows if contexts are shareable from the start.
    # Chromium's GPU/Vulkan compositor and Qt Quick's hardware RHI backend
    # fail on Wayland+NVIDIA inside a translucent overlay (leaving
    # WebEngine views blank); software compositing keeps Markdown and HTML
    # visible.
    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu")
    os.environ.setdefault("QT_QUICK_BACKEND", "software")
    # A tray action has no focused Wayland surface to receive the current MIME offer.
    os.environ.setdefault("QT_WAYLAND_USE_DATA_CONTROL", "1")
    QGuiApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = QApplication(sys.argv)
    # Draw with Qt's own style, not the desktop's. The panel is painted
    # entirely by the stylesheets below, so a third-party QStyle has nothing
    # to contribute here — but it can still act on the window, and some do:
    # Kvantum reads blurring/blur_translucent from its theme and asks KWin
    # to blur behind any translucent window, which turns the overlay's
    # WA_TranslucentBackground (there for the rounded corners and the drop
    # shadow) into a blur over the whole desktop, and reduce_window_opacity
    # makes the deliberately opaque panel see-through.
    #
    # This only became visible when the installer started preferring a
    # system PySide6: a bundled Qt cannot see /usr/lib/qt6/plugins, so it
    # always fell back to Fusion. Pinning it keeps the two installs
    # identical. Colours are unaffected — panel_theme = breeze follows the
    # Plasma scheme through QApplication.palette(), which the platform
    # theme still provides.
    app.setStyle("Fusion")
    app.setApplicationName("Quick View")
    app.setDesktopFileName("quickview")
    app.setWindowIcon(QIcon(str(theme.APP_ICON)))
    # Stay resident after the window is dismissed so the next preview is
    # instant — Qt/Python startup only ever happens once.
    app.setQuitOnLastWindowClosed(False)

    # Single instance: forward the paths to a running viewer, which toggles
    # or switches the preview — like pressing Space again in Finder.
    if scratchpad and forward_to_running_instance(ipc.SCRATCHPAD):
        return 0
    if paths and forward_to_running_instance(ipc.encode_request(os.getcwd(), paths)):
        return 0
    if daemon and not paths and daemon_already_running():
        return 0

    setup_logging()
    log.info("daemon starting (pid %d), logging to %s", os.getpid(), LOG_FILE)
    # A commented template, so the settings are discoverable without going
    # to the README. Only ever created, never rewritten.
    if config.write_default_if_missing():
        log.info("wrote default settings to %s", config.CONFIG_FILE)

    # A name containing '/' makes QLocalServer use it as the literal socket
    # path instead of placing it in QDir::tempPath(), keeping the location
    # independent of TMPDIR and identical to what client.py computes.
    QLocalServer.removeServer(SOCKET_PATH)
    server = QLocalServer()
    if not server.listen(SOCKET_PATH):
        # Without the socket every later invocation spawns another daemon;
        # better to fail loudly and let systemd retry.
        log.error(
            "cannot listen on %s: %s", SOCKET_PATH, server.errorString()
        )
        return 1

    viewer = QuickView()
    viewer.create_tray()
    viewer.watch_settings()
    restore_accessibility(SETTINGS, viewer._has_dolphin)
    from qv.desktop import widget
    widget.register(viewer)

    def on_connection():
        conn = server.nextPendingConnection()
        if conn is None:
            return
        # A large selection arrives in several chunks; accumulate until the
        # client closes its end (that close is the message framing) instead
        # of acting on the first readyRead and truncating the path list.
        buf = bytearray()

        def on_ready():
            buf.extend(bytes(conn.readAll()))

        def on_done():
            buf.extend(bytes(conn.readAll()))
            conn.deleteLater()
            if buf == ipc.SCRATCHPAD:
                viewer.open_scratchpad()
                return
            new_paths = resolve_remote_urls(ipc.decode_request(bytes(buf)))
            if not new_paths:
                return
            if (
                len(new_paths) == 1
                and viewer.isVisible()
                and viewer.current_path
                # realpath, so re-triggering through a symlink still toggles
                and os.path.realpath(new_paths[0])
                == os.path.realpath(viewer.current_path)
            ):
                viewer.dismiss("same path sent again")
            else:
                viewer.preview_request(new_paths)

        conn.readyRead.connect(on_ready)
        conn.disconnected.connect(on_done)

        def on_guard_timeout():
            # The message is incomplete by definition here — detach on_done
            # first so the forced close drops the buffer instead of acting
            # on a truncated path list.
            conn.disconnected.disconnect(on_done)
            conn.abort()
            conn.deleteLater()

        # A client that never closes must not hold the slot open forever;
        # the timer dies with conn, so it can't fire on a deleted socket.
        guard = QTimer(conn)
        guard.setSingleShot(True)
        guard.timeout.connect(on_guard_timeout)
        guard.start(2000)

    server.newConnection.connect(on_connection)
    # Boot the first workers now, while the user is still reaching for the
    # keyboard: the ~150 ms Qt import in the jail is what previews used to
    # wait on, and a resident daemon can pay it ahead of time.
    QTimer.singleShot(0, viewer.pool.prime)
    app.aboutToQuit.connect(viewer.pool.shutdown)
    app.aboutToQuit.connect(viewer._stop_follow)
    if scratchpad:
        viewer.open_scratchpad()
    elif paths:
        viewer.preview_request(paths)
    return app.exec()
