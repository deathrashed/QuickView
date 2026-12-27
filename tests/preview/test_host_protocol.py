"""The presenter seam fits both an offscreen QuickView and the test fake."""

import unittest
from string import Template


class HostProtocol(unittest.TestCase):
    def test_quickview_implements_host(self):
        from tests.support.qt import app
        from qv.app.window import QuickView
        from qv.preview.host import PreviewHost

        viewer = QuickView()
        self.addCleanup(app.processEvents)
        self.addCleanup(viewer.deleteLater)
        self.addCleanup(viewer.pool.shutdown)
        self.assertIsInstance(viewer, PreviewHost)

    def test_fake_implements_host_and_records_presenter_effects(self):
        from qv.preview.host import PreviewHost
        from tests.support.fake_host import FakePreviewHost

        host = FakePreviewHost(current_path="sample.log", current_kind="text")
        self.addCleanup(host.panel.deleteLater)
        self.assertIsInstance(host, PreviewHost)
        shell = host._make_shell("file-text")
        self.assertIs(host._shell, shell)
        self.assertIs(host.content.currentWidget(), shell)
        host._set_theme_style(shell, Template("color: $text"))
        self.assertEqual(shell.styleSheet(), f"color: {host.theme['text']}")

        host.show_text(host.current_path, log_page={"start": 0})
        host._copy_text("preview", "Copied")
        host.open_externally()
        self.assertEqual(host.text_previews[0][0], "sample.log")
        self.assertEqual(host.text_previews[0][1]["log_page"], {"start": 0})
        self.assertEqual(host.copied_text, ["preview"])
        self.assertEqual(host.notifications, [("Copied", "success")])
        self.assertEqual(host.external_paths, ["sample.log"])
