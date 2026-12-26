"""An offscreen presenter host with inspectable effects and no worker processes."""

import os
from unittest.mock import create_autospec

from PySide6.QtWidgets import QFrame, QStackedLayout

from qv.desktop import config, theme
from qv.preview.host import PreviewRenderRequest
from qv.preview.views import Shell
from tests.support.qt import app


class FakePreviewHost:
    """Build real preview widgets while recording host commands for assertions."""

    def __init__(self, *, current_path=None, current_kind=None, settings=None):
        self.current_path = current_path
        self.current_kind = current_kind
        self._applied_settings = config.load(os.devnull)
        self._applied_settings.update(settings or {})
        self.theme = theme.load("quicklook", app.palette(), preview=True)
        self.panel = QFrame()
        self.content = QStackedLayout(self.panel)
        self._shell: Shell | None = None
        self.render_request = create_autospec(PreviewRenderRequest, instance=True)
        self.text_previews = []
        self.messages = []
        self.notifications = []
        self.copied_text = []
        self.opened_files = []
        self.external_paths = []

    def _make_shell(self, icon, modes=(), mode=None, side=True):
        self._shell = Shell(self.theme, icon, modes, mode, side=side,
                            preferences=self._applied_settings)
        self.content.addWidget(self._shell)
        return self._shell

    def set_panel_size(self, w, h):
        self.panel.resize(w, h)

    def _set_theme_style(self, widget, template):
        widget.setProperty("quickviewThemeStyle", template.template)
        widget.setStyleSheet(template.substitute(self.theme))

    def show_text(self, path, *, warning=None, log_page=None, language=None, stack=None):
        self.text_previews.append((path, dict(
            warning=warning, log_page=log_page, language=language, stack=stack,
        )))

    def show_message(self, text, action=None):
        self.messages.append((text, action))

    def _copy_text(self, text, note):
        self.copied_text.append(text)
        self.notify(note)

    def notify(self, note, outcome="success"):
        self.notifications.append((note, outcome))

    def show_file(self, path, *, activate=True, **options):
        self.opened_files.append((path, activate, options))
        self.current_path = path

    def open_externally(self):
        if self.current_path is not None:
            self.external_paths.append(self.current_path)
