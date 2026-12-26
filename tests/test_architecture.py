"""Audit production imports and dialog constructors without loading QuickView."""

import ast
from importlib.util import resolve_name
from pathlib import Path
import unittest


SOURCE = Path(__file__).resolve().parents[1] / "src" / "qv"
UI_IMPORTS = ("PySide6.QtWidgets", "qv.app", "qv.preview")
LOWER_PACKAGES = {
    "artcraft", "desktop", "documents", "images", "ipc", "media",
    "preview", "rendering", "workers",
}

# Keep the established UI-free modules pinned even if they gain a bad import.
PURE_MODULES = {
    "documents/__init__.py",
    "documents/archive_manifest.py",
    "documents/binary_headers.py",
    "documents/data_files.py",
    "documents/extra_readers.py",
    "documents/mesh_materials.py",
    "documents/notes.py",
    "documents/offline_maps.py",
    "documents/point_cloud.py",
    "documents/project_files.py",
    "documents/readers.py",
    "documents/reading.py",
    "documents/reading_guides.py",
    "documents/remote_images.py",
    "documents/routes.py",
    "documents/structured.py",
    "documents/template_packages.py",
    "documents/template_tables.py",
    "documents/tensors.py",
    "images/__init__.py",
    "images/decode.py",
    "images/design_formats.py",
    "rendering/__init__.py",
    "rendering/document_io.py",
    "rendering/epub.py",
    "rendering/image.py",
    "rendering/log_page.py",
    "rendering/markdown.py",
    "rendering/pages.py",
    "rendering/pdf.py",
    "rendering/renderers.py",
    "rendering/sheets.py",
    "rendering/text.py",
}

# Existing upward dependencies may disappear. Add no new entries.
APP_IMPORT_BASELINE = {
    "artcraft/ui.py": {"qv.app.window", "qv.app.window.SandboxJob"},
    "desktop/tray.py": {"qv.app.clipboard.preview_clipboard"},
    "desktop/widget.py": {"qv.app.scratchpad.read_draft", "qv.app.scratchpad.save_draft"},
    "documents/extra_formats.py": {"qv.app.window", "qv.app.window.SETTINGS"},
    "documents/pdf_info.py": {"qv.app.window"},
    "images/tools.py": {
        "qv.app.window.SETTINGS", "qv.app.window.SandboxJob", "qv.app.window._guess_mime",
        "qv.app.window._siblings", "qv.app.window.image_from_raw",
    },
    "images/vector.py": {"qv.app.window.SandboxJob"},
    "media/inspector.py": {"qv.app.window.SandboxJob"},
    "preview/comparison.py": {"qv.app.window"},
    "preview/developer.py": {"qv.app.window.SETTINGS"},
    "preview/extra_widgets.py": {"qv.app.window.SETTINGS"},
    "preview/file_tools.py": {"qv.app.window.SandboxJob"},
    "preview/filmstrip.py": {"qv.app.window"},
    "preview/language_server.py": {"qv.app.window"},
    "preview/launch.py": {"qv.app.window.SETTINGS", "qv.app.window.friendly_time"},
    "preview/navigation.py": {"qv.app.window.SETTINGS", "qv.app.window._guess_mime"},
    "preview/quick_actions.py": {"qv.app.window.SandboxJob"},
    "preview/sunburst.py": {"qv.app.window._guess_mime"},
    "preview/views.py": {"qv.app.window.SETTINGS"},
}

DIALOG_BASELINE = {
    "app/reading_settings.py": 1,
    "media/tools.py": 1,
    "preview/developer.py": 1,
    "preview/file_tools.py": 1,
    "preview/quick_actions.py": 1,
}


def imports(tree, path):
    """Yield the full imported name, local binding, and source line."""
    package = ".".join(("qv", *Path(path).parts[:-1]))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for name in node.names:
                yield name.name, name.asname or name.name.split(".")[0], node.lineno
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level:
                module = resolve_name("." * node.level + module, package)
            for name in node.names:
                yield f"{module}.{name.name}", name.asname or name.name, node.lineno


def is_within(target, root):
    return target == root or target.startswith(root + ".")


def dialog_calls(tree, imported):
    names = {"QDialog"}
    names.update(binding for name, binding, _ in imported if name == "PySide6.QtWidgets.QDialog")
    return sorted(
        node.lineno for node in ast.walk(tree)
        if isinstance(node, ast.Call) and (
            isinstance(node.func, ast.Name) and node.func.id in names
            or isinstance(node.func, ast.Attribute) and node.func.attr == "QDialog"
        )
    )


class Architecture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not SOURCE.is_dir():
            raise FileNotFoundError(SOURCE)
        cls.trees = {
            path.relative_to(SOURCE).as_posix(): ast.parse(path.read_bytes(), filename=str(path))
            for path in sorted(SOURCE.rglob("*.py"))
        }
        cls.imports = {path: list(imports(tree, path)) for path, tree in cls.trees.items()}

    def assert_no_imports(self, paths, forbidden, guidance):
        violations = [
            f"{path}:{line} imports {target}"
            for path in paths
            for target, _, line in self.imports[path]
            if any(is_within(target, root) for root in forbidden)
        ]
        if violations:
            self.fail("\n".join([guidance, *violations]))

    def test_ipc_stays_qt_free(self):
        self.assert_no_imports(
            (path for path in self.imports if path.startswith("ipc/")),
            ("PySide6", "qv.app", "qv.preview"),
            "Keep IPC independent of Qt and the preview window.",
        )

    def test_workers_stay_headless(self):
        self.assert_no_imports(
            (path for path in self.imports if path.startswith("workers/")),
            UI_IMPORTS,
            "Keep worker imports headless and build widgets in the host process.",
        )

    def test_pure_decoders_stay_ui_free(self):
        self.assert_no_imports(
            sorted(PURE_MODULES & self.imports.keys()), UI_IMPORTS,
            "Keep decoder imports UI-free and render decoded values in a presenter.",
        )

    def test_lower_packages_do_not_add_app_imports(self):
        violations = [
            f"{path}:{line} imports {target}"
            for path, imported in self.imports.items()
            if path.split("/", 1)[0] in LOWER_PACKAGES
            for target, _, line in imported
            if is_within(target, "qv.app") and target not in APP_IMPORT_BASELINE.get(path, ())
        ]
        if violations:
            self.fail("\n".join([
                "Pass the window as qv.preview.host.PreviewHost instead of importing "
                "qv.app.window. Put shared non-UI code in its owning lower-level package.",
                *violations,
            ]))

    def test_presenters_never_import_app(self):
        self.assert_no_imports(
            (path for path in self.imports if path.startswith("preview/presenters/")),
            ("qv.app",),
            "Accept PreviewHost as an argument so presenters stay independent of qv.app.",
        )

    def test_no_new_direct_dialogs(self):
        violations = []
        for path, tree in self.trees.items():
            lines = dialog_calls(tree, self.imports[path])
            allowed = DIALOG_BASELINE.get(path, 0)
            if len(lines) > allowed:
                violations.append(f"{path}:{', '.join(map(str, lines))} "
                                  f"has {len(lines)} direct QDialog calls (allowed {allowed})")
        if violations:
            self.fail("\n".join(["Use the shared ThemedDialog for new dialogs.", *violations]))


class AuditSyntax(unittest.TestCase):
    def test_import_names_include_local_relative_and_type_checking_imports(self):
        tree = ast.parse(
            "from ...app import window as host\n"
            "import PySide6.QtGui\n"
            "if TYPE_CHECKING:\n"
            "    from qv import preview\n"
            "def render():\n"
            "    from PySide6 import QtWidgets as widgets\n"
        )
        self.assertCountEqual(imports(tree, "preview/presenters/demo.py"), [
            ("qv.app.window", "host", 1),
            ("PySide6.QtGui", "PySide6", 2),
            ("qv.preview", "preview", 4),
            ("PySide6.QtWidgets", "widgets", 6),
        ])
        self.assertFalse(is_within("qv.application", "qv.app"))

    def test_dialog_scan_counts_direct_calls_and_accepts_the_shared_subclass(self):
        tree = ast.parse(
            "from PySide6.QtWidgets import QDialog as Dialog, QDialogButtonBox\n"
            "class ThemedDialog(Dialog):\n"
            "    def __init__(self):\n"
            "        super().__init__()\n"
            "ThemedDialog()\n"
            "Dialog()\n"
            "QtWidgets.QDialog()\n"
            "QDialog()\n"
            "QDialogButtonBox()\n"
        )
        self.assertEqual(dialog_calls(tree, imports(tree, "preview/views.py")), [6, 7, 8])
