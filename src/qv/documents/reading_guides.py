"""Shortcuts derived solely from the current preview's headings and tasks."""

import re
from html.parser import HTMLParser
from itertools import cycle
from pathlib import Path

_ROLES = {
    "readme": "Readme",
    "skill": "Skill",
    "agents": "Agent Instructions",
    "claude": "Agent Instructions",
}
_TOPICS = {
    "Setup": r"install(?:ation)?|setup|getting started|quick[- ]?start|prerequisites",
    "Usage": r"usage|when to use|how to use|examples?|invocation",
    "Workflow": r"workflow|steps|procedure|process|instructions",
    "Test": r"tests?|testing|validation|verification|checks",
    "Rule": r"rules?|constraints?|safety|security|guidelines|restrictions",
    "Command": r"commands?|build|scripts?",
}
_GUIDES = {
    "Readme": ("Setup", "Usage", "Command", "Test"),
    "Skill": ("Usage", "Workflow", "Rule", "Test"),
    "Agent Instructions": ("Rule", "Command", "Test", "Workflow"),
}


def guide(window, insp, path, toc, fields, navigate):
    source = Path(path)
    role = (
        _ROLES.get(source.stem.casefold(), "Document")
        if source.suffix.lower() not in (".mermaid", ".mmd")
        else "Document"
    )
    insp.section(role)
    actions = []
    name = fields.get("name")
    if (
        role == "Skill"
        and isinstance(name, str)
        and re.fullmatch(r"[\w.-]{1,100}", name)
    ):
        actions.append(
            ("Copy Skill Name", lambda: window._copy_text(name, "Skill name copied"))
        )
    used = set()
    for topic in _GUIDES.get(role, ()):
        matches = re.compile(r"\b(?:" + _TOPICS[topic] + r")\b", re.IGNORECASE)
        ids = [
            entry["id"]
            for entry in toc[:400]
            if entry["id"] not in used and matches.search(entry["title"])
        ]
        if ids:
            used.update(ids)
            sections = cycle(ids)
            actions.append(
                (
                    f"Next {topic} Section",
                    lambda checked=False, it=sections: navigate(next(it)),
                )
            )
    return actions


class _OpenTasks(HTMLParser):
    """Collect visible checkbox labels without following links or reading resources."""

    def __init__(self):
        super().__init__()
        self.tasks = []
        self.active = False

    def handle_starttag(self, tag, attrs):
        if tag == "li":
            self.active = dict(attrs).get("id") == f"qv-open-{len(self.tasks) + 1}"
            if self.active:
                self.tasks.append([])

    def handle_endtag(self, tag):
        if tag == "li":
            self.active = False

    def handle_data(self, data):
        if self.active:
            self.tasks[-1].append(data)


def copy_open(window, labels):
    window._copy_text(
        "\n".join(f"- [ ] {text}" for text in labels), "Open tasks copied"
    )


def copy_markdown_tasks(window, markup):
    parser = _OpenTasks()
    parser.feed(markup)
    parser.close()
    copy_open(window, (" ".join("".join(parts).split()) for parts in parser.tasks))


def checklist(window, insp, edit, jump):
    checkbox = re.compile(r"^[ \t]*(?:[-*+][ \t]+)?\[([ xX])\][ \t]+(\S.*)")
    pending = {}
    done = 0
    for number, line in enumerate(edit.toPlainText().split("\n"), 1):
        if match := checkbox.match(line):
            if match[1] == " ":
                pending[number] = match[2].strip()
            else:
                done += 1
    if not (done or pending):
        return
    insp.section("Tasks", f"{done:,} of {done + len(pending):,} completed")
    if not pending:
        return

    def advance():
        here = edit.textCursor().blockNumber() + 1
        jump(next((n for n in pending if n > here), next(iter(pending))))

    insp.file_actions(
        [
            ("Next Open Task", advance),
            ("Copy Open Tasks", lambda: copy_open(window, pending.values())),
        ]
    )
