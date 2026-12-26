"""Inspector sections for build, container, SQL, configuration and service files.

Everything is read from the displayed text, never by running the tool that
owns the format. The one action, running a make target, is explicit and
confirmed.
"""

import html
import json
import os
import re
import shlex
from shutil import which
from xml.parsers import expat

from PySide6.QtWidgets import QMenu, QMessageBox

from qv.preview.launch import _identity, _terminal

MAX_CHARS = 512_000
MAX_LINES = 20_000
MAX_ROWS = 400
MAX_TARGETS = 40
MAX_FIELD = 200
MAX_LISTED = 24

_KINDS = {
    "ini": "INI", "conf": "Configuration", "config": "Configuration", "editorconfig": "EditorConfig",
    "inf": "Setup Information", "theme": "Windows Theme", "dsn": "ODBC Data Source",
    "reg": "Windows Registry", "properties": "Java Properties", "xcconfig": "Xcode Configuration",
    "gitattributes": "Git Attributes", "cmake": "CMake",
    "proto": "Protocol Buffers", "graphql": "GraphQL", "sln": "Visual Studio Solution",
    "less": "Less", "scss": "SCSS",
    "xsd": "XML Schema", "wsdl": "WSDL", "resx": ".NET Resources", "xaml": "XAML",
    "dtd": "DTD", "iml": "IntelliJ Module", "vcproj": "Visual C++ Project",
    "rs": "Rust", "js": "JavaScript", "mjs": "JavaScript", "cjs": "JavaScript", "jsx": "JavaScript",
    "ts": "TypeScript", "tsx": "TypeScript", "mts": "TypeScript", "cts": "TypeScript",
}

_XML_LABELS = {
    "Configuration": {"add": "Settings", "setting": "Settings"},
    "XML Schema": {"element": "Elements", "complexType": "Complex Types", "simpleType": "Simple Types",
                   "attribute": "Attributes"},
    "WSDL": {"message": "Messages", "portType": "Port Types", "operation": "Operations",
             "binding": "Bindings", "service": "Services"},
    ".NET Resources": {"data": "Resources", "metadata": "Metadata"},
    "XAML": {},
    "IntelliJ Module": {"component": "Components", "sourceFolder": "Source Folders",
                        "orderEntry": "Order Entries"},
    "Visual C++ Project": {"VisualStudioProject": "Projects", "Platform": "Platforms",
                           "Configuration": "Configurations", "Filter": "Filters", "File": "Files"},
}

_API_LABELS = {
    "Protocol Buffers": {"message": "Messages", "service": "Services", "rpc": "RPCs", "enum": "Enums"},
    "GraphQL": {"type": "Types", "query": "Queries", "mutation": "Mutations", "input": "Inputs",
                "enum": "Enums", "interface": "Interfaces", "subscription": "Subscriptions",
                "fragment": "Fragments", "scalar": "Scalars", "union": "Unions"},
}

_RUST = re.compile(
    r"(?:(pub(?:\([^)]*\))?)\s+)?(?:async\s+)?(?:unsafe\s+)?(?:const\s+(?=fn\b))?"
    r"(fn|enum|struct|trait|mod|type|const|static)\s+(\w+)"
)
_JS = re.compile(
    r"(?:(export)\s+(?:default\s+)?)?(?:declare\s+)?(?:async\s+)?"
    r"(function|class|const|let|var|interface|type|enum)\s+([\w$]+)"
)
_SOURCE_KINDS = ("JavaScript", "TypeScript", "Rust")

# A leading dash would read as an option and anything else outside this set
# could be mistaken for make syntax, so only plain names are offered to run.
SAFE_TARGET = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.+-]{0,63}")

_MAKE_VAR = re.compile(r"(?:(?:export|override)\s+)*([A-Za-z_][\w.]*)\s*(?:::|[:?+!])?=")
# One linear pass: strings become '' (newlines kept), comments become their newlines,
# and quoted identifiers stay whole. Unterminated forms run to the end of the text.
_SQL_TOKEN = re.compile(
    r"--[^\n]*|/\*.*?(?:\*/|\Z)|'(?:[^']|'')*(?:'|\Z)|\"[^\"]*(?:\"|\Z)|`[^`]*(?:`|\Z)",
    re.DOTALL,
)
_ASSIGNMENT = re.compile(r"[A-Za-z_]\w*=")
_SQL_CREATE = re.compile(
    r"\s*create\s+(?:or\s+replace\s+)?(?:(?:global|local|temp|temporary|unlogged|unique|"
    r"materialized|virtual|recursive)\s+)*(table|view|index|function|procedure|trigger|"
    r"schema|type|sequence|extension|database)\s+(?:if\s+not\s+exists\s+|concurrently\s+)?"
    r"((?:\"[^\"]*\"|`[^`]*`|[\w.$\[\]])+)",
    re.IGNORECASE,
)
_SQL_DROP = re.compile(r"\s*(?:drop\s+\w+|truncate)\b", re.IGNORECASE)
_SQL_INSERT = re.compile(r"\s*insert\s+into\b", re.IGNORECASE)


def kind_of(name):
    low = name.lower()
    if low == ".gitignore":
        return "Git Ignore"
    if low.endswith((".profile", ".bashrc", ".bash_profile", ".bash_login", ".bash_aliases",
                     ".zshrc", ".zprofile", ".zshenv", ".zlogin", ".kshrc")):
        return "Shell Profile"
    if low in ("makefile", "gnumakefile") or low.endswith((".mk", ".makefile")):
        return "Makefile"
    if low in ("dockerfile", "containerfile") or low.startswith(("dockerfile.", "containerfile.")) \
            or low.endswith(".dockerfile"):
        return "Dockerfile"
    if low.endswith((".sql", ".ddl", ".qry")):
        return "SQL"
    if low.endswith(".desktop"):
        return "Desktop Entry"
    if low.endswith(".service"):
        return "Systemd Unit"
    return _KINDS.get(low.rpartition(".")[2]) if "." in low else None


def analyze(name, text):
    """Facts, an outline of (badge, name, right, level, line) rows and runnable targets."""
    kind = kind_of(name)
    lines = text[:MAX_CHARS].splitlines()
    truncated = len(text) > MAX_CHARS or len(lines) > MAX_LINES
    lines = lines[:MAX_LINES]
    parse = {"Makefile": _makefile, "Dockerfile": _dockerfile, "SQL": _sql,
             "Desktop Entry": _ini, "Systemd Unit": _ini, "CMake": _cmake,
             "Git Ignore": _ignore, "Git Attributes": _attributes, "Visual Studio Solution": _solution,
             "Less": _stylesheet, "SCSS": _stylesheet, "DTD": _dtd, "Shell Profile": _profile}.get(kind)
    if kind in _API_LABELS:
        facts, outline, targets = _api(lines, kind)
    elif kind in _SOURCE_KINDS:
        facts, outline, targets = _source(lines, kind)
    elif kind in _XML_LABELS and (kind != "Configuration" or text[:MAX_CHARS].lstrip().startswith("<")):
        facts, outline, targets = _xml(lines, kind)
    else:
        facts, outline, targets = parse(lines) if parse else _config(lines, kind)
    return {
        "kind": kind,
        "facts": [(key, _clip(value)) for key, value in facts],
        "outline": [(b, _clip(n), r, lv, ln) for b, n, r, lv, ln in outline[:MAX_ROWS]],
        "targets": targets[:MAX_TARGETS],
        "truncated": truncated,
    }


def _clip(value):
    value = str(value)
    return value if len(value) <= MAX_FIELD else value[:MAX_FIELD - 1] + "…"


def _listed(items):
    items = list(items)
    shown = ", ".join(_clip(item) for item in items[:MAX_LISTED])
    return shown + f", … +{len(items) - MAX_LISTED}" if len(items) > MAX_LISTED else shown


def _rule(line):
    """Targets of a `targets: prerequisites` line, or None for anything else."""
    colon = line.find(":")
    head = line[:colon]
    if colon < 1 or "=" in head or "#" in head:
        return None
    rest = line[colon + 1:]
    rest = rest.removeprefix(":")
    # `:=` assignments and target-specific variables are not rules.
    if rest.startswith("=") or _MAKE_VAR.match(rest.strip()):
        return None
    return head.split()


def _makefile(lines):
    rows, targets, phony, variables, seen = [], [], set(), set(), set()
    includes, default, continued = 0, None, False
    for number, raw in enumerate(lines, 1):
        was_continued, continued = continued, raw.rstrip().endswith("\\")
        s = raw.strip()
        if raw.startswith("\t") or was_continued or not s or s.startswith("#"):
            continue
        if re.match(r"\.PHONY\s*:", s):
            phony.update(s.split(":", 1)[1].split())
        elif re.match(r"-?(?:include|sinclude)\s", s):
            includes += 1
        elif m := _MAKE_VAR.match(s):
            if m[1] not in variables:
                variables.add(m[1])
                rows.append(("variable", m[1], "variable", 0, number))
        elif (names := _rule(s)) is not None:
            for target in names:
                if target.startswith(".") or "%" in target or target in seen:
                    continue
                seen.add(target)
                rows.append(("target", target, "", 0, number))
                if default is None and "$" not in target:
                    default = target
                if SAFE_TARGET.fullmatch(target):
                    targets.append((target, number))
    rows = [(b, n, "phony" if n in phony else r, lv, ln) for b, n, r, lv, ln in rows]
    facts = [("Targets", str(len(seen)))]
    if default:
        facts.append(("Default Target", default))
    facts += [("Phony Targets", str(len(phony))), ("Variables", str(len(variables))),
              ("Includes", str(includes))]
    return facts, rows, targets


def _dockerfile(lines):
    rows, images, ports, unpinned = [], {}, {}, {}
    user, count, continued, healthcheck, command = None, 0, False, False, None
    for number, raw in enumerate(lines, 1):
        was_continued, continued = continued, raw.rstrip().endswith("\\")
        s = raw.strip()
        if was_continued or not s or s.startswith("#"):
            continue
        word, _, rest = s.partition(" ")
        word, args = word.upper(), rest.split()
        count += 1
        if word == "FROM":
            args = [a for a in args if not a.startswith("--")]
            if not args:
                continue
            stage = args[2] if len(args) >= 3 and args[1].lower() == "as" else None
            rows.append(("stage", stage or args[0], "", 0, number))
            images[args[0]] = None
            image = args[0]
            if image != "scratch" and "$" not in image and "@" not in image \
                    and (":" not in image.rsplit("/", 1)[-1] or image.endswith(":latest")):
                unpinned[image] = None
            user, healthcheck, command = None, False, None
        elif word == "EXPOSE":
            ports.update(dict.fromkeys(args))
        elif word == "USER" and args:
            user = args[0]
        elif word == "HEALTHCHECK":
            healthcheck = True
        elif word in ("CMD", "ENTRYPOINT"):
            program = _program(rest)
            command = f"{word.title()}: {program}" if program else None
    facts = [("Stages", str(len(rows))), ("Base Images", _listed(images)),
             ("Instructions", str(count))]
    if ports:
        facts.append(("Exposed Ports", _listed(ports)))
    facts.append(("Final User", user or "root (default)"))
    facts.append(("Healthcheck", "Yes" if healthcheck else "No"))
    if unpinned:
        facts.append(("Unpinned Images", _listed(unpinned)))
    if command:
        facts.append(("Starts With", command))
    return facts, rows, []


def _program(rest):
    """Only the program a CMD or ENTRYPOINT starts: arguments and env values can hold secrets."""
    try:
        words = json.loads(rest)
    except RecursionError:
        return ""
    except ValueError:
        if rest.lstrip().startswith("["):
            return ""
        try:
            return next((w for w in shlex.split(rest) if not _ASSIGNMENT.match(w)), "")
        except ValueError:
            return ""
    return words[0] if isinstance(words, list) and words and isinstance(words[0], str) else ""


def _mask(match):
    token = match[0]
    if token[0] == "'":
        return "''" + "\n" * token.count("\n")
    if token[0] in "\"`":
        return token
    return "\n" * token.count("\n")


def _sql(lines):
    # shortcut: dollar-quoted bodies are scanned as plain SQL, upgrade with a real SQL lexer.
    text = _SQL_TOKEN.sub(_mask, "\n".join(lines))
    clean = text.split("\n")
    counts, rows, inserts, destructive = {}, [], 0, 0
    for number, line in enumerate(clean, 1):
        if m := _SQL_CREATE.match(line):
            kind = m[1].lower()
            counts[kind] = counts.get(kind, 0) + 1
            rows.append(("f" if kind in ("function", "procedure", "trigger") else "·",
                         m[2].strip('"`[]'), kind, 0, number))
        elif _SQL_INSERT.match(line):
            inserts += 1
        elif _SQL_DROP.match(line):
            destructive += 1
    facts = [("Statements", str(text.count(";")))]
    for label, kinds in (("Tables", ("table",)), ("Views", ("view",)), ("Indexes", ("index",)),
                         ("Functions", ("function", "procedure")), ("Triggers", ("trigger",))):
        if n := sum(counts.get(k, 0) for k in kinds):
            facts.append((label, str(n)))
    if inserts:
        facts.append(("Inserts", str(inserts)))
    if destructive:
        facts.append(("Destructive", str(destructive)))
    return facts, rows, []


def _command(value):
    try:
        words = shlex.split(value)
    except ValueError:
        return None
    # systemd prefixes and desktop field codes are not part of the program name.
    return words[0].lstrip("-@:+!") if words and not words[0].startswith("%") else None


def _xml(lines, kind):
    labels = _XML_LABELS[kind]
    rows, counts = [], {}
    parser = expat.ParserCreate()

    def start(tag, attrs):
        tag = tag.rpartition(":")[2]
        label = "Elements" if kind == "XAML" else labels.get(tag)
        if label:
            counts[label] = counts.get(label, 0) + 1
            name = attrs.get("name") or attrs.get("Name") or attrs.get("x:Name")
            if kind == "Configuration":
                name = attrs.get("key") or name
            if len(rows) < MAX_ROWS:
                rows.append(("·", name or tag, _clip(tag) if name else "", 0, parser.CurrentLineNumber))

    def reject_doctype(*args):
        raise expat.ExpatError("Doctype disabled")

    parser.StartDoctypeDeclHandler = reject_doctype
    parser.StartElementHandler = start
    try:
        parser.Parse("\n".join(lines), True)
    except expat.ExpatError:
        pass  # Preserve complete declarations in a truncated or unfinished preview.
    finally:
        parser.StartElementHandler = None
    return list(counts.items()) or [("Declarations", 0)], rows, []


def _dtd(lines):
    labels = {"ELEMENT": "Elements", "ENTITY": "Entities", "ATTLIST": "Attribute Lists",
              "NOTATION": "Notations"}
    rows, counts = [], {}
    text = re.sub(r"""<!--.*?(?:-->|\Z)|"[^"]*"?|'[^']*'?""",
                  lambda m: "\n" * m[0].count("\n"), "\n".join(lines), flags=re.DOTALL)
    for number, raw in enumerate(text.split("\n"), 1):
        for m in re.finditer(r"<!([A-Z]+)\s+(?:%\s+)?([\w.:-]+)", raw):
            if label := labels.get(m[1]):
                counts[label] = counts.get(label, 0) + 1
                rows.append(("·", m[2], m[1].lower(), 0, number))
    return list(counts.items()) or [("Declarations", 0)], rows, []


def _profile(lines):
    rows, counts = [], {}
    clean = re.sub(r"""#[^\n]*|'[^']*'?|"(?:\\.|[^"\\])*"?""",
                   lambda m: " " + "\n" * m[0].count("\n"), "\n".join(lines), flags=re.DOTALL)
    for number, raw in enumerate(clean.split("\n"), 1):
        s = raw.strip()
        if m := re.match(r"export\s+([A-Za-z_]\w*)(?=\+?=|\s|$)", s):
            label, detail = "Exports", "export"
        elif m := re.match(r"([A-Za-z_]\w*)\+?=", s):
            label, detail = "Variables", "variable"
        elif m := re.match(r"alias\s+(?:-[gs]\s+)?([\w.-]+)=", s):
            label, detail = "Aliases", "alias"
        elif (m := re.match(r"function\s+([\w.-]+)", s)) or (m := re.match(r"([\w.-]+)\s*\(\s*\)", s)):
            label, detail = "Functions", "function"
        elif m := re.match(r"(?:setopt|unsetopt|shopt\s+-[su])\s+([\w-]+)", s):
            label, detail = "Options", "option"
        else:
            continue
        counts[label] = counts.get(label, 0) + 1
        rows.append(("f" if detail == "function" else detail, m[1], detail, 0, number))
    return list(counts.items()) or [("Declarations", 0)], rows, []


def _code_lines(lines, graphql=False, javascript=False):
    # Keep line numbers intact when skipping multiline comments or descriptions.
    pattern = r'#[^\n]*|""".*?(?:"""|\Z)' if graphql else r"//[^\n]*|/\*.*?(?:\*/|\Z)"
    pattern += r'|"(?:\\.|[^"\\\n])*"?' + r"|'(?:\\.|[^'\\\n])*'?"
    if javascript:
        pattern += r"|\x60(?:\\.|[^\x60\\])*\x60?"
    clean = re.sub(pattern, lambda m: " " + "\n" * m[0].count("\n"), "\n".join(lines), flags=re.DOTALL)
    return clean.split("\n")


def _source(lines, kind):
    # shortcut: scan named declaration starts, leave signatures and nesting to the source worker.
    rust = kind == "Rust"
    pattern = _RUST if rust else _JS
    labels = {"fn": "Functions", "function": "Functions", "class": "Classes", "mod": "Modules",
              "enum": "Enums", "struct": "Structs", "trait": "Traits", "type": "Types",
              "interface": "Interfaces"}
    rows, counts = [], {}
    public = 0
    for number, raw in enumerate(_code_lines(lines, javascript=not rust), 1):
        s = raw.strip()
        if m := pattern.match(s):
            visibility, detail, name = m.groups()
            if not rust and detail in ("const", "let", "var") and re.match(
                r"\s*=\s*(?:async\s+)?(?:function\b|(?:\([^)]*\)|[\w$]+)\s*=>)", s[m.end():]
            ):
                detail = "function"
            label = labels.get(detail, "Bindings")
            counts[label] = counts.get(label, 0) + 1
            if visibility in ("pub", "export"):
                public += 1
                detail = ("public " if rust else "exported ") + detail
        elif not rust and (m := re.match(r"(?:module\.)?exports\.([\w$]+)\s*=", s)):
            public += 1
            detail, name = "export", m[1]
        elif not rust and (m := re.match(r"export\s*\{([^}]*)\}", s)):
            for entry in m[1].split(","):
                if alias := re.fullmatch(r"(?:[\w$]+\s+as\s+)?([\w$]+)", entry.strip()):
                    public += 1
                    if len(rows) < MAX_ROWS:
                        rows.append(("export", alias[1], "export", 0, number))
            continue
        else:
            continue
        declaration = detail.split()[-1]
        badge = {"fn": "f", "function": "f", "const": "variable", "static": "variable",
                 "let": "variable", "var": "variable"}.get(declaration, declaration)
        rows.append((badge, name, detail, 0, number))
    if public:
        counts["Public Items" if rust else "Exports"] = public
    return list(counts.items()), rows, []


def _api(lines, kind):
    labels = _API_LABELS[kind]
    rows, counts = [], {}
    for number, raw in enumerate(_code_lines(lines, kind == "GraphQL"), 1):
        m = re.match(r"\s*(\w+)\s+([A-Za-z_]\w*)", raw)
        if m and m[1] in labels:
            label = labels[m[1]]
            counts[label] = counts.get(label, 0) + 1
            rows.append(("·", m[2], m[1], 0, number))
    return list(counts.items()) or [("Declarations", 0)], rows, []


def _solution(lines):
    rows, projects = [], 0
    configurations = False
    for number, raw in enumerate(lines, 1):
        s = raw.strip()
        if s.startswith("GlobalSection("):
            configurations = s.startswith("GlobalSection(SolutionConfigurationPlatforms)")
        elif s == "EndGlobalSection":
            configurations = False
        elif configurations and "=" in s:
            rows.append(("·", s.partition("=")[0].strip(), "configuration", 0, number))
        elif m := re.match(r'Project\("[^"]+"\)\s*=\s*"([^"]+)"', s):
            projects += 1
            rows.append(("§", m[1], "project", 0, number))
    return [("Projects", projects), ("Configurations", len(rows) - projects)], rows, []


def _stylesheet(lines):
    # shortcut: one declaration per line, upgrade for minified stylesheets.
    rows, variables = [], 0
    for number, raw in enumerate(_code_lines(lines), 1):
        s = raw.strip()
        if m := re.match(r"([@$][\w-]+)\s*:", s):
            variables += 1
            rows.append(("variable", m[1], "variable", 0, number))
        elif m := re.match(r"([.#&*\w:][^{};]*)\{", s):
            rows.append(("·", m[1].strip(), "rule", 0, number))
    return [("Variables", variables), ("Rules", len(rows) - variables)], rows, []


def _ignore(lines):
    rows, exceptions = [], 0
    for number, raw in enumerate(lines, 1):
        if not raw.strip() or raw.startswith("#"):
            continue
        negated = raw.startswith("!")
        pattern = raw.removeprefix("!").rstrip()
        if len(pattern) >= 2 and pattern[0] in "'\"" and pattern.endswith(pattern[0]):
            pattern = pattern[1:-1]
        pattern = re.sub(r"\\([ !#])", r"\1", pattern)
        kind = "exception" if negated else "pattern"
        exceptions += negated
        rows.append((kind, pattern, kind, 0, number))
    return [("Rules", len(rows)), ("Exceptions", exceptions)], rows, []


def _attributes(lines):
    rows, attributes = [], 0
    for number, raw in enumerate(lines, 1):
        if raw.lstrip().startswith("#"):
            continue
        try:
            fields = shlex.split(raw)
        except ValueError:
            continue
        if len(fields) > 1:
            attributes += len(fields) - 1
            rows.append(("·", fields[0], "pattern", 0, number))
    return [("Patterns", len(rows)), ("Attributes", attributes)], rows, []


def _cmake(lines):
    # shortcut: scan command starts, upgrade for multiline strings and bracket comments.
    rows, targets = [], 0
    for number, raw in enumerate(lines, 1):
        if m := re.match(r"\s*([A-Za-z_]\w*)\s*\(", raw):
            if m[1].lower() in ("add_executable", "add_library", "add_custom_target"):
                targets += 1
            rows.append(("f", m[1], "command", 0, number))
    return [("Commands", len(rows)), ("Targets", targets)], rows, []


def _config(lines, kind):
    key = {
        "Windows Registry": r'("[^"]+"|@)\s*=',
        "Java Properties": r"([^\s:=!#]+)[\s:=]",
        "Xcode Configuration": r"(\w+)(?:\[[^\]]*\])*\s*=",
    }.get(kind, r"([\w.-]+)\s*[:=]")
    rows = []
    sections = 0
    continued = False
    for number, raw in enumerate(lines, 1):
        s = raw.strip()
        if kind == "Java Properties":
            if not continued and s.startswith(("#", "!")):
                continue
            was_continued = continued
            continued = (len(raw) - len(raw.rstrip("\\"))) % 2 == 1
            if was_continued:
                continue
        if not s or s.startswith(("#", ";")):
            continue
        if s.startswith("[") and s.endswith("]"):
            sections += 1
            rows.append(("§", s[1:-1], "", 0, number))
        elif m := re.match(key, s):
            rows.append(("key", m[1].strip('"'), "key", 1 if sections else 0, number))
    facts = [("Sections", sections)] if sections else []
    return facts + [("Keys", len(rows) - sections)], rows, []


def _ini(lines):
    rows, values, group = [], {}, None
    for number, raw in enumerate(lines, 1):
        s = raw.strip()
        if s.startswith("[") and s.endswith("]"):
            group = s[1:-1]
            rows.append(("§", group, "", 0, number))
        elif group and "=" in s and not s.startswith(("#", ";")):
            key, _, value = s.partition("=")
            values.setdefault((group, key.strip()), value.strip())
    def get(group, key):
        return values.get((group, key))

    facts = []
    if ("Desktop Entry", "Name") in values or ("Desktop Entry", "Exec") in values:
        entry = "Desktop Entry"
        for key in ("Name", "Type", "Comment"):
            if get(entry, key):
                facts.append((key, get(entry, key)))
        program = _command(get(entry, "Exec") or "")
        if program:
            facts.append(("Command", program))
        for key, label in (("Terminal", "Terminal"), ("NoDisplay", "Hidden")):
            if get(entry, key):
                facts.append((label, "Yes" if get(entry, key).lower() == "true" else "No"))
        for key in ("Categories", "Icon"):
            if get(entry, key):
                facts.append((key, ", ".join(p for p in get(entry, key).split(";") if p)))
    else:
        program = _command(get("Service", "ExecStart") or "")
        for label, group, key in (("Description", "Unit", "Description"), ("Type", "Service", "Type")):
            if get(group, key):
                facts.append((label, get(group, key)))
        if program:
            facts.append(("Command", program))
        for label, group, key in (("Restart", "Service", "Restart"), ("User", "Service", "User"),
                                  ("After", "Unit", "After"), ("Wanted By", "Install", "WantedBy")):
            if get(group, key):
                facts.append((label, get(group, key)))
    return facts, rows, []


def attach(window, shell, path, text, jump, *, report=None):
    """Add the file's sections to the inspector; return its kind, or None if unrecognised."""
    name = os.path.basename(path)
    kind = kind_of(name)
    if not kind:
        return None
    info = report or analyze(name, text)
    # The reading inspector already owns Git Ignore navigation and counts.
    if kind == "Git Ignore":
        return kind
    if kind in _SOURCE_KINDS and not info["outline"]:
        return None
    insp = shell.inspector
    insp.section(kind)
    if not text.strip():
        insp.note("No content to inspect.")
        return kind
    for key, value in info["facts"]:
        insp.kv(key, str(value)[:256])
    if kind in (*_SOURCE_KINDS, "Shell Profile") and not info["truncated"]:
        actions = []
        counts = dict(info["facts"])
        for title, names in (
            ("Exports", [n for _, n, detail, _, _ in info["outline"] if detail.startswith("export")]),
            ("Public Items", [n for _, n, detail, _, _ in info["outline"] if detail.startswith("public ")]),
            ("Functions", [n for badge, n, _, _, _ in info["outline"] if badge == "f"]),
        ):
            if counts.get(title) == str(len(names)) and names and not any(n.endswith("…") for n in names):
                payload = "\n".join(dict.fromkeys(names))
                actions.append((f"Copy {title}", lambda _checked=False, value=payload:
                                window._copy_text(value, "Names copied")))
        if actions:
            insp.file_actions(actions)
    if info["truncated"]:
        insp.note(f"Only the first {MAX_LINES:,} lines were analysed.")
    if info["outline"]:
        insp.section(f"{kind} Outline")
        insp.symbols([(b, n, r, lv, lambda ln=ln: jump(ln)) for b, n, r, lv, ln in info["outline"]])
    if kind == "Makefile" and info["targets"]:
        _run_targets(window, shell, path, info["targets"])
    return kind


def _run_targets(window, shell, path, targets):
    original = _identity(window, path)
    # The window stages the identity of the text it loaded; a different file now is not offered.
    staged = getattr(shell, "build_identity", None)
    if not original or (staged is not None and staged != original):
        return
    directory, base = os.path.dirname(path) or "/", os.path.basename(path)

    def run(target):
        make, terminal = which("make"), _terminal()
        if not make or not terminal:
            window.notify("make or a terminal was not found", "failure")
            return
        shown = shlex.join(["make", "-C", directory, "-f", base, "--", target])
        answer = QMessageBox.question(
            window,
            "Run Make Target",
            f"<p>Run this in a terminal?</p><p><code>{html.escape(shown)}</code></p>"
            f"<p>Directory: <b>{html.escape(directory)}</b></p>"
            "<p>This runs outside the preview sandbox with your account’s permissions. "
            "The target’s recipe can do anything. Only run makefiles you trust.</p>",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        if window._shell is not shell or original != _identity(window, path):
            window.notify("File changed. Reopen the preview first.", "failure")
            return
        window._launch([*terminal, make, "-C", directory, "-f", base, "--", target], path, dismiss=False)

    insp = shell.inspector
    count = len(targets)
    insp.section("Run Target", f"{count} target{'s' * (count != 1)}",
                 hint="Opens a terminal. Nothing runs until you confirm.")
    from qv.desktop import theme
    icon = theme.icon("play", theme.BLAZE)
    rows = insp.items([(icon, f"Run {target}", f"Line {line}", lambda name=target: run(name))
                       for target, line in targets])
    if shell is window._shell:
        button = shell.bar.add_button("Run Target", "Run Make Target")
        button.setIcon(icon)
        button.setFixedWidth(button.fontMetrics().horizontalAdvance(button.text()) + 54)
        menu = QMenu(button)
        for (target, _), row in zip(targets, rows):
            menu.addAction(target).triggered.connect(row.click)
        button.setMenu(menu)
