"""Run real QuickView renderers with playground-only inspector experiments."""

import argparse
import csv
import os
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import QStorageInfo, Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QWidget,
)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
if __name__ == "__main__":
    # QuickView reads settings and resolves cache paths during import.
    workspace = TemporaryDirectory(prefix="QuickView-Lab-")
    for key in (
        "HOME",
        "XDG_CACHE_HOME",
        "XDG_CONFIG_HOME",
        "XDG_DATA_HOME",
        "XDG_STATE_HOME",
    ):
        os.environ[key] = workspace.name
    os.environ.pop("DBUS_SESSION_BUS_ADDRESS", None)
    os.environ.pop("QUICKVIEW_ALLOW_UNSANDBOXED", None)

from playground_audio import TRACK, make_track
from playground_surfaces import (
    ART,
    BREAKDOWNS,
    FILES,
    SCREENS,
    Breakdown,
)

from qv.app import window
from qv.app.settings_samples import make_sample
from qv.preview import views
from qv.preview.data_views import SeriesChart

DATA_CHARTS = SCREENS["Data Preview"][-1]


def samples(root):
    from docs.capture_gallery import fixtures, packed

    root.mkdir()
    # The documentation gallery also produces sparse placeholders. Only show
    # complete files when users drill into the playground folder.
    if (
        shutil.which("assimp")
        and Path(
            "/usr/share/fonts/abattis-cantarell-vf-fonts/Cantarell-VF.otf"
        ).is_file()
    ):
        fixtures(root)
        (root / "Fieldwork").rename(root.parent / "Placeholders")
    folder = root / "Fieldwork"
    folder.mkdir()
    for kind, name in (
        ("Audio", "Dawn.wav"),
        ("Image", "Sunrise.png"),
        ("Document", "Survey.pdf"),
        ("Code", "Welcome.py"),
    ):
        make_sample(folder / name, kind)
    make_track(folder, ART)
    if not QPixmap(str(ART)).save(str(folder / "Twilight.png")):
        raise OSError("Could not rasterize the sample artwork")
    with (folder / "Inventory.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["Name", "Type", "Size (MB)"])
        writer.writerows(FILES)
    (folder / "Readings.csv").write_text(
        "Station,Height,Weather\nCreek,348,Cloudy\nLookout,520,Clear\nCreek,352,Clear\nCamp,415,Cloudy\nCreek,354,Rain\n"
    )
    (folder / "Survey.json").write_text(
        '{"stops":[{"name":"Creek","height":348},{"name":"Lookout","height":520}],"complete":true,"notes":null}'
    )
    (folder / "Notes.md").write_text(
        "# Fieldwork\n\n## Morning\n\nThe creek is clear.\n\n## Afternoon\n\nClouds over the ridge."
    )
    for name in ("Ridge.gpx", "Orbit.glb", "Trail.patch"):
        if (root / name).exists():
            shutil.copy(root / name, folder / name)
    (root / "Fieldwork.zip").write_bytes(
        packed({p.name: p.read_bytes() for p in folder.iterdir()})
    )
    return [
        folder,
        *sorted(folder.iterdir()),
        *sorted(
            p
            for p in root.iterdir()
            if p.is_file()
            and p.suffix not in (".obj", ".mtl")
            and not (folder / p.name).exists()
        ),
    ]


class LiveInspector(views.Inspector):
    def __init__(self, shell, style):
        super().__init__(shell.theme)
        self.shell = shell
        self.style = style
        self.heading = ""

    def section(self, title, note="", *, hint=""):
        self.heading = title
        super().section(title, note, hint=hint)

    def stack(self, rows, chips=None, *, by_count=False):
        if by_count:
            return super().stack(rows, chips, by_count=True)
        # QuickView falls back to item counts for empty files. Never add
        # those counts to a byte total.
        if (
            self.heading != "Contents"
            or not rows
            or any(
                shown == views.human_size(0) or shown.endswith((" item", " items"))
                for _, _, shown, _ in rows
            )
        ):
            return super().stack(rows, chips)
        total = sum(amount for _, amount, _, _ in rows)
        if not total:
            return super().stack(rows, chips)

        def filter_type(label):
            chip = chips.get(label.partition("  ·  ")[0])
            if chip:
                chip.click()

        self._add(
            Breakdown(
                self.shell,
                rows,
                self.style,
                summary=views.human_size(total),
                on_select=filter_type if chips else None,
            )
        )

    def value_types(self, rows, *, on_select=None):
        self.bars(rows, on_select=on_select)

    def bars(self, rows, *, on_select=None):
        if self.heading not in ("Value Types", "Most Common", "Node Levels") or not any(
            v for _, v in rows
        ):
            return super().bars(rows, on_select=on_select)
        palette = list(views.CATEGORY_COLOUR.values())
        values = [
            (key, v, f"{v:,}", palette[i % len(palette)])
            for i, (key, v) in enumerate(rows)
        ]
        self._add(
            Breakdown(
                self.shell,
                values,
                self.style if self.heading == "Value Types" else "Ranking",
                summary=f"{sum(v for _, v in rows):,}",
                on_select=on_select,
            )
        )


class LivePreview(window.QuickView):
    def __init__(self, paths):
        super().__init__()
        self.paths = paths
        self.initial_chart = None
        bar = QWidget()
        bar.setStyleSheet(views.STYLE.substitute(self.theme))
        controls = QHBoxLayout(bar)
        controls.setContentsMargins(14, 4, 14, 8)
        controls.addWidget(QLabel("Playground"))
        self.sample = QComboBox()
        self.sample.setAccessibleName("Sample")
        self.sample.addItems([p.name for p in paths])
        controls.addWidget(self.sample, 1)
        self.design = QComboBox()
        self.design.setAccessibleName("Inspector Design")
        self.design.addItems(["Current", "Proposed"])
        self.design.setCurrentIndex(1)
        controls.addWidget(self.design)
        self.chart = QComboBox()
        self.chart.setAccessibleName("Breakdown")
        self.chart.addItems(BREAKDOWNS)
        controls.addWidget(self.chart)
        self.panel.layout().insertWidget(1, bar)
        self.sample.activated.connect(self.open_sample)
        self.design.activated.connect(self.refresh)
        self.chart.activated.connect(self.refresh)

    def open_sample(self, index):
        self.sample.setCurrentIndex(index)
        self.show_files([str(self.paths[index])])
        if self._editor:
            self.sample.setCurrentIndex(
                self.sample.findText(Path(self.current_path).name)
            )

    def refresh(self):
        if self._editor:
            self.design.setCurrentIndex(
                int(isinstance(self._shell.inspector, LiveInspector))
            )
            self.toast.display(
                "Close the editor before switching designs", "info", self.theme
            )
            return
        mode = self._shell.current_mode if self._shell else None
        self._preferred_view = mode
        self.show_file(self.current_path)

    def _make_shell(self, *args, **kwargs):
        shell = super()._make_shell(*args, **kwargs)
        self.sample.setCurrentIndex(self.sample.findText(Path(self.current_path).name))
        proposed = self.design.currentIndex() == 1
        self.chart.setVisible(
            proposed and self.current_kind in ("folder", "archive", "json")
        )
        if proposed:
            old = shell.inspector
            shell.inspector = LiveInspector(shell, self.chart.currentText())
            shell.set_side(shell.inspector)
            old.deleteLater()
        return shell

    def _show_csv_table(self, path, doc):
        super()._show_csv_table(path, doc)
        if self.initial_chart and "Chart" in self._shell.available_modes:
            self._shell.activate_mode("Chart")
            chart = self._shell.findChild(SeriesChart)
            chart.kind.setCurrentText(self.initial_chart)
            chart.inspect(0, select=True)
            self.initial_chart = None

    def _path_actions(self, insp, path, scan=None):
        if isinstance(insp, LiveInspector):
            shell = insp.shell
            if self.current_kind == "archive":
                entries = self._archive_data["rows"]
                files = [r for r in entries if not r[2]]
                expanded = sum(r[1] or 0 for r in files)
                if (
                    expanded
                    and self._archive_data["has_packed"]
                    and all(r[3] is not None for r in files)
                ):
                    saved = 100 * (1 - sum(r[3] for r in files) / expanded)
                    if 0 < saved <= 100:
                        insp.section("Compression", "listed files")
                        insp._add(
                            Breakdown(
                                shell,
                                [
                                    (
                                        "Saved",
                                        saved,
                                        f"{saved:.1f}%",
                                        views.CATEGORY_COLOUR["Code"],
                                    )
                                ],
                                "Rings",
                            )
                        )
            if self.current_kind == "folder":
                disk = QStorageInfo(str(path))
                if (
                    disk.isReady()
                    and disk.bytesTotal() > 0
                    and disk.bytesAvailable() >= 0
                ):
                    used = 100 * (1 - disk.bytesAvailable() / disk.bytesTotal())
                    insp.section("Storage", "volume")
                    insp._add(
                        Breakdown(
                            shell,
                            [("Used", used, f"{used:.1f}%", shell.theme["active"])],
                            "Rings",
                        )
                    )
                    insp.kv("Available", views.human_size(disk.bytesAvailable()))
        super()._path_actions(insp, path, scan)

    def dismiss(self, reason="request"):
        super().dismiss(reason)
        if not self.isVisible():
            QApplication.instance().quit()


def check(viewer):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QTableWidget

    assert {"Inventory.csv", "Sunrise.png"} <= {p.name for p in viewer.paths}
    assert viewer.chart.findText("Stage Bars") >= 0

    for index, path in enumerate(viewer.paths):
        if path.name == "Inventory.csv":
            viewer.initial_chart = "Heatmap"
        viewer.open_sample(index)
        for _ in range(200):
            QTest.qWait(40)
            if (
                viewer._shell
                and viewer._shell.body()
                and not viewer._render_job
                and not viewer._folder_scan
            ):
                break
        QTest.qWait(200)
        shell = viewer._shell
        assert (
            shell
            and shell.body()
            and not viewer._render_job
            and not viewer._folder_scan
        ), path
        if path.name in ("Fieldwork", "Fieldwork.zip", "Survey.json"):
            assert shell.inspector.findChild(Breakdown), path
        if path.name == TRACK:
            from PySide6.QtWidgets import QPushButton

            from qv.media.tools import AlbumArt, Timeline

            for _ in range(120):
                if (
                    viewer._media_controls["info"]
                    and viewer._media_controls["state"]["duration"]
                ):
                    break
                QTest.qWait(40)
            assert (
                shell.findChild(AlbumArt)
                and viewer._media_controls["info"]["title"] == "Afterglow"
            )
            assert 31000 <= viewer._media_controls["state"]["duration"] <= 33000
            shell.inspector.findChild(QPushButton, "addCue").click()
            assert shell.inspector.findChild(QPushButton, "jumpCue")
            if "Spectrogram" in shell.available_modes:
                assert shell.findChild(Timeline)
                shell.activate_mode("Spectrogram")
                assert shell.current_mode == "Spectrogram"
                QTest.qWait(350)
        if path.name == "Twilight.png":
            assert (
                len(shell.inspector.findChildren(QWidget, "inspectorHistogram")) == 1
            ), path
            assert shell.inspector.horizontalScrollBar().maximum() == 0
            for mode in shell.available_modes:
                shell.activate_mode(mode)
                QTest.qWait(200)
                assert shell.current_mode == mode and shell.body()
        if path.name == "Readings.csv":
            ranking = shell.inspector.findChild(Breakdown)
            table = shell.findChild(QTableWidget)
            assert ranking and table, path
            table.setCurrentCell(0, 0)
            QTest.keyClick(ranking, Qt.Key_Down)
            QTest.keyClick(ranking, Qt.Key_Return)
            assert table.currentRow() == 2
        if path.name == "Inventory.csv":
            table = shell.findChild(QTableWidget)
            assert table.rowCount() == 8
            assert (
                shell.current_mode == "Chart"
                and table.chart.kind.currentText() == "Heatmap"
            )
            trace = shell.inspector.findChild(QWidget, "columnTrace")
            assert trace
            QTest.keyClick(trace, Qt.Key_End)
            assert table.currentRow() == 7
        if path.name == "Fieldwork":
            assert {"Treemap", "Masonry", "Icicle"} <= set(shell.available_modes)
            chart = shell.inspector.findChild(Breakdown)
            chip = shell.filters.chips[chart.rows[0][0].partition("  ·  ")[0]]
            QTest.keyClick(chart, Qt.Key_Down)
            QTest.keyClick(chart, Qt.Key_Return)
            assert chip.isChecked()
            chip.click()
            for mode in shell.available_modes:
                shell.activate_mode(mode)
                QTest.qWait(120)
                assert shell.current_mode == mode and shell.body()
            shell.activate_mode("List")
            viewer.chart.setCurrentText("Stage Bars")
            for proposed in (False, True):
                viewer.design.setCurrentIndex(int(proposed))
                viewer.refresh()
                QTest.qWait(600)
                shell = viewer._shell
                assert shell.current_mode == "List"
                assert isinstance(shell.inspector, LiveInspector) == proposed
                if proposed:
                    assert shell.inspector.findChild(Breakdown).style == "Stage Bars"
                else:
                    assert shell.inspector.findChild(QWidget, "contentsRing")
        assert not viewer.panel.grab().isNull(), path
        print(path.name, shell.available_modes, flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--sample", default="Fieldwork")
    parser.add_argument("--view", choices=["Streams", "Spectrogram"])
    parser.add_argument(
        "--chart", choices=BREAKDOWNS + DATA_CHARTS, default=BREAKDOWNS[0]
    )
    args = parser.parse_args()
    app = QApplication([])
    QIcon.setThemeSearchPaths([*QIcon.themeSearchPaths(), "/usr/share/icons"])
    QIcon.setThemeName("Papirus-Dark")
    window.apply_settings(
        dict(
            window.SETTINGS,
            close_on_blur="off",
            media_autoplay="off",
            hover_previews="off",
            creative_projects="off",
            format_accents="on",
            animation_ms=240,
            folder_view_treemap="on",
            folder_view_masonry="on",
        )
    )
    paths = samples(Path(workspace.name) / "Samples")
    viewer = LivePreview(paths)
    if args.chart in DATA_CHARTS:
        viewer.initial_chart = args.chart
    else:
        viewer.chart.setCurrentText(args.chart)
    try:
        if args.check:
            check(viewer)
        else:
            if args.sample == TRACK and viewer.sample.findText(TRACK) < 0:
                args.sample = "Dawn.wav"
            viewer.open_sample(max(0, viewer.sample.findText(args.sample)))
            if (
                args.view
                and viewer._shell
                and args.view in viewer._shell.available_modes
            ):
                viewer._shell.activate_mode(args.view)
            return app.exec()
    finally:
        viewer.dismiss()
        viewer.pool.shutdown()
        app.processEvents()


if __name__ == "__main__":
    with workspace:
        sys.exit(main())
