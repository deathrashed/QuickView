"""Shared icons, descriptions and QtShadcn-style action rows."""

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (
    QGridLayout,
    QPushButton,
    QSizePolicy,
    QStyleOptionButton,
    QWidget,
)

from qv.desktop import theme

ICONS = {
    "Preview Entry": "eye", "Preview Manifest": "eye", "Select Manifest": "file-text",
    "Copy Source": "code-xml", "Export CSV": "file-output", "Copy Hex": "blocks",
    "Open": "arrow-up-right", "Open With": "app-window", "Open As": "code-xml",
    "Open Project": "folder-open", "Show Location": "folder-open", "Show Folder": "folder",
    "Terminal": "terminal", "Run in Terminal": "terminal", "Install in Terminal": "terminal",
    "More Actions": "ellipsis", "Quick Actions": "search", "Find": "search",
    "Preview Details": "info", "Quick View Settings": "settings-2", "Quick View Settings…": "settings-2",
    "New Window": "app-window", "Reload": "refresh-cw", "Find…": "search", "Go To": "hash", "Minimap": "panel-right",
    "Language Server": "languages", "Recent Folders": "history", "Focus Mode": "eye", "Presentation": "wallpaper", "Fullscreen": "maximize",
    "Pin Window": "pin", "Unpin Window": "pin", "Scratchpad": "file-pen",
    "Copy Image": "image", "Copy File": "files", "Copy Contents": "copy",
    "Create Symlink…": "arrow-up-right", "Preview Target": "eye",
    "Copy Tree": "list-tree", "Tree Options…": "list-tree", "Select by Rule…": "circle-check", "Copy Colour": "palette", "Copy Palette": "palette",
    "Set Wallpaper": "wallpaper", "Rotate": "rotate-ccw", "Flip": "flip-horizontal",
    "Resize": "maximize", "Convert": "replace", "Batch Convert": "replace",
    "Filmstrip": "film", "Create GIF": "film", "Save Frame": "camera", "Extract Audio": "music",
    "Remove Metadata": "file-text", "Change Background": "palette", "Print": "printer",
    "Edit Inline": "pencil", "Edit Text": "file-pen", "Edit Tags": "pencil",
    "Validate": "circle-check", "Filter Rows": "funnel", "Find Duplicates": "scan-search",
    "Checksum": "hash", "Permissions": "lock-keyhole", "View Dependencies": "blocks",
    "Repository": "git-branch", "Clone Repository…": "git-branch-plus",
    "Create Archive": "file-archive", "Browse Archive": "archive", "Test Archive": "circle-check",
    "Search Contents": "search", "Beginning": "step-back", "Latest": "step-forward",
    "Earlier": "chevron-left", "Later": "chevron-right", "Run Script": "play", "Run Program": "play", "Split": "flip-horizontal",
}
PREFIXES = {
    "Copy": "clipboard-copy", "Compare": "arrow-right-left", "View": "eye", "Install": "package",
    "Export": "file-output", "Save": "arrow-down-to-line", "Extract": "archive",
    "Format": "code-xml", "Pretty": "code-xml", "Minify": "code-xml",
    "Previous": "chevron-left", "Next": "chevron-right", "Edit": "pencil",
}
HINTS = {
    "Open With": "Choose an application to open this file or folder.",
    "More Actions": "Show the remaining actions for this preview.",
    "Copy Image": "Copy the original image and its file location.",
    "Copy File": "Copy the file for pasting in a file manager.",
    "Create Symlink…": "Choose a new location for a link to this item.",
    "Copy Contents": "Copy the text in this file to the clipboard.",
    "Copy Palette": "Copy the source filename and every colour as hex and RGB.",
    "Copy Tree": "Copy this folder and its contents as a text tree, four levels deep.",
    "Export Listing…": "Save the filtered listing as CSV or Markdown.",
    "Show Location": "Reveal this item in the file manager.",
    "Terminal": "Open a terminal in this folder.",
    "Edit Inline": "Edit this file without leaving Quick View.",
    "Set Wallpaper": "Set this image as your desktop wallpaper.",
    "Checksum": "Calculate a checksum to verify the file.",
    "Commit": "Review staged changes and enter a commit message.",
    "Stage File": "Choose a changed file to include in the next commit.",
    "Unstage File": "Remove a file from the next commit and keep its edits.",
    "Commit & Push Main": "Review staged changes before committing and pushing main.",
    "Sync": "Review the remote before pulling and pushing this branch.",
    "Push": "Send local commits to a remote repository.",
    "Pull": "Bring remote commits into the current branch.",
    "New Branch": "Create a branch from the current revision.",
    "Switch Branch": "Choose a local branch to check out.",
    "Merge": "Merge another branch into the current one.",
    "Refresh": "Reload repository status and history.",
}


def symbol(label):
    return ICONS.get(label, PREFIXES.get(label.partition(" ")[0], "app-window"))


class FramedButton(QPushButton):
    """Keep Qt's native button semantics and paint feedback inside the hit area."""

    def __init__(self, *args, radius=6, tint=True, variant=None, **kwargs):
        super().__init__(*args, **kwargs)
        if variant:
            self.setProperty("variant", variant)
        self.radius = radius
        self.tint = tint
        self.setAttribute(Qt.WA_Hover)
        self.setCursor(Qt.PointingHandCursor)

    def set_theme_icon(self, name, colours, ink="text"):
        self.icon_name = name
        self.icon_ink = {"default": "on_active", "destructive": "danger"}.get(self.property("variant"), ink)
        self.refresh_icon(colours)

    def refresh_icon(self, colours):
        if getattr(self, "icon_name", None):
            self.setIcon(theme.icon(self.icon_name, colours[self.icon_ink]))

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.property("variant") and not self.property("highlight"):
            return
        selected = self.isDown() or (self.isChecked() and self.objectName() not in ("inspHead", "distribution"))
        if not self.isEnabled() or not (selected or self.underMouse() or self.hasFocus() or self.property("highlight")):
            return
        colours = self._colours()
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            inset = 0.75 if selected else 0.5
            rect = QRectF(self.rect()).adjusted(inset, inset, -inset, -inset)
            if selected:
                tint, edge = QColor(colours["active"]), QColor(colours["active"])
                tint.setAlpha(36)
                edge.setAlpha(115)  # the same soft highlight as a selected tab
                if self.tint:
                    painter.setBrush(tint)
                painter.setPen(QPen(edge, 1))
            else:
                if colours["active"].lower() == theme.AMBER.lower():
                    gradient = QLinearGradient(rect.topLeft(), rect.topRight())
                    for stop, colour in ((0, theme.TURBO), (0.35, theme.AMBER),
                                         (0.70, theme.BLAZE), (1, theme.SCARLET)):
                        gradient.setColorAt(stop, QColor(colour))
                    painter.setPen(QPen(gradient, 1))
                else:
                    painter.setPen(QPen(QColor(colours["tint_line"]), 1))
            painter.drawRoundedRect(rect, self.radius, self.radius)
            if self.hasFocus():
                painter.setBrush(Qt.NoBrush)
                painter.setPen(QPen(QColor(colours["ring"]), 1.5))
                painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), self.radius, self.radius)

    def _colours(self):
        parent = self.parentWidget()
        while parent is not None:
            if isinstance(colours := getattr(parent, "theme", None), dict):
                return colours
            parent = parent.parentWidget()
        return theme.QUICKLOOK


class ActionButton(FramedButton):
    def setMenu(self, menu):
        super().setMenu(menu)
        menu.aboutToShow.connect(lambda: menu.setMinimumWidth(self.width()))

    def initStyleOption(self, option):
        super().initStyleOption(option)
        # Qt offsets the entire label for native menu arrows. The stylesheet supplies ours.
        option.features &= ~QStyleOptionButton.HasMenu
        if not option.icon.isNull():
            option.text = "\u2002" + option.text


def button(label, colours, icon=None, *, variant="secondary"):
    row = ActionButton(label.replace("&", "&&"), objectName="inspAction", variant=variant,
                       radius=int(colours["radius_btn"].removesuffix("px")))
    row.setProperty("qvSize", "sm")
    row.set_theme_icon(icon or symbol(label), colours, "ring" if label == "Open With" else "text_soft")
    row.setIconSize(QSize(15, 15))
    row.setAutoDefault(False)
    row.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
    row.setAccessibleName(label)
    hint = HINTS.get(label, label)
    row.setAccessibleDescription(hint)
    row.setToolTip(hint)
    return row


class ActionGrid(QWidget):
    """Pair adjacent short commands without separating labels from their icons."""

    def __init__(self):
        super().__init__()
        self.rows = QGridLayout(self)
        self.rows.setContentsMargins(0, 2, 0, 2)
        self.rows.setSpacing(4)
        for col in (0, 1):
            self.rows.setColumnStretch(col, 1)
        self.commands = []

    def add(self, button, group=None):
        self.commands.append((button, group))
        self.rows.addWidget(button, len(self.commands) - 1, 0, 1, 2)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.size().width() == event.oldSize().width():
            return
        width = (self.width() - self.rows.spacing()) // 2
        row = i = 0
        while i < len(self.commands):
            pair = self.commands[i:i + 2]
            menus = all(b.menu() for b, _ in pair)
            together = (len(pair) == 2
                        and (menus or (pair[0][1] == pair[1][1] and not any(b.menu() for b, _ in pair)))
                        and all(b.sizeHint().width() + (20 if menus else 8) <= width for b, _ in pair))
            for col, (command, _) in enumerate(pair if together else pair[:1]):
                self.rows.addWidget(command, row, col, 1, 1 if together else 2)
                i += 1
            row += 1
        self.rows.activate()


def decorate(menu, colours):
    menu.setToolTipsVisible(True)
    for action in menu.actions():
        if action.isSeparator():
            continue
        label = action.text().replace("&&", "&")
        # Once a command is on, its check mark needs the space.
        if not action.isChecked() and action.icon().isNull() and (label in ICONS or label.partition(" ")[0] in PREFIXES):
            action.setIcon(theme.icon(symbol(label), colours["text"], colours["sel_text"]))
        if label in HINTS:
            action.setToolTip(HINTS[label])
