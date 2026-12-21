import unittest

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest

from tests.images.test_image_tools import encoded, export
from tests.support.qt import app


class Adjust(unittest.TestCase):
    def test_save_edits_to_copy(self):
        data = encoded()
        image = QImage.fromData(
            export(
                data, action="Edit", edits={"crop": [0.5, 0, 1, 1], "saturation": -100}
            )
        )
        self.assertEqual(image.size().toTuple(), (6, 6))
        pixel = image.pixelColor(0, 0)
        self.assertEqual(pixel.red(), pixel.green())
        self.assertEqual(QImage.fromData(data).pixelColor(0, 0), QColor("blue"))

    def test_border_connected_only_and_vibrance(self):
        from qv.images.adjust import render

        image = QImage(12, 12, QImage.Format_RGBA8888)
        image.fill(Qt.white)
        for i in range(2, 10):
            for j in range(2, 10):
                image.setPixelColor(i, j, QColor("#a17873"))
        image.setPixelColor(4, 4, QColor("white"))
        result = render(image, {"remove": True, "tolerance": 3, "vibrance": 65})
        self.assertEqual(result.pixelColor(0, 0).alpha(), 0)
        self.assertEqual(result.pixelColor(4, 4).alpha(), 255)
        self.assertGreater(
            result.pixelColor(7, 7).saturation(), image.pixelColor(7, 7).saturation()
        )

    def test_drag_crop_draw_and_undo(self):
        from qv.app.window import QuickView
        from qv.images.adjust import Editor, render

        w = QuickView()
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.pool.shutdown)
        image = QImage(400, 300, QImage.Format_RGB32)
        image.fill(Qt.white)
        dlg = Editor(w, image)
        self.addCleanup(dlg.deleteLater)
        self.addCleanup(dlg.canvas.deleteLater)
        dlg.canvas.show()
        dlg.show()
        app.processEvents()
        c = dlg.canvas
        start = c.rect().center()
        end = start + QPoint(70, 55)
        for tool in ("Crop", "Pen"):
            dlg.tool.setCurrentText(tool)
            QTest.mousePress(c, Qt.LeftButton, pos=start)
            QTest.mouseMove(c, end)
            QTest.mouseRelease(c, Qt.LeftButton, pos=end)
        changed = render(image, dlg.edits)
        self.assertLess(changed.width(), 200)
        self.assertNotEqual(changed.pixelColor(1, 1), QColor("white"))
        dlg.undo.click()
        self.assertEqual(render(image, dlg.edits).pixelColor(1, 1), QColor("white"))
        dlg.undo.click()
        self.assertEqual(render(image, dlg.edits).size(), image.size())

    def test_before_after_scrubs_the_canvas_without_editing_the_image(self):
        from PySide6.QtWidgets import QCheckBox

        from qv.app.window import QuickView
        from qv.images.adjust import Editor, render

        w = QuickView()
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.pool.shutdown)
        image = QImage(400, 300, QImage.Format_RGB32)
        image.fill(Qt.white)
        editor = Editor(w, image)
        canvas = editor.canvas
        self.addCleanup(editor.deleteLater)
        self.addCleanup(canvas.deleteLater)
        canvas.resize(image.size())
        canvas.show()
        editor.sliders["brightness"].setValue(-100)
        editor.refresh()
        compare = next(b for b in editor.findChildren(QCheckBox) if b.accessibleName() == "Before & After")
        compare.click()
        checked = compare.grab().toImage()
        self.assertIn(QColor(w.theme["active"]).rgba(),
                      {checked.pixel(x, y) for x in range(checked.width()) for y in range(checked.height())})

        def pixel(x):
            captured = canvas.grab().toImage()
            return captured.pixelColor(round(x * captured.devicePixelRatio()), captured.height() // 3)

        self.assertEqual(pixel(100), QColor("white"))
        self.assertEqual(pixel(250), QColor("black"))
        QTest.mousePress(canvas, Qt.LeftButton, pos=QPoint(200, 150))
        QTest.mouseMove(canvas, QPoint(300, 150))
        QTest.mouseRelease(canvas, Qt.LeftButton, pos=QPoint(300, 150))
        self.assertEqual(pixel(250), QColor("white"))
        QTest.keyClick(canvas, Qt.Key_Home)
        self.assertEqual(pixel(100), QColor("black"))
        QTest.keyClick(canvas, Qt.Key_Right)
        self.assertEqual(pixel(5), QColor("white"))
        self.assertFalse(editor.undo.isEnabled())
        self.assertEqual(render(image, editor.edits), render(image, {"brightness": -100}))
        compare.click()
        self.assertEqual(pixel(100), QColor("black"))

    def test_button_opens_editor_and_submits_copy(self):
        from unittest.mock import patch

        from PySide6.QtGui import QPixmap
        from PySide6.QtWidgets import QPushButton

        from qv.app import window as q
        from tests.support.qt import Job

        w = q.QuickView()
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.pool.shutdown)
        self.addCleanup(w.dismiss)
        w.current_kind = "image"
        path = w.current_path = str(__file__)
        with (
            patch.object(q, "SandboxJob", Job),
        ):
            w._display_image(
                path, QPixmap.fromImage(QImage.fromData(encoded())), "12×6"
            )
            btn = next(
                b
                for b in w._shell.bar.findChildren(QPushButton)
                if b.text() == "Edit Image"
            )
            btn.click()
            editor = w._shell._side
            editor.remove.setChecked(True)
            editor.sliders["tolerance"].setValue(23)
            self.assertIn("23%", editor.hint.text())
            editor.remove.setChecked(False)
            self.assertNotIn("23%", editor.hint.text())
            self.assertTrue(w._shell.isAncestorOf(editor))
            self.assertIs(editor.canvas.parentWidget(), w._shell)
            next(
                b for b in editor.findChildren(QPushButton) if b.text() == "Save Copy"
            ).click()
            self.assertIs(w._shell._side, w._shell.inspector)
            self.assertEqual(w._action_job.request["action"], "Edit")
            self.assertIn("edits", w._action_job.request)
            w._shell.activate_mode("Histogram")
            self.assertTrue(
                w._shell.findChild(q.QWidget, "histogram").hasMouseTracking()
            )

    def test_editor_controls_use_neutral_picker_and_framed_icons(self):
        from PySide6.QtWidgets import QPushButton
        from qv.app.window import QuickView
        from qv.images.adjust import Editor
        from qv.preview.action_ui import FramedButton

        w = QuickView()
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.pool.shutdown)
        image = QImage(120, 90, QImage.Format_RGB32)
        image.fill(Qt.white)
        editor = Editor(w, image)
        self.addCleanup(editor.deleteLater)
        self.addCleanup(editor.canvas.deleteLater)
        self.assertNotIn(w.theme["active"], editor.tool.styleSheet())
        colour = next(b for b in editor.findChildren(QPushButton) if b.text() == "Colour")
        self.assertIsInstance(colour, FramedButton)
        self.assertIsInstance(editor.undo, FramedButton)
        self.assertFalse(colour.icon().isNull())
        self.assertFalse(editor.undo.icon().isNull())
