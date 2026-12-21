"""SVG structure from the jailed metadata probe and its read-only layer view."""


def inspect_svg(source):
    """Worker only. Read element attributes without resolving links or stylesheets."""
    from PySide6.QtCore import QBuffer, QIODevice, QXmlStreamReader

    limit = 4 << 20
    data = source.read(limit + 1)
    if len(data) > limit:
        return {}
    buf = QBuffer()
    buf.setData(data)
    buf.open(QIODevice.ReadOnly)
    reader = QXmlStreamReader(buf)
    reader.setEntityExpansionLimit(0)
    layers = []
    info = {"format": "SVG", "layers": layers, "groups": 0, "objects": 0, "paths": 0}
    elements = {"g", "svg", "a", "switch", "path", "rect", "circle", "ellipse",
                "line", "polygon", "polyline", "image", "text", "use"}
    depth = skip = 0
    while not reader.atEnd():
        token = reader.readNext()
        if token in (reader.TokenType.DTD, reader.TokenType.EntityReference):
            return {}
        if reader.isEndElement():
            if depth == skip:
                skip = 0
            depth -= 1
        if not reader.isStartElement():
            continue
        depth += 1
        if depth > 64:
            return {}
        if skip:
            continue
        tag = reader.name()
        attrs = reader.attributes()
        if depth == 1:
            if tag != "svg":
                return {}
            info["viewBox"] = attrs.value("viewBox")[:100]
            continue
        if tag not in elements:
            skip = depth
            continue
        group = tag in ("g", "svg", "a", "switch")
        info["groups" if group else "objects"] += 1
        if tag == "path":
            info["paths"] += 1
        if len(layers) < 512:
            name = (attrs.value("http://www.inkscape.org/namespaces/inkscape", "label")
                    or attrs.value("aria-label") or attrs.value("id") or ("Group" if group else tag.title()))
            layers.append([depth - 2, name[:100], tag, attrs.value("fill")[:48],
                           attrs.value("stroke")[:48], attrs.value("opacity")[:12]])
    return {} if reader.hasError() else info


def attach(shell, view):
    from PySide6.QtWidgets import QTreeWidget, QTreeWidgetItem

    tree = shell.svg_layers = QTreeWidget(objectName="svgLayers")
    tree.setAccessibleName("SVG Layers")
    tree.setHeaderLabels(["Layer", "Element", "Fill", "Stroke", "Opacity"])
    tree.setUniformRowHeights(True)
    tree.setIndentation(16)
    for i, width in enumerate((150, 82, 90, 90, 80)):
        tree.setColumnWidth(i, width)
    QTreeWidgetItem(tree, ["Layer details unavailable"])
    shell._body.addWidget(tree, 1)
    tree.hide()

    def change(mode):
        tree.setVisible(mode == "Layers")
        view.setVisible(mode == "Image")
        shell.zoom.setVisible(mode == "Image")

    shell.mode_changed.connect(change)


def populate(shell, meta):
    from PySide6.QtGui import QColor, QIcon, QPixmap
    from PySide6.QtWidgets import QTreeWidgetItem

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
    for depth, *fields in layers:
        del parents[depth + 1:]
        row = QTreeWidgetItem(parents[-1], fields)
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
    if meta["viewBox"]:
        actions.append(("Copy ViewBox", lambda: window._copy_text(meta["viewBox"], "ViewBox copied")))
    insp.file_actions(actions, icons={"View Layers": "layers"})
