"""Guide shortcuts and checklists use only the previewed document."""

import unittest
from unittest.mock import Mock

from PySide6.QtWidgets import QLabel, QPushButton, QWidget

from qv.documents import notes_ui
from tests.documents import test_notes
from tests.preview import test_text_insights
from tests.support.qt import app


class ReadingGuides(unittest.TestCase):
    setUp = test_text_insights.TextInsights.setUp
    click = test_text_insights.TextInsights.click
    open = test_text_insights.TextInsights.open
    frame = test_text_insights.TextInsights.frame
    preview = test_text_insights.TextInsights.preview

    def markdown(self, name, text):
        path = self.root / name
        doc = test_notes.Notes().render(text)
        jump = Mock()
        notes_ui.show_note(self.w, str(path), QWidget(), doc, jump)
        self.labels = [v.text() for v in self.w._shell.inspector.findChildren(QLabel)]
        return jump

    def test_readme_jumps_use_worker_ids_and_return_to_formatted(self):
        jump = self.markdown(
            "readme.MD", "# App\n## Installation\n## Quick Start\n## Installation"
        )
        self.assertIn("Readme", self.labels)
        self.w._shell.activate_mode("Outline")
        self.click("Next Setup Section")
        self.assertEqual(self.w._shell.current_mode, "Formatted")
        jump.assert_called_once_with("installation")
        self.click("Next Setup Section")
        self.assertNotEqual(jump.call_args.args[0], "installation")

    def test_agent_instructions_omit_missing_topics(self):
        for name in ("AGENTS.md", "CLAUDE.md"):
            jump = self.markdown(
                name, "# Project\n## Running Tests\n## Security Rules\n"
            )
            self.assertIn("Agent Instructions", self.labels)
            self.click("Next Test Section")
            jump.assert_called_once_with("running-tests")
            self.assertNotIn(
                "Next Setup Section",
                [b.text() for b in self.w._shell.findChildren(QPushButton)],
            )

    def test_skill_keeps_properties_and_copies_just_name(self):
        jump = self.markdown(
            "SKILL.md",
            "---\nname: local-example\ndescription: Example\n---\n# Skill\n## When to Use\n",
        )
        self.assertIn("Skill", self.labels)
        self.assertIn("Frontmatter", self.labels)
        self.click("Copy Skill Name")
        self.assertEqual(app.clipboard().text(), "local-example")
        self.click("Next Usage Section")
        jump.assert_called_once_with("when-to-use")

    def test_generic_markdown_copies_only_open_task_text(self):
        self.markdown(
            "memo.md",
            "# Plan\n- [ ] **Bring** tea\n- [x] Done\n- [ ] Another\n\n~~~\n- [ ] Code\n~~~",
        )
        self.assertIn("Document", self.labels)
        self.click("Copy Open Tasks")
        self.assertEqual(app.clipboard().text(), "- [ ] Bring tea\n- [ ] Another")

    def test_text_checklist_skips_completed_tasks_and_cycles(self):
        self.preview(
            "memo.txt", "Plan\n[x] Finished\n[ ] First\n- [ ] Second\nOrdinary [ ] note"
        )
        for index in (2, 3, 2):
            self.click("Next Open Task")
            self.assertEqual(self.w._code_view.textCursor().blockNumber(), index)
        self.click("Copy Open Tasks")
        self.assertEqual(app.clipboard().text(), "- [ ] First\n- [ ] Second")

    def test_overlapping_guide_topics_offer_one_shortcut_per_heading(self):
        self.markdown("AGENTS.md", "# Project\n## Test Commands")
        actions = [
            button.text()
            for button in self.w._shell.inspector.findChildren(QPushButton)
            if button.text().endswith(" Section")
        ]
        self.assertEqual(len(actions), 1)

    def test_task_copy_uses_labels_only(self):
        self.markdown(
            "note.md",
            "- [ ] Read [docs](https://example.invalid/private)\n    - [x] Done\n    - [ ] Reply",
        )
        self.click("Copy Open Tasks")
        self.assertEqual(app.clipboard().text(), "- [ ] Read docs\n- [ ] Reply")
