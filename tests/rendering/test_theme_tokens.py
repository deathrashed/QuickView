"""Palette regression coverage for the HTML and raster Markdown paths."""

from html.parser import HTMLParser
import re
import tempfile
import unittest

from PySide6.QtGui import QColor, QImage, QPalette
from PySide6.QtWidgets import QApplication

from qv.desktop.theme import QUICKLOOK, breeze
from qv.rendering.markdown import markdown_html, markdown_pages


_app = QApplication.instance() or QApplication([])

DOCUMENT = b"""# Rendered Markdown

[Link](https://example.com), `inline code`, and <kbd>Esc</kbd>.

> A quotation.

> [!WARNING]
> A warning.

| Name | Value |
| --- | --- |
| Token | Surface |

```python
def example():
    return 42
```
"""


def palettes():
    light = QPalette()
    for role, color in ((QPalette.Window, "#eff0f1"), (QPalette.WindowText, "#232629"),
                        (QPalette.Base, "#ffffff"), (QPalette.Button, "#fcfcfc"),
                        (QPalette.Highlight, "#3daee9")):
        light.setColor(role, QColor(color))
    return (("dark", QUICKLOOK), ("light", breeze(light)))


class ThemeTokens(unittest.TestCase):
    def test_html_uses_the_panel_palette_for_document_chrome(self):
        for scheme, palette in palettes():
            with self.subTest(scheme=scheme), tempfile.TemporaryFile() as source:
                source.write(DOCUMENT)
                source.flush()
                html = markdown_html(source.fileno(), "readme.md", palette, notes=False)["html"]
                css = html.split("<style>", 1)[1].split("</style>", 1)[0]
                self.assertEqual(css.count("{"), css.count("}"))
                self.assertIn(f"color-scheme: {scheme}", css)
                for selector, declaration in (
                    ("body", f"background: {palette['bg']}; color: {palette['text']}"),
                    ("code", f"background: {palette['surface_alt']}"),
                    (".code-block", f"border: 1px solid {palette['border']}"),
                    ("pre.highlight", f"background: {palette['surface_alt']}"),
                    ("th", f"background: {palette['surface_head']}"),
                    ("blockquote.alert-warning", f"border-left-color: {palette['warn']}"),
                ):
                    rule = re.search(rf"(?:^|\n){re.escape(selector)}\s*\{{([^}}]*)\}}", css)
                    self.assertIsNotNone(rule, selector)
                    self.assertIn(declaration, rule[1])
                if scheme == "light":
                    self.assertNotIn(QUICKLOOK["surface_alt"], css)

                class Tags(HTMLParser):
                    def handle_starttag(self, tag, attrs):
                        seen.add(tag)

                seen = set()
                parser = Tags()
                parser.feed(html)
                parser.close()
                self.assertLessEqual({"html", "h1", "a", "kbd", "blockquote", "details", "table"}, seen)

    def test_raster_background_uses_the_same_palette(self):
        for scheme, palette in palettes():
            with self.subTest(scheme=scheme), tempfile.TemporaryFile() as source:
                source.write(DOCUMENT)
                source.flush()
                pages = markdown_pages(source.fileno(), "readme.md", 400, 1, theme=palette)
                info, png = next(pages)
                image = QImage.fromData(png)
                self.assertFalse(image.isNull())
                self.assertEqual(image.pixelColor(0, 0).name(), palette["bg"])
                self.assertEqual(info["chapters"][0]["title"], "Rendered Markdown")
                # The middle of the fenced block has a full-width colour band.
                self.assertGreater(sum(image.pixelColor(image.width() // 2, y).name() == palette["surface_alt"]
                                       for y in range(image.height())), 10)
