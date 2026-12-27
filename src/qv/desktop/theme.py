#!/usr/bin/env python3
# QuickView — a Quick Look style file previewer for KDE Plasma.
# Copyright (C) 2026 Mustapha Alioglou
#
# This program is free software: you can redistribute it and/or modify it
# under the terms of the GNU General Public License as published by the
# Free Software Foundation, either version 3 of the License, or (at your
# option) any later version. This program is distributed WITHOUT ANY
# WARRANTY; see the LICENSE file, or <https://www.gnu.org/licenses/>.

"""Panel palettes.

Quick Look uses a fixed dark palette by default.
Breeze follows the desktop through QPalette.
"""

from functools import lru_cache
from pathlib import Path
from string import Template

ARTWORK = Path(__file__).resolve().parents[3] / 'resources' / 'icons'
ICONS = ARTWORK / 'lucide'
APP_ICON = ARTWORK / 'quickview.png'
AMBER = "#febb02"
TURBO = "#fee801"
GOLD = "#fedb01"
ORANGE = "#fe9702"
BLAZE = "#fd6f01"
SCARLET = "#fc3401"
GRENADIER = "#d42d06"
TABASCO = "#ad310b"
STONE = "#595957"
SHOW_IN = (("Dock and Tray", "both"), ("Dock Only", "dock"), ("Tray Only", "tray"))

_FILE_ICONS = {path.stem: path for path in (ARTWORK / "filetypes").glob("*") if path.suffix in {".svg", ".png"}}
_ALIASES = {
    "py": "python", "pyw": "python", "pyi": "python", "rs": "rust", "md": "markdown",
    "mdx": "markdown", "txt": "plain-text", "yml": "yaml", "jsonl": "json", "geojson": "geo-json",
    "sh": "bash", "fish": "bash", "zsh": "bash", "ps1": "powershell", "mjs": "js", "cjs": "js",
    "rb": "ruby", "pl": "perl", "kt": "kotlin", "c": "c-source", "h": "c-header",
    "cpp": "c-plus-plus-source", "cc": "c-plus-plus-source", "hpp": "c-plus-plus-header",
    "cs": "c-sharp", "hs": "haskell", "ex": "elixir", "exs": "elixir", "tex": "latex",
    "jpg": "jpeg", "tif": "tiff", "ico": "icon", "svgz": "svg", "mid": "midi", "htm": "html",
    "mpg": "mpeg", "xlsx": "xls", "blend": "blender", "flatpakref": "flatpak-ref",
    "dockerfile": "docker", "cmakelists.txt": "cmake", "gnumakefile": "makefile", "patch": "diff",
    "text/x-python": "python", "application/json": "json", "text/markdown": "markdown",
    "application/x-shellscript": "bash", "text/x-shellscript": "bash", "text/yaml": "yaml",
    "application/toml": "toml", "audio/mpeg": "mp3", "audio/x-wav": "wav", "image/svg+xml": "svg",
}


def file_icon(name, mime):
    leaf = Path(name).name.lower()
    key = leaf if leaf == "cmakelists.txt" else leaf.rpartition(".")[2]
    if leaf.endswith((".tar.gz", ".tar.xz", ".tar.bz2", ".tar.zst")):
        key = "tar-" + key
    path = _FILE_ICONS.get(_ALIASES.get(key, key)) or _FILE_ICONS.get(_ALIASES.get(mime))
    return _bundled_icon(path) if path else None


@lru_cache(maxsize=160)
def _bundled_icon(path):
    from PySide6.QtGui import QIcon

    icon = QIcon(str(path))
    return None if icon.isNull() else icon


BUTTON_VARIANTS = """
QPushButton[variant] {
    color: $text; border: 1px solid transparent; border-radius: $radius_btn;
    padding: 4px 10px; font-weight: 500;
}
QPushButton[variant="default"] { background: $active; color: $on_active; font-weight: 600; }
QPushButton[variant="default"]:enabled:hover { background: $active_hover; color: $on_active; }
QPushButton[variant="secondary"] { background: $surface; border-color: $line; }
QPushButton[variant="outline"] { background: $surface_alt; border-color: $border; }
QPushButton[variant="ghost"] { background: transparent; }
QPushButton[variant="secondary"]:enabled:hover, QPushButton[variant="outline"]:enabled:hover,
QPushButton[variant="ghost"]:enabled:hover, QPushButton[variant="ghost"]:checked,
QPushButton[variant="secondary"]:checked, QPushButton[variant="outline"]:checked {
    background: $tint; border-color: $tint_line; color: $text_bright;
}
QPushButton[variant="destructive"] { background: $danger_bg; color: $danger; border-color: $danger; }
QPushButton[variant="destructive"]:enabled:hover { background: $danger_bg; color: $danger; border-color: $text_bright; }
QPushButton[variant]:enabled:pressed { border-color: $text_bright; }
QPushButton[variant]:disabled { background: $muted; color: $muted_fg; border-color: $line; }
QPushButton[variant]:focus, QPushButton[variant]:enabled:hover:focus { border-color: $ring; }
QPushButton[variant="default"]:focus, QPushButton[variant="default"]:hover:focus { border-color: $on_active; }
QPushButton[size="xs"], QPushButton[qvSize="xs"] { padding: 1px 6px; min-height: 18px; font-size: 11px; }
QPushButton[size="sm"], QPushButton[qvSize="sm"] { padding: 2px 8px; min-height: 20px; font-size: 12px; }
QPushButton[size="md"], QPushButton[qvSize="md"] { padding: 4px 12px; min-height: 22px; font-size: 13px; }
QPushButton[size="icon"], QPushButton[qvSize="icon"] { padding: 0; min-width: 26px; min-height: 26px; }
"""

PRIMITIVES = """
QPlainTextEdit#inlineDraft { border-top: 1px solid $line; }
QFrame[qvRole="card"] {
    background: $card; color: $text; border: 1px solid $card_border; border-radius: $radius_panel;
}
QFrame[qvRole="emptyState"] {
    background: transparent; color: $text; border: none;
}
QLabel[qvRole="emptyIcon"] {
    background: $surface; border: 1px solid $line; border-radius: 10px;
}
QLabel[qvRole="emptyState"] { padding: 16px; }
QLabel[qvRole="badge"] { background: $badge_bg; color: $badge_fg; border: 1px solid $badge_border;
    border-radius: $radius_btn; font-size: 11px; font-weight: 600; padding: 2px 7px; }
QFrame[qvRole="alert"] { border: 1px solid $info_border; background: $info_bg; border-radius: $radius_btn; }
QLabel[qvRole="badge"][tone="accent"], QFrame[qvRole="alert"][tone="info"] {
    background: $info_bg; border-color: $info_border; color: $info;
}
QLabel[qvRole="badge"][tone="warn"], QFrame[qvRole="alert"][tone="warn"] {
    background: $warn_bg; border-color: $warn_border; color: $warn;
}
QLabel[qvRole="badge"][tone="danger"], QFrame[qvRole="alert"][tone="error"] {
    background: $danger_bg; border-color: $danger_border; color: $danger;
}
QLabel[qvRole="badge"][tone="ok"], QFrame[qvRole="alert"][tone="success"] {
    background: $ok_bg; border-color: $ok_border; color: $ok;
}
QLabel[qvRole="messageTitle"] { background: transparent; color: $text_bright; font-weight: 600; }
QLabel[qvRole="messageDetail"] { background: transparent; color: $muted_fg; font-size: 12px; }
QFrame[qvRole="emptyState"] QLabel[qvRole="messageTitle"] { font-size: 13.5px; font-weight: 500; }
"""

DESTRUCTIVE = BUTTON_VARIANTS + PRIMITIVES

TOOLTIPS = """
QToolTip {
    background-color: $popover; color: $text;
    border: 1px solid $popover_border; border-radius: 6px;
    padding: 5px 8px; font-size: 11.5px;
}
"""

POPUPS = """
QComboBox { combobox-popup: 0; }
QComboBox QAbstractItemView {
    background: $popover; color: $text; border: 1px solid $popover_border;
    border-radius: 8px; padding: 4px; outline: none;
    selection-background-color: $tree_hover; selection-color: $text_bright;
}
QComboBox QAbstractItemView::item { min-height: 24px; padding: 2px 8px; border-radius: 5px; }
QComboBox QAbstractItemView::item:selected { background: $tree_hover; color: $text_bright; }
QComboBox QAbstractItemView::item:disabled { color: $text_muted; background: transparent; }
"""

STEPPERS = """
QSpinBox { padding: 0; min-height: 24px; max-height: 24px; }
QSpinBox QLineEdit { padding: 0; margin: 0; border: none; background: transparent; }
QSpinBox::up-button, QSpinBox::down-button { subcontrol-origin: border; background: transparent;
    border: none; width: 24px; top: 1px; bottom: 1px; }
QSpinBox::up-button { subcontrol-position: center right; border-left: 1px solid $line;
    border-top-right-radius: $radius_btn; border-bottom-right-radius: $radius_btn; }
QSpinBox::down-button { subcontrol-position: center left; border-right: 1px solid $line;
    border-top-left-radius: $radius_btn; border-bottom-left-radius: $radius_btn; }
QSpinBox::up-button:hover, QSpinBox::down-button:hover { background: $btn_hover; }
QSpinBox::up-button:pressed, QSpinBox::down-button:pressed { background: $sel_tree; }
QSpinBox::up-arrow { image: url("@icons@/plus.svg"); width: 14px; height: 14px; }
QSpinBox::down-arrow { image: url("@icons@/minus.svg"); width: 14px; height: 14px; }
""".replace("@icons@", ICONS.as_posix())

SCROLLBARS = Template("""
QScrollBar:vertical {
    background: transparent; width: 10px; margin: 0; border: none;
}
QScrollBar:horizontal {
    background: transparent; height: 10px; margin: 0; border: none;
}
QScrollBar::handle:vertical {
    background: $scroll_handle; border-radius: 3px;
    min-height: 32px; margin: 2px;
}
QScrollBar::handle:horizontal {
    background: $scroll_handle; border-radius: 3px;
    min-width: 32px; margin: 2px;
}
QScrollBar::handle:hover { background: $text_muted; }
QScrollBar::handle:pressed { background: $ring; }
QScrollBar::add-line, QScrollBar::sub-line {
    width: 0; height: 0; border: none; background: none;
}
QScrollBar::add-page, QScrollBar::sub-page { background: none; }
QAbstractScrollArea::corner { background: transparent; border: none; }
""")

QUICKLOOK = {
    # Surfaces, back to front.
    "bg": "#1c1c1c",            # the panel itself
    "bg_alt": "#242424",        # sidebar, alternating table rows
    "surface": "#2c2c2c",       # menus, table headers, tabs
    "surface_alt": "#292929",   # text inputs, an unrendered page
    "surface_head": "#303030",  # a spreadsheet's own header row
    "border": "#3b3b3b",        # panel and menu outline
    "line": "#3b3b3b",          # gridlines, dividers
    # Text, brightest first.
    "text_bright": "#f5f5f5",
    "text": "#ebebeb",
    "text_dim": "#dedede",
    "text_soft": "#d4d4d4",
    "text_faint": "#b5b5b5",
    "text_head": "#adadad",
    "text_status": "#adadad",
    "text_muted": "#a3a3a3",
    "tree_text": "#d5d5d5",
    "tab_text": "#bdbdbd",
    # Buttons.
    "btn": "#3b3b3b",
    "btn_hover": "#505050",
    "close_bg": "#3b3b3b",
    "close_hover": "#ff5f57",       # the traffic-light red this imitates
    "close_hover_text": "#4b0d0a",
    "input_border": "#3b3b3b",
    "input_hover": "#333333",
    # Selection and accent.
    "accent": AMBER,
    "accent_text": "#1e1e1e",
    "active": AMBER,
    "on_active": "#1e1e1e",
    "sel_text": "#f5f5f5",
    "sel_tree": "#3b3b3b",
    "sel_table": "#3b3b3b",
    "tree_hover": "#303030",
    "tab_sel": "#3b3b3b",
    "tab_sel_text": "#f5f5f5",
    # Furniture.
    "scroll_handle": "#757575",
    "slider_groove": "#333333",
    "slider_handle": AMBER,
    # States the rich views flag: an unusual archive member, a valid file.
    "warn": BLAZE,
    "danger": SCARLET,
    "toast_failure": SCARLET, "toast_followup": ORANGE,
    "ok": TURBO,
    "diff_add_bg": "#3446bb75",
    "diff_remove_bg": "#34e76767",
    "diff_hunk_bg": "#344b95ea",
    # Geometry, and where the close button goes. Quick Look puts it top
    # left, which is the one piece of this that is layout rather than paint.
    "radius_panel": "12px",
    "radius_btn": "6px",
    "radius_close": "12px",     # half of the 24px button: a circle
    "close_side": "left",
}


def _hex(colour) -> str:
    return colour.name()


def _mix(a, b, weight: float):
    """`weight` of b over a."""
    from PySide6.QtGui import QColor

    return QColor(
        round(a.red() * (1 - weight) + b.red() * weight),
        round(a.green() * (1 - weight) + b.green() * weight),
        round(a.blue() * (1 - weight) + b.blue() * weight),
    )


def _shift(colour, amount: int, dark: bool):
    """Move a colour away from the background: lighter on a dark scheme."""
    from PySide6.QtGui import QColor

    delta = amount if dark else -amount
    return QColor(
        min(max(colour.red() + delta, 0), 255),
        min(max(colour.green() + delta, 0), 255),
        min(max(colour.blue() + delta, 0), 255),
    )


def _contrast_level(c):
    r, g, b = (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
               for v in c.getRgbF()[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b + 0.05


def accent_ink(background, preferred="#ffffff"):
    """Preserve the theme's ink when readable, otherwise use the higher-contrast extreme."""
    from PySide6.QtGui import QColor

    bg, fg = _contrast_level(QColor(background)), _contrast_level(QColor(preferred))
    if max(bg, fg) >= 4.5 * min(bg, fg):
        return preferred
    return "#000000" if bg / 0.05 > 1.05 / bg else "#ffffff"


def checkbox_style(panel):
    """QtShadcn 1.1.0 indicators and checkmarks, tinted for QuickView's palettes."""
    def check(fill):
        ink = "light" if accent_ink(fill) == "#ffffff" else "dark"
        return (ARTWORK / "qtshadcn" / f"check-{ink}.svg").as_posix()

    return f"""
    QCheckBox::indicator, QListWidget::indicator {{
        width: 14px; height: 14px; border-radius: 4px;
        background: {panel['surface_alt']}; border: 1px solid {panel['input_border']};
    }}
    QCheckBox::indicator:unchecked:hover, QListWidget::indicator:unchecked:hover {{
        border-color: {panel['text_bright']};
    }}
    QCheckBox::indicator:checked, QListWidget::indicator:checked {{
        background: {panel['active']}; border-color: {panel['active']};
        image: url("{check(panel['active'])}");
    }}
    QCheckBox::indicator:unchecked:disabled, QListWidget::indicator:unchecked:disabled {{
        border-color: {panel['line']};
    }}
    QCheckBox::indicator:checked:disabled, QListWidget::indicator:checked:disabled {{
        background: {panel['scroll_handle']}; border-color: {panel['scroll_handle']};
        image: url("{check(panel['scroll_handle'])}");
    }}
    """


def readable(colour: str, panel: dict, surfaces=("bg", "bg_alt")) -> str:
    """Keep syntax and status colours readable on the panel and sidebar."""
    from PySide6.QtGui import QColor

    backgrounds = [_contrast_level(QColor(panel[key])) for key in surfaces]
    for weight in (0, 0.2, 0.4, 0.6, 0.8):
        ink = _mix(QColor(colour), QColor(panel["text"]), weight)
        level = _contrast_level(ink)
        if all(max(level, bg) >= 4.5 * min(level, bg) for bg in backgrounds):
            return ink.name()
    return accent_ink(panel[surfaces[-1]], panel["text"])


def _accent_tokens(panel):
    from PySide6.QtGui import QColor

    active = QColor(panel["active"])
    sidebar = QColor(panel["bg_alt"])
    lift = _mix(active, QColor(accent_ink(panel["on_active"])), 0.1).name()
    panel.update(ring=readable(panel["active"], panel), active_hover=lift,
                 tint=_mix(sidebar, active, 0.16).name(), tint_line=_mix(sidebar, active, 0.45).name())
    return panel


def _semantic(panel):
    from PySide6.QtGui import QColor

    panel.update(card=panel["bg_alt"], card_border=panel["line"], muted=panel["bg_alt"],
                 popover=panel["surface"], popover_border=panel["border"],
                 badge_bg=panel["surface"], badge_border=panel["line"])
    panel.update(muted_fg=readable(panel["text_muted"], panel),
                 badge_fg=readable(panel["text_soft"], panel, ("badge_bg",)))
    base = QColor(panel["bg"])
    panel["info"] = "#5899d8"
    for key in ("info", "warn", "danger", "ok"):
        tone = QColor(panel[key])
        panel[key + "_bg"] = _mix(base, tone, 0.10).name()
        panel[key + "_border"] = _mix(base, tone, 0.42).name()
        panel[key] = readable(panel[key], panel, ("bg", "bg_alt", key + "_bg"))
    panel.setdefault("toast_failure", readable(panel["danger"], panel, ("popover",)))
    panel.setdefault("toast_followup", readable(panel["warn"], panel, ("popover",)))
    return _accent_tokens(panel)


_semantic(QUICKLOOK)


def breeze(palette) -> dict:
    return _semantic(_desktop_colours(palette))


def _desktop_colours(palette):
    """The palette the desktop is already using.

    Everything is read from QPalette rather than named, so this follows the
    user's Plasma colour scheme — light or dark, and whatever accent they
    picked — instead of being a second hardcoded theme that happens to look
    like today's Breeze.
    """
    from PySide6.QtGui import QPalette

    role = QPalette.ColorRole

    win = palette.color(role.Window)
    text = palette.color(role.WindowText)
    base = palette.color(role.Base)
    alt = palette.color(role.AlternateBase)
    button = palette.color(role.Button)
    btn_text = palette.color(role.ButtonText)
    highlight = palette.color(role.Highlight)
    highlight_text = palette.color(role.HighlightedText)
    dark = win.lightness() < 128
    # Flat desktop schemes can give Window, Mid and AlternateBase the same colour.
    if abs(alt.lightness() - win.lightness()) < 8:
        alt = _shift(win, 8, dark)
    mid = _mix(win, text, 0.16)
    faint = _mix(win, text, 0.78)

    panel = {
        "bg": _hex(win),
        "bg_alt": _hex(alt),
        "surface": _hex(button),
        "surface_alt": _hex(base),
        "surface_head": _hex(_shift(button, 8, dark)),
        "border": _hex(mid),
        "line": _hex(mid),

        "text_bright": _hex(text),
        "text": _hex(text),
        "text_dim": _hex(text),
        "text_soft": _hex(btn_text),
        "text_faint": _hex(faint),
        "text_head": _hex(faint),
        "text_status": _hex(faint),
        "text_muted": _hex(faint),
        "tree_text": _hex(text),
        "tab_text": _hex(faint),

        "btn": _hex(button),
        # Breeze tints a hovered control towards the accent rather than
        # simply lightening it, which is most of why its buttons feel
        # like Breeze buttons.
        "btn_hover": _hex(_mix(button, highlight, 0.3)),
        "close_bg": _hex(button),
        # Plasma's own close button goes red on hover too; this is Breeze's
        # negative colour rather than the macOS traffic light.
        "close_hover": "#da4453",
        "close_hover_text": "#ffffff",
        "input_border": _hex(mid),
        "input_hover": _hex(_mix(base, highlight, 0.2)),

        "accent": _hex(highlight),
        "accent_text": accent_ink(_hex(highlight), _hex(highlight_text)),
        "active": _hex(highlight),
        "on_active": accent_ink(_hex(highlight), _hex(highlight_text)),
        "sel_tree": _hex(highlight),
        "sel_table": _hex(highlight),
        "tree_hover": _hex(_mix(alt, highlight, 0.2)),
        "tab_sel": _hex(base),
        "tab_sel_text": _hex(text),

        "scroll_handle": _hex(_mix(win, text, 0.5)),
        "slider_groove": _hex(mid),
        "slider_handle": _hex(highlight),

        "warn": "#f67400",
        "danger": "#d32036",
        "ok": "#27ae60",

        # Breeze is a squarer look than Quick Look's: 3px on controls, a
        # small radius on the window, and the close button on the right
        # where every Plasma window decoration puts it.
        "radius_panel": "6px",
        "radius_btn": "3px",
        "radius_close": "3px",
        "close_side": "right",
    }
    panel["sel_text"] = panel["accent_text"]
    alpha = "34" if dark else "24"
    for role, colour in (("add", panel["ok"]), ("remove", panel["danger"]), ("hunk", "#4b95ea")):
        panel[f"diff_{role}_bg"] = "#" + alpha + colour[1:]
    return panel


def _vscode(data):
    """Map the editor workbench onto the same colour roles as a desktop theme."""
    from PySide6.QtGui import QColor, QPalette
    from qv.desktop.code_themes import editor_colours

    colours = data["colors"]
    bg, fg = editor_colours(data)
    background, text = QColor(bg), QColor(fg)
    sidebar = colours.get("sideBar.background", bg)
    button = colours.get("button.secondaryBackground", _mix(background, text, 0.14).name())
    accent = colours.get("button.background", colours.get("focusBorder", AMBER))
    ink = colours.get("button.foreground", "#ffffff")
    palette = QPalette()
    for role, value in ((QPalette.Window, bg), (QPalette.WindowText, fg),
                        (QPalette.AlternateBase, sidebar), (QPalette.Button, button),
                        (QPalette.Base, colours.get("input.background", button)),
                        (QPalette.ButtonText, fg), (QPalette.Highlight, accent),
                        (QPalette.HighlightedText, ink)):
        palette.setColor(role, QColor(value))
    panel = _desktop_colours(palette)
    # Keep QuickView's geometry and visible separators even for borderless themes.
    for key in ("radius_panel", "radius_btn", "radius_close", "close_side"):
        panel[key] = QUICKLOOK[key]
    border = colours.get("panel.border")
    if border and border not in (bg, sidebar):
        panel.update(line=border, border=border)
    panel.update(active=panel["accent"], on_active=panel["accent_text"],
                 input_border=colours.get("input.border", panel["line"]),
                 surface=colours.get("editorWidget.background", button),
                 tree_hover=colours.get("list.hoverBackground", panel["tree_hover"]))
    return _semantic(panel)


def _base(name, palette) -> dict:
    """The named theme, falling back to the default one."""
    if name == "breeze" and palette is not None:
        return breeze(palette)
    if isinstance(name, dict) or (isinstance(name, str) and name.startswith("vs-")):
        from qv.desktop.code_themes import resolve
        data = resolve(name)
        if isinstance(data, dict):
            return _vscode(data)
    return dict(QUICKLOOK)


def load(name, palette=None, accent="system", *, preview=False) -> dict:
    """Share selection and control colours across Settings and the preview."""
    from PySide6.QtGui import QColor

    panel = _base(name, palette)
    if accent != "system":
        colour = QColor(accent)
        if colour.isValid() and colour.name() == "#feb802":
            colour = QColor(AMBER)
        if colour.isValid() and not (name == "quicklook" and colour.name() == AMBER):
            fill = colour.name()
            ink = accent_ink(fill)
            panel.update(accent=fill, accent_text=ink, active=fill, on_active=ink,
                         sel_tree=fill, sel_table=fill, sel_text=ink, slider_handle=fill)
            if fill == AMBER:
                # Broad selections need a quieter fill than small controls or diagram marks.
                selection = _mix(QColor(panel["btn"]), colour, 0.10).name()
                panel.update(sel_tree=selection, sel_table=selection,
                             sel_text=accent_ink(selection, panel["text"]))
            _accent_tokens(panel)
    return panel


@lru_cache(maxsize=128)
def icon(name, colour, selected=None, *, directory=ICONS):
    """Tint bundled controls independently of the user's file icon theme."""
    from PySide6.QtCore import QBuffer, QIODevice, QSize
    from PySide6.QtGui import QIcon, QImageReader, QPixmap

    svg = (directory / (name + ".svg")).read_bytes()
    result = QIcon()
    for mode, ink in ((QIcon.Normal, colour), (QIcon.Selected, selected)):
        if ink:
            buffer = QBuffer()
            buffer.setData(svg.replace(b"currentColor", ink.encode()))
            buffer.open(QIODevice.ReadOnly)
            reader = QImageReader(buffer, b"svg")
            reader.setScaledSize(QSize(48, 48))
            pix = QPixmap.fromImage(reader.read())
            pix.setDevicePixelRatio(2)
            result.addPixmap(pix, mode)
    return result


def contrast(panel):
    from PySide6.QtGui import QColor

    dark = QColor(panel["bg"]).lightness() < 128
    ink, bg = ("#ffffff", "#000000") if dark else ("#000000", "#ffffff")
    for key in panel:
        if key.startswith("text") or key in ("tab_text", "tree_text", "scroll_handle", "border", "line", "input_border"):
            panel[key] = ink
    for key in ("bg", "bg_alt", "surface", "surface_head", "surface_alt", "btn", "btn_hover", "tree_hover"):
        panel[key] = bg
    panel.update(accent=ink, accent_text=bg, sel_tree=ink, sel_table=ink, sel_text=bg, tab_sel=ink,
                 tab_sel_text=bg, active=ink, on_active=bg, slider_handle=ink, danger=ink, ring=ink)
    _semantic(panel)


def interface_font(values):
    from PySide6.QtWidgets import QApplication

    font = QApplication.font()
    if values.get("global_font", "system") != "system":
        font.setFamily(values["global_font"])
    if font.pointSizeF() > 0:
        font.setPointSizeF(font.pointSizeF() * values.get("ui_scale", 100) / 100)
    return font


def set_theme_style(widget, template, colours):
    if isinstance(template, str):
        template = Template(template)
    widget.setProperty("quickviewThemeStyle", template.template)
    widget.setStyleSheet(template.substitute(colours))


def interface_style(style, values, colours=None):
    import re

    if 'qvRole="emptyState"' not in style:
        style = Template(BUTTON_VARIANTS + PRIMITIVES).substitute(colours or QUICKLOOK) + "\n" + style
    scale = values.get("ui_scale", 100) / 100
    if scale != 1:
        style = re.sub(r"font-size: (\d+)px", lambda m: f"font-size: {round(int(m[1])*scale)}px", style)
    if values.get("large_controls") == "on":
        style += ("\nQPushButton, QPushButton[qvSize], QSpinBox, QComboBox, QLineEdit, QKeySequenceEdit "
                  "{ min-height: 30px; max-height: 34px; }")
    density = values.get("density")
    if density in ("compact", "spacious"):
        padding = 1 if density == "compact" else 6
        style += f"\nQTreeView::item, QListView::item {{ padding-top: {padding}px; padding-bottom: {padding}px; }}"
    return style


def kdeglobals_path():
    import os

    # `or`, not a get() default: an empty XDG_CONFIG_HOME means unset, and
    # joining onto "" would look for kdeglobals in the current directory.
    return os.path.join(
        os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
        "kdeglobals",
    )


# Platform theme plugins that hand Qt a palette of their own. The portal one
# is left out: Qt loads it inside Flatpak and it reports only light or dark.
_PALETTE_THEMES = ("KDEPlasmaPlatformTheme", "qt6ct", "qt5ct", "qgtk3")


def qt_follows_desktop(maps=None):
    """Whether Qt already took the palette from a desktop theme plugin.

    Under Plasma the KDE plugin reads kdeglobals itself, and an application
    style such as Kvantum then adjusts that palette; qt6ct or GTK supply
    their own. Overlaying kdeglobals on any of them would paint QuickView
    differently from every other app. Asked of the loaded libraries rather
    than the environment, because a private PySide6 may not ship the plugin
    the desktop asks for. Call it after the QApplication exists.
    """
    if maps is None:
        try:
            with open("/proc/self/maps", encoding="utf-8",
                      errors="replace") as source:
                maps = source.read()
        except OSError:
            return False
    return any(
        "/platformthemes/" in line
        and any(name in line.rsplit("/", 1)[-1] for name in _PALETTE_THEMES)
        for line in maps.splitlines()
    )


def desktop_palette(fallback, path=None):
    """Read KDE's saved colours when Qt's platform plugin is unavailable.

    For when qt_follows_desktop() is false: outside Plasma, or a private
    PySide6 installation without the KDE platform plugin. Missing or
    invalid entries retain Qt's palette instead of inventing a desktop
    scheme.
    """
    import configparser
    from PySide6.QtGui import QColor, QPalette

    settings = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        with open(path or kdeglobals_path(), encoding="utf-8") as source:
            settings.read_file(source)
    except (OSError, UnicodeError, configparser.Error):
        return QPalette(fallback)

    palette = QPalette(fallback)
    role = QPalette.ColorRole
    entries = (
        ("Window", "BackgroundNormal", role.Window),
        ("Window", "ForegroundNormal", role.WindowText),
        ("View", "BackgroundNormal", role.Base),
        ("View", "BackgroundAlternate", role.AlternateBase),
        ("View", "ForegroundNormal", role.Text),
        ("Button", "BackgroundNormal", role.Button),
        ("Button", "ForegroundNormal", role.ButtonText),
        ("Selection", "BackgroundNormal", role.Highlight),
        ("Selection", "ForegroundNormal", role.HighlightedText),
        ("Tooltip", "BackgroundNormal", role.ToolTipBase),
        ("Tooltip", "ForegroundNormal", role.ToolTipText),
    )

    def colour(section, key):
        value = settings.get("Colors:" + section, key, fallback="")
        try:
            channels = [int(part) for part in value.split(",")]
        except ValueError:
            return None
        if len(channels) not in (3, 4) or any(c < 0 or c > 255 for c in channels):
            return None
        return QColor(*channels)

    # Active and Inactive only. setColor(role, colour) would also overwrite
    # the Disabled group, and breeze() reads its faint text from Disabled
    # WindowText — a scheme without ForegroundInactive would lose the dimming.
    group = QPalette.ColorGroup
    normal = (group.Active, group.Inactive)

    def put(target, value):
        for g in normal:
            palette.setColor(g, target, value)

    for section, key, target in entries:
        value = colour(section, key)
        if value is not None:
            put(target, value)
    window = palette.color(role.Window)
    text = palette.color(role.WindowText)
    muted = colour("Window", "ForegroundInactive")
    if muted is None and colour("Window", "ForegroundNormal") is not None:
        # The fallback's own Disabled colour belongs to whatever scheme Qt
        # had, likely the wrong brightness; dim the text that is shown.
        muted = _mix(text, window, 0.45)
    if muted is not None:
        palette.setColor(group.Disabled, role.WindowText, muted)
    # Mid is a derived Qt role rather than a key in KDE's colour sets. Only
    # reached without a desktop plugin, so Qt's Mid was derived from the
    # fallback palette and does not match these colours.
    if colour("Window", "BackgroundNormal") is not None:
        put(role.Mid, _mix(window, text, 0.25))
    return palette
