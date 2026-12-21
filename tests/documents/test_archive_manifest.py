import io
import json
import plistlib
import unittest
import zipfile

from qv.documents.archive_manifest import describe


def manifest(ext, member, data):
    with zipfile.ZipFile(io.BytesIO(), "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(member, data)
        return describe(archive, "sample." + ext)


class ArchiveManifest(unittest.TestCase):
    def test_jar_only_main_section_with_continuation(self):
        doc = manifest(
            "JAR",
            "META-INF/MANIFEST.MF",
            "Manifest-Version: 1.0\r\nMain-Class: org.\r\n demo.Start\r\nClass-Path: private\r\n\r\nName: private\r\n",
        )
        self.assertEqual(
            dict(doc["facts"]),
            {"Manifest Version": "1.0", "Main Class": "org.demo.Start"},
        )
        self.assertEqual(doc["member"], "META-INF/MANIFEST.MF")

    def test_browser_extensions_show_counts_without_grants_or_urls(self):
        for ext in ("crx", "xpi"):
            doc = manifest(
                ext,
                "manifest.json",
                json.dumps(
                    {
                        "name": "Example",
                        "version": "1.2",
                        "manifest_version": 3,
                        "permissions": ["tabs", "private"],
                        "host_permissions": ["https://private"],
                        "description": "private",
                        "key": "private",
                    }
                ),
            )
            self.assertTrue(doc["title"])
            self.assertEqual(
                dict(doc["facts"]),
                {
                    "Name": "Example",
                    "Version": "1.2",
                    "Manifest Version": "3",
                    "Permissions": "2",
                    "Host Permissions": "1",
                },
            )
            self.assertNotIn("private", str(doc))

    def test_wacz_resource_count_without_locations(self):
        doc = manifest(
            "wacz",
            "datapackage.json",
            json.dumps(
                {
                    "metadata": {"title": "Archive", "creator": "private"},
                    "wacz_version": "1.1.1",
                    "resources": [{"path": "private"}],
                }
            ),
        )
        self.assertEqual(
            dict(doc["facts"]),
            {"Title": "Archive", "WACZ Version": "1.1.1", "Resources": "1"},
        )

    def test_plist_locations_and_encodings(self):
        for ext, member, fmt in (
            ("ipa", "Payload/Test.app/Info.plist", plistlib.FMT_BINARY),
            ("safarixtz", "Info.plist", plistlib.FMT_XML),
        ):
            doc = manifest(
                ext,
                member,
                plistlib.dumps(
                    {
                        "CFBundleName": "Example",
                        "CFBundleIdentifier": "org.demo",
                        "CFBundleVersion": "42",
                        "CFBundleURLTypes": ["private"],
                    },
                    fmt=fmt,
                ),
            )
            self.assertEqual(doc["member"], member)
            self.assertEqual(
                dict(doc["facts"]),
                {"Name": "Example", "Bundle ID": "org.demo", "Build": "42"},
            )

    def test_plain_xml_manifests(self):
        apk = manifest(
            "apk",
            "AndroidManifest.xml",
            '<manifest xmlns:android="urn:test" package="org.demo" android:versionName="1"><uses-permission android:name="private"/></manifest>',
        )
        self.assertEqual(
            dict(apk["facts"]),
            {"Package": "org.demo", "Version": "1", "Permissions": "1"},
        )
        opera = manifest(
            "oex",
            "config.xml",
            '<widget xmlns="urn:test" version="2" id="https://private"><name>Widget</name></widget>',
        )
        self.assertEqual(dict(opera["facts"]), {"Name": "Widget", "Version": "2"})

    def test_reject_missing_malformed_oversized_and_untrusted_fields(self):
        for ext, member, data in (
            ("zip", "manifest.json", '{"name":"Wrong"}'),
            ("crx", "other.json", '{"name":"Wrong"}'),
            (
                "ipa",
                "Payload/../Test.app/Info.plist",
                plistlib.dumps({"CFBundleName": "Unsafe"}),
            ),
            (
                "xpi",
                "manifest.json",
                '{"name":"https://private","version":"token=private"}',
            ),
            ("crx", "manifest.json", '{"name":"Wrong"}' + " " * 262144),
            ("wacz", "datapackage.json", "[]"),
            ("jar", "META-INF/MANIFEST.MF", "broken"),
            ("safarixtz", "Info.plist", b"bplist00broken"),
            ("apk", "AndroidManifest.xml", b"\x00\x01"),
            (
                "oex",
                "config.xml",
                '<!DOCTYPE widget [<!ENTITY x "private">]><widget><name>&x;</name></widget>',
            ),
        ):
            with self.subTest(ext=ext, member=member):
                self.assertEqual(manifest(ext, member, data), {})

    def test_invalid_plist_date_and_website_name(self):
        for raw in (
            b"<plist><dict><key>a</key><date>invalid</date></dict></plist>",
            b"<plist><dict><key>CFBundleName</key><string>www.private.example</string></dict></plist>",
        ):
            self.assertEqual(manifest("safarixtz", "Info.plist", raw), {})
