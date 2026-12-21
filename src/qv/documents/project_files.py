"""Bounded working-tree discovery for the repository worker."""

import json
import os
import re
import stat
import tomllib
from itertools import islice
from pathlib import Path

STAGED = (
    "diff",
    "--cached",
    "--raw",
    "--no-abbrev",
    "--no-renames",
    "--no-ext-diff",
    "--no-textconv",
    "-z",
)


def read(name, limit=64000, *, parent=None):
    try:
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        with os.fdopen(fd, "rb") as source:
            if stat.S_ISREG(os.fstat(fd).st_mode):
                data = source.read(limit + 1)
                if b"\0" not in data:
                    return data[:limit].decode("utf-8-sig", "replace") + (
                        "\n…" if len(data) > limit else ""
                    )
    except OSError:
        pass
    return ""


_SETUP = {
    "install",
    "installation",
    "setup",
    "getting-started",
    "quickstart",
    "prerequisites",
    "requirements",
    "building",
    "build",
    "dependencies",
}
_MANIFESTS = {
    "pyproject.toml",
    "package.json",
    "cargo.toml",
    "go.mod",
    "composer.json",
    "gemfile",
    "build.gradle",
    "build.gradle.kts",
    "makefile",
    "dockerfile",
    "pipfile",
    "environment.yml",
    "pom.xml",
    "cmakelists.txt",
    "setup.cfg",
    "setup.py",
    "setup.sh",
    "install.sh",
    "install.ps1",
}
_IMAGES = {
    ".png",
    ".jpeg",
    ".jpg",
    ".webp",
    ".gif",
    ".svg",
    ".avif",
    ".ico",
    ".bmp",
    ".tiff",
}
_DOCS = {"docs", "doc", "documentation", "guides"}
_FOLDERS = {
    "Assets": {"assets", "resources", "public", "static"},
    "Components": {"components", "widgets"},
    "Images": {"images", "img", "icons", "screenshots"},
}
_PRIORITY = _DOCS.union({"requirements", "src"}, *_FOLDERS.values())


def installer(file, parent):
    name = file.name
    suffix = file.suffix.lower()
    if suffix in {".rpm", ".deb", ".flatpak", ".appimage", ".flatpakref"}:
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        with os.fdopen(fd, "rb") as source:
            head = source.read(32)
        if (
            suffix == ".appimage"
            and head.startswith(b"\x7fELF")
            and head[8:11] in (b"AI\1", b"AI\2")
        ):
            return "AppImage"
        for ext, magic, label in (
            (".rpm", b"\xed\xab\xee\xdb", "RPM"),
            (".deb", b"!<arch>\ndebian-b", "Debian"),
            (".flatpak", b"flatpak\0", "Flatpak"),
            (".flatpakref", b"[Flatpak Ref]", "Flatpak"),
        ):
            if suffix == ext and head.startswith(magic):
                return label
    if len(file.parts) != 1:
        return None
    if name in ("Makefile", "makefile", "GNUmakefile") and re.search(
        r"(?m)^install[ \t]*:(?!=)", read(name, parent=parent)
    ):
        return "Makefile"
    if name in ("install.sh", "install"):
        text = read(name, parent=parent)
        if text and (name == "install.sh" or text.startswith("#!")):
            if re.match(r"^#!(?:/usr/bin/env |/(?:usr/)?bin/)sh\b", text):
                return "Shell"
            if text.startswith(
                ("#!/bin/bash", "#!/usr/bin/bash", "#!/usr/bin/env bash")
            ) or not text.startswith("#!"):
                return "Bash"
    try:
        if name == "Cargo.toml":
            manifest = tomllib.loads(read(name, parent=parent))
            package = manifest.get("package")
            if isinstance(package, dict) and package.get("name"):
                default = package.get("autobins", True) and (
                    Path("src/main.rs").is_file() or any(Path("src/bin").glob("*.rs"))
                )
                if default or manifest.get("bin"):
                    return "Cargo"
        if name == "pyproject.toml":
            manifest = tomllib.loads(read(name, parent=parent))
            if manifest.get("project", {}).get("name") or manifest.get(
                "build-system", {}
            ).get("build-backend"):
                return "Python"
        if name == "package.json" and json.loads(read(name, parent=parent)).get("bin"):
            return "npm"
    except (ValueError, AttributeError, RecursionError):
        pass
    return None


def discover(excluded):
    guides, setup = [], []
    installers = {}
    resources = {"Assets": [], "Components": [], "Images": []}
    readme = readme_path = ""
    remaining = 4096
    directories = 128

    def scan(parent, folder, path):
        nonlocal readme, readme_path, remaining, directories
        directories -= 1
        try:
            fd = os.open(folder, os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
        except OSError:
            return
        try:
            with os.scandir(fd) as entries:
                batch = list(islice(entries, min(remaining, 1024)))
            remaining -= len(batch)
            children = []
            for entry in sorted(batch, key=lambda e: e.name.casefold()):
                name = entry.name
                if (
                    name.startswith(".")
                    or (name in excluded and name != "dist")
                    or not name.isprintable()
                ):
                    continue
                file = path / name
                key = str(file)
                if len(key) > 512:
                    continue
                if entry.is_dir(follow_symlinks=False):
                    if "dist" in file.parts:
                        if len(file.parts) <= 3:
                            children.append(name)
                        continue
                    for category, folders in _FOLDERS.items():
                        if name.lower() in folders and len(resources[category]) < 100:
                            resources[category].append(key + "/")
                    if len(file.parts) <= 5:
                        children.append(name)
                    continue
                if not entry.is_file(follow_symlinks=False):
                    continue
                if len(installers) < 64 and (
                    not path.parts
                    or path.parts[0]
                    in {
                        "dist",
                        "release",
                        "releases",
                        "packages",
                        "packaging",
                        "artifacts",
                        "bin",
                    }
                ):
                    try:
                        if method := installer(file, fd):
                            installers[key] = method
                    except OSError:
                        pass
                if "dist" in path.parts:
                    continue
                parts = {p.lower() for p in path.parts}
                suffix = file.suffix.lower()
                stem = file.stem.lower()
                lower = name.lower()
                if not parts and lower in (
                    "readme",
                    "readme.md",
                    "readme.markdown",
                    "readme.txt",
                    "readme.rst",
                ):
                    if (not readme or lower == "readme.md") and (
                        text := read(name, parent=fd)
                    ):
                        readme, readme_path = text, key
                    continue
                prose = suffix in (".md", ".markdown", ".rst", ".txt", ".mdx")
                if (
                    not parts
                    and lower in _MANIFESTS
                    or stem in _SETUP
                    and (prose or not suffix)
                    or suffix in (".txt", ".in")
                    and ("requirements" in parts or stem.startswith("requirements"))
                ):
                    if len(setup) < 16 and read(name, 12000, parent=fd):
                        setup.append(key)
                elif (
                    prose
                    and (not parts or parts & _DOCS or stem == "readme")
                    and len(guides) < 24
                    and read(name, 12000, parent=fd)
                ):
                    guides.append(key)
                for category, matches in (
                    ("Assets", parts & _FOLDERS["Assets"]),
                    (
                        "Components",
                        parts & _FOLDERS["Components"]
                        or suffix in (".vue", ".svelte", ".jsx", ".tsx"),
                    ),
                    ("Images", suffix in _IMAGES),
                ):
                    if matches and len(resources[category]) < 100:
                        resources[category].append(key)
            for child in sorted(children, key=lambda n: n.lower() not in _PRIORITY):
                if not remaining or not directories:
                    break
                scan(fd, child, path / child)
        except OSError:
            pass
        finally:
            os.close(fd)

    scan(None, ".", Path())
    if re.search(
        r"^#{1,6}[ \t]+.*?\b(install(?:ation|ing)?|setup|getting started|requirements|prerequisites|quick start)\b",
        readme,
        re.IGNORECASE | re.MULTILINE,
    ):
        setup.insert(0, readme_path)
    return {
        "readme_path": readme_path,
        "documentation": guides,
        "install": setup,
        "installers": installers,
        "resources": {k: v for k, v in resources.items() if v},
    }
