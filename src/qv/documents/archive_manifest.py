"""Public package metadata from known ZIP members, without extraction."""

import json
import plistlib
import re
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.parsers.expat import ExpatError

from qv.documents.template_packages import _member
from qv.media.score_formats import _xml

_MANIFESTS = {
    ".jar": ("Java Archive", "META-INF/MANIFEST.MF"),
    ".apk": ("Android Package", "AndroidManifest.xml"),
    ".ipa": ("iOS App", ""),
    ".safarixtz": ("Safari Extension", "Info.plist"),
    ".xpi": ("Firefox Extension", "manifest.json"),
    ".crx": ("Chrome Extension", "manifest.json"),
    ".oex": ("Opera Extension", "config.xml"),
    ".wacz": ("Web Archive", "datapackage.json"),
}


def _count(data, key):
    value = data.get(key)
    return len(value) if isinstance(value, list) else None


def _fields(ext, raw):
    if ext == ".jar":
        main = raw.decode("utf-8").replace("\r\n", "\n").partition("\n\n")[0]
        attributes = dict(
            line.split(": ", 1) for line in main.replace("\n ", "").splitlines()
        )
        return {
            "Title": attributes.get("Implementation-Title"),
            "Version": attributes.get("Implementation-Version"),
            "Manifest Version": attributes.get("Manifest-Version"),
            "Main Class": attributes.get("Main-Class"),
        }
    if ext in (".apk", ".oex"):
        root = _xml(raw)
        if ext == ".oex" and root.tag == "widget":
            return {"Name": root.findtext("name"), "Version": root.get("version")}
        if ext == ".apk" and root.tag == "manifest" and root.get("package"):
            attrs = {key.rsplit("}", 1)[-1]: val for key, val in root.items()}
            return {
                "Package": root.get("package"),
                "Version": attrs.get("versionName"),
                "Permissions": len(root.findall("uses-permission")),
            }
        return {}
    if ext in (".ipa", ".safarixtz"):
        if b"<!ENTITY" in raw.replace(b"\0", b""):
            return {}
        data = plistlib.loads(raw)
        if not isinstance(data, dict):
            return {}
        return {
            "Name": data.get("CFBundleDisplayName") or data.get("CFBundleName"),
            "Bundle ID": data.get("CFBundleIdentifier"),
            "Version": data.get("CFBundleShortVersionString"),
            "Build": data.get("CFBundleVersion"),
        }
    data = json.loads(raw)
    if not isinstance(data, dict):
        return {}
    if ext == ".wacz":
        metadata = data.get("metadata", {})
        return {
            "Title": metadata.get("title") if isinstance(metadata, dict) else None,
            "WACZ Version": data.get("wacz_version"),
            "Resources": _count(data, "resources"),
        }
    return {
        "Name": data.get("name"),
        "Version": data.get("version"),
        "Manifest Version": data.get("manifest_version"),
        "Permissions": _count(data, "permissions"),
        "Host Permissions": _count(data, "host_permissions"),
    }


def describe(zf, name):
    ext = Path(name).suffix.lower()
    if ext not in _MANIFESTS or len(zf.infolist()) > 100000:
        return {}
    title, member = _MANIFESTS[ext]
    if ext == ".ipa":
        member = next(
            (
                item.filename
                for item in zf.infolist()
                if re.fullmatch(
                    r"Payload/[\w .()+-]{1,128}\.app/Info\.plist", item.filename
                )
            ),
            "",
        )
    if not member or sum(item.filename == member for item in zf.infolist()) != 1:
        return {}
    try:
        raw = _member(zf, member, 128 << 10)
        if not raw:
            return {}
        fields = _fields(ext, raw)
    except (
        ValueError,
        AttributeError,
        TypeError,
        LookupError,
        OverflowError,
        RecursionError,
        ET.ParseError,
        ExpatError,
        plistlib.InvalidFileException,
    ):
        return {}
    facts = []
    for label, value in fields.items():
        if type(value) is int and value.bit_length() <= 64:
            value = str(value)
        if (
            isinstance(value, str)
            and re.fullmatch(r"[\w .()+,$'&-]{1,96}", value)
            and value.strip()
            and "www." not in value.lower()
        ):
            facts.append([label, value.strip()])
    return {"title": title, "member": member, "facts": facts} if facts else {}
