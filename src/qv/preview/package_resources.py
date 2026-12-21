"""Browse document resources without opening a member until requested."""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QTreeWidget,
    QVBoxLayout,
    QWidget,
)

from qv.desktop import theme
from qv.documents.project_view import _sections
from qv.preview import action_ui, views
from qv.rendering.renderers import ARCHIVE_MEMBER_MAX

_PREVIEW = (
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".tif",
    ".tiff",
    ".webp",
    ".heic",
    ".avif",
    ".pdf",
    ".xml",
    ".txt",
    ".plist",
    ".json",
    ".csv",
    ".mov",
    ".mp4",
    ".m4a",
    ".mp3",
    ".wav",
)


def validate(resources):
    if not isinstance(resources, list) or len(resources) > 500:
        raise ValueError("Invalid package listing")
    for name, size in resources:
        if (
            not isinstance(name, str)
            or len(name) > 512
            or name.count("/") >= 12
            or not name.isprintable()
            or "\\" in name
            or ":" in name
            or any(part in ("", ".", "..") for part in name.split("/"))
            or type(size) is not int
            or size < 0
        ):
            raise ValueError("Invalid package member")


def page(window, shell, path, doc):
    widget = QWidget()
    layout = QVBoxLayout(widget)
    search = QLineEdit(placeholderText="Filter Resources")
    search.setAccessibleName("Filter Resources")
    search.setClearButtonEnabled(True)
    layout.addWidget(search)
    bar = QHBoxLayout()
    layout.addLayout(bar)
    tree = QTreeWidget(objectName="packageResources")
    tree.setAccessibleName("Package Resources")
    tree.setHeaderLabels(["Resource", "Size"])
    tree.header().setStretchLastSection(False)
    tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
    tree.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
    tree.setTextElideMode(Qt.ElideMiddle)
    tree.setUniformRowHeights(True)
    _sections(tree)
    layout.addWidget(tree, 1)

    def button(label, icon, callback):
        control = action_ui.FramedButton(label, radius=5)
        control.setIcon(theme.icon(icon, window.theme["text"]))
        control.clicked.connect(callback)
        bar.addWidget(control)
        return control

    folders = {}
    leaves = {}
    files = {}
    for name, size in doc["resources"]:
        parts = name.split("/")
        parent = tree
        for i, part in enumerate(parts[:-1], 1):
            key = "/".join(parts[:i])
            if key not in folders:
                folder = folders[key] = views.SortItem(parent, [part])
                folder.setData(0, views.DIR_ROLE, True)
                folder.setIcon(0, window._file_icon(part, True))
            parent = folders[key]
        item = leaves[name] = views.SortItem(
            parent, [parts[-1], views.human_size(size)]
        )
        item.setData(0, Qt.UserRole, name)
        item.setData(1, views.SORT_ROLE, size)
        item.setIcon(0, window._file_icon(parts[-1]))
        item.setToolTip(0, name.replace("<", "&lt;"))
        if size <= ARCHIVE_MEMBER_MAX and name.lower().endswith(_PREVIEW):
            files[name] = False
    tree.header().setSortIndicator(0, Qt.AscendingOrder)
    tree.setSortingEnabled(True)
    tree.expandToDepth(0)

    def selected():
        item = tree.currentItem()
        return item.data(0, Qt.UserRole) if item else None

    def preview():
        name = selected()
        if name in files and window.current_path == path:
            window._extract_member(path, name, files)

    button("Expand All", "chevron-down", tree.expandAll)
    button("Collapse All", "chevron-right", tree.collapseAll)
    bar.addStretch()
    copy = button(
        "Copy Path",
        "clipboard-copy",
        lambda: window._copy_text(selected(), "Path copied"),
    )
    show = button("Preview", "eye", preview)
    count = QLabel()
    layout.addWidget(count)
    total = dict(doc["rows"]).get("Package Files", len(leaves))

    def select():
        copy.setEnabled(bool(selected()))
        show.setEnabled(selected() in files)

    def filter_resources(query):
        tree.setCurrentItem(None)
        query = query.casefold()
        matches = 0
        for name, item in leaves.items():
            match = query in name.casefold()
            item.setHidden(not match)
            matches += match
        for folder in reversed(folders.values()):
            visible = any(
                not folder.child(i).isHidden() for i in range(folder.childCount())
            )
            folder.setHidden(not visible)
            if visible and query:
                folder.setExpanded(True)
        count.setText(f"{matches} of {total} files")

    tree.currentItemChanged.connect(select)
    tree.itemDoubleClicked.connect(preview)
    search.textChanged.connect(filter_resources)
    select()
    filter_resources("")
    back = window._archive_return
    if back and back[0] == path:
        window._archive_return = None
        if back[1] in leaves:
            tree.setCurrentItem(leaves[back[1]])
            tree.scrollToItem(tree.currentItem())

            # The caller adds the page to the tabs after we return.
            def restore():
                if window._shell is shell:
                    if "Resources" in shell.available_modes:
                        shell.activate_mode("Resources")
                    else:
                        shell.body().setCurrentWidget(widget)
                    tree.setFocus()

            QTimer.singleShot(0, widget, restore)
    return widget
