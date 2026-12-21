import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QPushButton, QTreeWidget

from qv.app import window as q
from tests.support.qt import Job, app


class Filmstrip(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for guard in (patch.object(q, 'SandboxJob', Job),
                      patch.dict(q.SETTINGS, folder_mode='grid', folder_zoom=100,
                                 folder_remember='off', reduced_motion='on')):
            guard.start()
            self.addCleanup(guard.stop)
        self.w = q.QuickView()
        self.addCleanup(self.w.deleteLater)
        self.addCleanup(self.w.pool.shutdown)
        self.addCleanup(self.w.dismiss)

    def browse(self):
        self.w.show_files([str(self.root)])
        self.shell = self.w._shell
        self.shell.activate_mode('Filmstrip')
        self.strip = self.w._folder_view
        self.preview = self.shell.body().findChild(q.QWidget, 'filmPreview')
        for _ in range(100):
            if self.preview.current_path:
                break
            QTest.qWait(20)

    def test_sizes_scroll_and_selection_are_independent_of_long_text(self):
        for index in range(24):
            (self.root / f'{index:02}.py').write_text('pass\n' * 2000)
        self.browse()
        self.assertEqual(self.strip.iconSize().width(), 112)
        buttons = {b.text(): b for b in self.shell.zoom.findChildren(QPushButton)}
        self.assertTrue(buttons['Medium'].isChecked())
        self.strip.setCurrentRow(17)
        QTest.qWait(250)
        self.preview._render_job.frame(json.dumps({'text': 'pass\n' * 2000}).encode())
        app.processEvents()
        text = self.preview._code_view.verticalScrollBar()
        for name, size in [('Large', 168), ('Small', 56), ('Medium', 112)]:
            buttons[name].click()
            app.processEvents()
            self.assertEqual(self.strip.iconSize().width(), size)
            self.assertEqual(self.strip.currentRow(), 17)
            self.assertTrue(self.strip.visualItemRect(self.strip.currentItem()).intersects(self.strip.viewport().rect()))
        horizontal = self.strip.horizontalScrollBar()
        self.assertGreater(horizontal.maximum(), 0)
        horizontal.setValue(70)
        text.setValue(300)
        self.assertGreater(text.value(), 0)
        self.assertEqual(horizontal.value(), 70)
        self.assertEqual(self.preview.current_path, str(self.root / '17.py'))
        self.assertEqual(self.w.current_path, str(self.root))

    def test_short_window_keeps_preview_and_thumbnails_visible(self):
        (self.root / 'note.txt').write_text('test')
        self.w.show_files([str(self.root)])
        self.w.panel.setFixedSize(350, 340)
        app.processEvents()
        shell = self.w._shell
        shell.activate_mode('Filmstrip')
        QTest.qWait(200)
        strip = self.w._folder_view
        self.assertGreater(strip.preview.height(), 80)
        self.assertGreater(strip.preview.width(), 240)
        self.assertGreater(strip.viewport().height(), 30)
        self.assertLessEqual(strip.geometry().bottom(), shell.body().height())
        preview = strip.preview
        preview._render_job.frame(json.dumps({'text': 'test\n' * 100}).encode())
        app.processEvents()
        self.assertEqual(preview._shell.status.height(), 0)
        self.assertTrue(preview._shell.bar.isVisible())
        self.assertGreater(preview._code_view.viewport().height(), 28)
        self.w.panel.setFixedSize(760, 760)
        app.processEvents()
        self.assertEqual(preview._shell.status.height(), preview._shell.status.HEIGHT)

    def test_folder_expansion_image_and_source(self):
        sub = self.root / 'album' / 'nested'
        sub.mkdir(parents=True)
        (sub / 'file.txt').touch()
        image = str(self.root / 'picture.svg')
        Path(image).touch()
        self.browse()
        tree = self.preview.findChild(QTreeWidget)
        self.assertIsNotNone(tree)
        item = tree.topLevelItem(0)
        item.setExpanded(True)
        self.assertEqual(item.child(0).text(0), 'file.txt')
        QTest.keyClick(self.strip, Qt.Key_Right)
        QTest.qWait(250)
        self.assertEqual(self.preview.current_kind, 'svg')
        pixmap = QPixmap(40, 32)
        pixmap.fill(Qt.red)
        self.preview._display_image(image, pixmap, '40 × 32')
        app.processEvents()
        self.assertTrue(self.preview._shell.image_tools.view.isVisible())
        self.preview._shell.activate_mode('Source')
        self.preview._render_job.frame(b'{"text":"<svg/>"}')
        self.assertEqual(self.preview._shell.current_mode, 'Source')
        self.assertEqual(self.strip.currentItem().text(), 'picture.svg')
        self.assertIs(self.shell, self.w._shell)

    def test_repository_badge_and_return_to_selected_file(self):
        repo = self.root / 'repo'
        (repo / '.git').mkdir(parents=True)
        (repo / '.git/config').touch()
        (repo / 'first').touch()
        (repo / 'second').touch()
        self.w.show_files([str(self.root)])
        self.assertIn('Git', self.w._folder_view.item(0).data(Qt.AccessibleDescriptionRole))
        self.w.open_externally()
        self.w._folder_view.setCurrentRow(1)
        with patch.object(q.extra_formats, 'repository_command', return_value=['/usr/bin/true']):
            for checked in (False, True):
                button = next(b for b in self.w._shell.bar.findChildren(QPushButton) if b.text() == 'Git')
                self.assertEqual(button.isChecked(), checked)
                button.click()
                QTest.qWait(50)
        self.assertEqual(self.w._folder_view.currentItem().text(), 'second')
