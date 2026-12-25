"""SVG worker boundaries and preview controls."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QPushButton

from qv.app import window as q
from tests.support.qt import Job, app


SVG = b"""<svg xmlns="http://www.w3.org/2000/svg"
 xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape"
 width="60" height="30" viewBox="0 0 60 30">
 <defs><path id="guide"/></defs>
 <g id="layer1" inkscape:label="Sky"><rect width="60" height="30" fill="#ff0000"/>
 <g id="cloud"><path id="curve" stroke="blue" d="M0 0L1 2"/></g></g>
</svg>"""


def source(data):
    buf = QBuffer()
    buf.setData(data)
    buf.open(QIODevice.ReadOnly)
    return buf


class Vector(unittest.TestCase):
    def test_selected_layers_preserve_transforms_and_shared_resources(self):
        from qv.images.vector import inspect_svg

        svg = b'''<svg xmlns="http://www.w3.org/2000/svg" width="60" height="30">
        <defs><linearGradient id="paint"><stop stop-color="red"/></linearGradient></defs>
        <g transform="translate(5 1)" fill="url(#paint)">
        <rect width="10" height="10"/>
        <rect x="20" width="10" height="10" fill="blue"/>
        </g>
        <rect x="40" width="10" height="10" fill="green"/>
        </svg>'''
        meta = inspect_svg(source(svg))
        job = {"action": "Export PNG", "layers": [1, 3], "digest": meta.get("digest")}
        image = QImage.fromData(q.image_tools.export(source(svg), job))
        self.assertEqual(image.pixelColor(8, 4).name(), "#ff0000")
        self.assertEqual(image.pixelColor(28, 4).alpha(), 0)
        self.assertEqual(image.pixelColor(45, 4).name(), "#008000")
        with self.assertRaises(ValueError):
            q.image_tools.export(source(svg), {**job, "digest": "changed"})

    def test_export_from_intrinsic_dimensions(self):
        for w, h, width, expected in ((3, 2, 4, (4, 3)), (200, 3, 32, (32, 1)),
                                      (200, 3, None, (200, 3))):
            with self.subTest(width=width):
                svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}"/>'.encode()
                job = {"action": "Export PNG"}
                if width:
                    job["width"] = width
                image = QImage.fromData(q.image_tools.export(source(svg), job))
                self.assertEqual((image.width(), image.height()), expected)

    def test_oversized_vector_rejected_before_rasterisation(self):
        for job in ({"action": "Export PNG", "width": 7000}, {"action": "Export JPEG"}):
            svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="8000" height="8000"/>'
            with self.subTest(job=job), patch("PySide6.QtGui.QImageReader.read",
                                               side_effect=AssertionError("unexpected decode")):
                with self.assertRaisesRegex(ValueError, "40 megapixels"):
                    q.image_tools.export(source(svg), job)

    def test_thumbnail_keeps_one_pixel_on_the_short_axis(self):
        from qv.images.decode import decode_image
        for w, h, expected in ((200, 3, (32, 1)), (3, 200, (1, 32))):
            with self.subTest(width=w):
                svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}"/>'.encode()
                image, _ = decode_image(source(svg), 32, 32)
                self.assertEqual((image.width(), image.height()), expected)

    def test_worker_bounds_and_ignores_links(self):
        from qv.images.vector import inspect_svg

        for data in (b'<svg>', b'<note/>', b'<!DOCTYPE svg><svg/>',
                     b'<svg>' + b' ' * (4 << 20) + b'</svg>',
                     b'<svg>' + b'<g>' * 80 + b'</g>' * 80 + b'</svg>'):
            with self.subTest(data=data[:20]):
                self.assertEqual(inspect_svg(source(data)), {})
        data = b'<svg><image href="https://example.invalid"/>' + b'<path/>' * 900 + b'</svg>'
        info = inspect_svg(source(data))
        self.assertEqual(len(info["layers"]), 512)
        self.assertEqual(info["objects"], 901)
        self.assertNotIn("example.invalid", str(info))

    def test_layers_and_sized_export_from_preview(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(q, "SandboxJob", Job):
            path = Path(folder) / "test.svg"
            path.write_bytes(SVG)
            w = q.QuickView()
            self.addCleanup(w.deleteLater)
            self.addCleanup(w.dismiss)
            w.show_files([str(path)])
            w._display_image(str(path), q.QPixmap(60, 30), "60×30")
            shell = w._shell
            self.assertIn("Layers", shell.available_modes)
            self.assertTrue(w._probe_job.request["vector"])
            w._probe_job.frame(b'{"layers":[[999, null]]}')
            self.assertEqual(shell.svg_layers.topLevelItem(0).text(0), "Layer details unavailable")
            from qv.images.vector import inspect_svg
            w._probe_job.frame(json.dumps(inspect_svg(source(SVG))).encode())
            app.processEvents()
            self.assertIn("0 0 60 30", [v.accessibleName() for v in shell.inspector.findChildren(q.QLabel)])
            shell.activate_mode("Layers")
            self.assertFalse(shell.image_tools.view.isHidden())
            tree = shell.findChild(q.QTreeWidget, "svgLayers")
            self.assertFalse(tree.isHidden())
            self.assertEqual(tree.topLevelItemCount(), 1)
            group = tree.topLevelItem(0)
            self.assertEqual(group.text(0), "Sky")
            self.assertEqual(group.child(0).text(2), "#ff0000")
            swatch = group.child(0).icon(2).pixmap(12).toImage()
            self.assertFalse(swatch.isNull())
            self.assertEqual(swatch.pixelColor(5, 5).name(), "#ff0000")
            self.assertTrue(group.icon(2).isNull())
            self.assertEqual(group.child(1).child(0).text(0), "curve")
            shell.activate_mode("Image")
            self.assertTrue(tree.isHidden())
            self.assertFalse(shell.body().isHidden())
            export = next(b for b in shell.bar.findChildren(QPushButton) if b.text() == "Export")
            choices = {a.text(): a for a in export.menu().actions()}
            self.assertIn("Export PNG", choices)
            with patch("qv.images.tools.QInputDialog.getInt", return_value=(180, True)):
                choices["Export JPEG"].trigger()
            job = w._action_job.request
            self.assertEqual(job["op"], "image_export")
            self.assertEqual(job["action"], "Export JPEG")
            image = QImage.fromData(q.image_tools.export(source(SVG), job), "JPEG")
            self.assertEqual((image.width(), image.height()), (180, 90))
            self.assertGreater(image.pixelColor(60, 45).red(), 245)
