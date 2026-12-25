"""The Contents breakdown says something in every part of it."""

import itertools
from unittest.mock import patch

from PySide6.QtCore import QEvent
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QWidget

from qv.app import window as q
from qv.desktop import config
from qv.preview import views
from tests.preview.test_folder_tools import Folder
from tests.support.qt import app


class Breakdown(Folder):
    def scanned(self):
        self.write("media/clip.mp4", 6000)
        self.write("src/a.py", 1000)
        self.write("notes.md", 3000)
        self.open()
        q.QThreadPool.globalInstance().start.call_args.args[0]()
        app.processEvents()
        QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        return self.w._shell.inspector

    def tab(self, panel, name):
        next(b for b in panel.findChildren(QPushButton) if b.text() == name
             and b.accessibleDescription() == "Breakdown").click()
        QApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    def texts(self, panel):
        return [w.accessibleName() if isinstance(w, views.FitLabel) else w.text()
                for w in panel.findChildren(QLabel) if not w.isHidden()]

    def test_kinds_have_colours_that_can_be_told_apart(self):
        for (a, x), (b, y) in itertools.combinations(views.CATEGORIES, 2):
            x, y = QColor(x), QColor(y)
            gap = sum(abs(i - j) for i, j in zip(x.getRgb()[:3], y.getRgb()[:3]))
            self.assertGreater(gap, 45, f"{a} and {b}")

    def test_ring_names_the_largest_share_and_no_total_until_filtered(self):
        panel = self.scanned()
        ring = panel.findChild(QWidget, "contentsRing")
        self.assertEqual(ring.text().partition("<br>")[0], "60%")
        self.assertIn("Video", ring.text())
        self.assertTrue(ring.title.isHidden())
        self.assertTrue(ring.amount.isHidden())

    def test_every_tab_shows_percentages(self):
        panel = self.scanned()
        for name in ("Kind", "Age", "Type"):
            self.tab(panel, name)
            self.assertTrue(any("%" in text for text in self.texts(panel)), name)

    def test_folder_tab_lists_subfolders_by_size_and_opens_one(self):
        panel = self.scanned()
        self.tab(panel, "Folder")
        rows = [b for b in panel.findChildren(QPushButton) if b.accessibleName() in ("media", "src")]
        self.assertEqual([b.accessibleName() for b in rows], ["media", "src"])
        rows[0].click()
        self.assertEqual(self.w.current_path, str(self.root / "media"))

    def test_hovering_a_row_keeps_every_text_still_and_names_it_in_the_ring(self):
        panel = self.scanned()
        bar = panel.findChild(views.StackBar)
        ring = panel.findChild(QWidget, "contentsRing")
        before = [t for t in self.texts(panel) if t != ring.text()]
        bar.highlight(1)
        self.assertEqual(before, [t for t in self.texts(panel) if t != ring.text()])
        self.assertTrue(ring.title.isHidden())
        self.assertIn("30%", ring.text())
        self.assertIn("Doc", ring.text())

    def test_a_picked_row_counted_in_its_own_unit_keeps_it(self):
        inspector = views.Inspector(self.scanned().theme)
        inspector.stack([("users", 3, "3 rows", "#fd6f01"), ("orders", 4, "4 rows", "#a3a3a3")],
                        on_select=lambda key: None, selected="users")
        self.assertEqual(inspector.findChild(QWidget, "contentsRing").amount.text(), "3 rows")

class Activity(Folder):
    scanned, tab = Breakdown.scanned, Breakdown.tab

    def test_age_page_shows_which_days_files_changed(self):
        self.write("old.md", 10, days=20)
        self.write("ancient.md", 10, days=400)
        panel = self.scanned()
        self.tab(panel, "Age")
        grid = panel.findChild(QWidget, "activityGrid")
        self.assertEqual(len(grid.counts), 84)
        self.assertEqual((grid.counts[0], grid.counts[20], sum(grid.counts)), (3, 1, 4))
        self.assertEqual(grid.accessibleName(), "4 files changed in the last 12 weeks")


class Chart(Folder):
    scanned = Breakdown.scanned

    def test_ring_can_be_swapped_for_bars_and_the_choice_is_kept(self):
        with patch.object(config, "CONFIG_FILE", str(self.root / ".qv.conf")), \
                patch.dict(q.SETTINGS, {"breakdown_chart": "ring"}):
            panel = self.scanned()
            ring = panel.findChild(QWidget, "contentsRing")
            self.assertFalse(ring.isHidden())
            self.assertTrue(panel.findChild(QWidget, "shareBar").isHidden())
            next(b for b in panel.findChildren(QPushButton) if b.text() == "Bars").click()
            self.assertTrue(ring.isHidden())
            self.assertFalse(panel.findChild(QWidget, "shareBar").isHidden())
            next(b for b in panel.findChildren(QPushButton) if b.text() == "Ring").click()
            self.assertTrue(panel.findChild(QWidget, "shareBar").isHidden())  # the ring already says it
            next(b for b in panel.findChildren(QPushButton) if b.text() == "Bars").click()
            self.assertEqual(q.SETTINGS["breakdown_chart"], "bars")
            self.assertIn("breakdown_chart = bars", (self.root / ".qv.conf").read_text())


class Accents(Folder):
    scanned = Breakdown.scanned

    def test_each_section_header_has_its_own_accent(self):
        panel = self.scanned()
        heads = panel.findChildren(QPushButton, "inspHead")[:3]
        self.assertEqual(len({h.property("accent") for h in heads}), 3)
