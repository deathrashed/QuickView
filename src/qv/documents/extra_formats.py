"""File-specific preview presentation and public entry points."""

import json
import os
from pathlib import Path

if __name__ == "__main__":
    # repository_command runs this file with python -I, without qv on sys.path.
    import runpy

    runpy.run_path(
        str(Path(__file__).with_name("extra_readers.py")), run_name="__main__"
    )
else:
    from qv.documents.extra_readers import (
        DISK_IMAGES as DISK_IMAGES,
        FONTS,
        MIB,
        PACKAGES as PACKAGES,
        PALETTES as PALETTES,
        PROJECT_DIRS as PROJECT_DIRS,
        SQLITE as SQLITE,
        _kind,
        _read,
        decode as decode,
        detect as detect,
        is_environment as is_environment,
    )


def _summary(doc, options):
    """Summarise the worker sample without copying free text into the sidebar."""
    kind = doc["kind"]
    rows = doc.get("rows", [])
    if kind == "Notebook":
        cells = [cell[0] for cell in doc["cells"][:200]]
        return {
            "Cells": len(cells),
            **{name.title(): cells.count(name) for name in ("code", "markdown", "raw") if name in cells},
            "Executed": sum(type(n) is int for n in doc.get("executions", [])[:200]),
            "Figures": len(doc.get("figures", [])),
        }
    if kind in ("Palette", "Gradient"):
        colours = [colour for colour, _ in doc["swatches"][:512]]
        counts = {"Colours": len(colours)} if kind == "Palette" else {
            "Stops": len(colours), "Segments": len(colours) // 2,
        }
        return {**counts, "Unique Colours": len(set(colours))}
    if kind == "Font":
        return {"Families": len(doc["families"]), "Variable Axes": len(doc.get("axes", {}))}
    if kind == "Web Archive":
        return {"Resources": len(rows), "Preview Images": len(doc.get("images", []))}
    if kind == "Patch":
        changed = [row for row in rows if row[0] or row[2]]
        return {
            "Files": len(rows) - len(changed),
            "Added": sum(bool(r[2]) and (not r[0] or r[1] != r[3]) for r in changed),
            "Removed": sum(bool(r[0]) and (not r[2] or r[1] != r[3]) for r in changed),
        }
    if kind == "Crash Report":
        frames = sum(k == "Frame" or k.isdecimal() for k, _ in rows)
        return {"Fields": len(rows) - frames, "Stack Frames": frames}
    if kind in ("3D Model", "Point Cloud"):
        return {}  # The mesh inspector already shows all model statistics.
    if kind == "Gettext":
        return {"Rows": len(rows)}  # Translation progress and status have their own sections.

    facts = {}
    if pages := doc.get("pages"):
        facts["Page"] = f"{options.get('page', 0) + 1:,} of {pages:,}"
    if kind in ("Graphviz", "PlantUML", "TextPack", "TextBundle", "LaTeX", "reStructuredText"):
        source = doc.get("source", "")[:240000]
        facts["Source Lines"] = source.count("\n") + int(bool(source) and not source.endswith("\n"))
        facts["Characters"] = len(source)
    for key, value in doc.get("stats", [])[:8]:
        if type(value) not in (int, str) or len(str(value)) > 40:
            continue
        if key in ("Objects", "Pages", "Shapes", "Parts", "Lines", "Playlists", "Assets",
                   "Members", "Measures", "Tracks", "Sample Blocks", "Trackers", "Piece Bytes",
                   "Files", "Zoom") and (str(value).isdecimal() or value == "1,000+"):
            facts[key] = value
        elif key in ("Rate", "Frame Rate", "Grid", "Dimensions", "Version",
                     "Compression", "Mode", "Dates") and "<" not in str(value):
            facts[key] = value
    return facts or ({"Rows on Page" if "has_next" in doc else "Rows": len(rows)} if "rows" in doc else {"Format": kind})


def _present(window, path, shell, doc, options):
    from qv.documents import binary_headers, template_packages, template_tables
    from qv.preview import cards, facets
    from qv.preview.extra_widgets import body
    from qv.preview.views import SectionTabs

    if doc["kind"] == "SQLite":
        options = dict(options, table=doc["table"])

    def reload(**updates):
        show(window, path, **{**options, **updates})

    shell.bar.set_stats([("Format", doc["kind"]), *doc.get("stats", [])])
    if doc["kind"] == "Repository":
        from qv.documents.project_view import git_icon
        shell.bar._icon.setPixmap(git_icon().pixmap(22))
    shell.inspector.clear()
    grouped = doc["kind"] in facets.KINDS and doc.get("rows")
    binary = doc["kind"] in binary_headers.KINDS.values()
    properties = binary or doc["kind"] in template_packages.KINDS.values()
    records = doc["kind"] in template_tables.KINDS.values()
    if not grouped:
        shell.inspector.section(doc["kind"] if properties or records or doc["kind"] == "Text Clipping" else "Details")
    for key, value in doc.get("font_info", []):
        shell.inspector.kv(key, value)
    if doc["kind"] == "Repository" and "changes" in doc:
        shell.inspector.kv("Contributors", str(doc["contributors"]))
        shell.inspector.kv("Branches", str(len(doc["branches"])))
    elif doc["kind"] in ("GPX", "KML", "KMZ", "TCX", "WKT", "GeoPackage"):
        from qv.preview.visuals import map_details

        if doc["kind"] == "GPX":
            cards.route(window, shell.inspector, doc["rows"])
            map_details(shell.inspector, {**doc, "rows": [r for r in doc["rows"] if r[0] not in ("Distance", "Points")]},
                        options.get("layer", 0))
        else:
            map_details(shell.inspector, doc, options.get("layer", 0))
    elif properties:
        for key, value in doc["rows"][:8]:
            shell.inspector.kv(key, value)
        shell.inspector.file_actions([("Copy Details", lambda: window._copy_text(
            "\n".join(f"{k}: {v}" for k, v in doc["rows"]), "Details copied"))])
    elif records or doc["kind"] == "Text Clipping":
        for key, value in doc["stats"]:
            shell.inspector.kv(key, f"{value:,}")
        if doc["kind"] == "XLIFF":
            from qv.preview.data_views import progress

            stats = dict(doc["stats"])
            shell.inspector._add(progress("Translated", stats["Translated"], stats["Units"]))
        if records and not doc["rows"]:
            shell.inspector.note("No entries in this preview.")
    elif not grouped:
        for key, value in _summary(doc, options).items():
            shell.inspector.kv(key, value)
        if doc["kind"] == "Patch":
            cards.patch(window, shell.inspector, doc.get("rows", []))
    from qv.app.window import SETTINGS

    repository = (
        doc["kind"] == "Repository"
        and "changes" in doc
        and SETTINGS["project_preview"] == SETTINGS["enhanced_previews"] == "on"
    )
    if doc["kind"] == "AppImage":
        from qv.preview.launch import appimage

        tabs = SectionTabs(window.theme, overflow_only=True)
        tabs.addTab(appimage(window, shell, path, doc), "Overview")
        if doc.get("rows"):
            tabs.addTab(body(window, shell, doc, options, reload), "Contents")
        shell.set_body(tabs)
    elif doc["kind"] in ("RPM", "Debian", "Flatpak") and Path(path).suffix.lower() != ".flatpakrepo":
        from qv.preview.launch import package
        shell.set_body(package(window, shell, path, doc))
    elif doc["kind"] == "Text Clipping":
        from PySide6.QtWidgets import QPlainTextEdit

        text = QPlainTextEdit(doc["source"])
        text.setReadOnly(True)
        text.document().setDocumentMargin(20)
        shell.set_body(text)
        shell.inspector.file_actions([("Copy Excerpt" if doc.get("notice") else "Copy Text",
                                       lambda: window._copy_text(doc["source"], "Text copied"))])
    elif properties and not (doc.get("source") or doc.get("image_b64")):
        from qv.preview.launch import overview
        from qv.preview.properties import sample

        page = overview(shell, window._file_icon(path), doc["kind"], Path(path).name, dict(doc["rows"]))
        if binary and (data := sample(path)):
            from PySide6.QtGui import QFontDatabase
            from PySide6.QtWidgets import QPlainTextEdit, QStackedWidget
            views_stack = QStackedWidget()
            views_stack.addWidget(page)
            hex_view = QPlainTextEdit(window._hex_text(data))
            hex_view.setReadOnly(True)
            hex_view.setLineWrapMode(QPlainTextEdit.NoWrap)
            hex_view.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
            views_stack.addWidget(hex_view)
            shell.mode_changed.connect(lambda mode: views_stack.setCurrentIndex(mode == "Hex"))
            views_stack.setCurrentIndex(shell.current_mode == "Hex")
            window._byte_sample(shell, data)
            page = views_stack
        elif doc.get("resources"):
            tabs = SectionTabs(window.theme, overflow_only=True)
            tabs.addTab(page, "Overview")
            page = tabs
        shell.set_body(page)
    elif repository:
        from qv.documents.project_view import overview

        shell.set_body(overview(window, shell, doc))
    else:
        if any(key in doc for key in ("image_b64", "schema", "source")):
            from qv.preview.extra_widgets import document_view

            shell.set_body(document_view(window, shell, doc, options, reload))
        else:
            page = body(window, shell, doc, options, reload)
            if records:
                from qv.preview import record_pages

                page = record_pages.attach(window, shell, doc, page)
            shell.set_body(page)
    if doc.get("resources") and properties and not binary:
        from qv.preview import package_resources

        shell.body().addTab(package_resources.page(window, shell, path, doc), "Resources")
    shell.extra_doc = {k: doc[k] for k in ("kind", "family", "digest") if k in doc}
    shell.extra_options = options
    window._path_actions(shell.inspector, path)
    if repository and "branch" in doc:
        from qv.documents import git_actions

        git_actions.attach(window, shell, path, doc)
    if doc.get("notice"):
        shell.banner.show_message(doc["notice"])


def show(window, path, **options):
    from qv.documents import binary_headers, template_packages

    window.clear_content()
    mime = window.mime_db.mimeTypeForFile(path).name()
    job = dict(
        op="extra",
        name=os.path.basename(path),
        mime=mime,
        ink=window.theme["text"],
        **options,
    )
    kind = _kind(job["name"], mime)
    modes = ("Overview", "Hex") if kind in binary_headers.KINDS.values() else ()
    if kind == "Environment":
        modes = ("Environment", "Source")
    shell = window._make_shell(window._file_icon(path), modes)
    if kind == "Environment":
        shell.set_mode_enabled("Source", False)
    if kind in ("SQLite", "Parquet"):
        from qv.app.window import SETTINGS

        job["page_size"] = SETTINGS["data_page_size"]
    elif kind in ("GPX", "KML", "KMZ", "TCX", "WKT", "GeoPackage"):
        from qv.app.window import SETTINGS

        job["route_colours"] = SETTINGS["route_colours"]
    shell.bar.set_stats([("Format", kind)])
    shell.status.set_parts(["Loading…"])

    def frame(data):
        if len(data) > 24 * MIB:
            return
        try:
            doc = json.loads(data)
            if not isinstance(doc, dict) or doc.get("kind") != kind:
                return
            if kind in template_packages.KINDS.values() and doc.get("resources"):
                from qv.preview import package_resources

                package_resources.validate(doc["resources"])
            if not all(
                isinstance(doc.get(k, []), list) and len(doc.get(k, [])) <= limit
                for k, limit in (
                    ("rows", 2000 if kind == "Gettext" else 1000),
                    ("headers", 128 if kind == "DBF" else 40),
                    ("schema", 1000),
                    ("stats", 40),
                )
            ):
                return
            if not isinstance(doc.get("source", ""), str) or not isinstance(
                doc.get("pages", 0), int
            ):
                return
            if len(doc.get("triangles", [])) > 4000 or len(doc.get("cells", [])) > 200:
                return
            shell.status.set_parts([])
            _present(window, path, shell, doc, options)
        except (
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            RecursionError,
            OverflowError,
        ):
            return  # A malformed frame follows the ordinary failure path in done().

    def done(ok, error):
        from qv.documents import binary_headers, template_tables

        if not hasattr(shell, "extra_doc"):
            if kind == "AppImage":
                shell.status.set_parts([])
                _present(window, path, shell, {"kind": kind, "rows": [],
                         "notice": "Could not read the embedded AppImage contents."}, options)
            elif kind == "TextBundle":
                window.clear_content()
                window.current_kind = "folder"
                window.show_folder(path)
            elif kind in binary_headers.KINDS.values() or kind in ("DBF", "Text Clipping"):
                window.clear_content()
                window.current_kind = "other"
                window.show_fallback(path, mime)
            elif kind in (
                "XLIFF",
                "Comic",
                "KMZ",
                "TextPack",
                "Sketch",
                "Procreate",
                "DWF",
                "DWFx",
            ) or (kind in template_packages.KINDS.values() and kind not in template_packages.FLAT.values()):
                window.clear_content()
                window.current_kind = "archive"
                window.show_archive(path, mime)
            elif kind in (
                "Notebook",
                "Lockfile",
                "BibTeX",
                "Gettext",
                "Compose",
                "Graphviz",
                "PlantUML",
                "WKT",
                "GPX",
                "KML",
                "TCX",
                "Patch",
                "Crash Report",
                "LaTeX",
                "reStructuredText",
            ) or kind in template_packages.FLAT.values() or kind in template_tables.KINDS.values():
                window.clear_content()
                window.show_text(
                    path, warning=("Could not read this document.", "Showing source")
                )
            else:
                shell.status.set_parts([])
                message = f"Could not preview this {kind} file."
                if kind in ("GeoPackage", "MBTiles"):
                    message = "Expected raster tiles or WGS 84 / Web Mercator features in a map up to 64 MiB. Vector layers require Shapely."
                if kind == "Point Cloud":
                    message = "Point cloud previews require laspy and, for LAZ, lazrs."
                if kind == "DjVu" and not os.access("/usr/bin/ddjvu", os.X_OK):
                    message = "Install DjVuLibre for DjVu previews."
                if kind == "3D Model" and Path(path).suffix.lower() not in (
                    ".obj",
                    ".stl",
                ):
                    message = (
                        "Could not load this mesh. Use a self-contained model."
                        if os.access("/usr/bin/assimp", os.X_OK)
                        else "Install Assimp for this 3D format."
                    )
                shell.banner.show_message(message, "warn")
                window._path_actions(shell.inspector, path)

    window.render_request.start(path, job, frame, done)


def install_font(path, digest, directory):
    from hashlib import sha256

    path = Path(path)
    with path.open("rb") as src:
        data = _read(src.fileno(), 32 * MIB)
    if sha256(data).hexdigest() != digest or path.suffix.lower() not in FONTS:
        raise ValueError("The file changed. Reopen the preview first.")
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / path.name).open("xb") as out:
        out.write(data)


def _confirm_install(window, path, digest):
    from PySide6.QtCore import QStandardPaths
    from PySide6.QtWidgets import QMessageBox

    directory = (
        Path(QStandardPaths.writableLocation(QStandardPaths.GenericDataLocation))
        / "fonts"
    )
    if (
        QMessageBox.question(
            window, "Install Font", "Install this font for your account?"
        )
        != QMessageBox.Yes
    ):
        return
    try:
        install_font(path, digest, directory)
    except FileExistsError:
        window.notify("A font with this filename already exists", "followup")
    except (OSError, ValueError):
        window.notify("Could not install the font", "failure")
    else:
        window.notify("Font installed")


def actions(window, path):
    shell = window._shell
    doc = getattr(shell, "extra_doc", {})
    kind = doc.get("kind")
    if kind == "Repository":
        return [("Show Folder", lambda: window.show_file(path))]
    if window.current_kind == "folder" and _repository_root(path):
        return [("Repository", lambda: _show_repository(window, path))]
    if kind == "Font":

        def characters():
            show(
                window, path, **{**shell.extra_options, "characters": True, "start": 0}
            )

        buttons = [
            ("Copy Name", lambda: window._copy_text(doc["family"], "Name copied")),
            ("View Characters", characters),
        ]
        if path not in window._member_of:
            buttons.append(
                ("Install Font", lambda: _confirm_install(window, path, doc["digest"]))
            )
        return buttons
    if kind in ("Palette", "Gradient"):

        def copy():
            from PySide6.QtCore import Qt
            from PySide6.QtWidgets import QListWidget

            item = shell.body().findChild(QListWidget).currentItem()
            if item:
                window._copy_text(item.data(Qt.UserRole), "Colour copied")

        return [("Copy Colour", copy)]
    return []


def _repository_root(path):
    git = Path(path) / ".git"
    config = git / "config"
    return (
        git.is_dir()
        and not git.is_symlink()
        and config.is_file()
        and not config.is_symlink()
    )


def repository_command(path, member=None):
    from qv.app import window as q

    bwrap = q.find_bwrap()
    if member is not None and (
        not member or Path(member).is_absolute() or ".." in Path(member).parts
    ):
        raise ValueError("Invalid repository path.")
    if not bwrap or not _repository_root(path):
        raise ValueError("Repository preview unavailable.")
    # Git can invoke programs from local config. Replace it with empty stdin
    # in the jail and expose only a read-only view of this repository.
    return q.sandbox_flags(bwrap) + [
        "--ro-bind",
        os.path.abspath(path),
        "/work",
        "--ro-bind-data",
        "0",
        "/work/.git/config",
        "--chdir",
        "/work",
        "--setenv",
        "GIT_CONFIG_NOSYSTEM",
        "1",
        "--setenv",
        "GIT_OPTIONAL_LOCKS",
        "0",
        "--",
        "/usr/bin/python3",
        "-I",
        os.path.abspath(__file__),
        "--repository",
        *([member] if member else []),
    ]


def repository_toggle(window, shell, path, active=False):
    from PySide6.QtGui import QKeySequence, QShortcut

    from qv.app.window import SETTINGS
    from qv.desktop import config
    from qv.documents.project_view import git_icon

    key = config.secondary_key(SETTINGS, "Ctrl+Shift+G")
    label = "Show Folder" if active else "Show Git Repository"
    button = shell.bar.add_button("Git", f"{label} ({key})" if key else label, checkable=True)
    button.setIcon(git_icon())
    button.setFixedWidth(max(58, button.sizeHint().width()))
    button.setChecked(active)

    def toggle():
        button.setChecked(active)
        if window._shell is not shell:
            return
        window._lock_panel_size = True
        if active:
            window.show_file(path)
        else:
            _show_repository(window, path)

    button.clicked.connect(toggle)
    if key:
        QShortcut(QKeySequence(key), shell, activated=button.click)


def _show_repository(window, path):
    from PySide6.QtCore import QProcess, QTimer

    try:
        command = repository_command(path)
    except ValueError as error:
        window.notify(str(error), "error")
        return
    if window._folder_view is not None:
        window._folder_select = window._folder_item_path(window._folder_view.currentItem())
    window.clear_content()
    from qv.documents.project_view import git_icon

    shell = window._make_shell(git_icon())
    repository_toggle(window, shell, path, active=True)
    shell.status.set_parts(["Reading repository…"])
    process = QProcess(shell)
    process.setStandardInputFile(QProcess.nullDevice())

    def finished(*_):
        from shiboken6 import isValid

        if (
            not isValid(process)
            or window._shell is not shell
            or hasattr(shell, "extra_doc")
        ):
            return
        shell.status.set_parts([])
        try:
            doc = json.loads(bytes(process.readAllStandardOutput()))
        except ValueError:
            doc = {
                "kind": "Repository",
                "headers": ["Changes"],
                "rows": [],
                "notice": "Could not read this repository.",
            }
        _present(window, path, shell, doc, {})

    process.finished.connect(finished)
    process.errorOccurred.connect(finished)
    process.start(command[0], command[1:])
    QTimer.singleShot(8000, process, process.kill)
