"""Bounded source analysis in the text worker. No project code is loaded."""

import ast
import importlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

LANGUAGES = dict(
    py="python",
    pyi="python",
    js="javascript",
    jsx="javascript",
    mjs="javascript",
    ts="typescript",
    tsx="typescript",
    rs="rust",
    c="c",
    cpp="cpp",
    cc="cpp",
    hpp="cpp",
    h="cpp",
    go="go",
    java="java",
)


def _tree(text, ext):
    from tree_sitter import Parser, Language

    module = importlib.import_module("tree_sitter_" + LANGUAGES[ext])
    suffix = ("_tsx" if ext == "tsx" else "_typescript") if ext in ("tsx", "ts") else ""
    parser = Parser(Language(getattr(module, "language" + suffix)()))
    cursor = parser.parse(text.encode()).walk()
    folds = {}
    symbols = []
    for _ in range(90000):
        node = cursor.node
        start, end = node.start_point.row + 1, node.end_point.row + 1
        if end > start and node.is_named and node.parent is not None:
            if node.type in (
                "block",
                "class_body",
                "statement_block",
                "compound_statement",
                "object",
                "array",
                "dictionary",
                "list",
                "declaration_list",
                "arguments",
                "comment",
                "field_declaration_list",
            ):
                folds[start] = end
        if node.is_named and (
            "definition" in node.type
            or "declaration" in node.type
            or node.type.endswith("_item")
        ):
            name = node.child_by_field_name("name")
            if name and len(symbols) < 400:
                signature = node.child_by_field_name("parameters")
                value = (name.text + (signature.text if signature else b""))[
                    :160
                ].decode(errors="replace")
                symbols.append(
                    [node.type[0].upper(), value, start, node.start_point.column]
                )
                if end > start:
                    folds[start] = end
        if cursor.goto_first_child():
            continue
        while not cursor.goto_next_sibling():
            if not cursor.goto_parent():
                return symbols, list(folds.items())[:1500]
    return symbols, list(folds.items())[:1500]


def _tags(text, ext):
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / ("file." + ext)
        src.write_text(text)
        with tempfile.TemporaryFile() as out:
            subprocess.run(
                [
                    "/usr/bin/ctags",
                    "--options=NONE",
                    "--output-format=json",
                    "--fields=+nKZSe",
                    "-f",
                    "-",
                    str(src),
                ],
                stdout=out,
                stderr=subprocess.DEVNULL,
                timeout=1,
                check=True,
            )
            out.seek(0)
            rows = []
            for raw in out.read(512000).splitlines()[:600]:
                tag = json.loads(raw)
                if tag.get("kind") in (
                    "import",
                    "local",
                    "parameter",
                    "anonymous",
                ) or not tag.get("line"):
                    continue
                name = tag["name"] + (tag.get("signature") or "")
                rows.append(
                    [
                        tag["kind"][0].upper(),
                        name[:160],
                        tag["line"],
                        int(bool(tag.get("scope"))),
                    ]
                )
            return sorted(rows, key=lambda r: r[2])[:400]


def _python_facts(text, first):
    try:
        module = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return {}
    facts = {"Classes": 0, "Functions": 0, "Imports": 0, "Entry Point": "No main guard"}
    for node in ast.walk(module):
        if isinstance(node, ast.ClassDef):
            key = "Classes"
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            key = "Functions"
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            key = "Imports"
        else:
            continue
        facts[key] += 1
        first[key] = min(first.get(key, node.lineno), node.lineno)
    for statement in module.body:
        if isinstance(statement, ast.If):
            match statement.test:
                case ast.Compare(
                    ast.Name("__name__"), [ast.Eq()], [ast.Constant("__main__")]
                ) | ast.Compare(
                    ast.Constant("__main__"), [ast.Eq()], [ast.Name("__name__")]
                ):
                    facts["Entry Point"] = f"Line {statement.lineno}"
                    first["Entry Point"] = statement.lineno
                    break
    return facts


def has_private_key(text):
    return (
        re.search(r"-----BEGIN (?:[A-Z0-9-]+ ){0,5}PRIVATE KEY-----", text) is not None
    )


def _shell_interpreter(line):
    """Keep only recognised interpreters and flags without arguments."""
    import shlex

    try:
        words = shlex.split(line)
    except ValueError:
        return ""
    display = []
    if words and words[0] in ("env", "/bin/env", "/usr/bin/env"):
        display.append(words.pop(0))
        if words and words[0] == "-S":
            display.append(words.pop(0))
        while words and "=" in words[0]:
            words.pop(0)
    if not words:
        return ""
    program = words.pop(0)
    shell = os.path.basename(program)
    if shell not in ("sh", "bash", "zsh", "ksh", "dash", "fish"):
        return ""
    display.append(
        program if os.path.dirname(program) in ("/bin", "/usr/bin") else shell
    )
    for flag in words:
        if not re.fullmatch(r"-[eunxv]{1,5}|--noprofile|--norc", flag):
            break
        display.append(flag)
    return " ".join(display)


def public_key(text):
    """Only return the algorithm and OpenSSH fingerprint of a single public record."""
    import base64
    import hashlib

    if len(text) > 16384 or len(text.strip().splitlines()) != 1:
        return {}
    fields = text.split(maxsplit=2)
    if len(fields) < 2 or not re.fullmatch(
        r"ssh-(?:ed25519|rsa|dss)|ecdsa-sha2-nistp(?:256|384|521)|"
        r"sk-(?:ssh-ed25519|ecdsa-sha2-nistp256)@openssh\.com",
        fields[0],
    ):
        return {}
    try:
        blob = base64.b64decode(fields[1], validate=True)
    except ValueError:
        return {}
    algorithm = fields[0].encode()
    if not blob.startswith(len(algorithm).to_bytes(4, "big") + algorithm):
        return {}
    offset = 4 + len(algorithm)
    sizes = []
    while offset < len(blob) and len(sizes) < 4:
        size = int.from_bytes(blob[offset : offset + 4], "big")
        sizes.append(size)
        offset += 4 + size
    count = 1 if b"ed25519" in algorithm else 4 if algorithm == b"ssh-dss" else 2
    if (
        offset != len(blob)
        or len(sizes) != count + algorithm.startswith(b"sk-")
        or not all(sizes)
        or (b"ed25519" in algorithm and sizes[0] != 32)
    ):
        return {}
    fingerprint = base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip("=")
    return {"Algorithm": fields[0], "Fingerprint": "SHA256:" + fingerprint}


def _reading(doc, name, ext):
    text = doc["text"]
    ignore = name == ".gitignore"
    licence = re.fullmatch(r"licen[cs]e(?:[._-].+)?", name) and ext not in LANGUAGES
    if not (
        ignore
        or licence
        or ext == "txt"
        or (
            not ext
            and not name.startswith(".")
            and not text.startswith("#!")
            and doc.get("lexer") in (None, "Text only", "Text")
            and name not in ("makefile", "dockerfile", "containerfile", "gnumakefile")
        )
    ):
        return False
    rows = []
    targets = []
    starts = True
    count = exceptions = directories = 0
    notice = ""
    for number, line in enumerate(text.split("\n"), 1):
        if ignore:
            if not line.strip() or line.startswith("#"):
                continue
            exceptions += line.startswith("!")
            directories += line.rstrip().endswith("/")
        else:
            line = line.strip()
            if licence and not notice and re.match(r"(?i)^(copyright\b|©)", line):
                notice = line[:512]
            new = starts and bool(line)
            starts = not line
            if not new:
                continue
        count += 1
        if len(targets) < 16000 and (not ignore or line.startswith("!")):
            targets.append(number)
        if len(rows) < 120:
            rows.append(["§", line[:150], number, 0])
    if ignore:
        doc["reading"] = {
            "Rules": count,
            "Exceptions": exceptions,
            "Directories": directories,
        }
    else:
        doc["reading"] = {
            "Paragraphs": count,
            "Characters": len(text),
            "Reading Time": f"{max(1, round(len(text.split()) / 230))} min",
        }
        if licence:
            doc["reading"]["Licence"] = text.strip().split("\n", 1)[0][:100]
            doc["notice"] = notice
    doc["outline"] = rows
    doc["reading_lines"] = targets
    return True


def enrich(doc, name):
    text = doc.get("text", "")
    ext = Path(name).suffix[1:].lower()
    if (
        not text
        or len(text) > 512000
        or ext == "pub"
        or doc.get("private_key")
        or has_private_key(text)
    ):
        return
    reading = _reading(doc, Path(name).name.lower(), ext)
    if reading and ext != "txt":
        return
    shebang = text[:256].split("\n", 1)[0][2:].strip() if text.startswith("#!") else ""
    interpreter = _shell_interpreter(shebang) if shebang else ""
    if ext in ("py", "pyi", "pyw") or (
        not ext and not interpreter and "python" in shebang
    ):
        doc["fact_lines"] = {}
        doc["facts"] = _python_facts(text, doc["fact_lines"])
    elif ext in ("sh", "bash", "zsh", "fish", "ksh") or interpreter:
        functions = re.finditer(
            r"(?m)^[ \t]*(?:function[ \t]+[\w.-]+|[\w.-]+[ \t]*\([ \t]*\))", text
        )
        first = next(functions, None)
        if first:
            doc["fact_lines"] = {"Functions": text.count("\n", 0, first.start()) + 1}
        doc["facts"] = {
            "Interpreter": interpreter or ("Unknown" if shebang else "No shebang"),
            "Functions": 1 + sum(1 for _ in functions) if first else 0,
        }
    if not re.fullmatch("[a-z0-9]{1,12}", ext):
        return
    symbols = []
    if ext in LANGUAGES:
        try:
            symbols, folds = _tree(text, ext)
            doc["folds"] = [list(f) for f in folds]
        except (ImportError, AttributeError, ValueError, TypeError, RuntimeError):
            pass
    if not reading and os.access("/usr/bin/ctags", os.X_OK):
        try:
            symbols = _tags(text, ext) or symbols
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
            pass
    if symbols:
        doc["symbols"] = symbols
        doc["outline"] = symbols
    imports, tasks, colours = [], [], []
    for number, line in enumerate(text.splitlines()[:16000], 1):
        if number == 1 and shebang:
            continue
        line = line.strip()[:500]
        if len(imports) < 120 and re.match(
            r"(?:from |import |use |require[ (]|#include|using )", line
        ):
            imports.append(["I", line[:150], number, 0])
        if len(tasks) < 120 and re.search(r"\b(TODO|FIXME|NOTE|HACK)\b", line):
            tasks.append(["!", line[:150], number, 0])
        if len(colours) < 60:
            for colour in re.findall(r"#[A-Fa-f0-9]{6}\b|#[A-Fa-f0-9]{3}\b", line)[:5]:
                colours.append(["#", colour, number, 0])
    doc.update(imports=imports, tasks=tasks, colours=colours)


def validate(info, lines):
    for key in ("symbols", "imports", "tasks", "colours", "outline"):
        rows = info.get(key)
        info[key] = (
            [
                row
                for row in rows[:400]
                if isinstance(row, list)
                and len(row) == 4
                and isinstance(row[0], str)
                and isinstance(row[1], str)
                and isinstance(row[2], int)
                and 1 <= row[2] <= lines
                and isinstance(row[3], int)
            ]
            if isinstance(rows, list)
            else []
        )
    folds = info.get("folds")
    return (
        {
            row[0]: row[1]
            for row in folds[:1500]
            if isinstance(row, list)
            and len(row) == 2
            and all(isinstance(n, int) for n in row)
            and 0 < row[0] < row[1] <= lines
        }
        if isinstance(folds, list)
        else {}
    )


def structure(info):
    from PySide6.QtWidgets import QTreeWidget, QTreeWidgetItem
    from PySide6.QtGui import QColor
    from PySide6.QtCore import Qt

    tree = QTreeWidget()
    tree.setHeaderLabels(["Structure", "Line"])
    tree.setColumnWidth(0, 380)
    for key in ("symbols", "imports", "tasks", "colours"):
        if not info.get(key):
            continue
        head = QTreeWidgetItem(tree, [key.title()])
        for _, text, line, _ in info[key]:
            row = QTreeWidgetItem(head, [text, str(line)])
            row.setData(0, Qt.UserRole, line)
            if key == "colours":
                row.setBackground(0, QColor(text))
                row.setForeground(
                    0, QColor("black" if QColor(text).lightness() > 128 else "white")
                )
        head.setExpanded(True)
    return tree
