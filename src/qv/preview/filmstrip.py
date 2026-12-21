import os
import stat

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QShortcut
from PySide6.QtWidgets import QSizePolicy

from qv.app import window
from qv.desktop import config


class FilmPreview(window.QuickView):
    def __init__(self, owner, strip=None):
        super().__init__(owner)
        self.setWindowFlags(Qt.Widget)
        self.setObjectName('filmPreview' if strip is not None else 'repositoryPreview')
        self.setAccessibleName('File Preview')
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.setMinimumHeight(96)
        self.titlebar.hide()
        self.grip.hide()
        self.panel.graphicsEffect().setEnabled(False)
        self._side_open = False
        self._history = []
        self.tree = None
        self.strip = strip
        for shortcut in self.findChildren(QShortcut):
            shortcut.setContext(Qt.WidgetShortcut)
        self.delay = QTimer(self, interval=150, singleShot=True)
        if strip is not None:
            self.delay.timeout.connect(self.load_selection)
            strip.currentItemChanged.connect(self.select)
            self.select(strip.currentItem())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._shell:
            self._fit_footer(self._shell)
        shell = self._primary._shell
        if shell and self.width() < 240 and shell.current_mode == 'Filmstrip' and shell.side_btn.isChecked():
            shell.side_btn.setChecked(False)

    def _place_panel(self):
        self.panel.setGeometry(self.rect())

    def set_panel_size(self, w, h):
        self._place_panel()

    def fit_overlay(self):
        self._place_panel()

    def _fit_footer(self, shell):
        room = self.height() - shell.bar.height() - shell.status.HEIGHT
        compact = room < 5 * self.fontMetrics().lineSpacing() or shell.bar.isHidden()
        shell.status.setFixedHeight(0 if compact else shell.status.HEIGHT)

    def _make_shell(self, *args, **kwargs):
        shell = super()._make_shell(*args, **kwargs)
        self._fit_footer(shell)
        if hasattr(shell, 'path_bar'):
            shell.path_bar.hide()
        self.panel.graphicsEffect().setEnabled(False)
        return shell

    def show_file(self, path, **kwargs):
        if path != self.current_path:
            self._primary._open_folder_child(path)
            return
        super().show_file(path, **dict(kwargs, activate=False))

    def stop(self):
        self.delay.stop()
        self._live.watch()
        self.tree = None
        self.current_path = self.current_kind = None
        self.clear_content()
        self._drop_members()
        if self._prefetch_job:
            self._prefetch_job.cancel()
            self._prefetch_job = None

    def select(self, item):
        self.stop()
        if item:
            self.delay.start()

    def tree_has_focus(self):
        return self.tree is not None and self.tree.hasFocus()

    def load_selection(self):
        owner = self._primary
        if owner._folder_view is not self.strip:
            return
        self.preview_path(owner._folder_item_path(self.strip.currentItem()))

    def preview_path(self, path):
        owner = self._primary
        if not path or config.sensitive(path, window.SETTINGS):
            self.show_message('Preview hidden by Protected Files')
            return
        try:
            mode = os.lstat(path).st_mode
            if stat.S_ISDIR(mode):
                entries, _ = owner._list_folder(path, nested=True)
                self.tree = owner._folder_items(path, entries, nested_tree=True)
                self.tree.setAccessibleName(os.path.basename(path))
                self.content.addWidget(self.tree)
            elif stat.S_ISREG(mode):
                self.selection = [path]
                self.current_path = path
                self.show_file(path)
            else:
                self.show_message('Preview unavailable')
        except OSError as error:
            self.show_message(str(error))
