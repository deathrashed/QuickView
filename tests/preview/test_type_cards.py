import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from qv.app import window as q
from qv.documents import extra_readers, mail_preview
from tests.support.qt import Job

EVENT = (b"BEGIN:VCALENDAR\nBEGIN:VEVENT\nSUMMARY:Release review\nDTSTART:20260312T100000\n"
         b"DTEND:20260312T113000\nLOCATION:Room 4\nEND:VEVENT\nEND:VCALENDAR\n")
CONTACT = (b"BEGIN:VCARD\nFN:Ada Lovelace\nORG:Analytical\nEMAIL:ada@example.com\n"
           b"TEL:+44 20 1234\nEND:VCARD\n")
MESSAGE = (b"From: Grace Hopper <grace@example.com>\nSubject: Compiler notes\n"
           b"Date: Thu, 12 Mar 2026 09:30:00 +0000\n\nThe body.\n")
DIFF = (b"--- a/one.py\n+++ b/one.py\n@@ -1,2 +1,3 @@\n keep\n-old\n+new\n+more\n"
        b"--- a/two.md\n+++ b/two.md\n@@ -1 +1 @@\n-a\n+b\n")
GPX = (b'<gpx version="1.1"><trk><trkseg><trkpt lat="1" lon="2"><ele>10</ele></trkpt>'
       b'<trkpt lat="1.1" lon="2"><ele>40</ele></trkpt></trkseg></trk></gpx>')


class TypeCards(unittest.TestCase):
    def show(self, name, data):
        path = self.open(name, data)
        items = mail_preview.decode(data, path.suffix)
        self.w._render_job.frame(json.dumps(items).encode())
        self.side = self.w._shell.inspector

    def open(self, name, data):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / name
        path.write_bytes(data)
        for patcher in (patch.object(q, "SandboxJob", Job), patch.object(q, "QThreadPool")):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.w = q.QuickView()
        self.addCleanup(self.w.deleteLater)
        self.addCleanup(self.w.dismiss)
        self.w.show_files([str(path)])
        return path

    def show_extra(self, name, data):
        path = self.open(name, data)
        fd = os.open(path, os.O_RDONLY)
        self.addCleanup(os.close, fd)
        doc = extra_readers.decode(fd, {"name": name})
        self.w._render_job.frame(json.dumps(doc).encode())
        self.side = self.w._shell.inspector

    def texts(self):
        return [label.text() for label in self.side.findChildren(QLabel)]

    def card(self):
        return [label.text() for label in self.side.findChild(QLabel, "cardBadge").parent().findChildren(QLabel)]

    def press(self, name):
        next(b for b in self.side.findChildren(QPushButton) if b.accessibleName() == name).click()
        return QApplication.clipboard().text()

    def test_event_shows_a_date_tile_and_copies_its_details(self):
        self.show("a.ics", EVENT)
        self.assertEqual(self.card(), ["MAR\n12", "Release review", "Thursday 10:00 – 11:30", "Room 4"])
        self.assertEqual(self.press("Copy Event"),
                         "Release review\nThursday 12 March 2026, 10:00 – 11:30\nRoom 4")

    def test_contact_shows_initials_and_copies_or_writes_to_the_address(self):
        self.show("a.vcf", CONTACT)
        self.assertEqual(self.card(), ["AL", "Ada Lovelace", "Analytical"])
        self.assertEqual(self.press("Copy Email"), "ada@example.com")
        self.assertEqual(self.press("Copy Phone"), "+44 20 1234")
        with patch.object(QDesktopServices, "openUrl") as opened:
            self.press("Write Email")
        self.assertEqual(opened.call_args[0][0].toString(), "mailto:ada@example.com")

    def test_message_shows_the_sender_and_copies_address_and_body(self):
        self.show("a.eml", MESSAGE)
        self.assertEqual(self.card(), ["GH", "Grace Hopper", "grace@example.com", "12 March 2026, 09:30"])
        self.assertEqual(self.press("Copy Sender"), "grace@example.com")
        self.assertEqual(self.press("Copy Body").strip(), "The body.")

    def test_patch_lists_changes_per_file_and_copies_them(self):
        self.show_extra("a.diff", DIFF)
        for text in ("one.py", "+2 −1", "two.md", "+1 −1"):
            self.assertIn(text, self.texts())
        self.assertEqual(self.press("Copy Changed Files"), "one.py\ntwo.md")
        self.assertEqual(self.press("Copy Added Lines"), "new\nmore\nb")

    def test_route_leads_with_its_distance_and_copies_a_summary(self):
        self.show_extra("a.gpx", GPX)
        self.assertEqual(self.side.findChild(QLabel, "inspBig").text(), "11.12 km")
        self.assertIn("Distance: 11.12 km\nPoints: 2", self.press("Copy Summary"))

    def test_environment_copies_names_without_values(self):
        self.show_extra(".env", b"TOKEN=secret\nURL=https://e.invalid\n")
        self.assertEqual(self.press("Copy Keys"), "TOKEN\nURL")
        self.assertEqual(self.press("Copy Example"), "TOKEN=\nURL=\n")


if __name__ == "__main__":
    unittest.main()
