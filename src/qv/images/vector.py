"""SVG structure and selected artwork from the jailed preview worker."""

from hashlib import sha256

GROUPS = ("g", "svg", "a", "switch")
ELEMENTS = (*GROUPS, "path", "rect", "circle", "ellipse",
            "line", "polygon", "polyline", "image", "text", "use")


def _read_svg(source):
    from PySide6.QtCore import QBuffer, QIODevice, QXmlStreamReader
    from xml.dom.minidom import parseString

    data = bytes(source.read((4 << 20) + 1))
    if len(data) > 4 << 20:
        raise ValueError("Layer tools support SVGs up to 4 MiB.")
    buffer = QBuffer()
    buffer.setData(data)
    buffer.open(QIODevice.ReadOnly)
    reader = QXmlStreamReader(buffer)
    reader.setEntityExpansionLimit(0)
    depth = 0
    while not reader.atEnd():
        token = reader.readNext()
        if token in (reader.TokenType.DTD, reader.TokenType.EntityReference):
            raise ValueError("Layer tools require an SVG without entity declarations.")
        if reader.isEndElement():
            depth -= 1
        if reader.isStartElement():
            depth += 1
            if depth > 64:
                raise ValueError("The SVG is nested too deeply for layer tools.")
    if reader.hasError():
        raise ValueError("Could not read the SVG structure.")
    digest = sha256(data).hexdigest()
    root = parseString(data).documentElement
    if root.localName != "svg":
        raise ValueError("Choose a readable SVG.")
    return root, digest


def _elements(parent, depth=0):
    for child in parent.childNodes:
        if child.nodeType == child.ELEMENT_NODE and child.localName in ELEMENTS:
            yield child, depth
            yield from _elements(child, depth + 1)


def inspect_svg(source):
    """Read element attributes without resolving links or stylesheets."""
    from xml.parsers.expat import ExpatError

    try:
        root, digest = _read_svg(source)
    except (ValueError, ExpatError):
        return {}
    layers = []
    info = {"format": "SVG", "layers": layers, "groups": 0, "objects": 0, "paths": 0,
            "viewBox": root.getAttribute("viewBox")[:100], "digest": digest}
    for element, depth in _elements(root):
        tag = element.localName
        group = tag in GROUPS
        info["groups" if group else "objects"] += 1
        if tag == "path":
            info["paths"] += 1
        if len(layers) < 512:
            name = (element.getAttributeNS("http://www.inkscape.org/namespaces/inkscape", "label")
                    or element.getAttribute("aria-label") or element.getAttribute("id")
                    or ("Group" if group else tag.title()))
            layers.append([depth, name[:100], tag, element.getAttribute("fill")[:48],
                           element.getAttribute("stroke")[:48], element.getAttribute("opacity")[:12]])
    return info


def selected_svg(source, selection, reviewed_digest):
    from itertools import islice
    from PySide6.QtCore import QBuffer, QIODevice

    if (not isinstance(selection, list) or not 0 < len(selection) <= 512
            or any(type(index) is not int or not 0 <= index < 512 for index in selection)):
        raise ValueError("Select one or more SVG layers.")
    root, digest = _read_svg(source)
    if digest != reviewed_digest:
        raise ValueError("The SVG changed. Reopen it before exporting layers.")
    chosen = set(selection)
    keep = set()
    selected = set()
    for index, (node, _) in enumerate(islice(_elements(root), 512)):
        if index in chosen:
            selected.add(node)
            parent = node
            while parent is not root:
                keep.add(parent)
                parent = parent.parentNode
    if not selected or len(selected) != len(chosen):
        raise ValueError("A selected SVG layer could not be found.")

    def hide_unselected(parent):
        for child in list(parent.childNodes):
            if child.nodeType != child.ELEMENT_NODE or child.localName not in ELEMENTS:
                continue
            if child not in keep:
                definition = root.ownerDocument.createElementNS(root.namespaceURI, "defs")
                parent.replaceChild(definition, child)
                definition.appendChild(child)
            elif child not in selected:
                hide_unselected(child)

    hide_unselected(root)
    buf = QBuffer()
    buf.setData(root.toxml(encoding="utf-8"))
    buf.open(QIODevice.ReadOnly)
    return buf


def attach(shell, view):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QAbstractItemView, QSplitter, QTreeWidget, QTreeWidgetItem

    tree = shell.svg_layers = QTreeWidget(objectName="svgLayers")
    tree.setAccessibleName("SVG Layers")
    tree.setHeaderLabels(["Layer", "Element", "Fill", "Stroke", "Opacity"])
    tree.setUniformRowHeights(True)
    tree.setIndentation(16)
    tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
    for i, width in enumerate((150, 82, 90, 90, 80)):
        tree.setColumnWidth(i, width)
    QTreeWidgetItem(tree, ["Layer details unavailable"])
    split = QSplitter(Qt.Vertical)
    shell._body.removeWidget(view)
    split.addWidget(view)
    split.addWidget(tree)
    split.setStretchFactor(0, 3)
    split.setStretchFactor(1, 1)
    split.setCollapsible(0, False)
    split.setCollapsible(1, False)
    shell._body.addWidget(split, 1)
    tree.hide()

    def change(mode):
        tree.setVisible(mode == "Layers")
        shell.zoom.setVisible(mode in ("Image", "Layers"))
        if mode == "Layers":
            split.setSizes([max(220, split.height() - 190), 190])

    shell.mode_changed.connect(change)


def populate(shell, meta):
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtGui import QColor, QIcon, QPen, QPixmap, QTransform
    from PySide6.QtWidgets import QTreeWidgetItem
    from shiboken6 import isValid
    from qv.app.window import SandboxJob
    from qv.images import tools

    layers = meta.get("layers")
    if (not isinstance(layers, list) or len(layers) > 512
            or not isinstance(meta.get("viewBox"), str) or len(meta["viewBox"]) > 100
            or any(type(meta.get(k)) is not int or not 0 <= meta[k] <= 4 << 20
                   for k in ("groups", "objects", "paths"))):
        return
    max_depth = 0
    for layer in layers:
        if (not isinstance(layer, list) or len(layer) != 6 or type(layer[0]) is not int
                or not 0 <= layer[0] <= min(max_depth, 62)
                or not all(isinstance(s, str) and len(s) <= 100 for s in layer[1:])):
            return
        max_depth = layer[0] + 1
    tree = shell.svg_layers
    tree.clear()
    parents = [tree.invisibleRootItem()]
    muted = QColor(shell.theme["text_muted"])
    for index, (depth, *fields) in enumerate(layers):
        del parents[depth + 1:]
        row = QTreeWidgetItem(parents[-1], fields)
        row.setData(0, Qt.UserRole, index)
        row.setForeground(1, muted)
        for column in (2, 3):
            colour = QColor(fields[column])
            if colour.isValid():
                swatch = QPixmap(12, 12)
                swatch.fill(colour)
                row.setIcon(column, QIcon(swatch))
        parents.append(row)
    tree.expandToDepth(1)
    total = meta["objects"] + meta["groups"]
    if not total:
        QTreeWidgetItem(tree, ["No drawing elements"])
    elif total > len(layers):
        QTreeWidgetItem(tree, [f"Showing the first {len(layers)} of {total:,} elements"])
    insp = shell.inspector
    insp.section("Vector")
    if meta["viewBox"]:
        insp.kv("ViewBox", meta["viewBox"])
    for field in ("groups", "objects", "paths"):
        insp.kv(field.title(), f"{meta[field]:,}")
    window = shell.image_tools.window
    actions = []
    if layers:
        def copy_layer():
            item = tree.currentItem()
            if item and item.text(1):
                fields = [f"{tree.headerItem().text(i)}: {item.text(i)}"
                          for i in range(tree.columnCount()) if item.text(i)]
                window._copy_text("\n".join(fields), "Layer copied")

        tree.setCurrentItem(tree.topLevelItem(0))
        actions.extend([("View Layers", lambda: shell.activate_mode("Layers")),
                        ("Copy Layer", copy_layer)])
    digest = meta.get("digest")
    if layers and isinstance(digest, str) and len(digest) == 64:
        view = shell.image_tools.view
        rect = view.sceneRect()
        veil = view.scene().addRect(rect, QPen(Qt.NoPen), QColor(18, 18, 18, 190))
        artwork = view.scene().addPixmap(QPixmap())
        artwork.setTransformationMode(Qt.SmoothTransformation)
        veil.hide()
        artwork.hide()
        path = shell.image_tools.path
        request = None

        def selection():
            return sorted(item.data(0, Qt.UserRole) for item in tree.selectedItems()
                          if item.data(0, Qt.UserRole) is not None)

        def highlight():
            nonlocal request
            selected = selection()
            if not selected or shell.current_mode != "Layers":
                return
            width = max(1, round(800 * rect.width() / max(rect.width(), rect.height())))

            def frame(payload):
                pix = QPixmap()
                if request is task and pix.loadFromData(payload, "PNG"):
                    artwork.setPixmap(pix)
                    artwork.setTransform(QTransform.fromScale(rect.width() / pix.width(), rect.height() / pix.height()))
                    veil.show()
                    artwork.show()

            def done(ok, error):
                nonlocal request
                if request is task:
                    request = None

            task = request = SandboxJob(window.pool, path, {
                "op": "image_export", "action": "Export PNG", "width": width,
                "layers": selected, "digest": digest,
            }, frame, done, tree)

        timer = QTimer(tree, singleShot=True, interval=100)
        timer.timeout.connect(highlight)

        def cancel():
            nonlocal request
            if request:
                old, request = request, None
                old.cancel()

        def changed(*_):
            timer.stop()
            cancel()
            veil.hide()
            artwork.hide()
            selected = bool(selection())
            for name in ("Copy Artwork", "Export Layers…"):
                if isValid(buttons[name]):
                    buttons[name].setEnabled(selected)
            if selected and shell.current_mode == "Layers":
                timer.start()

        def output(copy):
            if selected := selection():
                tools._save(window, path, "Export PNG", layers=selected, digest=digest, copy=copy)

        actions.extend([("Copy Artwork", lambda: output(True)),
                        ("Export Layers…", lambda: output(False))])
    if meta["viewBox"]:
        actions.append(("Copy ViewBox", lambda: window._copy_text(meta["viewBox"], "ViewBox copied")))
    buttons = insp.file_actions(actions, icons={"View Layers": "layers"})
    if "Copy Artwork" in buttons:
        shell.mode_changed.connect(changed)
        tree.itemSelectionChanged.connect(changed)
        tree.destroyed.connect(cancel)
        changed()
