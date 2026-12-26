"""Run .venv/bin/python scripts/docs/capture_gallery.py with Assimp, FFmpeg, ExifTool, Git and Cantarell VF installed."""

import io
import json
import math
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
SHOTS = ROOT / "resources/documentation/screenshots"
BODY = SHOTS / "body"
sys.path.insert(0, str(ROOT / "src"))


def packed(files):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return output.getvalue()


def sculpture(folder):
    from math import cos, sin, tau

    source = folder / "Orbit.obj"
    lines = ["mtllib Orbit.mtl", "usemtl Brass"]
    (folder / "Orbit.mtl").write_text("newmtl Brass\nKd 1.0 0.66 0.16\n")
    for i in range(80):
        t = tau * i / 80
        for j in range(16):
            u = tau * j / 16
            radius = 2 + 0.45 * cos(3 * t) + 0.53 * cos(u)
            lines.append(
                f"v {radius * cos(t)} {radius * sin(t)} {0.82 * sin(3 * t) + 0.53 * sin(u)}"
            )
    for i in range(80):
        for j in range(16):
            face = [
                1 + (a % 80) * 16 + b % 16
                for a, b in ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))
            ]
            lines.append("f " + " ".join(map(str, face)))
    source.write_text("\n".join(lines) + "\n")
    subprocess.run(
        ["assimp", "export", source, folder / "Orbit.glb", "-fglb2"],
        check=True,
        stdout=subprocess.DEVNULL,
    )


def make_landscape(path, *, dusk=False, fmt="JPEG"):
    """Draw a crisp alpine sunrise/dusk illustration with rich gradients, peaks, sun and lake."""
    w, h = 1280, 800
    img = Image.new("RGB", (w, h))
    px = img.load()
    for y in range(h):
        t = y / (h - 1)
        if dusk:
            r = int(26 + 150 * (t ** 1.35))
            g = int(28 + 64 * (t ** 1.5))
            b = int(68 + 72 * (1 - abs(t - 0.45)))
        else:
            r = int(32 + 178 * (t ** 1.6))
            g = int(78 + 130 * (t ** 1.2))
            b = int(152 + 88 * (1 - t * 0.6))
        for x in range(w):
            px[x, y] = (min(255, r), min(255, g), min(255, b))
    draw = ImageDraw.Draw(img)
    # Sun / moon glow
    cx, cy = (920, 210) if not dusk else (380, 230)
    sun_col = (254, 212, 92) if not dusk else (255, 134, 96)
    for rad, alpha_mix in ((130, 0.25), (86, 0.55), (52, 1.0)):
        c = tuple(int(v * alpha_mix + (255 if not dusk else 80) * (1 - alpha_mix) * 0.2) for v in sun_col)
        draw.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=c if rad == 52 else None, outline=sun_col, width=3)
    draw.ellipse((cx - 52, cy - 52, cx + 52, cy + 52), fill=sun_col)

    # Layered mountain ridges
    layers = [
        (0.54, [(0, 480), (190, 320), (370, 410), (590, 250), (810, 390), (1040, 285), (1280, 430), (1280, 800), (0, 800)],
         (52, 74, 108) if not dusk else (56, 44, 78)),
        (0.66, [(0, 560), (240, 390), (470, 500), (720, 345), (960, 470), (1160, 360), (1280, 460), (1280, 800), (0, 800)],
         (34, 62, 76) if not dusk else (42, 34, 62)),
        (0.78, [(0, 620), (310, 520), (620, 590), (920, 495), (1280, 585), (1280, 800), (0, 800)],
         (24, 48, 52) if not dusk else (26, 26, 44)),
    ]
    for _, poly, col in layers:
        draw.polygon(poly, fill=col)

    # Snow highlights on main ridge
    snow = [(590, 250), (540, 305), (585, 295), (610, 315), (642, 298)]
    draw.polygon(snow, fill=(240, 244, 248) if not dusk else (238, 194, 186))
    snow2 = [(720, 345), (676, 395), (712, 386), (738, 404), (766, 388)]
    draw.polygon(snow2, fill=(230, 238, 244) if not dusk else (224, 178, 174))

    # Alpine lake reflection + trail line
    draw.rectangle((0, 650, w, h), fill=(20, 44, 64) if not dusk else (20, 22, 42))
    for i in range(18):
        y = 660 + i * 8
        span = max(18, 120 - i * 5)
        draw.line((cx - span, y, cx + span, y), fill=sun_col, width=2)
    # Bright gold trail contour across foreground ridge
    trail_pts = [(80, 628), (240, 592), (420, 608), (640, 574), (880, 548), (1140, 578)]
    draw.line(trail_pts, fill=(254, 184, 2), width=5)
    for tx, ty in (trail_pts[1], trail_pts[3], trail_pts[4]):
        draw.ellipse((tx - 9, ty - 9, tx + 9, ty + 9), fill=(254, 184, 2), outline=(24, 24, 26), width=3)

    img.save(path, format=fmt, quality=92)


def make_media_fixtures(folder):
    """Create license-clean synthetic MP4 (9 colour scenes + artwork + audio) and tagged MP3 with owl cover art."""
    owl = ROOT / "resources/icons/quickview.png"
    cover_jpg = folder / "_cover.jpg"
    im = Image.open(owl).convert("RGBA")
    bg = Image.new("RGB", (600, 600), (24, 24, 28))
    im.thumbnail((460, 460))
    bg.paste(im, ((600 - im.width) // 2, (600 - im.height) // 2), im)
    bg.save(cover_jpg, "JPEG", quality=92)

    # 1. Tagged MP3 (16s musical chord arpeggio with clear harmonic structure for waveform & spectrogram)
    mp3_path = folder / "SummitTheme.mp3"
    expr = (
        "0.28*sin(2*PI*(220+110*floor(mod(t,4)))*t)"
        "+0.18*sin(2*PI*(330+165*floor(mod(t,4)))*t)"
        "+0.12*sin(2*PI*(660+220*floor(mod(t/2,4)))*t)"
        "+0.08*sin(2*PI*880*t)*sin(2*PI*3*t)"
        "*(0.65+0.35*sin(2*PI*0.75*t))"
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", f"aevalsrc='{expr}':s=44100:d=16",
            "-i", str(cover_jpg),
            "-map", "0:a", "-map", "1:v",
            "-c:a", "libmp3lame", "-b:a", "320k",
            "-c:v", "mjpeg", "-disposition:v", "attached_pic",
            "-id3v2_version", "3",
            "-metadata", "title=Summit Dawn",
            "-metadata", "artist=Highland Field Collective",
            "-metadata", "album=Ridge Sessions",
            "-metadata", "album_artist=Highland Field Collective",
            "-metadata", "track=1/8",
            "-metadata", "disc=1/1",
            "-metadata", "date=2026-12-26",
            "-metadata", "genre=Ambient Electronic",
            "-metadata", "composer=Maya Chen",
            "-metadata", "publisher=QuickView Audio",
            "-metadata", "TBPM=116",
            "-metadata", "comment=Synthetic test recording for Quick View gallery",
            str(mp3_path),
        ],
        check=True,
    )

    # 2. Synthetic 18-second 1280x720 MP4 with 9 distinct visual scenes (2s each) so Storyboard & Scenes shine!
    scenes_dir = folder / "_scenes"
    scenes_dir.mkdir()
    palettes = [
        ("01 · DAWN LOOKOUT", (24, 34, 58), (254, 184, 2), (56, 137, 175)),
        ("02 · CREEK CROSSING", (18, 46, 52), (98, 204, 148), (61, 174, 233)),
        ("03 · TRAMWAY BEND", (42, 32, 24), (242, 134, 48), (254, 184, 2)),
        ("04 · CANOPY CLEARING", (22, 42, 30), (112, 214, 128), (210, 255, 0)),
        ("05 · NORTH RIDGE", (34, 28, 56), (187, 155, 247), (134, 185, 245)),
        ("06 · WEST SADDLE", (52, 24, 32), (255, 118, 118), (254, 184, 2)),
        ("07 · ALPINE TARN", (18, 38, 66), (76, 186, 240), (144, 238, 212)),
        ("08 · GOLDEN HOUR", (54, 34, 20), (255, 198, 64), (236, 98, 72)),
        ("09 · TRAILHEAD CAMP", (22, 26, 36), (210, 255, 0), (98, 204, 148)),
    ]
    scene_pngs = []
    for idx, (label, bg_c, acc1, acc2) in enumerate(palettes):
        frame = Image.new("RGB", (1280, 720), bg_c)
        d = ImageDraw.Draw(frame)
        cx = 260 + (idx * 95) % 760
        cy = 180 + (idx * 55) % 240
        d.ellipse((cx - 110, cy - 110, cx + 110, cy + 110), fill=acc1)
        d.ellipse((cx - 155, cy - 155, cx + 155, cy + 155), outline=acc2, width=4)
        shift = (idx * 70) % 360
        poly1 = [(0, 560), (220 + shift // 2, 280), (480, 440), (740 - shift // 3, 240), (1020, 410), (1280, 320), (1280, 720), (0, 720)]
        poly2 = [(0, 620), (300, 430), (620 + shift // 4, 530), (940, 370), (1280, 520), (1280, 720), (0, 720)]
        d.polygon(poly1, fill=tuple(max(12, int(c * 0.55)) for c in acc2))
        d.polygon(poly2, fill=tuple(max(10, int(c * 0.72)) for c in bg_c))
        pts = [(60 + x * 40, 610 - int(36 * math.sin(x * 0.6 + idx))) for x in range(30)]
        d.line(pts, fill=acc1, width=5)
        d.rounded_rectangle((56, 48, 430, 104), radius=12, fill=(14, 15, 18), outline=acc1, width=2)
        try:
            fnt = ImageFont.truetype("/usr/share/fonts/abattis-cantarell-vf-fonts/Cantarell-VF.otf", 26)
        except OSError:
            fnt = ImageFont.load_default()
        d.text((78, 62), label, fill=(244, 244, 242), font=fnt)
        png = scenes_dir / f"scene_{idx:02d}.png"
        frame.save(png, "PNG")
        scene_pngs.append(png)

    mp4_path = folder / "TrailReel.mp4"
    ff_cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    for png in scene_pngs:
        ff_cmd += ["-loop", "1", "-t", "2", "-framerate", "24", "-i", str(png)]
    ff_cmd += [
        "-f", "lavfi", "-i", "aevalsrc=0.22*sin(2*PI*330*t)+0.14*sin(2*PI*495*t):s=48000:d=18",
        "-i", str(cover_jpg),
        "-filter_complex", "".join(f"[{i}:v]" for i in range(9)) + "concat=n=9:v=1:a=0,format=yuv420p[vout]",
        "-map", "[vout]", "-map", "9:a", "-map", "10:v",
        "-c:v:0", "libx264", "-r", "24", "-g", "24", "-crf", "22",
        "-c:a", "aac", "-b:a", "192k",
        "-c:v:1", "mjpeg", "-disposition:v:1", "attached_pic",
        "-t", "18",
        "-metadata", "title=Ridge Loop Field Reel",
        "-metadata", "artist=Highland Field Survey",
        "-metadata", "date=2026",
        "-metadata", "genre=Documentary",
        "-metadata", "comment=Nine-scene synthetic survey reel for Quick View",
        str(mp4_path),
    ]
    subprocess.run(ff_cmd, check=True)


def make_git_repo(folder):
    """Create a realistic local Git repository with commits, branches, tags, modified & untracked files."""
    repo = folder / "TrailKit"
    repo.mkdir()

    def git(*args):
        subprocess.run(
            ["git", *args],
            cwd=repo,
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env={
                **os.environ,
                "GIT_AUTHOR_NAME": "Maya Chen",
                "GIT_AUTHOR_EMAIL": "maya@trail.example",
                "GIT_COMMITTER_NAME": "Maya Chen",
                "GIT_COMMITTER_EMAIL": "maya@trail.example",
            },
        )

    git("init", "-b", "main")
    (repo / ".gitignore").write_text(
        "\n".join(
            [
                "__pycache__/",
                ".venv/",
                "build/",
                "dist/",
                "*.pyc",
                "*.sqlite-wal",
                ".env.local",
                "!docs/examples/*.env",
                "cache/",
                "logs/",
                ".DS_Store",
            ]
        )
        + "\n"
    )
    (repo / "pyproject.toml").write_text(
        """[project]
name = "trailkit"
version = "0.4.2"
requires-python = ">=3.11"
dependencies = [
  "click>=8.1",
  "pydantic>=2.9",
  "rich>=13.9",
  "gpxpy>=1.6",
]

[project.optional-dependencies]
dev = ["pytest>=8.3", "ruff>=0.8"]
"""
    )
    (repo / "README.md").write_text(
        """# TrailKit

Offline trail telemetry utilities for GPX routes, station batteries and weather logs.

## Quick Start

```bash
./deploy.sh --check
python -m trailkit.tracker --route Ridge.gpx
```

## Architecture

| Module | Purpose | Status |
| --- | --- | --- |
| `tracker.py` | Elevation gain and station battery checks | Stable |
| `deploy.sh` | Package wheel and sync field devices | Active |
| `alerts.py` | Low-battery warning thresholds | Planned |

## Field Checklist

- Verify GPX waypoint coordinates before departure
- Confirm battery voltage above 60% on all alpine stations
- Export SQLite telemetry snapshot to offline archive
"""
    )
    (repo / "tracker.py").write_text(
        '''"""Compute elevation gain and station health from GPX telemetry."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Station:
    name: str
    elevation_m: int
    battery_pct: float


def total_ascent(points: list[int]) -> int:
    """Return cumulative positive elevation gain in metres."""
    return sum(max(0, b - a) for a, b in zip(points, points[1:]))


def low_battery(stations: list[Station], threshold: float = 50.0) -> list[str]:
    """Identify stations below the battery warning threshold."""
    return [s.name for s in stations if s.battery_pct < threshold]


def format_report(stations: list[Station]) -> str:
    gain = total_ascent([s.elevation_m for s in stations])
    return f"Stations: {len(stations)} | Ascent: {gain} m"
'''
    )
    deploy = repo / "deploy.sh"
    deploy.write_text(
        """#!/usr/bin/env bash
# Package TrailKit and verify offline telemetry fixtures before field sync.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
DIST_DIR="${ROOT_DIR}/dist"
DRY_RUN=0

usage() {
  echo "usage: ./deploy.sh [--check] [--dry-run]"
}

check_environment() {
  command -v python3 >/dev/null 2>&1 || { echo "python3 missing" >&2; exit 1; }
  command -v sqlite3 >/dev/null 2>&1 || { echo "sqlite3 missing" >&2; exit 1; }
  echo "Environment checks passed for ${ROOT_DIR}"
}

build_archive() {
  mkdir -p "${DIST_DIR}"
  if [[ "${DRY_RUN}" -eq 1 ]]; then
    echo "[dry-run] would archive ${ROOT_DIR}/tracker.py"
    return 0
  fi
  tar -czf "${DIST_DIR}/trailkit.tar.gz" -C "${ROOT_DIR}" tracker.py README.md
  echo "Built ${DIST_DIR}/trailkit.tar.gz"
}

main() {
  for arg in "$@"; do
    case "$arg" in
      --check) check_environment; exit 0 ;;
      --dry-run) DRY_RUN=1 ;;
      -h|--help) usage; exit 0 ;;
      *) echo "unknown option: $arg" >&2; exit 2 ;;
    esac
  done
  check_environment
  build_archive
}

main "$@"
"""
    )
    deploy.chmod(0o755)
    git("add", ".")
    git("commit", "-m", "feat: initialize TrailKit telemetry utilities")
    git("tag", "v0.4.0")

    # Second commit modifying tracker.py and deploy.sh
    (repo / "tracker.py").write_text(
        '''"""Compute elevation gain, wind alerts and station health from GPX telemetry."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Station:
    name: str
    elevation_m: int
    battery_pct: float
    wind_kph: float = 0.0


def total_ascent(points: list[int]) -> int:
    """Return cumulative positive elevation gain in metres."""
    return sum(max(0, b - a) for a, b in zip(points, points[1:]))


def low_battery(stations: list[Station], threshold: float = 55.0) -> list[str]:
    """Identify stations below the battery warning threshold."""
    return [s.name for s in stations if s.battery_pct < threshold]


def peak_wind(stations: list[Station]) -> tuple[str, float]:
    """Return the station with the highest recorded wind gust."""
    top = max(stations, key=lambda s: s.wind_kph)
    return top.name, top.wind_kph


def format_report(stations: list[Station]) -> str:
    gain = total_ascent([s.elevation_m for s in stations])
    gust_station, gust = peak_wind(stations)
    return f"Stations: {len(stations)} | Ascent: {gain} m | Peak gust: {gust:.1f} kph ({gust_station})"
'''
    )
    git("add", "tracker.py")
    git("commit", "-m", "feat: add peak wind gust reporting to tracker")
    git("branch", "feature/wind-alerts")

    # Third commit updating .gitignore & deploy.sh
    deploy.write_text(
        deploy.read_text().replace(
            '  echo "Built ${DIST_DIR}/trailkit.tar.gz"',
            '  sha256sum "${DIST_DIR}/trailkit.tar.gz" > "${DIST_DIR}/SHA256SUMS"\n  echo "Built ${DIST_DIR}/trailkit.tar.gz"',
        )
    )
    (repo / ".gitignore").write_text((repo / ".gitignore").read_text() + "tmp/\n")
    git("add", "deploy.sh", ".gitignore")
    git("commit", "-m", "chore: emit SHA256SUMS and ignore tmp artifacts")
    git("tag", "v0.4.2")

    # Leave unstaged working tree modifications + an untracked file so Changes / Diff / Blame look alive!
    (repo / "tracker.py").write_text(
        (repo / "tracker.py").read_text().replace(
            "threshold: float = 55.0",
            "threshold: float = 60.0",
        )
        + "\n\ndef healthy_count(stations: list[Station]) -> int:\n    return sum(1 for s in stations if s.battery_pct >= 60.0)\n"
    )
    deploy.write_text(
        deploy.read_text().replace("DRY_RUN=0", "DRY_RUN=0\nVERIFY_CHECKSUMS=1")
    )
    (repo / ".gitignore").write_text((repo / ".gitignore").read_text() + "*.bak\n")
    (repo / "notes.txt").write_text("Pending field calibration notes for West Saddle.\n")
    return repo


def fixtures(folder):
    sculpture(folder)
    make_media_fixtures(folder)
    make_git_repo(folder)

    # Rich alpine photos with EXIF + comparison pair
    photo_day = folder / "AlpineRidge.jpg"
    make_landscape(photo_day, dusk=False, fmt="JPEG")
    subprocess.run(
        [
            "exiftool", "-overwrite_original", "-q",
            "-Make=Fujifilm",
            "-Model=X-T5",
            "-LensModel=XF 23mm f/1.4 R LM WR",
            "-FocalLength=23.0 mm",
            "-FNumber=4.0",
            "-ExposureTime=1/500",
            "-ISO=200",
            "-DateTimeOriginal=2026:12:26 06:42:18",
            "-Artist=Maya Chen",
            "-GPSLatitude=42.8821", "-GPSLatitudeRef=S",
            "-GPSLongitude=147.3272", "-GPSLongitudeRef=E",
            str(photo_day),
        ],
        check=True,
    )
    make_landscape(folder / "AlpineDay.png", dusk=False, fmt="PNG")
    make_landscape(folder / "AlpineDusk.png", dusk=True, fmt="PNG")

    # Multi-layer SVG with semantic named groups for SVG Layers view
    (folder / "trail-badge.svg").write_text(
        """<svg xmlns="http://www.w3.org/2000/svg" width="512" height="512" viewBox="0 0 512 512" fill="none">
  <g id="Backdrop">
    <rect x="24" y="24" width="464" height="464" rx="76" fill="#182236"/>
    <circle cx="356" cy="144" r="54" fill="#FEB802"/>
    <circle cx="356" cy="144" r="78" stroke="#FEB802" stroke-opacity="0.35" stroke-width="6"/>
  </g>
  <g id="MountainPeaks">
    <path d="M56 368 L184 182 L292 314 L368 218 L456 368 Z" fill="#3489AF"/>
    <path d="M56 396 L216 254 L322 346 L456 266 L456 396 Z" fill="#23485E"/>
    <path d="M184 182 L154 226 L184 216 L204 232 L214 218 Z" fill="#F4F6F8"/>
  </g>
  <g id="TrailRoute">
    <path d="M92 392 C164 336, 224 378, 286 320 C338 272, 384 304, 424 274" stroke="#D2FF00" stroke-width="10" stroke-linecap="round"/>
  </g>
  <g id="Waypoints">
    <circle cx="152" cy="360" r="11" fill="#FEB802" stroke="#182236" stroke-width="4"/>
    <circle cx="286" cy="320" r="11" fill="#62CC94" stroke="#182236" stroke-width="4"/>
    <circle cx="424" cy="274" r="11" fill="#FF8585" stroke="#182236" stroke-width="4"/>
  </g>
  <g id="Frame" opacity="0.85">
    <rect x="24" y="24" width="464" height="464" rx="76" stroke="#FFFFFF" stroke-opacity="0.22" stroke-width="6"/>
  </g>
</svg>
"""
    )

    # Rich Markdown document for Formatted / Source / Outline
    (folder / "TrailGuide.md").write_text(
        """# Highland Ridge Field Guide

A complete offline reference for the **North Ridge Loop**, station telemetry and emergency shelter checkpoints.

> [!NOTE]
> All maps, elevation profiles and station logs are stored locally so they open cleanly without network access.

## Route Overview

The full circuit spans **24.8 km** with **533 m** peak elevation across six telemetry stations.

| Waypoint | Elevation | Shelter | Battery |
| --- | --- | --- | --- |
| North Lookout | 520 m | Timber hut | 96.4% |
| Creek Footbridge | 348 m | None | 88.2% |
| Tramway Camp | 415 m | Covered deck | 91.0% |
| West Saddle | 472 m | Emergency box | 42.5% |
| Ridge Cairn | 533 m | Stone windbreak | 99.1% |

## Station Telemetry Checks

### Battery Thresholds

Run the field check before leaving camp:

```python
alerts = [s for s in stations if s.battery_pct < 60.0]
if alerts:
    print("Pack spare cell for:", ", ".join(alerts))
```

### Weather Advisories

- Gusts above **35 kph** trigger an amber warning on exposed ridges.
- Fog layers below 400 m reduce cairn visibility after 16:00.
- Creek water gauges update every 15 minutes in `Survey.sqlite`.

## Packing Checklist

- [x] Offline GPX route (`Ridge.gpx`)
- [x] Spare 18650 station cell for West Saddle
- [x] Calibrated barometer and field notebook
- [ ] Winter rain shell and thermal liner

## Emergency Contacts

Call Highland Park Rangers on VHF Channel 16 or inspect `Guide.vcf` in the shared folder.
"""
    )

    points = []
    for i in range(420):
        t = math.tau * i / 420
        radius = (
            1
            + 0.14 * math.sin(5 * t)
            + 0.06 * math.cos(11 * t)
            + 0.02 * math.sin(29 * t)
        )
        points.append(
            [
                round(145 + 0.033 * radius * math.cos(t), 6),
                round(-37 + 0.015 * radius * math.sin(t) + 0.006 * math.cos(t), 6),
                round(
                    415
                    + 80 * math.sin(t * 2)
                    + 35 * math.sin(5 * t)
                    + 8 * math.cos(19 * t)
                ),
            ]
        )
    marks = [(34, "Lookout"), (170, "Creek"), (285, "Camp")]
    track = "".join(
        f'<trkpt lat="{y}" lon="{x}"><ele>{z}</ele></trkpt>\n' for x, y, z in points
    )
    labels = "".join(
        f'<wpt lat="{points[i][1]}" lon="{points[i][0]}"><name>{name}</name></wpt>\n'
        for i, name in marks
    )
    (folder / "Ridge.gpx").write_text(
        f'<gpx version="1.1">\n{labels}<trk><trkseg>\n{track}</trkseg></trk></gpx>'
    )
    features = [
        {
            "type": "Feature",
            "geometry": {"type": "LineString", "coordinates": [p[:2] for p in points]},
        }
    ]
    for i, name in marks:
        features.append(
            {
                "type": "Feature",
                "properties": {"name": name},
                "geometry": {"type": "Point", "coordinates": points[i][:2]},
            }
        )
    (folder / "Loop.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": features})
    )
    entries = []
    for i, (name, start, ms) in enumerate(
        [
            ("/", 0, 80),
            ("base.css", 80, 120),
            ("main.js", 85, 210),
            ("type.woff2", 150, 194),
            ("owl.png", 170, 92),
            ("icons.svg", 174, 170),
            ("index.json", 289, 116),
            ("route.gpx", 295, 214),
            ("cover.webp", 355, 260),
            ("notes.md", 449, 115),
            ("profile.svg", 487, 108),
            ("app.js", 521, 190),
            ("footer.css", 532, 77),
            ("favicon.ico", 580, 58),
        ]
    ):
        entries.append(
            {
                "startedDateTime": f"2026-01-10T09:30:00.{start:03d}Z",
                "time": ms,
                "request": {
                    "method": "GET",
                    "url": "https://trail.test/" + name.lstrip("/"),
                },
                "response": {"status": 304 if i % 4 == 2 else 200},
            }
        )
    (folder / "Loading.har").write_text(
        json.dumps({"log": {"entries": entries}}, indent=2)
    )
    (folder / "Readings.jsonl").write_text(
        "\n".join(
            json.dumps({"station": n, "height": points[i][2], "active": True})
            for i, n in marks
        )
    )
    (folder / "Theme.json5").write_text("""{
  // Trail colours
  name: 'Woodland',
  palette: {
    sun: '#feb802',
    water: '#3489af',
    forest: '#4a9364',
  },
  labels: ['Lookout', 'Creek', 'Camp'],
  contours: true,
  interval: 25,
}""")
    (folder / "Trail.patch").write_text(
        """diff --git a/trail.py b/trail.py
--- a/trail.py
+++ b/trail.py
@@ -1,10 +1,13 @@
 from pathlib import Path
+import json

-def load(file):
-    return file.read_text()
+def load(path):
+    data = Path(path).read_text()
+    return json.loads(data)

-def label(point):
-    return point.name
+def label(stop):
+    height = stop['height']
+    return f"{height} m"

-for place in stops:
-    print(place)
+for stop in load("ridge.json"):
+    print(label(stop))
""".replace("\n\n", "\n \n")
    )
    (folder / "Report.ips").write_text(
        json.dumps(
            {
                "app_name": "Trail Journal",
                "procName": "TrailJournal",
                "osVersion": "15.2",
                "exception": {"type": "EXC_BAD_ACCESS", "signal": "SIGSEGV"},
                "termination": {"reason": "Invalid address"},
                "faultingThread": 0,
                "threads": [
                    {
                        "triggered": True,
                        "frames": [
                            {"symbol": name}
                            for name in [
                                "Route.point(at:)",
                                "Track.interpolate()",
                                "Elevation.update()",
                                "MapView.draw()",
                                "Window.display()",
                                "Journal.run()",
                                "main",
                            ]
                        ],
                    }
                ],
            },
            indent=2,
        )
    )
    note = """# Ridge Loop

A morning walk along the **north ridge**. Three stops, one creek crossing and a view over the valley.

## Field Notes

| Stop | Elevation | Observation |
| --- | --- | --- |
| Lookout | 520 m | Clear above the canopy |
| Creek | 348 m | Footbridge open |
| Camp | 415 m | Sheltered clearing |

## In the Pack

- Field notebook and pencil
- Camera with a spare battery
- Offline GPX track

> The last section follows the old tramway back to the trailhead.
"""
    (folder / "Journal.textpack").write_bytes(
        packed({"Journal.textbundle/text.md": note})
    )
    (folder / "Survey.rst").write_text("""Ridge Survey
============

The field team recorded **three waypoints** along the loop.

Observations
------------

* The creek level dropped overnight.
* Morning cloud cleared by ten.
* The western path is open again.

Recording a stop
----------------

Use the station name and elevation in metres::

    station = "Lookout"
    elevation = 520

Next Visit
----------

Repeat the survey after the first winter rain.
""")
    (folder / "Distance.tex").write_text(r"""\section{Measuring a Trail}
The route consists of a sequence of sample points. Each point has a latitude, longitude and elevation.
\subsection{Segment Length}
For short distances, use local coordinates in metres.
\[d = \sqrt{\Delta x^2 + \Delta y^2}\]
\subsection{Elevation}
The change in height is $\Delta h = h_2 - h_1$.
Only positive changes contribute to total ascent.
\section{Field Notes}
The measured distance depends on the spacing of the samples.
""")
    (folder / "Atlas.sketch").write_bytes(
        packed(
            {
                "previews/preview.png": (
                    ROOT / "resources/icons/quickview.png"
                ).read_bytes(),
                **{
                    f"pages/{i}.json": json.dumps(
                        {"name": name, "layers": [{}] * (i + 3)}
                    )
                    for i, name in enumerate(
                        ["Cover", "Route Map", "Waypoints", "Elevation", "Legend"]
                    )
                },
            }
        )
    )
    (folder / "Cantarell.otf").write_bytes(
        Path(
            "/usr/share/fonts/abattis-cantarell-vf-fonts/Cantarell-VF.otf"
        ).read_bytes()
    )
    captions = [
        "Morning light on the ridge.",
        "The trail starts beside the creek.",
        "Follow the old tramway north.",
        "The forest opens into a clearing.",
        "A marker points to the summit.",
        "Pause here for the valley view.",
        "The track turns west.",
        "Look for the stones by the water.",
        "Cross the wooden footbridge.",
        "The last climb is short.",
        "Camp is just beyond the bend.",
        "The loop ends at the trailhead.",
    ]
    (folder / "Walk.srt").write_text(
        "\n".join(
            f"{i + 1}\n00:00:{i * 4:02},000 --> 00:00:{i * 4 + 3:02},500\n{line}\n"
            for i, line in enumerate(captions)
        )
    )
    project = folder / "Fieldwork"
    project.mkdir()
    shutil.copy(folder / "AlpineRidge.jpg", project / "AlpineRidge.jpg")
    shutil.copy(folder / "trail-badge.svg", project / "Map.svg")
    shutil.copy(folder / "TrailGuide.md", project / "Journal.md")
    shutil.copy(folder / "Ridge.gpx", project / "Ridge.gpx")
    shutil.copy(folder / "Orbit.glb", project / "Orbit.glb")
    sizes = {
        "Film.mp4": 3200,
        "Audio.flac": 1780,
        "Report.pdf": 830,
        "Readings.csv": 550,
        "Notes.txt": 145,
    }
    for name, size in sizes.items():
        with (project / name).open("wb") as file:
            file.truncate(1024 * size)
    (folder / "Survey.zip").write_bytes(
        packed(
            {
                **{
                    p.name: p.read_bytes()
                    for p in folder.iterdir()
                    if p.is_file()
                    and p.suffix
                    in (".har", ".gpx", ".glb", ".otf", ".srt", ".textpack", ".geojson")
                },
                "Padded.csv": b"0," * 1200000,
            }
        )
    )

    # SQLite with Foreign Keys & Indexes so Data, Schema, AND Relationships graph all shine!
    db_path = folder / "Survey.sqlite"
    con = sqlite3.connect(db_path)
    con.execute("PRAGMA foreign_keys = ON")
    con.execute(
        """CREATE TABLE stations (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            elevation_m INTEGER NOT NULL,
            status TEXT NOT NULL,
            battery_pct REAL NOT NULL
        )"""
    )
    con.execute(
        """CREATE TABLE readings (
            id INTEGER PRIMARY KEY,
            station_id INTEGER NOT NULL REFERENCES stations(id),
            temp_c REAL NOT NULL,
            wind_kph REAL NOT NULL,
            recorded_at TEXT NOT NULL
        )"""
    )
    con.execute(
        """CREATE TABLE alerts (
            id INTEGER PRIMARY KEY,
            station_id INTEGER NOT NULL REFERENCES stations(id),
            reading_id INTEGER REFERENCES readings(id),
            severity TEXT NOT NULL,
            message TEXT NOT NULL
        )"""
    )
    con.execute("CREATE INDEX idx_readings_station ON readings(station_id)")
    con.execute("CREATE INDEX idx_readings_time ON readings(recorded_at)")
    con.execute("CREATE INDEX idx_alerts_severity ON alerts(severity)")
    stations = [
        (1, "North Lookout", 520, "online", 96.4),
        (2, "Creek Footbridge", 348, "online", 88.2),
        (3, "Tramway Camp", 415, "online", 91.0),
        (4, "West Saddle", 472, "degraded", 42.5),
        (5, "Ridge Cairn", 533, "online", 99.1),
        (6, "South Gate", 298, "online", 84.7),
    ]
    con.executemany("INSERT INTO stations VALUES (?, ?, ?, ?, ?)", stations)
    con.executemany(
        "INSERT INTO readings VALUES (?, ?, ?, ?, ?)",
        [
            (i + 1, (i % 6) + 1, round(11.4 + (i % 9) * 0.8, 1), round(6.5 + (i % 7) * 2.1, 1), f"2026-12-26 {8 + (i // 12):02d}:{(i % 12) * 5:02d}")
            for i in range(145)
        ],
    )
    con.executemany(
        "INSERT INTO alerts VALUES (?, ?, ?, ?, ?)",
        [
            (1, 4, 4, "warning", "Battery dropped below 50%"),
            (2, 5, 11, "info", "Wind gust exceeded 25 kph"),
            (3, 4, 16, "error", "Telemetry retry timeout"),
        ],
    )
    con.commit()
    con.close()

    (folder / "Analysis.ipynb").write_text(
        json.dumps(
            {
                "nbformat": 4,
                "nbformat_minor": 5,
                "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"}},
                "cells": [
                    {
                        "cell_type": "markdown",
                        "metadata": {},
                        "source": ["# Ridge Telemetry Analysis\n", "Compute total elevation gain and peak gusts across six stations."],
                    },
                    {
                        "cell_type": "code",
                        "execution_count": 1,
                        "metadata": {},
                        "source": [
                            "elevations = [520, 348, 415, 472, 533, 298]\n",
                            "gain = sum(max(0, b - a) for a, b in zip(elevations, elevations[1:]))\n",
                            "print(f'Total ascent: {gain} m · Peak: {max(elevations)} m')\n",
                        ],
                        "outputs": [
                            {"output_type": "stream", "name": "stdout", "text": ["Total ascent: 185 m · Peak: 533 m\n"]}
                        ],
                    },
                    {
                        "cell_type": "code",
                        "execution_count": 2,
                        "metadata": {},
                        "source": [
                            "alerts = [s for s, b in [('West Saddle', 42.5), ('Creek', 88.2)] if b < 50]\n",
                            "alerts\n",
                        ],
                        "outputs": [
                            {"output_type": "execute_result", "execution_count": 2, "data": {"text/plain": ["['West Saddle']"]}, "metadata": {}}
                        ],
                    },
                ],
            },
            indent=2,
        )
    )

    # Rich 48-line log so Log Density bar & level filter pills (All / Err / Warn / Info / Debug) look awesome
    log_entries = [
        ("08:00:01", "INFO ", "quickview.daemon", "Listening on /run/user/1000/quickview.sock"),
        ("08:00:03", "INFO ", "quickview.worker", "Bubblewrap sandbox initialized (network=off, ro-bind=/usr)"),
        ("08:00:05", "DEBUG", "quickview.theme ", "Resolved desktop accent #feb802 from kdeglobals"),
        ("08:00:08", "INFO ", "quickview.cache ", "Loaded 42 thumbnails from memory cache (14.8 MB)"),
        ("08:00:12", "DEBUG", "quickview.ipc   ", "Client connected (pid=4812, protocol=v2)"),
        ("08:00:14", "INFO ", "quickview.route ", "Decoded Ridge.gpx (420 points, 3 waypoints, 185 m ascent)"),
        ("08:00:19", "WARN ", "quickview.office", "LibreOffice skipped for Metrics.csv; using native table renderer"),
        ("08:00:22", "INFO ", "quickview.media ", "Waveform decoded for SummitTheme.mp3 (16.0 s, 320 kbps)"),
        ("08:00:25", "ERROR", "quickview.decode", "Corrupt PNG IHDR chunk in broken-export.png (offset 0x0010)"),
        ("08:00:26", "INFO ", "quickview.ui    ", "Displayed damaged-file banner; disabled image export actions"),
        ("08:00:31", "DEBUG", "quickview.cache ", "Cache hit for AlpineRidge.jpg (1280x800, 0.9 ms)"),
        ("08:00:35", "WARN ", "quickview.follow", "Dolphin DBus query busy; retrying active selection (attempt 2/3)"),
        ("08:00:36", "INFO ", "quickview.follow", "Synced active file: TrailKit/tracker.py"),
        ("08:00:40", "INFO ", "quickview.git   ", "Loaded git repository overview (branch=main, 3 modified)"),
        ("08:00:44", "DEBUG", "quickview.shiki ", "Highlighted deploy.sh with Bash grammar (42 lines, 3.4 ms)"),
        ("08:00:49", "ERROR", "quickview.sqlite", "Read-only WAL frame mismatch on stale-backup.sqlite; fallback snapshot"),
        ("08:00:52", "WARN ", "quickview.zip   ", "Archive Survey.zip contains high compression ratio entry Padded.csv (112x)"),
        ("08:00:55", "INFO ", "quickview.media ", "Loudness scan completed: Integrated -14.1 LUFS, True Peak -1.2 dBFS"),
        ("08:00:58", "DEBUG", "quickview.media ", "Storyboard extracted 9 keyframes for TrailReel.mp4 (412 ms)"),
        ("08:01:02", "INFO ", "quickview.html  ", "Sandboxed HTML preview rendered with JS=off, network=blocked"),
        ("08:01:07", "WARN ", "quickview.env   ", "App.env contains 6 secret-like keys; values masked by default"),
        ("08:01:11", "ERROR", "quickview.plugin", "Optional renderer 'artcraft' not found; falling back to embedded PNG"),
        ("08:01:14", "INFO ", "quickview.3d    ", "Loaded Orbit.glb mesh (2,560 triangles, Brass PBR material)"),
        ("08:01:19", "DEBUG", "quickview.font  ", "Variable font Cantarell-VF.otf exposes axis wght [100..800]"),
        ("08:01:24", "WARN ", "quickview.worker", "Cancelled superseded render job #18 during rapid arrow stepping"),
        ("08:01:27", "INFO ", "quickview.pdf   ", "Rendered pigz.pdf page 1 of 4 at 144 DPI (Poppler)"),
        ("08:01:31", "ERROR", "quickview.decode", "Unsupported legacy codec in archive-sample.rmvb; showing metadata only"),
        ("08:01:35", "INFO ", "quickview.ui    ", "Saved inline edit buffer to scratchpad.py (UTF-8, LF)"),
        ("08:01:39", "DEBUG", "quickview.cache ", "Evicted 3 expired entries; cache usage 12.1 MB / 256 MB"),
        ("08:01:44", "INFO ", "quickview.daemon", "Health check OK (uptime 103s, 0 leaked workers)"),
    ]
    (folder / "Service.log").write_text(
        "\n".join(f"2026-12-26 {ts} {lvl} {mod} {msg}" for ts, lvl, mod, msg in log_entries) + "\n"
    )

    (folder / "Summit.ics").write_text(
        "\n".join(
            [
                "BEGIN:VCALENDAR",
                "VERSION:2.0",
                "PRODID:-//QuickView//Gallery//EN",
                "BEGIN:VEVENT",
                "SUMMARY:Ridge Trail Survey & Release Check",
                "DTSTART:20261228T093000Z",
                "DTEND:20261228T110000Z",
                "LOCATION:North Lookout Trailhead",
                "ORGANIZER;CN=Maya Chen:mailto:maya@trail.example",
                "DESCRIPTION:Review GPX elevation stations, inspect offline maps and sign off on v0.1.0.",
                "END:VEVENT",
                "END:VCALENDAR",
            ]
        )
        + "\n"
    )
    (folder / "Guide.vcf").write_text(
        "\n".join(
            [
                "BEGIN:VCARD",
                "VERSION:3.0",
                "FN:Maya Chen",
                "N:Chen;Maya;;;",
                "ORG:Highland Field Survey",
                "TITLE:Lead Cartographer",
                "EMAIL;TYPE=WORK:maya@trail.example",
                "TEL;TYPE=CELL:+61 400 123 456",
                "URL:https://trail.example/maya",
                "ADR;TYPE=WORK:;;42 Ridge Road;Hobart;TAS;7000;Australia",
                "END:VCARD",
            ]
        )
        + "\n"
    )
    (folder / "Dispatch.eml").write_text(
        "\n".join(
            [
                "From: Maya Chen <maya@trail.example>",
                "To: Field Team <team@trail.example>",
                "Date: Sat, 26 Dec 2026 09:15:00 +1100",
                "Subject: Ridge Loop telemetry & map pack ready",
                "Content-Type: text/plain; charset=utf-8",
                "",
                "Hi team,",
                "",
                "All six elevation stations reported in this morning. West Saddle battery",
                "dipped to 42.5%, so let's pack a spare cell for Monday's survey.",
                "",
                "Attached in the shared folder: Ridge.gpx, Survey.sqlite and Report.html.",
                "",
                "-- Maya",
            ]
        )
        + "\n"
    )
    # Rich grouped .env so Groups horizontal bars look just like a real project config
    (folder / "App.env").write_text(
        "\n".join(
            [
                "# Quick View local telemetry environment",
                "APP_ENV=production",
                "APP_REGION=ap-southeast-2",
                "APP_LOG_LEVEL=info",
                "APP_TIMEZONE=Australia/Hobart",
                "CACHE_LIMIT_MB=256",
                "CACHE_TTL_SECONDS=3600",
                "CACHE_BACKEND=disk",
                "SANDBOX_NETWORK=off",
                "SANDBOX_BWRAP_PATH=/usr/bin/bwrap",
                "SANDBOX_MAX_WORKERS=4",
                "DATABASE_URL=postgres://viewer:demo_local_only@localhost:5432/survey",
                "DATABASE_POOL_MAX=12",
                "DATABASE_READONLY=true",
                "API_TOKEN=qv_demo_98f2a7c4e1b0d5f6a2c8",
                "API_ENDPOINT=https://telemetry.trail.example/v1",
                "WEBHOOK_SECRET=whsec_demo_4f8b92c0a1d7e3f5",
                "WEBHOOK_RETRY_LIMIT=3",
                "STORAGE_BUCKET=ridge-snapshots",
                "STORAGE_RETENTION_DAYS=90",
            ]
        )
        + "\n"
    )
    # Rich 16-row CSV so Table histograms, sparklines AND Bar/Line Charts look great
    (folder / "Metrics.csv").write_text(
        "\n".join(
            [
                "station,elevation_m,distance_km,wind_kph,temp_c,battery_pct,status",
                "Trailhead Gate,245,0.0,6.2,17.2,100,online",
                "Fern Gully,292,1.8,7.4,16.5,98,online",
                "North Lookout,520,3.4,18.2,13.4,96,online",
                "Creek Footbridge,348,5.1,8.6,15.1,88,online",
                "Cedar Terrace,394,6.9,10.2,14.7,94,online",
                "Tramway Camp,415,8.7,11.4,14.2,91,online",
                "Granite Step,462,10.3,16.9,12.8,86,online",
                "West Saddle,472,11.9,24.8,11.9,43,check",
                "Windy Knoll,508,13.2,29.4,11.1,79,online",
                "Ridge Cairn,533,14.6,27.1,10.8,99,online",
                "Tarn Overlook,486,16.4,21.5,11.7,92,online",
                "South Gate,298,18.5,7.3,16.0,85,online",
                "Pine Spur,454,21.2,15.5,12.7,93,online",
                "Mist Clearing,376,22.9,9.8,14.5,91,online",
                "Valley Bend,312,24.8,6.9,16.4,90,online",
                "Base Camp,252,26.1,5.4,17.0,97,online",
            ]
        )
        + "\n"
    )
    (folder / "Report.html").write_text(
        """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Ridge Survey Summary</title>
<style>body{font-family:sans-serif;max-width:680px;margin:28px auto;padding:0 20px;line-height:1.5;color:#e6e6e6;background:#1c1c1c}
h1{color:#feb802;margin-bottom:6px}table{width:100%;border-collapse:collapse;margin-top:16px}
th,td{border-bottom:1px solid #383838;padding:8px;text-align:left}th{color:#aaa}</style></head>
<body><h1>Ridge Survey Summary</h1><p>Sandboxed HTML preview with JavaScript disabled and network requests blocked.</p>
<table><tr><th>Station</th><th>Elevation</th><th>Battery</th></tr>
<tr><td>North Lookout</td><td>520 m</td><td>96%</td></tr>
<tr><td>West Saddle</td><td>472 m</td><td>43%</td></tr>
<tr><td>Ridge Cairn</td><td>533 m</td><td>99%</td></tr></table></body></html>"""
    )
    bin_path = folder / "runner.bin"
    shutil.copy("/bin/true", bin_path)
    bin_path.chmod(0o755)

    # Non-executable binary file with structured header + ASCII strings + zero blocks for Byte Sample histogram
    buf = bytearray(b"\x37\x7f\x06\x82\x00\x2d\xe2\x18TRAILKIT_SNAPSHOT_V2\x00\x00\x00\x00")
    for i in range(256):
        buf.extend(bytes([i, (i * 7) % 256, 0, 0, (i * 13) % 256]))
    buf.extend(b"\x00" * 1024)
    buf.extend(b"station=North Lookout\nstation=West Saddle\nstation=Ridge Cairn\nchecksum=sha256:9f82a4c1\n")
    buf.extend(bytes((i * 37 + 19) % 256 for i in range(4096)))
    (folder / "snapshot.dat").write_bytes(bytes(buf))


def normalize_groups(groups):
    """Pad body crops within each multi-view group to identical dimensions for pixel-locked switching & compare."""
    for group in groups:
        paths = [BODY / f"demo-{k}.png" for k in group if (BODY / f"demo-{k}.png").exists()]
        if len(paths) < 2:
            continue
        imgs = [(p, Image.open(p)) for p in paths]
        max_w = max(im.width for _, im in imgs)
        max_h = max(im.height for _, im in imgs)
        for p, im in imgs:
            if im.size != (max_w, max_h):
                bg = im.getpixel((im.width - 2, im.height - 2))
                canvas = Image.new(im.mode, (max_w, max_h), bg)
                canvas.paste(im, (0, 0))
                canvas.save(p)


def capture(folder):
    for key in (
        "HOME",
        "XDG_CONFIG_HOME",
        "XDG_CACHE_HOME",
        "XDG_DATA_HOME",
        "XDG_RUNTIME_DIR",
    ):
        os.environ[key] = str(folder)
    os.environ.pop("DBUS_SESSION_BUS_ADDRESS", None)
    os.environ.pop("QUICKVIEW_ALLOW_UNSANDBOXED", None)
    screen = folder / "screen.json"
    screen.write_text(
        json.dumps(
            {
                "screens": [
                    {
                        "name": "Gallery",
                        "width": 1440,
                        "height": 960,
                        "logicalDpi": 96,
                        "devicePixelRatio": 1,
                    }
                ]
            }
        )
    )
    os.environ["QT_QPA_PLATFORM"] = f"offscreen:configfile={screen}"
    from PySide6.QtCore import QPoint, QRect, Qt
    from PySide6.QtGui import QColor, QPalette
    from PySide6.QtTest import QTest
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWidgets import (
        QComboBox,
        QDialog,
        QDialogButtonBox,
        QDoubleSpinBox,
        QFormLayout,
        QLabel,
        QLineEdit,
        QListWidget,
        QPushButton,
        QSlider,
        QTabWidget,
    )

    from qv.app import window as q
    from qv.documents import extra_formats
    from qv.media import tools as media_tools

    app = q.QApplication([])
    q.QIcon.setThemeName("Papirus-Dark")
    q.apply_settings(
        {
            **q.SETTINGS,
            "close_on_blur": "off",
            "book_theme": "dark",
            "creative_projects": "off",
            "hover_previews": "off",
        }
    )
    w = q.QuickView()

    def ready(wait_extra=120):
        for _ in range(300):
            QTest.qWait(40)
            if (
                w._shell
                and w._shell.body()
                and not w._render_job
                and not w._folder_scan
            ):
                if wait_extra:
                    QTest.qWait(wait_extra)
                return w._shell.body()
        raise RuntimeError(w.current_path)

    def shot(key, *, wait=220):
        BODY.mkdir(parents=True, exist_ok=True)
        w.set_panel_size(1080, 720)
        QTest.qWait(wait)
        panel = w.panel.grab()
        print(key, panel.size(), flush=True)
        if not panel.save(str(SHOTS / f"demo-{key}.png")):
            raise OSError(key)
        if w._shell and w._shell.body():
            union = QRect()
            for i in range(w._shell._body.count()):
                item = w._shell._body.itemAt(i).widget()
                if item is not None and item.isVisible():
                    tl = item.mapTo(w.panel, QPoint(0, 0))
                    union = union.united(QRect(tl, item.size()))
            if union.width() > 20 and union.height() > 20:
                panel.copy(union).save(str(BODY / f"demo-{key}.png"))
            else:
                b = w._shell.body()
                pos = b.mapTo(w.panel, QPoint(0, 0))
                panel.copy(QRect(pos, b.size())).save(str(BODY / f"demo-{key}.png"))

    def find_btn(text_contains, root=None):
        root = root or w.panel
        for b in root.findChildren(QPushButton):
            if text_contains in b.text().replace("\n", " ") or b.accessibleName() == text_contains:
                return b
        return None

    def wait_git_loaded(tabs):
        for _ in range(150):
            QTest.qWait(40)
            cur = tabs.currentWidget()
            if cur and hasattr(cur, "toPlainText") and cur.toPlainText() != "Loading…":
                QTest.qWait(120)
                return

    try:
        # --- 1. GIT REPOSITORY (Overview / Changes + Diff / History / Dependencies) ---
        repo = folder / "TrailKit"
        w.show_files([str(repo)])
        ready()
        extra_formats._show_repository(w, str(repo))
        body = ready(250)
        shot("git-repo")
        tabs = body if isinstance(body, QTabWidget) else w._shell.findChild(QTabWidget)
        if tabs:
            tab_names = [tabs.tabText(i) for i in range(tabs.count())]
            if "Changes" in tab_names:
                tabs.setCurrentIndex(tab_names.index("Changes"))
                QTest.qWait(180)
                lst = tabs.currentWidget().findChild(QListWidget)
                if lst and lst.count() > 0:
                    # Select tracker.py (modified tracked file) so live diff loads!
                    for r in range(lst.count()):
                        if "tracker.py" in lst.item(r).text():
                            lst.setCurrentRow(r)
                            break
                    else:
                        lst.setCurrentRow(0)
                    QTest.qWait(700)
                shot("git-repo-changes")
            if "History" in tab_names:
                tabs.setCurrentIndex(tab_names.index("History"))
                QTest.qWait(180)
                shot("git-repo-history")
            if "Dependencies" in tab_names:
                tabs.setCurrentIndex(tab_names.index("Dependencies"))
                QTest.qWait(180)
                shot("git-repo-deps")
        w.dismiss()

        # --- 2. BASH SCRIPT INSIDE GIT REPO (Formatted / Structure / Changes / Blame / History) ---
        w.show_files([str(repo / "deploy.sh")])
        ready(250)
        shot("script")
        if "Structure" in getattr(w._shell, "_modes", {}):
            w._shell.activate_mode("Structure")
            QTest.qWait(220)
            shot("script-structure")
        if "Changes" in getattr(w._shell, "_modes", {}):
            w._shell.activate_mode("Changes")
            QTest.qWait(650)
            gt = w._shell.body().findChild(QTabWidget)
            if gt:
                wait_git_loaded(gt)
                shot("script-changes")
                for idx, suffix in ((1, "script-blame"), (2, "script-history")):
                    if idx < gt.count():
                        gt.setCurrentIndex(idx)
                        QTest.qWait(180)
                        shot(suffix)
        w.dismiss()

        # --- 3. .GITIGNORE INSIDE GIT REPO (Formatted / Changes) ---
        w.show_files([str(repo / ".gitignore")])
        ready(250)
        shot("gitignore")
        if "Changes" in getattr(w._shell, "_modes", {}):
            w._shell.activate_mode("Changes")
            QTest.qWait(650)
            gt = w._shell.body().findChild(QTabWidget)
            if gt:
                wait_git_loaded(gt)
            shot("gitignore-changes")
        w.dismiss()

        # --- 4. SQLITE DATABASE (Data / Schema / Relationships graph) ---
        w.show_files([str(folder / "Survey.sqlite")])
        body = ready(200)
        # Switch table selector to 'readings' (145 rows, paginated) for a rich Data view!
        for cb in w.panel.findChildren(QComboBox):
            idx = cb.findText("readings")
            if idx >= 0:
                cb.setCurrentIndex(idx)
                body = ready(240)
                break
        shot("db")
        tabs = body if isinstance(body, QTabWidget) else w._shell.findChild(QTabWidget)
        if tabs:
            for idx, suffix in ((1, "db-alt"), (2, "db-rels")):
                if idx < tabs.count():
                    tabs.setCurrentIndex(idx)
                    QTest.qWait(220)
                    shot(suffix)
        w.dismiss()

        # --- 5. CSV (Table / Chart Bars / Chart Line / Source) ---
        w.show_files([str(folder / "Metrics.csv")])
        ready(220)
        shot("csv")
        if "Chart" in getattr(w._shell, "_modes", {}):
            w._shell.activate_mode("Chart")
            QTest.qWait(300)
            shot("csv-chart")
            chart = w._shell.findChild(QComboBox, "")
            combos = w._shell.findChildren(QComboBox)
            for cb in combos:
                if cb.accessibleName() == "Chart Style":
                    idx = cb.findText("Line")
                    if idx >= 0:
                        cb.setCurrentIndex(idx)
                        QTest.qWait(240)
                        shot("csv-line")
                    break
        if "Source" in getattr(w._shell, "_modes", {}):
            w._shell.activate_mode("Source")
            ready(180)
            shot("csv-alt")
        w.dismiss()

        # --- 6. LOGS (All Levels / Errors Only / Warnings Only) ---
        w.show_files([str(folder / "Service.log")])
        ready(220)
        shot("log")
        err_btn = find_btn("Errors")
        if err_btn:
            err_btn.click()
            ready(220)
            shot("log-errors")
        warn_btn = find_btn("Warnings")
        if warn_btn:
            warn_btn.click()
            ready(220)
            shot("log-warnings")
        w.dismiss()

        # --- 7. ENVIRONMENT FILE (.env: Masked / Revealed / Source) ---
        w.show_files([str(folder / "App.env")])
        ready(220)
        shot("env")
        from PySide6.QtWidgets import QTableWidget
        tbl = w._shell.body() if isinstance(w._shell.body(), QTableWidget) else w.panel.findChild(QTableWidget)
        if tbl:
            for r in range(tbl.rowCount()):
                if tbl.item(r, 0) and tbl.item(r, 0).text() == "API_TOKEN":
                    tbl.setCurrentCell(r, 0)
                    QTest.qWait(80)
                    break
        rev_btn = find_btn("Reveal Value")
        if rev_btn:
            rev_btn.click()
            ready(220)
            shot("env-revealed")
        src_btn = find_btn("Reveal Source")
        if src_btn:
            src_btn.click()
            ready(220)
            shot("env-source")
        w.dismiss()

        # --- 8. RASTER PHOTO WITH EXIF (Image / Histogram / EXIF / Channels) ---
        w.show_files([str(folder / "AlpineRidge.jpg")])
        ready(260)
        shot("photo")
        for mode, suffix in (("Histogram", "photo-hist"), ("EXIF", "photo-exif"), ("Channels", "photo-channels")):
            if mode in getattr(w._shell, "_modes", {}):
                w._shell.activate_mode(mode)
                QTest.qWait(350)
                shot(suffix)
        w.dismiss()

        # --- 9. VECTOR SVG (Image / Layers / Source) ---
        w.show_files([str(folder / "trail-badge.svg")])
        ready(240)
        shot("svg")
        for mode, suffix in (("Layers", "svg-layers"), ("Source", "svg-source")):
            if mode in getattr(w._shell, "_modes", {}):
                w._shell.activate_mode(mode)
                ready(220)
                shot(suffix)
        w.dismiss()

        # --- 10. MARKDOWN (Formatted / Source / Outline) ---
        w.show_files([str(folder / "TrailGuide.md")])
        ready(240)
        shot("md")
        for mode, suffix in (("Source", "md-source"), ("Outline", "md-outline")):
            if mode in getattr(w._shell, "_modes", {}):
                w._shell.activate_mode(mode)
                ready(200)
                shot(suffix)
        w.dismiss()

        # --- 11. AUDIO (Play + Cue Point / Streams + Live Loudness / Spectrogram / Edit Tags Dialog) ---
        w.show_files([str(folder / "SummitTheme.mp3")])
        ready(350)
        # Add a Cue Point and label it so Play shows both waveform + Cue Point editor!
        add_cue = find_btn("Add Cue")
        if add_cue:
            add_cue.click()
            QTest.qWait(180)
            for le in w.panel.findChildren(QLineEdit):
                if le.placeholderText() == "Name":
                    le.setText("Chorus Drop")
                    break
            QTest.qWait(150)
        shot("audio-play")
        if "Streams" in getattr(w._shell, "_modes", {}):
            w._shell.activate_mode("Streams")
            QTest.qWait(300)
            loud = find_btn("Loudness")
            if loud:
                loud.click()
                for _ in range(150):
                    QTest.qWait(60)
                    if loud.isEnabled():
                        break
                QTest.qWait(180)
            shot("audio-streams")
        if "Spectrogram" in getattr(w._shell, "_modes", {}):
            w._shell.activate_mode("Spectrogram")
            for _ in range(120):
                QTest.qWait(60)
                if not w._render_job:
                    break
            QTest.qWait(450)
            shot("audio-spectrogram")
        # Capture authentic Edit Tags dialog centered inside panel dimensions
        dlg = QDialog(w)
        dlg.setWindowTitle("Edit Tags")
        dlg.setStyleSheet(w.panel.styleSheet() + " QDialog { background: #1e1e20; color: #e6e6e6; } QLineEdit { background: #2c2c2f; color: #e6e6e6; border: 1px solid #3c3c40; border-radius: 6px; padding: 6px 8px; } QLabel { color: #d6d6da; }")
        form = QFormLayout(dlg)
        form.setContentsMargins(20, 18, 20, 18)
        form.setSpacing(10)
        form.addRow(QLabel("Save your changes to a new copy."))
        sample_tags = {
            "title": "Summit Dawn",
            "artist": "Highland Field Collective",
            "album": "Ridge Sessions",
            "album_artist": "Highland Field Collective",
            "track": "1/8",
            "disc": "1/1",
            "date": "2026-12-26",
            "genre": "Ambient Electronic",
            "composer": "Maya Chen",
            "publisher": "QuickView Audio",
            "bpm": "116",
            "comment": "Synthetic test recording for Quick View gallery",
        }
        for k, label in media_tools.TAGS.items():
            form.addRow(label, QLineEdit(sample_tags.get(k, "")))
        btns = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        form.addRow(btns)
        dlg.resize(440, dlg.sizeHint().height())
        dlg.show()
        QTest.qWait(180)
        dlg_pix = dlg.grab()
        dlg.close()
        dlg.deleteLater()
        # Composite Edit Tags dialog cleanly over dimmed audio preview for full + centered card for body
        base_full = Image.open(SHOTS / "demo-audio-play.png").convert("RGBA")
        dim = Image.new("RGBA", base_full.size, (10, 10, 12, 165))
        full_comp = Image.alpha_composite(base_full, dim)
        dlg_tmp = folder / "_edit_tags.png"
        dlg_pix.save(str(dlg_tmp))
        dlg_im = Image.open(dlg_tmp).convert("RGBA")
        full_comp.paste(dlg_im, ((full_comp.width - dlg_im.width) // 2, (full_comp.height - dlg_im.height) // 2), dlg_im)
        full_comp.convert("RGB").save(SHOTS / "demo-audio-tags.png")
        base_body = Image.open(BODY / "demo-audio-play.png").convert("RGBA")
        body_comp = Image.alpha_composite(base_body, Image.new("RGBA", base_body.size, (10, 10, 12, 175)))
        scaled_dlg = dlg_im.copy()
        scaled_dlg.thumbnail((body_comp.width - 36, body_comp.height - 24))
        body_comp.paste(scaled_dlg, ((body_comp.width - scaled_dlg.width) // 2, (body_comp.height - scaled_dlg.height) // 2), scaled_dlg)
        body_comp.convert("RGB").save(BODY / "demo-audio-tags.png")
        w.dismiss()

        # --- 12. VIDEO (Play / Streams + Loudness + Scenes / Storyboard 3x3) ---
        w.show_files([str(folder / "TrailReel.mp4")])
        ready(450)
        # Let video decode a frame or check if offscreen video widget painted
        QTest.qWait(500)
        shot("video-play")
        if "Streams" in getattr(w._shell, "_modes", {}):
            w._shell.activate_mode("Streams")
            QTest.qWait(350)
            loud = find_btn("Loudness")
            if loud:
                loud.click()
                for _ in range(150):
                    QTest.qWait(60)
                    if loud.isEnabled():
                        break
            scenes = find_btn("Scenes")
            if scenes:
                scenes.click()
                for _ in range(150):
                    QTest.qWait(60)
                    if not scenes.isVisible():
                        break
            QTest.qWait(220)
            shot("video-streams")
        if "Storyboard" in getattr(w._shell, "_modes", {}):
            w._shell.activate_mode("Storyboard")
            sb = next((lbl for lbl in w.panel.findChildren(QLabel) if lbl.accessibleName() == "Storyboard"), None)
            for _ in range(250):
                QTest.qWait(80)
                if sb is not None and getattr(sb, "complete", False):
                    break
            QTest.qWait(300)
            shot("video-storyboard")
        w.dismiss()

        # --- 13. NON-EXECUTABLE BINARY (Overview + Byte Sample / Hex / Text) ---
        w.show_files([str(folder / "snapshot.dat")])
        ready(220)
        shot("binsample")
        for mode, suffix in (("Hex", "binsample-hex"), ("Text", "binsample-text")):
            if mode in getattr(w._shell, "_modes", {}):
                w._shell.activate_mode(mode)
                QTest.qWait(200)
                shot(suffix)
        w.dismiss()

        # --- 14. FOLDER MULTI-VIEW (Treemap / Sunburst Radial / Sunburst Linear / List / Grid / Tree / Filmstrip) ---
        w.show_files([str(folder / "Fieldwork")])
        ready(250)
        for mode, suffix in (
            ("Treemap", "folder"),
            ("List", "folder-alt"),
            ("Grid", "folder-grid"),
            ("Tree", "folder-tree"),
            ("Filmstrip", "folder-filmstrip"),
        ):
            if mode in getattr(w._shell, "_modes", {}):
                w._shell.activate_mode(mode)
                QTest.qWait(260)
                shot(suffix)
        if "Sunburst" in getattr(w._shell, "_modes", {}):
            w._shell.activate_mode("Sunburst")
            QTest.qWait(260)
            shot("sunburst")
            if getattr(w._shell, "chart_layout", None):
                w._shell.chart_layout.setCurrentText("Linear")
                QTest.qWait(260)
                shot("sunburst-alt")
        w.dismiss()

        # --- 15. COMPARE TWO SELECTIONS (Split / Slider / Overlay / Difference) ---
        w.show_files([str(folder / "AlpineDay.png"), str(folder / "AlpineDusk.png")])
        ready(300)
        for mode, suffix in (
            ("Split", "compare-split"),
            ("Slider", "compare-slider"),
            ("Overlay", "compare-overlay"),
            ("Difference", "compare-diff"),
        ):
            if mode in getattr(w._shell, "_modes", {}):
                w._shell.activate_mode(mode)
                QTest.qWait(220)
                shot(suffix)
        w.dismiss()

        # --- 16. EXISTING CORE FIXTURES ---
        for name, key in [
            ("Ridge.gpx", "ridge"),
            ("Loop.geojson", "loop"),
            ("Loading.har", "loading"),
            ("Theme.json5", "theme"),
            ("Readings.jsonl", "readings"),
            ("Trail.patch", "patch"),
            ("Report.ips", "crash"),
            ("Journal.textpack", "journal"),
            ("Survey.rst", "survey"),
            ("Distance.tex", "distance"),
            ("Walk.srt", "walk"),
            ("Orbit.glb", "orbit"),
            ("Atlas.sketch", "atlas"),
            ("Cantarell.otf", "font"),
            ("Survey.zip", "zip"),
            ("Analysis.ipynb", "notebook"),
            ("Summit.ics", "event"),
            ("Guide.vcf", "contact"),
            ("Dispatch.eml", "mail"),
            ("Report.html", "html"),
            ("runner.bin", "binary"),
        ]:
            w.show_files([str(folder / name)])
            body = ready()
            if key == "atlas":
                actions = dict(
                    pair for group in w._file_actions(w.current_path) for pair in group
                )
                actions["Package Details"]()
                body = ready()
            if key == "ridge":
                body.findChild(QSlider, "elevationTracker").setValue(157)
            if key == "walk":
                w._shell.findChild(QSlider, "cueTimeline").setValue(20600)
            if key == "html":
                for _ in range(300):
                    QTest.qWait(40)
                    view = w.panel.findChild(QWebEngineView)
                    if view and view.page().contentsSize().height() > 0:
                        QTest.qWait(300)
                        break
            if key == "font":
                w._shell.findChild(QDoubleSpinBox).setValue(740)
                next(
                    b for b in w._shell.findChildren(QPushButton) if b.text() == "Apply"
                ).click()
                body = ready()
            shot(key)
            if key == "binary":
                w._shell.activate_mode("Hex")
                ready()
            elif key == "mail":
                w._shell.activate_mode("Headers")
                QTest.qWait(200)
            elif key == "html":
                w._shell.activate_mode("Source")
                ready()
            elif key in ("event", "contact"):
                if "Source" in getattr(w._shell, "_modes", {}):
                    w._shell.activate_mode("Source")
                else:
                    w._toggle_source_if_any()
                ready()
            elif key == "notebook":
                w.dismiss()
                continue
            elif isinstance(body, QTabWidget) and body.count() > 1:
                body.setCurrentIndex(1)
            elif key in ("theme", "readings", "walk"):
                w._toggle_source_if_any()
                ready()
            elif key == "font":
                w._shell.findChild(QDoubleSpinBox).setValue(200)
                next(
                    b for b in w._shell.findChildren(QPushButton) if b.text() == "Apply"
                ).click()
                ready()
            elif key == "orbit":
                next(
                    b
                    for b in w._shell.findChildren(QPushButton)
                    if b.text() == "Wireframe"
                ).click()
            else:
                w.dismiss()
                continue
            shot(key + "-alt")
            w.dismiss()

        # --- 17. LIGHT vs DARK THEME COMPARISON ---
        (folder / "kdeglobals").write_text(
            "[Colors:Window]\nBackgroundNormal=239,240,241\nBackgroundAlternate=227,229,231\nForegroundNormal=35,38,41\n"
            "[Colors:View]\nBackgroundNormal=255,255,255\nForegroundNormal=35,38,41\n"
            "[Colors:Button]\nBackgroundNormal=252,252,252\nForegroundNormal=35,38,41\n"
            "[Colors:Selection]\nBackgroundNormal=61,174,233\nForegroundNormal=255,255,255\n"
        )
        pal = QPalette()
        role = QPalette.ColorRole
        for r, c in (
            (role.Window, "#eff0f1"), (role.WindowText, "#232629"), (role.Base, "#ffffff"),
            (role.AlternateBase, "#e3e5e7"), (role.Button, "#fcfcfc"), (role.ButtonText, "#232629"),
            (role.Highlight, "#3daee9"), (role.HighlightedText, "#ffffff"),
        ):
            pal.setColor(r, QColor(c))
        app.setPalette(pal)
        q.apply_settings({**q.SETTINGS, "panel_theme": "breeze", "close_on_blur": "off"})
        w.theme_name = "breeze"
        w.theme = q.theme.load("breeze", app.palette(), accent=q.SETTINGS["accent"])
        w._apply_panel_style()
        w.show_files([str(folder / "Trail.patch")])
        ready()
        shot("light")
        w.dismiss()
        q.apply_settings({**q.SETTINGS, "panel_theme": "quicklook", "close_on_blur": "off"})
        w.theme_name = "quicklook"
        w.theme = q.theme.load("quicklook", app.palette(), accent=q.SETTINGS["accent"])
        w._apply_panel_style()
        w.show_files([str(folder / "Trail.patch")])
        ready()
        shot("light-alt")
        w.dismiss()
    finally:
        w.dismiss()
        w.pool.shutdown()
        app.processEvents()

    # Pixel-align every multi-view group's body crops so view switches & split compare align 1:1
    normalize_groups([
        ("git-repo", "git-repo-changes", "git-repo-history", "git-repo-deps"),
        ("script", "script-structure", "script-changes", "script-blame", "script-history"),
        ("gitignore", "gitignore-changes"),
        ("db", "db-alt", "db-rels"),
        ("csv", "csv-chart", "csv-line", "csv-alt"),
        ("log", "log-errors", "log-warnings"),
        ("env", "env-revealed", "env-source"),
        ("photo", "photo-hist", "photo-exif", "photo-channels"),
        ("svg", "svg-layers", "svg-source"),
        ("md", "md-source", "md-outline"),
        ("audio-play", "audio-streams", "audio-spectrogram", "audio-tags"),
        ("video-play", "video-streams", "video-storyboard"),
        ("binsample", "binsample-hex", "binsample-text"),
        ("binary", "binary-alt"),
        ("folder", "folder-alt", "folder-grid", "folder-tree", "folder-filmstrip", "sunburst", "sunburst-alt"),
        ("compare-split", "compare-slider", "compare-overlay", "compare-diff"),
        ("ridge", "ridge-alt"),
        ("loop", "loop-alt"),
        ("loading", "loading-alt"),
        ("theme", "theme-alt"),
        ("readings", "readings-alt"),
        ("patch", "patch-alt"),
        ("crash", "crash-alt"),
        ("journal", "journal-alt"),
        ("survey", "survey-alt"),
        ("distance", "distance-alt"),
        ("walk", "walk-alt"),
        ("orbit", "orbit-alt"),
        ("atlas", "atlas-alt"),
        ("font", "font-alt"),
        ("event", "event-alt"),
        ("contact", "contact-alt"),
        ("mail", "mail-alt"),
        ("html", "html-alt"),
        ("light", "light-alt"),
    ])


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="Gallery-") as tmp:
        fixtures(Path(tmp))
        capture(Path(tmp))
