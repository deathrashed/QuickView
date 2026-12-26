"""The window capabilities available to format presenters."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from string import Template
from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from PySide6.QtWidgets import QFrame, QStackedLayout, QStackedWidget, QWidget

    from qv.preview.views import Shell


class PreviewRenderRequest(Protocol):
    """One replaceable worker stream for the active preview."""

    def start(
        self,
        path: str,
        request: dict[str, object],
        on_frame: Callable[[bytes], None],
        on_done: Callable[[bool, str], None] | None = None,
    ) -> None: ...

    def cancel(self) -> None: ...


@runtime_checkable
class PreviewHost(Protocol):
    """Read the active preview state and ask the window to perform UI effects."""

    @property
    def theme(self) -> Mapping[str, str]: ...

    @property
    def _applied_settings(self) -> Mapping[str, object]: ...

    @property
    def current_path(self) -> str | None: ...

    @property
    def current_kind(self) -> str | None: ...

    @property
    def _shell(self) -> Shell | None: ...

    @property
    def panel(self) -> QFrame: ...

    @property
    def content(self) -> QStackedLayout: ...

    @property
    def render_request(self) -> PreviewRenderRequest: ...

    def _make_shell(
        self, icon: str, modes: Sequence[str] = (), mode: str | None = None,
        side: bool = True,
    ) -> Shell: ...

    def set_panel_size(self, w: int, h: int) -> None: ...

    def _set_theme_style(self, widget: QWidget, template: Template) -> None: ...

    def show_text(
        self, path: str, *, warning: str | None = None,
        log_page: dict[str, object] | None = None, language: str | None = None,
        stack: QStackedWidget | None = None,
    ) -> None: ...

    def show_message(
        self, text: str, action: tuple[str, Callable[[], None]] | None = None,
    ) -> None: ...

    def _copy_text(self, text: str, note: str) -> None: ...

    def notify(self, note: str, outcome: str = "success") -> None: ...

    def show_file(self, path: str, *, activate: bool = True, **options: object) -> None: ...

    def open_externally(self) -> None: ...


class PreviewPresenter(Protocol):
    """A callable the window dispatches after it has selected a format."""

    def __call__(self, host: PreviewHost, path: str, /) -> None: ...
