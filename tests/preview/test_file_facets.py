"""Search, grouping and inspector facets for .env, Compose, lockfile, BibTeX and gettext previews.

Only artificial data: no real environment file is ever read.
"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QComboBox, QLabel, QLineEdit, QPushButton, QTableWidget

from qv.app import window as q
from qv.documents import extra_formats
from qv.preview import facets
from tests.support.qt import Job, app

ENV = [
    ["DB_HOST", "••••••••"],
    ["DB_PORT", "••••••••"],
    ["AWS_KEY", "••••••••"],
    ["DB_HOST", "••••••••"],
    ["DEBUG", "••••••••"],
]


class Pure(unittest.TestCase):
    def test_environment_groups_by_prefix_and_flags_duplicates(self):
        info = facets.summary("Environment", ENV)
        self.assertEqual(info["groups"][0], ("DB", 3))
        self.assertIn(("General", 1), info["groups"])
        self.assertEqual(info["lists"]["Duplicates"], [("DB_HOST", "2×")])
        self.assertNotIn("•", str(info).replace("••••••••", "") + "x")

    def test_environment_search_ignores_values(self):
        rows = [["TOKEN", "needle-value"]]
        self.assertFalse(facets.matches("Environment", rows[0], "needle"))
        self.assertTrue(facets.matches("Environment", rows[0], "tok"))

    def test_compose_ranks_dependencies_and_counts_published_ports(self):
        rows = [
            ["web", "nginx:1.25", "8080:80", "api, db", "front"],
            ["api", "acme/api:2", "", "db", "front, back"],
            ["db", "postgres:16", "", "", "back"],
            ["job", "Local Build", "", "db", ""],
        ]
        info = facets.summary("Compose", rows)
        self.assertEqual(info["lists"]["Most Depended On"][0], ("db", "3"))
        self.assertEqual(dict(info["facts"])["Published Ports"], "1")
        self.assertEqual(dict(info["groups"])["nginx"], 1)
        self.assertEqual(facets.group("Compose", rows[3]), "Local Build")

    def test_lockfile_lists_packages_with_several_versions(self):
        rows = [
            ["a", "1", "registry.test", "Direct"],
            ["a", "2", "registry.test", "—"],
            ["b", "1", "Local", "—"],
        ]
        info = facets.summary("Lockfile", rows)
        self.assertEqual(info["lists"]["Multiple Versions"], [("a", "2")])
        self.assertEqual(dict(info["facts"])["Direct"], "1")

    def test_bibtex_groups_by_decade_and_counts_gaps(self):
        rows = [
            ["k1", "T", "Ann Lee and Bo Ng", "1986"],
            ["k2", "T", "Ann Lee", "1989"],
            ["k3", "T", "—", "—"],
        ]
        info = facets.summary("BibTeX", rows)
        self.assertEqual(info["groups"], [("1980s", 2), ("Undated", 1)])
        self.assertEqual(info["lists"]["Frequent Authors"][0], ("Ann Lee", "2"))
        self.assertEqual(dict(info["facts"])["Missing Author"], "1")

    def test_gettext_groups_by_status_and_lists_contexts(self):
        rows = [
            ["One", "Translated", "Un", "menu"],
            ["Two", "Fuzzy", "x", "menu"],
            ["Three", "Missing", "", ""],
        ]
        info = facets.summary("Gettext", rows)
        self.assertEqual(
            info["groups"], [("Translated", 1), ("Fuzzy", 1), ("Missing", 1)]
        )
        self.assertEqual(info["lists"]["Contexts"], [("menu", "2")])


class Panel(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        jobs = patch.object(q, "SandboxJob", Job)
        jobs.start()
        self.addCleanup(jobs.stop)
        self.w = q.QuickView()
        self.addCleanup(self.w.deleteLater)
        self.addCleanup(self.w.dismiss)

    def preview(self, name, text, **options):
        path = self.root / name
        path.write_text(text)
        self.w.show_files([str(path)])
        request = self.w._render_job.request
        with path.open("rb") as f:
            doc = extra_formats.decode(f.fileno(), {**request, **options})
        self.w._render_job.frame(json.dumps(doc).encode())
        app.processEvents()
        return self.w._shell

    def visible(self, shell):
        table = shell.findChild(QTableWidget)
        return [
            table.item(i, 0).text()
            for i in range(table.rowCount())
            if not table.isRowHidden(i)
        ]

    def test_environment_key_search_and_group_filter_keep_values_masked(self):
        shell = self.preview(
            "app.env", "DB_HOST=secret-one\nDB_PORT=5432\nAWS_KEY=secret-two\nDB_HOST=again\n"
        )
        search = shell.findChild(QLineEdit, "facetSearch")
        search.setText("aws")
        self.assertEqual(self.visible(shell), ["AWS_KEY"])
        search.setText("secret")
        self.assertEqual(self.visible(shell), [])
        search.setText("")
        group = shell.findChild(QComboBox, "facetGroup")
        group.setCurrentText("DB")
        self.assertEqual(self.visible(shell), ["DB_HOST", "DB_PORT", "DB_HOST"])
        labels = [x.text() for x in shell.inspector.findChildren(QLabel)]
        self.assertIn("Duplicates", labels)
        self.assertIn("Variables", labels)
        self.assertNotIn("Rows", labels)
        self.assertNotIn("secret-one", " ".join(labels))

    def test_large_group_list_shows_its_limit_and_keeps_every_group_selectable(self):
        shell = self.preview("app.env", "".join(f"GROUP{i}_KEY=example\n" for i in range(53)))
        group = shell.findChild(QComboBox, "facetGroup")
        self.assertEqual(group.count(), 54)
        group.setCurrentText("GROUP52")
        self.assertEqual(self.visible(shell), ["GROUP52_KEY"])
        self.assertIn("8 of 53", [x.text() for x in shell.inspector.findChildren(QLabel)])

    def test_gettext_status_filter_hides_translated_rows(self):
        shell = self.preview(
            "fr.po",
            'msgid ""\nmsgstr "Language: fr\\n"\n\nmsgid "One"\nmsgstr "Un"\n\n'
            'msgid "Save"\nmsgstr ""\n',
        )
        shell.findChild(QComboBox, "facetGroup").setCurrentText("Missing")
        self.assertEqual(self.visible(shell), ["Save"])

    def test_environment_source_requires_reveal_and_returns_to_masked_table(self):
        shell = self.preview("app.env", "DB_HOST=secret\nAWS_KEY=sample\n")
        self.assertEqual(shell.available_modes, ("Environment", "Source"))
        table = shell.findChild(QTableWidget)
        search = shell.findChild(QLineEdit, "facetSearch")
        search.setText("aws")
        reveal = next(btn for btn in shell.findChildren(QPushButton) if btn.text() == "Reveal Value")
        self.assertEqual(reveal.property("variant"), "outline")
        self.assertFalse(shell.findChildren(QPushButton, "databasePager"))
        shell.activate_mode("Source")
        self.assertIsNone(self.w._code_view)
        raw = next(btn for btn in shell.findChildren(QPushButton) if btn.text() == "Reveal Source")
        self.assertTrue(raw.isVisibleTo(shell))
        self.assertEqual(raw.property("variant"), "outline")
        raw.click()
        self.assertEqual(self.w._render_job.request["op"], "text")
        self.w._render_job.frame(json.dumps({"text": "DB_HOST=secret\nAWS_KEY=sample\n"}).encode())
        self.assertIn("secret", self.w._code_view.toPlainText())
        self.assertIs(self.w._shell, shell)
        shell.activate_mode("Environment")
        self.assertTrue(table.isVisibleTo(shell))
        self.assertFalse(self.w._code_view.isVisibleTo(shell))
        self.assertEqual(search.text(), "aws")
        self.assertEqual(table.item(1, 1).text(), "••••••••")
        self.assertTrue(reveal.isEnabled())
        shell.activate_mode("Source")
        self.assertTrue(raw.isVisibleTo(shell))
        raw.click()
        self.assertTrue(self.w._code_view.isVisibleTo(shell))
        self.assertTrue(self.w._showing_source)

    def test_returning_from_source_discards_late_secret_frames(self):
        shell = self.preview("app.env", "TOKEN=secret\n")
        shell.activate_mode("Source")
        next(btn for btn in shell.findChildren(QPushButton) if btn.text() == "Reveal Source").click()
        pending = self.w._render_job
        shell.activate_mode("Environment")
        pending.frame(b'{"text":"TOKEN=secret"}')
        self.assertIsNone(self.w._code_view)
        self.assertTrue(shell.findChild(QTableWidget).isVisibleTo(shell))

    def test_reveal_tracks_only_visible_keys(self):
        shell = self.preview("app.env", "DB_HOST=placeholder\nAWS_KEY=sample\n")
        table = shell.findChild(QTableWidget)
        search = shell.findChild(QLineEdit, "facetSearch")
        reveal = next(b for b in shell.findChildren(QPushButton) if b.text() == "Reveal Value")
        search.setText("absent")
        self.assertFalse(reveal.isEnabled())
        search.setText("aws")
        self.assertTrue(reveal.isEnabled())
        self.assertEqual(table.currentRow(), 1)
        table.setCurrentCell(0, 0)
        self.assertFalse(reveal.isEnabled())
        table.setCurrentCell(1, 0)
        reveal.click()
        self.assertEqual(self.w._render_job.request["reveal"], 1)

    def test_sort_before_and_after_filter_preserves_matching_package(self):
        shell = self.preview("go.sum", "zeta v2 h1:one\nalpha v1 h1:two\n")
        table = shell.findChild(QTableWidget)
        table.sortItems(0, q.Qt.AscendingOrder)
        shell.findChild(QLineEdit, "facetSearch").setText("zeta")
        self.assertEqual(self.visible(shell), ["zeta"])
        table.sortItems(0, q.Qt.DescendingOrder)
        self.assertEqual(self.visible(shell), ["zeta"])

    def test_long_environment_prefix_fits_toolbar(self):
        shell = self.preview("app.env", "LONG" * 25 + "_KEY=sample\nDB_HOST=placeholder\n")
        shell.setFixedSize(950, 580)
        app.processEvents()
        self.assertLessEqual(shell.bar.minimumSizeHint().width(), shell.bar.width())
        search = shell.findChild(QLineEdit, "facetSearch")
        self.assertEqual(search.palette().base().color(), q.QColor(shell.theme["btn"]))
        for button in shell.findChildren(QPushButton):
            if button.text().startswith("Reveal"):
                self.assertTrue(shell.bar.rect().contains(button.geometry()))


if __name__ == "__main__":
    unittest.main()
