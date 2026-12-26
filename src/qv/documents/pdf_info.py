"""Lazy PDF inspection. File parsing and OCR run only in the worker."""

import json
from pathlib import Path
from string import Template
import subprocess
import tempfile


def _read(root, *args, limit=500000, failure=""):
    with tempfile.TemporaryFile() as out:
        try:
            subprocess.run(
                args,
                cwd=root,
                stdout=out,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                timeout=8,
                check=True,
                env={"HOME": str(root), "OMP_THREAD_LIMIT": "2", "LANG": "C.UTF-8"},
            )
        except (OSError, subprocess.SubprocessError):
            return failure
        out.seek(0)
        return out.read(limit).decode("utf-8", "replace")


def inspect(fd, limit, page=None):
    from qv.workers.craft import _copy

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src = root / "source.pdf"
        _copy(fd, src)
        if page is not None:
            if not 1 <= page <= limit:
                raise ValueError("Invalid page")
            _read(
                root,
                "/usr/bin/pdftoppm",
                "-singlefile",
                "-f",
                str(page),
                "-scale-to",
                "1900",
                "-png",
                src,
                "scan",
            )
            data = _read(
                root, "/usr/bin/tesseract", "scan.png", "stdout", "-l", "eng", "tsv"
            )
            words = []
            for line in data.splitlines()[1:10001]:
                fields = line.split("\t", 11)
                if len(fields) != 12:
                    continue
                x, y, w, h = map(int, fields[6:10])
                if fields[0] == "1":
                    width, height = w, h
                elif fields[0] == "5" and fields[-1].strip():
                    words.append(
                        [x / width, y / height, w / width, h / height, fields[-1][:200]]
                    )
            return {"words": words}
        reply = {
            "annotations": [],
            "attachments": [],
            "properties": [],
            "fonts": [],
        }
        for line in _read(root, "/usr/bin/pdfinfo", src, limit=8192).splitlines():
            key, _, value = line.partition(":")
            if value.strip():
                reply["properties"].append([key, value.strip()])
        reply["fonts"] = _read(
            root, "/usr/bin/pdffonts", "-l", str(limit), src, limit=32000
        ).splitlines()[2:202]
        reply["text"] = _read(
            root, "/usr/bin/pdftotext", "-l", str(limit), "-layout", src, "-", failure=None
        )
        reply["attachments"] = _read(
            root, "/usr/bin/pdfdetach", "-list", src, limit=16384
        ).splitlines()[1:101]
        try:
            from pypdf import PdfReader

            pdf = PdfReader(src)
            if not reply["attachments"]:
                reply["attachments"] = [
                    str(k)[:256] for k in list(pdf.attachments)[:100]
                ]
            for index in range(min(limit, len(pdf.pages))):
                page = pdf.pages[index]
                for annot in (page.annotations or [])[:100]:
                    obj = annot.get_object()
                    kind = str(obj.get("/Subtype", "")).strip("/")
                    if kind == "Link":
                        continue
                    desc = str(obj.get("/Contents") or obj.get("/T") or "")[:800]
                    if obj.get("/FT") == "/Sig":
                        kind = "Signature Field"
                        desc += " · Unverified"
                    reply["annotations"].append([str(index + 1), kind, desc])
                    if len(reply["annotations"]) >= 500:
                        break
                if len(reply["annotations"]) >= 500:
                    break
        except Exception:
            # Keep Poppler's results if the optional annotation parser fails.
            reply["annotation_error"] = "Annotations unavailable"
        return reply


def attach(window, path, shell, holder, modes):
    from qv.app import window as q
    from qv.desktop import settings_ui, theme
    from qv.preview import action_ui, views
    from PySide6.QtCore import QSize, Qt
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import (
        QListWidget,
        QPlainTextEdit,
        QStackedWidget,
        QTreeWidget,
        QTreeWidgetItem,
        QWidget,
        QHBoxLayout,
        QVBoxLayout,
        QLabel,
        QSpinBox,
        QScrollArea,
    )

    stack = QStackedWidget()
    stack.addWidget(holder)
    shell.set_body(stack)
    grid = QListWidget()
    grid.setObjectName("slideGrid")
    grid.setViewMode(QListWidget.IconMode)
    grid.setMovement(QListWidget.Static)
    grid.setResizeMode(QListWidget.Adjust)
    grid.setIconSize(QSize(144, 186))
    grid.setGridSize(QSize(172, 218))
    for i in range(len(window._pdf_labels)):
        grid.addItem(f"Page {i + 1}")
    stack.addWidget(grid)
    text = None
    if "Text" in modes:
        text = QPlainTextEdit()
        text.setReadOnly(True)
        stack.addWidget(text)
    details = QTreeWidget()
    details.setFrameShape(QTreeWidget.NoFrame)
    details.setIndentation(16)
    details.setHeaderLabels(["Page / Type", "Details"])
    details.setColumnWidth(0, 180)
    details.setWordWrap(True)
    stack.addWidget(details)

    def jump(page):
        shell.activate_mode("Pages")
        window.scroll_to_page(page)

    grid.itemActivated.connect(lambda item: jump(grid.row(item)))
    details.itemActivated.connect(
        lambda item: (
            jump(item.data(0, Qt.UserRole))
            if item.data(0, Qt.UserRole) is not None
            else None
        )
    )

    text_error = "Could not extract text from this PDF."
    group_icons = {
        "Annotations": "circle-alert",
        "Attachments": "files",
        "Fonts": "file-text",
        "Properties": "info",
    }

    def present(data):
        if text is not None:
            content = data.get("text")
            if isinstance(content, str):
                hint = " Try OCR on the selected page." if "OCR" in modes else ""
                text.setPlainText(
                    content.replace("\f", "\n\n").strip() or "No text layer found." + hint
                )
            else:
                text.setPlainText(text_error)
        details.clear()
        bold = details.font()
        bold.setBold(True)
        for label, key in (
            ("Annotations", "annotations"),
            ("Attachments", "attachments"),
            ("Fonts", "fonts"),
            ("Properties", "properties"),
        ):
            rows = data.get(key, [])
            head = QTreeWidgetItem(details, [label, str(len(rows))])
            head.setIcon(0, theme.icon(group_icons[label], window.theme["text_soft"]))
            head.setFont(0, bold)
            head.setBackground(0, QColor(window.theme["surface_alt"]))
            head.setBackground(1, QColor(window.theme["surface_alt"]))
            for row in rows:
                if key == "annotations":
                    item = QTreeWidgetItem(head, [f"{row[0]} · {row[1]}", row[2]])
                    item.setData(0, Qt.UserRole, int(row[0]) - 1)
                    tint = window.theme["warn" if "Signature" in row[1] else "accent"]
                    item.setForeground(0, QColor(theme.readable(tint, window.theme)))
                elif key == "properties":
                    QTreeWidgetItem(head, row)
                else:
                    QTreeWidgetItem(head, ["", row])
            head.setExpanded(True)
        if data.get("annotation_error"):
            QTreeWidgetItem(details, ["Annotations", data["annotation_error"]])

    jobs = shell.pdf_jobs = {}

    def reset_ocr():
        if "ocr" in jobs:
            jobs.pop("ocr").cancel()
        transcript.clear()
        copy_text.setEnabled(False)
        scan.hide()
        if previous := scan.takeWidget():
            previous.deleteLater()

    def request(page=None):
        kind = "document" if page is None else "ocr"
        if page is not None:
            reset_ocr()
        elif kind in jobs:
            jobs.pop(kind).cancel()
        frames = []

        def done(ok, error):
            if window._shell is not shell or jobs.get(kind) is not task:
                return
            del jobs[kind]
            try:
                if not ok or not frames:
                    raise ValueError
                data = json.loads(frames[0])
                if not isinstance(data, dict):
                    raise ValueError
                if page is None:
                    present(data)
                else:
                    overlay(data["words"], page)
            except (ValueError, TypeError, KeyError, IndexError, RecursionError):
                if page is None and text is not None:
                    text.setPlainText(text_error)
                shell.banner.show_message(
                    "Could not read this page or document.", "warn"
                )

        job = dict(op="pdf_details", limit=q.PDF_MAX_PAGES, page=page)
        task = jobs[kind] = q.SandboxJob(
            window.pool, path, job, frames.append, done, window
        )

    def overlay(words, page):
        pix = window._pdf_labels[page - 1].pixmap()
        if not words or not pix or pix.isNull():
            shell.banner.show_message(
                "No text detected. Check that the page and OCR language are available.",
                "warn",
            )
            return
        canvas = QLabel()
        views.set_theme_style(canvas, Template("""
            QLabel { color: transparent; background: transparent;
                selection-color: $on_active; selection-background-color: $active; }
        """), window.theme)
        pix = pix.scaledToWidth(max(500, stack.width() - 40), Qt.SmoothTransformation)
        pix.setDevicePixelRatio(1)
        canvas.setPixmap(pix)
        canvas.setFixedSize(pix.size())
        for x, y, w, h, word in words[:3000]:
            label = QLabel(canvas)
            label.setTextFormat(Qt.PlainText)
            label.setText(word)
            label.setGeometry(
                round(x * pix.width()),
                round(y * pix.height()),
                round(w * pix.width()) + 2,
                round(h * pix.height()) + 2,
            )
            font = label.font()
            font.setPixelSize(max(6, label.height() - 2))
            label.setFont(font)
            label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        scan.setWidget(canvas)
        canvas.setAutoFillBackground(False)
        scan.show()
        recognized = " ".join(r[-1] for r in words)
        transcript.setPlainText(recognized)
        if copy_text is not None:
            copy_text.setEnabled(bool(recognized.strip()))

    copy_text = None
    if "OCR" in modes:
        panel = QWidget()
        views.set_theme_style(panel, Template(settings_ui.BUTTON_STYLE), window.theme)
        layout = QVBoxLayout(panel)
        controls = QHBoxLayout()
        number = QSpinBox()
        number.setRange(1, max(1, len(window._pdf_labels)))
        number.setAccessibleName("Page")
        process = action_ui.FramedButton("Read Page", radius=6)
        process.setObjectName("openBtn")
        process.setProperty("variant", "default")
        process.setIcon(theme.icon("scan-search", window.theme["on_active"]))
        process.clicked.connect(lambda: request(number.value()))
        copy_text = action_ui.FramedButton("Copy Text", radius=6)
        copy_text.setProperty("variant", "outline")
        copy_text.setIcon(theme.icon("clipboard-copy", window.theme["text"]))
        copy_text.setEnabled(False)
        copy_text.clicked.connect(lambda: window._copy_text(transcript.toPlainText(), "Text copied"))
        controls.addWidget(QLabel("Page"))
        controls.addWidget(number)
        controls.addWidget(process)
        controls.addWidget(copy_text)
        controls.addStretch()
        layout.addLayout(controls)
        scan = QScrollArea(objectName="ocrScan")
        scan.setFrameShape(QScrollArea.NoFrame)
        scan.viewport().setAutoFillBackground(False)
        scan.hide()
        layout.addWidget(scan, 3)
        transcript = QPlainTextEdit()
        transcript.setReadOnly(True)
        transcript.setPlaceholderText("Choose Read Page to recognise and select text.")
        number.valueChanged.connect(reset_ocr)
        layout.addWidget(transcript, 1)
        stack.addWidget(panel)

    def switch(mode):
        window.close_find()
        stack.setCurrentIndex(modes.index(mode))
        if (
            mode in ("Text", "Details")
            and not details.topLevelItemCount()
            and "document" not in jobs
        ):
            if text is not None:
                text.setPlainText("Reading document…")
            request()

    shell.mode_changed.connect(switch)
