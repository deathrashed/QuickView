import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    import tests  # noqa: F401 - Isolate HOME, XDG paths and session buses for direct runs.

from qv.app import window as q
from tests.support.qt import Job, app
from PySide6.QtTest import QTest


class Following(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.files = [Path(temp.name, name) for name in ("a.txt", "b.txt", "c.txt")]
        for path in self.files:
            path.write_text("example")
        patcher = patch.object(q, "SandboxJob", Job)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.w = q.QuickView()
        self.addCleanup(self.w.deleteLater)
        self.addCleanup(self.w.dismiss)
        self.w.show_files([str(self.files[1])])
        app.processEvents()

    def test_vertical_keys_and_find(self):
        w = self.w
        QTest.keyClick(w, q.Qt.Key_Up)
        self.assertEqual(w.current_path, str(self.files[0]))
        QTest.keyClick(w, q.Qt.Key_Down)
        self.assertEqual(w.current_path, str(self.files[1]))
        w._render_job.frame(b'{"text":"abc"}')
        w.open_find()
        QTest.keyClick(w._find_input, q.Qt.Key_Up)
        self.assertEqual(w.current_path, str(self.files[1]))

    def test_preview_arrows_work_with_keyboard_focus_on_the_view_selector(self):
        directory = self.files[0].parent / "photos"
        directory.mkdir()
        paths = [directory / path.with_suffix(".png").name for path in self.files]
        pix = q.QPixmap(24, 24)
        pix.fill(q.Qt.red)
        for path in paths:
            pix.save(str(path))
        w = self.w
        w.show_files([str(paths[1])])
        w._display_image(str(paths[1]), pix, "24×24")
        app.processEvents()
        button = w._shell._modes["Image"]
        button.setFocus(q.Qt.TabFocusReason)
        w.setAttribute(q.Qt.WA_KeyboardFocusChange, True)
        QTest.keyClick(button, q.Qt.Key_Right)
        self.assertEqual(w.current_path, str(paths[2]))

    def test_losing_focus_closes_unless_pinned_or_disabled(self):
        w = self.w
        other = q.QWidget()
        self.addCleanup(other.close)
        for pin, close, visible in ((True, "on", True), (False, "off", True), (False, "on", False)):
            with patch.dict(q.SETTINGS, close_on_blur=close):
                w.set_pinned(pin)
                w.activateWindow()
                QTest.qWait(30)
                other.show()
                other.activateWindow()
                QTest.qWait(380)
                self.assertEqual(w.isVisible(), visible)
                other.hide()

    def test_focus_return_and_dialog_dont_dismiss(self):
        from PySide6.QtWidgets import QDialog
        dialog = QDialog(self.w)
        dialog.setModal(True)
        dialog.show()
        QTest.qWait(350)
        self.assertTrue(self.w.isVisible())
        dialog.close()
        self.w.activateWindow()
        QTest.qWait(350)
        self.assertTrue(self.w.isVisible())

    def test_dolphin_selection_updates_without_requesting_focus(self):
        w = self.w
        w._dolphin_active = True
        with patch.object(w, "activateWindow") as activate:
            w._follow_selection("../file")
            self.assertEqual(w.current_path, str(self.files[1]))
            w._follow_selection(self.files[2].name)
            self.assertEqual(w.current_path, str(self.files[2]))
            activate.assert_not_called()
        self.assertTrue(w.isVisible())

    def test_grid_and_compact_use_dolphins_layout(self):
        from qv.desktop.dolphin_follow import adjacent
        self.assertEqual(adjacent(8, "up", 4, 10, False), 4)
        self.assertEqual(adjacent(3, "down", 4, 10, False), 7)
        self.assertEqual(adjacent(3, "up", 4, 10, False), 3)
        self.assertEqual(adjacent(3, "up", 4, 10, True), 2)
        self.assertEqual(adjacent(5, "down", 1, 10, False), 6)

    def test_originating_dolphin_can_keep_focus_then_lose_it(self):
        self.w._dolphin_active = True
        other = q.QWidget()
        self.addCleanup(other.close)
        other.show()
        other.activateWindow()
        QTest.qWait(380)
        self.assertTrue(self.w.isVisible())
        self.w._dolphin_active = False
        self.w._check_focus()
        self.assertFalse(self.w.isVisible())

    def test_bound_folder_routes_arrows_and_stops_following_on_close(self):
        w = self.w
        w._has_dolphin = True
        folder = self.files[0].parent
        sub = folder / "selected"
        sub.mkdir()
        (folder / "dolphin_follow.py").write_text(
            'print(\'[false, "selected"]\', flush=True)\n'
            'if input() == "up": print(\'[false, "c.txt"]\', flush=True)\n'
            'input()\n')
        with patch.object(q, "DOLPHIN_HELPER", str(folder / "dolphin_follow.py")):
            w.preview_request([str(sub)])
        # Pressing an arrow immediately after Space must still use Dolphin order.
        QTest.keyClick(w, q.Qt.Key_Up)
        for _ in range(60):
            if w.current_path == str(self.files[2]):
                break
            QTest.qWait(10)
        self.assertEqual(w.current_path, str(self.files[2]))
        w.dismiss()
        QTest.qWait(50)
        self.assertFalse(w.isVisible())
        self.assertIsNone(w._dolphin)

    def test_image_burst_and_focus_return_before_dolphin_is_ready(self):
        folder = self.files[0].parent / "photos"
        folder.mkdir()
        images = [folder / f"{n:02}.png" for n in range(10)]
        for image in images:
            pix = q.QPixmap(20, 20)
            pix.fill(q.Qt.red)
            pix.save(str(image))
        helper = folder.parent / "follow.py"
        log = folder.parent / "moves"
        helper.write_text(
            'import time, json, sys\ntime.sleep(.4)\n'
            'print(json.dumps([True, None, "local"]), flush=True)\n'
            f'with open({str(log)!r}, "w") as out:\n'
            ' for index, line in enumerate(sys.stdin, 1):\n'
            '  print(line.strip(), file=out, flush=True)\n'
            '  print(json.dumps([True, f"{index:02}.png", "local"]), flush=True)\n')
        w = self.w
        w._has_dolphin = True
        with patch.object(q, "DOLPHIN_HELPER", str(helper)):
            w.preview_request([str(images[0])])
        for _ in range(9):
            QTest.keyClick(w, q.Qt.Key_Right)
        other = q.QWidget()
        self.addCleanup(other.close)
        other.show()
        other.activateWindow()
        QTest.qWait(650)
        self.assertTrue(w.isVisible())
        self.assertEqual(w.current_path, str(images[-1]))
        self.assertEqual(log.read_text().splitlines(), ["right"] * 9)
        self.assertEqual(w.selection, [w.current_path])
        w.dismiss()
        QTest.qWait(30)

    def test_return_from_edit_restores_dolphin_order(self):
        self.w._has_dolphin = True
        folder = self.files[0].parent
        (folder / "dolphin_follow.py").write_text(
            'print(\'[false, "b.txt"]\', flush=True)\n'
            'if input() == "up": print(\'[false, "c.txt"]\', flush=True)\n'
            'input()\n')
        with patch.object(q, "DOLPHIN_HELPER", str(folder / "dolphin_follow.py")):
            self.w.preview_request([str(self.files[1])])
            self.w._edit_inline()
            QTest.keyClick(self.w._editor.editor, q.Qt.Key_Escape)
            self.assertIsNone(self.w._editor)
            QTest.keyClick(self.w, q.Qt.Key_Up)
            for _ in range(60):
                if self.w.current_path == str(self.files[2]):
                    break
                QTest.qWait(10)
            self.assertEqual(self.w.current_path, str(self.files[2]))
        self.w.dismiss()
        QTest.qWait(50)

    def test_accessibility_is_restored_only_after_opting_in(self):
        from qv.desktop import dolphin_follow

        for restore, follow, managed, expected in (
                ("on", "on", True, 1), ("off", "on", True, 0),
                ("on", "off", True, 0), ("on", "on", False, 0)):
            with patch.object(dolphin_follow, "desktop_accessibility") as access:
                dolphin_follow.restore_accessibility(
                    {"restore_accessibility": restore, "follow_dolphin": follow}, managed)
                QTest.qWait(50)
            self.assertEqual(access.call_count, expected, (restore, follow, managed))

    def test_preview_says_to_reopen_an_unreadable_dolphin_window(self):
        self.w._has_dolphin = True
        folder = self.files[0].parent
        (folder / "dolphin_follow.py").write_text(
            'print(\'[false, null, "unreadable"]\', flush=True)\ninput()\n')
        with patch.object(q, "DOLPHIN_HELPER", str(folder / "dolphin_follow.py")), \
             patch.object(self.w, "notify") as notify:
            self.w.preview_request([str(self.files[1])])
            QTest.qWait(400)
        self.assertIn("Arrow keys still work", notify.call_args.args[0])

    def test_preview_says_when_it_cannot_follow_dolphin(self):
        self.w._has_dolphin = True
        folder = self.files[0].parent
        (folder / "dolphin_follow.py").write_text(
            'for _ in range(2): print(\'[false, null, "no-access"]\', flush=True)\ninput()\n')
        with patch.object(q, "DOLPHIN_HELPER", str(folder / "dolphin_follow.py")), \
             patch.object(self.w, "notify") as notify:
            self.w.preview_request([str(self.files[1])])
            QTest.qWait(400)
            self.w.preview_request([str(self.files[2])])
            QTest.qWait(400)
        said = [call.args[0] for call in notify.call_args_list]
        self.assertEqual(len(said), 1, said)
        self.assertIn("accessibility", said[0])

    def test_helper_reports_accessibility_being_off(self):
        from io import StringIO
        from qv.desktop import dolphin_follow

        with patch.object(dolphin_follow, "desktop_accessibility", return_value=False), \
             patch("sys.stdout", new_callable=StringIO) as out:
            dolphin_follow.main(str(self.files[1]))
        self.assertEqual(out.getvalue(), '[false, null, "no-access"]\n')

    def test_helper_reports_a_dolphin_window_it_cannot_read(self):
        from io import StringIO
        from types import SimpleNamespace
        from qv.desktop import dolphin_follow

        atspi = SimpleNamespace(set_timeout=lambda *_: None)
        repository = SimpleNamespace(Atspi=atspi)
        with patch.dict(sys.modules, {"gi": SimpleNamespace(repository=repository), "gi.repository": repository}), \
             patch.dict(dolphin_follow.os.environ, {"WAYLAND_DISPLAY": ""}), \
             patch.object(dolphin_follow, "desktop_accessibility", return_value=True), \
             patch.object(dolphin_follow, "find_view", return_value=None), \
             patch.object(dolphin_follow, "follow_local") as local, \
             patch("sys.stdout", new_callable=StringIO) as out:
            dolphin_follow.main(str(self.files[1]), "preview", "off", "org.kde.dolphin-1", "/dolphin/Dolphin_1")
        self.assertEqual(out.getvalue(), '[false, null, "unreadable"]\n')
        local.assert_called_once()

    def test_helper_looks_again_before_giving_up_on_a_busy_dolphin(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock
        from io import StringIO
        from qv.desktop import dolphin_follow

        atspi = SimpleNamespace(set_timeout=lambda *_: None, StateType=MagicMock())
        repository = SimpleNamespace(Atspi=atspi)
        with patch.dict(sys.modules, {"gi": SimpleNamespace(repository=repository), "gi.repository": repository}), \
             patch.dict(dolphin_follow.os.environ, {"WAYLAND_DISPLAY": ""}), \
             patch.object(dolphin_follow, "desktop_accessibility", return_value=True), \
             patch.object(dolphin_follow, "find_view", side_effect=[None, None, (MagicMock(), MagicMock())]) as find, \
             patch.object(dolphin_follow, "matches_folder", return_value=False), \
             patch.object(dolphin_follow, "follow_local") as local, \
             patch("sys.stdout", new_callable=StringIO) as out:
            dolphin_follow.main(str(self.files[1]), "preview", "off", "org.kde.dolphin-1", "/dolphin/Dolphin_1")
        self.assertEqual((find.call_count, out.getvalue()), (3, ""))
        local.assert_not_called()

    def test_a_failure_to_follow_is_written_to_the_log(self):
        self.w._has_dolphin = True
        folder = self.files[0].parent
        (folder / "dolphin_follow.py").write_text(
            'import sys\nprint("follow: no view shows /x", file=sys.stderr, flush=True)\n'
            'print(\'[false, null, "unreadable"]\', flush=True)\ninput()\n')
        with patch.object(q, "DOLPHIN_HELPER", str(folder / "dolphin_follow.py")), \
             patch.object(self.w, "notify"), self.assertLogs("quickview", "WARNING") as logs:
            self.w.preview_request([str(self.files[1])])
            QTest.qWait(400)
        self.assertIn("no view shows /x", "\n".join(logs.output))

    def test_opt_out_and_multiple_requests_do_not_bind_dolphin(self):
        w = self.w
        w._has_dolphin = True
        with patch.dict(q.SETTINGS, follow_dolphin="off"):
            w.preview_request([str(self.files[0])])
            self.assertIsNone(w._dolphin)
        w.preview_request([str(f) for f in self.files])
        self.assertIsNone(w._dolphin)


class DolphinScrolling(unittest.TestCase):
    def test_reveal_uses_the_matched_window_and_an_existing_item(self):
        from unittest.mock import Mock
        from qv.desktop.dolphin_follow import reveal
        try:
            from gi.repository import Gio
        except ImportError:
            self.skipTest("PyGObject unavailable")
        frame = Mock()
        frame.get_accessible_id.return_value = "QApplication.Dolphin#2"
        frame.get_process_id.return_value = 123
        get_bus = patch.object(Gio, "bus_get_sync")
        bus = get_bus.start().return_value
        self.addCleanup(get_bus.stop)
        bus.call_sync.return_value = (True,)
        self.assertTrue(reveal(frame, "/tmp/A #1.txt"))
        calls = bus.call_sync.call_args_list
        self.assertEqual([call.args[3] for call in calls], ["isItemVisibleInAnyView", "openFiles"])
        self.assertEqual(calls[1].args[:2], ("org.kde.dolphin-123", "/dolphin/Dolphin_2"))
        self.assertEqual(calls[1].args[4].unpack(), (["file:///tmp/A%20%231.txt"], False))

        bus.reset_mock()
        bus.call_sync.return_value = (False,)
        self.assertFalse(reveal(frame, "/tmp/removed.txt"))
        self.assertEqual(bus.call_sync.call_count, 1)
        frame.get_accessible_id.return_value = "unknown"
        self.assertFalse(reveal(frame, "/tmp/other.txt"))
        self.assertEqual(bus.call_sync.call_count, 1)

    def test_dolphin_moves_before_the_preview_finishes_opening(self):
        from unittest.mock import MagicMock
        from qv.desktop import dolphin_follow as follow

        atspi, dolphin, frame, view = (MagicMock() for _ in range(4))
        dolphin.get_name.return_value = "Dolphin"
        dolphin.__iter__.return_value = [frame]
        frame.get_role.return_value = atspi.Role.FRAME
        frame.get_accessible_id.return_value = "QApplication.Dolphin#1"
        frame.get_process_id.return_value = 42
        frame.__iter__.return_value = [view]
        view.get_role.return_value = atspi.Role.LIST
        view.get_description.return_value = "location file:///tmp/photos"
        view.get_n_selected_children.return_value = 1
        view.get_selected_child.return_value.get_name.return_value = "03.png"
        atspi.get_desktop.return_value = [dolphin]
        args = atspi, "/tmp/photos", "01.png"
        self.assertIsNone(follow.find_view(*args))
        origin = ("org.kde.dolphin-42", "/dolphin/Dolphin_1")
        self.assertEqual(follow.find_view(*args, origin), (frame, view))
        self.assertIsNone(follow.find_view(*args, ("org.kde.dolphin-12", origin[1])))

    def test_local_arrows_skip_filtered_files_and_reject_path_escape(self):
        from qv.desktop import dolphin_follow as follow
        try:
            from gi.repository import Gio
        except ImportError:
            self.skipTest("PyGObject unavailable")
        with tempfile.TemporaryDirectory() as folder:
            files = [Path(folder, name) for name in ("a.png", "b.png", "c.png")]
            for file in files:
                file.touch()
            window = ("org.kde.dolphin-42", "/dolphin/Dolphin_1")
            with (patch.object(Gio, "bus_get_sync") as bus,
                  patch.object(follow.select, "select", return_value=([1], [], [])),
                  patch.object(sys, "stdin") as stdin, patch("builtins.print") as send,
                  patch.object(follow, "reveal", side_effect=[False, True]) as reveal):
                bus.return_value.call_sync.return_value = (False,)
                stdin.buffer.raw.readline.side_effect = [b'"../other.png"\n', b'right\n', b'']
                follow.follow_local(window, str(files[0]), False)
                self.assertEqual([c.args[1] for c in reveal.call_args_list], list(map(str, files[1:])))
                self.assertEqual(send.call_count, 2)
                self.assertIn("c.png", send.call_args.args[0])

    def test_disabled_accessibility_does_not_query_open_windows(self):
        from qv.desktop import dolphin_follow
        with patch.object(dolphin_follow, "desktop_accessibility", return_value=False), \
             patch.object(dolphin_follow, "find_view") as query:
            dolphin_follow.main("/tmp/sample.txt")
            query.assert_not_called()

    def test_visual_target_measures_grid_columns_from_item_extents(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock
        from qv.desktop.dolphin_follow import _visual_target

        # 9 items in a 3-column icons grid, while AT-SPI get_n_columns() wrongly reports 1.
        boxes = [SimpleNamespace(x=(i % 3) * 100, y=(i // 3) * 80, width=90, height=70) for i in range(9)]
        view = MagicMock()
        view.get_n_columns.return_value = 1
        view.get_child_at_index.side_effect = lambda i: SimpleNamespace(get_extents=lambda _c: boxes[i])
        atspi = SimpleNamespace(CoordType=SimpleNamespace(WINDOW=0))
        self.assertEqual(_visual_target(atspi, view, 1, "down", 9), 4)
        self.assertEqual(_visual_target(atspi, view, 4, "up", 9), 1)
        self.assertEqual(_visual_target(atspi, view, 4, "right", 9), 5)
        self.assertEqual(_visual_target(atspi, view, 4, "left", 9), 3)

    def test_dolphin_siblings_matches_folders_first_hidden_last_natural_order(self):
        from qv.desktop.dolphin_follow import dolphin_siblings

        with tempfile.TemporaryDirectory() as folder:
            for name in ("zeta_dir", "alpha_dir"):
                Path(folder, name).mkdir()
            for name in ("file10.txt", "file2.txt", "README.md", ".hidden"):
                Path(folder, name).write_text("x")
            with patch.dict("os.environ", {"XDG_CONFIG_HOME": folder}):
                entries, idx = dolphin_siblings(str(Path(folder, "file2.txt")), True)
            names = [e.name for e in entries]
            self.assertEqual(names, ["alpha_dir", "zeta_dir", "file2.txt", "file10.txt", "README.md", ".hidden"])
            self.assertEqual(idx, 2)

    def test_handle_ipc_paths_closes_reliably_on_space_toggle(self):
        from unittest.mock import MagicMock

        with tempfile.TemporaryDirectory() as folder:
            a, b, c = (Path(folder, n) for n in ("a.txt", "b.txt", "c.txt"))
            for f in (a, b, c):
                f.write_text("x")
            w = q.QuickView()
            self.addCleanup(w.deleteLater)
            self.addCleanup(w.dismiss)
            with patch.object(q, "SandboxJob", Job):
                # 1. While actively following Dolphin, Space closes even if Dolphin moved to b before poll.
                w.show_files([str(a)])
                w._dolphin = MagicMock()
                w._dolphin_active = True
                self.assertTrue(w.isVisible())
                w.handle_ipc_paths([str(b)])
                self.assertFalse(w.isVisible())

                # 2. Multi-file compare selection toggles closed when Space sends the same 2 files.
                w.show_files([str(a), str(b)])
                self.assertTrue(w.isVisible())
                w.handle_ipc_paths([str(a), str(b)])
                self.assertFalse(w.isVisible())

                # 3. When pinned and not matching, Space previews the new file instead of closing.
                w.show_files([str(a)])
                w.set_pinned(True)
                w._dolphin = MagicMock()
                w.handle_ipc_paths([str(c)])
                self.assertTrue(w.isVisible())
                self.assertEqual(w.current_path, str(c))

    def test_startup_stale_selection_does_not_yank_preview_to_top_item(self):
        import json
        from unittest.mock import MagicMock
        from qv.desktop import dolphin_follow as follow

        # Simulate Dolphin AT-SPI reporting child 0 ("00-top.txt") when QuickView
        # opens "18-selected.txt", then later moving to "19-next.txt".
        top = MagicMock()
        top.get_name.return_value = "00-top.txt"
        nxt = MagicMock()
        nxt.get_name.return_value = "19-next.txt"
        frame, view = MagicMock(), MagicMock()
        frame.get_state_set.return_value.contains.return_value = True
        view.get_state_set.return_value.contains.return_value = True
        view.get_description.return_value = "in location file:///tmp/folder"
        view.get_n_selected_children.return_value = 1
        # Polls: init=top, loop0=top (stale), loop1=top (still stale), loop2=nxt (real move), loop3=stop
        view.get_selected_child.side_effect = [top, top, top, nxt, nxt]
        state_calls = [True, True, True, False]
        view.get_state_set.return_value.contains.side_effect = lambda _s: state_calls.pop(0) if state_calls else False

        emitted = []
        with (patch.object(follow, "desktop_accessibility", return_value=True),
              patch.object(follow, "find_view", return_value=(frame, view)),
              patch.object(follow, "keep_above"),
              patch.object(follow.select, "select", return_value=([], [], [])),
              patch("builtins.print", side_effect=lambda line, **_kw: emitted.append(json.loads(line)))):
            follow.main("/tmp/folder/18-selected.txt", "preview", "off", "org.kde.dolphin-1", "/dolphin/Dolphin_1")

        # Must stay on 18-selected.txt while stale child 0 persists, then follow 19-next.txt once changed.
        self.assertEqual([name for _active, name in emitted], ["18-selected.txt", "19-next.txt"])


if __name__ == "__main__":
    unittest.main()
