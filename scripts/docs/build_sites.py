#!/usr/bin/env python3
"""Build standalone Quick View websites (Editorial & Linjal Workbench) into docs/."""
import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"

# 36 real offscreen Quick View captures (28 before/after pairs + 8 single views)
# Every entry has both a clean inner body capture (body=...) and full window capture (full=...).
SAMPLES = [
    ("ridge", "folders", "Folders & Maps", "Ridge.gpx", "GPX KML KMZ TCX",
     "Follow the elevation profile along the trail. The linked marker connects distance and altitude to a point on the offline route.",
     "folders.png", "demo-ridge.png", "Route", "demo-ridge-alt.png", "Details"),
    ("orbit", "images", "3D & Visuals", "Orbit.glb", "GLB glTF FBX 3MF OBJ STL",
     "Compare shaded lighting with wireframe geometry. In Quick View, drag to rotate the mesh and inspect material colours.",
     "images.png", "demo-orbit.png", "Lighting On", "demo-orbit-alt.png", "Wireframe"),
    ("sunburst", "folders", "Folders & Maps", "Fieldwork (Sunburst)", "Folder Sunburst",
     "Switch between Radial Sunburst and Linear Icicle charts to spot the heaviest files and directories at a glance.",
     "folders.png", "demo-sunburst.png", "Radial", "demo-sunburst-alt.png", "Linear"),
    ("light", "code", "Themes & UI", "Trail.patch (Themes)", "Light Dark Breeze",
     "Follow System adapts panels, syntax styles, chart greys and red/green patch tints to your desktop theme automatically.",
     "code.png", "demo-light.png", "Light Theme", "demo-light-alt.png", "Dark Theme"),
    ("loading", "code", "Code & Data", "Loading.har", "HAR",
     "Spot overlapping requests and slowest durations in an offline waterfall. Query strings are omitted from the waterfall view.",
     "code.png", "demo-loading.png", "Waterfall", "demo-loading-alt.png", "Tree"),
    ("db", "code", "Code & Data", "Survey.sqlite", "SQLite DB DB3",
     "Browse paginated table rows (up to 100 rows on page) and inspect columns, indexes and foreign keys in a read-only snapshot.",
     "code.png", "demo-db.png", "Data", "demo-db-alt.png", "Schema"),
    ("csv", "code", "Code & Data", "Metrics.csv", "CSV TSV PSV",
     "Inspect detected column types, value distributions, inline histograms and sparklines, or flip directly to raw Source.",
     "code.png", "demo-csv.png", "Table", "demo-csv-alt.png", "Source"),
    ("patch", "code", "Code & Data", "Trail.patch", "PATCH DIFF",
     "Match removed lines on the left to their replacements on the right with synced line numbers and red/green row tints.",
     "code.png", "demo-patch.png", "Changes", "demo-patch-alt.png", "Source"),
    ("binary", "code", "Code & Data", "runner.bin", "ELF Binary Hex",
     "Executable binaries open on an Overview page with permissions, ELF architecture and a guarded Run Program button — Hex is one tab away.",
     "code.png", "demo-binary.png", "Overview", "demo-binary-alt.png", "Hex"),
    ("html", "documents", "Docs & Cards", "Report.html", "HTML HTM",
     "Render local web pages with JavaScript disabled and network requests blocked, using the same header, tabs and sidebar as other docs.",
     "documents.png", "demo-html.png", "Rendered", "demo-html-alt.png", "Source"),
    ("notebook", "code", "Code & Data", "Analysis.ipynb", "Jupyter IPYNB",
     "Read Markdown headings, shaded code cells and saved outputs without executing cells or loading remote embeds.",
     "code.png", "demo-notebook.png", "Notebook", None, None),
    ("log", "code", "Code & Data", "Service.log", "LOG TXT",
     "Review structured application logs with severity density bars, readable level filter buttons and quick error navigation.",
     "code.png", "demo-log.png", "Log View", None, None),
    ("event", "documents", "Docs & Cards", "Summit.ics", "ICS iCalendar",
     "Read calendar invitations alongside a dated sidebar hero card with one-click Copy Event and Copy Location actions.",
     "documents.png", "demo-event.png", "Event", "demo-event-alt.png", "Source"),
    ("contact", "documents", "Docs & Cards", "Guide.vcf", "VCF vCard",
     "Inspect contact details with a round-initials sidebar hero card and instant Copy Email or Write Email actions.",
     "documents.png", "demo-contact.png", "Contact", "demo-contact-alt.png", "Source"),
    ("mail", "documents", "Docs & Cards", "Dispatch.eml", "EML MBOX",
     "Read email messages, inspect full RFC headers or save individual attachments locally without opening a mail client.",
     "documents.png", "demo-mail.png", "Message", "demo-mail-alt.png", "Headers"),
    ("env", "code", "Code & Data", "App.env", "ENV Config",
     "Inspect environment keys grouped by prefix while tokens, database URLs and webhook secrets stay masked until revealed.",
     "code.png", "demo-env.png", "Environment", None, None),
    ("font", "documents", "Docs & Cards", "Cantarell.otf", "OTF TTF TTC WOFF WOFF2",
     "Type custom specimen text, inspect glyph counts and language coverage, and scrub variable font axes live.",
     "documents.png", "demo-font.png", "Weight 740", "demo-font-alt.png", "Weight 200"),
    ("walk", "media", "Audio & Media", "Walk.srt", "SRT VTT ASS SSA",
     "Read timed dialogue cleanly without formatting tags and scrub the timeline to jump to any cue.",
     "media.png", "demo-walk.png", "Formatted", "demo-walk-alt.png", "Source"),
    ("folder", "folders", "Folders & Maps", "Fieldwork (Treemap)", "Folder Treemap",
     "Spot the largest files by area and filter by Kind, Age or Type across subfolders. Double-click any tile to open it.",
     "folders.png", "demo-folder.png", "Treemap", "demo-folder-alt.png", "List"),
    ("loop", "folders", "Folders & Maps", "Loop.geojson", "GeoJSON",
     "Trace named points, lines and polygons completely offline, then switch to the geometry and property tree.",
     "folders.png", "demo-loop.png", "Map", "demo-loop-alt.png", "Tree"),
    ("atlas", "images", "3D & Visuals", "Atlas.sketch", "Sketch Procreate DWF",
     "Inspect embedded design artwork alongside page and layer records without launching the creative suite.",
     "images.png", "demo-atlas.png", "Preview", "demo-atlas-alt.png", "Details"),
    ("zip", "folders", "Folders & Maps", "Survey.zip", "ZIP RAR 7Z TAR",
     "Check compression savings, largest files and unusual expansion ratio warnings before extracting an archive.",
     "folders.png", "demo-zip.png", "Tree", None, None),
    ("theme", "code", "Code & Data", "Theme.json5", "JSON5 JSONC",
     "Expand typed configuration values in JSON files with comments, single quotes and trailing commas.",
     "code.png", "demo-theme.png", "Tree", "demo-theme-alt.png", "Source"),
    ("readings", "code", "Code & Data", "Readings.jsonl", "JSONL NDJSON",
     "Expand individual newline-delimited sensor records into a structured tree while preserving raw Source.",
     "code.png", "demo-readings-alt.png", "Tree", "demo-readings.png", "Source"),
    ("crash", "code", "Code & Data", "Report.ips", "IPS CRASH",
     "Locate the process, exception signal, termination reason and faulting thread stack frames immediately.",
     "code.png", "demo-crash.png", "Details", "demo-crash-alt.png", "Source"),
    ("journal", "documents", "Docs & Cards", "Journal.textpack", "TextPack TextBundle",
     "Read bundled Markdown field notes with tables and checklists while external resources stay unloaded.",
     "documents.png", "demo-journal.png", "Preview", "demo-journal-alt.png", "Source"),
    ("survey", "documents", "Docs & Cards", "Survey.rst", "RST reStructuredText",
     "Preview formatted reStructuredText with file inclusion and raw directives safely disabled.",
     "documents.png", "demo-survey.png", "Preview", "demo-survey-alt.png", "Source"),
    ("distance", "documents", "Docs & Cards", "Distance.tex", "TeX LaTeX",
     "Read LaTeX sections, prose and mathematical symbols cleanly without invoking a TeX compiler.",
     "documents.png", "demo-distance.png", "Preview", "demo-distance-alt.png", "Source"),
    ("plugins.md", "documents", "Docs & Cards", "plugins.md", "Markdown MD",
     "Compare formatted Markdown (tables, callouts, code blocks, heading outline) against its highlighted Source.",
     "documents.png", "markdown.png", "Formatted", "markdown-source.png", "Source"),
    ("hero.svg", "images", "3D & Visuals", "hero.svg", "SVG Vector",
     "Inspect rendered SVG artwork, select individual layers, toggle Checkerboard transparency or view highlighted XML.",
     "images.png", "hero-image.png", "Image", "hero-source.png", "Source"),
    ("scratchpad.py", "code", "Code & Data", "scratchpad.py", "Python Code",
     "Jump through functions in the symbol outline or switch straight into Edit Inline with Ctrl+S saving.",
     "code.png", "python.png", "Formatted", "inline.png", "Edit Inline"),
    ("complete.oga", "media", "Audio & Media", "complete.oga", "OGG FLAC MP3 WAV",
     "Compare audio playback controls and seekable waveform against an FFmpeg frequency spectrogram.",
     "media.png", "spectrum.png", "Spectrogram", "audio.png", "Play"),
    ("quickview.png", "images", "3D & Visuals", "quickview.png", "PNG WebP AVIF",
     "Inspect image dimensions, alpha channel transparency, proportional colour palette swatches and zoom controls.",
     "images.png", "owl.png", "Image", None, None),
    ("metadata.json", "code", "Code & Data", "metadata.json", "JSON TOML",
     "Expand nested JSON objects into a typed tree, search keys, copy JSON paths or pinpoint syntax errors.",
     "code.png", "json.png", "Tree", None, None),
    ("pdf", "documents", "Docs & Cards", "pigz.pdf", "PDF AI",
     "Scroll multi-page PDF manuals with bookmarks, Page Grid, text extraction and optional Tesseract OCR.",
     "documents.png", "pdf.png", "Pages", None, None),
    ("gupload", "folders", "Folders & Maps", "QuickView Folder", "Folder Git Repo",
     "Explore a project tree with recursive folder totals, 12-week activity grid, Kind/Age/Type filters and Git actions.",
     "folders.png", "folder-tree.png", "Tree", None, None),
]

FORMAT_GROUPS = [
    ("Folders, Archives & Disk Images", [
        ("Folder & Git Repository", "Grid, List, Tree, Treemap, Sunburst (Radial/Linear), Filmstrip, Repository", "Recursive folder size & item totals, Kind/Age/Type sidebar filters, 12-week activity grid, SHA-256 duplicate finder, Copy Tree, Export Listing (CSV/MD), Git status/blame/history/branches/actions."),
        (".zip .rar .7z .tar .tgz .tbz .txz .gz .bz2 .xz", "Tree, Flat List", "Built-in ZIP/TAR readers, expansion-ratio warnings, top-5 largest files, Enter to preview members privately, Backspace to return."),
        (".jar .war .apk .aab .ipa", "Tree, Flat List", "Browse package entries and preview bundled resources safely."),
        (".iso .dmg .img .vhd .vhdx .vdi .vmdk .qcow2", "Tree, Flat List", "Browse disk image contents without mounting when archive tools are installed."),
        (".deb .rpm .AppImage .flatpak .app", "Package Details / Contents", "Inspect package metadata, Type 2 AppImage icons/contents (unsquashfs) and Apple .app bundles."),
    ]),
    ("Code, Notes & Web Pages", [
        (".md .markdown .textpack .textbundle .canvas .mermaid", "Formatted, Source, Outline, Graph", "Tables, alerts, task lists, local images, Rich Notes wikilinks/backlinks/callouts, Obsidian Canvas & optional Mermaid/KaTeX."),
        (".html .htm", "Rendered, Source", "Qt WebEngine render with JavaScript & plugins disabled and network blocked, sharing the standard header, tabs & sidebar."),
        (".py .js .ts .rs .go .sh .bash .c .cpp .java .kt .sql .rb .php .lua …", "Formatted, Source, Structure, Edit Inline", "Pygments or Shiki (VS Code themes), light-theme auto-switch, symbol outline, code/comment/blank bars, Minimap, Format Code, Run Script."),
        (".diff .patch", "Changes, Source", "Side-by-side unified diff with synced line numbers and red/green row tints in both light and dark themes (up to 1,000 rows)."),
        (".rst .tex .crash .ips", "Preview / Details, Source", "Safe Docutils RST, pylatexenc LaTeX math reading without running TeX, and Apple crash report thread frames."),
        (".log .env .ini .cfg .toml .xml .desktop .service", "Structured / Highlighted / Source", "Log severity filters & density bars, masked .env secret tables with copy actions, configuration outlines."),
    ]),
    ("Tables, Databases & Structured Data", [
        (".csv .tsv .tab .psv", "Table, Source", "Column type chips, ranges, frequent values, inline histograms & sparklines, row filtering, JSON export."),
        (".sqlite .sqlite3 .db .db3 .parquet", "Data (Rows on Page), Schema", "Read-only SQLite snapshot (up to 64 MiB, 200 tables, paginated 100 rows on page) with indexes & foreign keys; Parquet via DuckDB."),
        (".json .json5 .jsonc .jsonl .ndjson .yaml .yml .plist", "Tree, Source, Compose", "Typed JSON/JSON5/JSONL/TOML/plist tree navigation, copy field paths, Docker Compose service summaries."),
        (".ipynb", "Notebook", "Shaded code cells, Markdown headings and saved outputs without executing code or loading remote embeds."),
        (".gpx .kml .kmz .tcx .geojson", "Route / Map, Details, Source", "Offline route drawing with waypoints, linked elevation slider, ascent/descent profile and GeoJSON geometry tree."),
        (".har", "Waterfall, Tree, Source", "Request timing waterfall (up to 1,000 entries) with query strings & credentials stripped from waterfall."),
        (".npy .npz .gguf .safetensors", "Formatted, Source (Hex)", "NumPy shapes/dtypes without unpickling objects; GGUF v2/v3 & Safetensors headers safely inspected."),
    ]),
    ("Documents, Spreadsheets, Books & Cards", [
        (".pdf .ai (PDF-compatible)", "Pages, Grid, Text, Details, OCR", "Progressive multi-page view, Ctrl+F, bookmarks, fonts/annotations, PNG page export, Poppler text & Tesseract OCR."),
        (".docx .odt .doc .rtf", "Pages, Outline, Text", "Built-in layout, LibreOffice or WordCraft rendering with heading navigation."),
        (".xlsx .xlsm .ods .xls .xlsb", "Table, Formatted, Formulas, Charts", "Multi-sheet tabs, sparse cell preservation, formulas & chart ranges with GridCraft/LibreOffice."),
        (".pptx .ppsx .ppt .odp", "Slides, Grid, Notes", "Slide thumbnails, full-size deck reading and speaker notes."),
        (".epub .fb2 .mobi .azw3 .cbz .cbr .djvu .ps .eps", "Book / Comic Pages, Chapters", "Paginated reading with chapter sidebar, file sidebar, search and reading themes."),
        (".eml .mbox .ics .vcf .vcard", "Message / Event / Contact, Source", "Type-specific sidebar hero cards (dated tile for events, round initials for people) with one-click copy & mailto actions."),
    ]),
    ("Images, 3D, Fonts & Creative Projects", [
        (".png .jpg .webp .avif .gif .ico .tif .bmp .qoi", "Image, Histogram, EXIF, Channels", "Zoom, pixel sampler, proportional palette swatches, Checkerboard toggle, largest .ico frame, rotate/flip/crop/adjust/Export As."),
        (".svg", "Image, Layers, Source", "Interactive multi-layer selection (Ctrl/Shift-click), copy selected artwork, export PNG or inspect highlighted XML."),
        (".arw .cr2 .cr3 .dng .nef .orf .raf .rw2 .x3f", "Developed / Embedded, EXIF", "Compare RAW photo renderings against embedded camera previews."),
        (".psd .psb .kra .ora .sketch .procreate .dwf .dwg", "Composite / Package Details", "Flattened artwork, Sketch page/layer counts, Procreate layer opacity records, DWF sheets & optional ArtCraft readers."),
        (".glb .gltf .obj .stl .fbx .3mf", "Interactive 3D Mesh", "Drag to rotate, scroll to zoom, toggle Wireframe / Materials & studio lighting (up to 4,000 triangles via Assimp)."),
        (".otf .ttf .ttc .woff .woff2 .gpl .pal .ggr", "Specimen, Characters, Axes", "Custom sample text, glyph counts, Fontconfig languages, live variable font axis sliders, GIMP/JASC palettes."),
        (".blend .fcstd .xcf .kdenlive .kicad_pcb .drawio .musicxml .aup3", "Preview & Project Details", "Thumbnails, schematics, diagrams, MusicXML pitches and Audacity project levels."),
    ]),
    ("Audio, Video, Certificates & Binaries", [
        (".mp4 .mkv .webm .mov .avi .m4v", "Play, Streams, Storyboard, Transcript", "Timeline frame hover, stream/subtitle picker, chapter jump, frame step, HDR details, Save Frame & 1–15s GIF export."),
        (".flac .mp3 .ogg .oga .wav .opus .aac .m4a", "Play, Streams, Spectrogram, Lyrics", "Seekable waveform (with quiet-track fill & cover fallback icon), FFmpeg spectrogram, timed lyrics, loop/speed/mute."),
        (".srt .vtt .ass .ssa", "Formatted, Source", "Scrubbable cue timeline for up to 5,000 subtitle entries alongside raw timing markup."),
        (".crt .cer .der .pem · ELF / .bin Executables", "Overview, Hex, Dependencies", "X.509 issuer/expiry; binary Overview with icon, permissions, ELF architecture, SHA-256, readelf dependencies & guarded Run Program."),
    ]),
]

FILE_MANAGERS = [
    ("Dolphin (KDE Plasma)", "Space / Ctrl+Shift+Space", "Quick View service menu + Follow Dolphin arrow-key browsing (Icons & Details layout aware)."),
    ("Nautilus (GNOME Files)", "Native Space¹", "Scripts → Quick Look menu action + native QtDBus Space preview handoff."),
    ("Nemo", "Native Space¹", "Quick Look context menu + native Space preview service."),
    ("Thunar", "Space / Ctrl+Shift+Space", "Quick Look custom action with keyboard shortcut support."),
    ("PCManFM & PCManFM-Qt", "Menu action", "Quick Look where custom actions are enabled."),
    ("Caja", "Menu action", "Scripts → Quick Look menu integration."),
    ("COSMIC Files", "Open With", "Open With → Quick View for supported local files."),
    ("Pantheon Files", "Menu action", "Quick Look via Contractor integration."),
]

SHORTCUTS = [
    ("Space / Esc / Q", "Open or close the preview window"),
    ("← / →", "Browse neighbouring files in the folder"),
    ("↑ / ↓", "Move as Dolphin does while following it, or navigate lists/tables"),
    ("Tab / Shift+Tab", "Escape tables in one press; step top-to-bottom across controls with clear focus outlines"),
    ("Enter / Backspace", "Open file or peek inside folder/archive entry; Backspace returns"),
    ("Ctrl+U", "Toggle between Formatted / Rendered preview and Source view"),
    ("Ctrl+F", "Search inside code, PDFs, EPUBs, folders, archives, tables or Settings"),
    ("Ctrl+K", "Search actions available for the current file"),
    ("Ctrl+N", "Open Scratchpad (auto-saved draft shared with Plasma 6 widget)"),
    ("Ctrl+S / Ctrl+Shift+S", "Save or Save As while editing inline or in Scratchpad"),
    ("Ctrl+Shift+P / F11", "Pin window above other apps / toggle fullscreen"),
]

SANDBOX_STEPS = [
    ("01", "Sub-millisecond Unix Socket IPC", "The launcher invokes the compiled Rust client (or Python fallback) over a per-user Unix socket — skipping Python & Qt startup when the daemon is warm."),
    ("02", "Size-Aware Memory & Disk Cache", "Matches file fingerprint and requested dimensions to return cached bitmaps immediately without waking a decoder."),
    ("03", "Bubblewrap Worker Isolation", "Cache misses pass an open file descriptor to a network-isolated bubblewrap worker with read-only runtime access; pixels stream back before the cache write completes."),
    ("04", "Stale-Job Cancellation & Privacy", "Stepping rapidly cancels superseded jobs so late pixels never overwrite the current file. Privacy Mode clears recent paths and disables caching & logging."),
]

CHANGELOG_SECTIONS = [
    ("UI & Accessibility Polish", [
        "Tab leaves tables in one press and moves top-to-bottom across every control with clear focus outlines.",
        "Light themes automatically switch default syntax styles, tint patch diffs red/green, brighten chart greys, make log-level buttons readable, and align Follow System with your desktop accent.",
        "Narrow windows give space to the preview first and let the sidebar button swap between preview and sidebar.",
        "Rendered HTML, books, text-only slides and GIFs now share the standard header, tabs and sidebar; .ico files decode their largest frame.",
        "Damaged, empty and missing files clearly explain the issue and hide actions that cannot work.",
        "Audio without embedded cover art shows a music symbol above its title and quiet recordings fill the waveform.",
    ]),
    ("Previews, Sidebar Visuals & Actions", [
        "Unified folder Contents sidebar with Kind, Age (12-week activity grid) and Type tabs plus Radial & Linear Sunburst layouts.",
        "Header preview action bar left of the icon+name view switch, with Checkerboard toggle, Run Script, guarded Run Program (including .bin), and Button Labels setting.",
        "Type-specific sidebar hero cards for calendar events (.ics), contacts (.vcf), email (.eml), patches, GPX routes, .env secrets and subtitles.",
        "Sidebar visuals: code/comment/blank bars, column type chips & histograms for CSV, proportional image palette swatches, and paginated Rows on Page labels for SQLite.",
        "Folder tools: Copy Tree, Export Listing (CSV/Markdown), Tree Options, Select by Rule and SHA-256 duplicate finder.",
    ]),
    ("Runtime, Packaging & Reliability", [
        "bin/quickview automatically rebuilds .venv (with flock & desktop notification) if a system cleaner removes it.",
        "AppImage setup writes permanent AppImage & icon paths and cleans up icons on uninstall.",
        "Portable AppImage & Flatpak packages declare full Python dependencies in requirements/package.txt; native RPM/DEB/Arch packages declare optional recommendations + Fedora CI smoke test.",
        "uninstall.sh --purge cleans folder history and Shiki modules while preserving your Scratchpad draft.",
    ]),
]


def esc(text):
    return html.escape(str(text), quote=True)


def build_samples_html(prefix="../resources/"):
    chunks = []
    for (key, cat, cat_label, name, types, note, icon, right_img, right_alt, left_img, left_alt) in SAMPLES:
        attrs = (
            f'data-key="{esc(key)}" data-cat="{esc(cat)}" data-cat-label="{esc(cat_label)}" '
            f'data-name="{esc(name)}" data-types="{esc(types)}" data-note="{esc(note)}" '
            f'data-icon="{prefix}icons/peek/{esc(icon)}" '
            f'data-right-body="{prefix}documentation/screenshots/body/{esc(right_img)}" '
            f'data-right-full="{prefix}documentation/screenshots/{esc(right_img)}" '
            f'data-right-alt="{esc(right_alt)}"'
        )
        if left_img:
            attrs += (
                f' data-left-body="{prefix}documentation/screenshots/body/{esc(left_img)}"'
                f' data-left-full="{prefix}documentation/screenshots/{esc(left_img)}"'
                f' data-left-alt="{esc(left_alt)}"'
            )
        chunks.append(f"  <div {attrs}></div>")
    return "\n".join(chunks)


def build_format_cards_html(mode="editorial"):
    out = []
    for group_title, rows in FORMAT_GROUPS:
        items_html = []
        for exts, views, desc in rows:
            search_blob = esc(f"{group_title} {exts} {views} {desc}".lower())
            if mode == "linjal":
                items_html.append(
                    f'<tr class="fmt-row" data-search="{search_blob}">'
                    f'<td class="fmt-ext">{esc(exts)}</td>'
                    f'<td class="fmt-views">{esc(views)}</td>'
                    f'<td class="fmt-desc">{esc(desc)}</td>'
                    f'</tr>'
                )
            else:
                items_html.append(
                    f'<div class="fmt-row" data-search="{search_blob}">'
                    f'<div class="fmt-row__ext">{esc(exts)}</div>'
                    f'<div class="fmt-row__views">{esc(views)}</div>'
                    f'<div class="fmt-row__desc">{esc(desc)}</div>'
                    f'</div>'
                )
        if mode == "linjal":
            out.append(
                f'<section class="doc-group" data-group="{esc(group_title.lower())}">'
                f'<h3>{esc(group_title)}</h3>'
                f'<table class="doc-table"><thead><tr><th>Formats</th><th>Views</th><th>Capabilities</th></tr></thead>'
                f'<tbody>{"".join(items_html)}</tbody></table></section>'
            )
        else:
            out.append(
                f'<section class="fmt-group" data-group="{esc(group_title.lower())}">'
                f'<h3>{esc(group_title)}</h3>'
                f'<div class="fmt-table">{"".join(items_html)}</div></section>'
            )
    return "\n".join(out)


def build_changelog_html():
    blocks = []
    for title, bullets in CHANGELOG_SECTIONS:
        lis = "".join(f"<li>{esc(b)}</li>" for b in bullets)
        blocks.append(f'<div class="cl-card"><h4>{esc(title)}</h4><ul>{lis}</ul></div>')
    return "\n".join(blocks)


def build_shortcuts_html():
    return "\n".join(
        f'<tr><td><kbd>{esc(k)}</kbd></td><td>{esc(v)}</td></tr>'
        for k, v in SHORTCUTS
    )


def build_linjal():
    samples_html = build_samples_html("../resources/")
    formats_html = build_format_cards_html("linjal")
    changelog_html = build_changelog_html()
    shortcuts_html = build_shortcuts_html()
    fm_cards = "\n".join(
        f'<div class="fm-card"><div class="fm-card__top"><span class="fm-card__name">{esc(n)}</span>'
        f'<span class="fm-card__key">{esc(k)}</span></div><p class="fm-card__desc">{esc(d)}</p></div>'
        for n, k, d in FILE_MANAGERS
    )
    pipe_cards = "\n".join(
        f'<div class="pipe-card"><div class="pipe-card__step">STEP {esc(num)}</div>'
        f'<h4>{esc(title)}</h4><p>{esc(desc)}</p></div>'
        for num, title, desc in SANDBOX_STEPS
    )

    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Quick View — Linux File Preview Workbench</title>
<meta name="theme-color" content="#18181a">
<meta name="color-scheme" content="dark">
<meta name="description" content="Quick View for Linux — 36 live sandboxed file previews, 28 before/after view comparisons, full format encyclopedia, file manager shortcuts, sandboxing and installation.">
<link rel="icon" href="../resources/icons/quickview.png">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap" rel="stylesheet">
<style>
:root {{
  --bg: #161617;
  --surface-sunken: #18181a;
  --surface: #212123;
  --surface-raised: #2c2c2f;
  --control-on: #46464a;
  --divider: #0e0e0f;
  --border: #ffffff12;
  --border-strong: #ffffff21;
  --text: #e6e6e6;
  --text-muted: #9b9b9f;
  --text-muted-lit: #a9a9ad;
  --text-faint: #67676b;
  --control-line: #7c7c80;
  --brand: #2ff0b4;
  --brand-soft: #2ff0b41a;
  --brand-line: #2ff0b459;
  --accent: #2476d6;
  --selected: #263f5e;
  --focus-ring: #6aa9f7;
  --blue-mid: #9e9eff;
  --guide: #2fd3e0;
  --amber: #ffb224;
  --success: #3fb950;
  --font-sans: "Inter Variable", "Inter", ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  --font-mono: "JetBrains Mono Variable", "JetBrains Mono", ui-monospace, "SF Mono", "Cascadia Code", Menlo, monospace;
  --radius-xs: 3px;
  --radius-sm: 4px;
  --radius-md: 6px;
  --radius-pill: 9999px;
  --shadow-md: rgba(0, 0, 0, 0.25) 0px 2px 12px 0px;
  --row-h: 36px;
  --rail-w: 44px;
  --inspector-w: 316px;
  --dock-h: 204px;
  --status-h: 26px;
  --dur-fast: 80ms;
  --dur-instant: 100ms;
}}
*, *::before, *::after {{ box-sizing: border-box; }}
html, body {{
  margin: 0; height: 100%;
  background: var(--surface-sunken); color: var(--text);
  font-family: var(--font-sans); font-size: 13px; line-height: 1.42;
  -webkit-font-smoothing: antialiased;
}}
img {{ max-width: 100%; display: block; }}
a {{ color: var(--blue-mid); text-decoration: none; }}
a:hover {{ text-decoration: underline; text-underline-offset: 3px; }}
button, input {{ font: inherit; color: inherit; }}
button {{ cursor: pointer; }}
kbd {{
  font-family: var(--font-mono); font-size: 11px;
  background: var(--surface-sunken); border: 1px solid var(--border-strong);
  border-radius: var(--radius-xs); padding: 1px 5px; color: var(--brand);
}}
[hidden] {{ display: none !important; }}
:focus-visible {{ outline: 1.5px solid var(--focus-ring); outline-offset: 1px; }}
.skip-link {{
  position: fixed; top: -60px; left: 8px; z-index: 400;
  background: var(--brand); color: #0e0e0f; padding: 6px 10px;
  border-radius: var(--radius-sm); font-size: 12px; font-weight: 600;
}}
.skip-link:focus {{ top: 6px; }}
.ico {{ width: 15px; height: 15px; stroke: currentColor; stroke-width: 1.875; stroke-linecap: round; stroke-linejoin: round; fill: none; flex: none; }}
.ico--sm {{ width: 13px; height: 13px; }}

/* App Workbench Shell */
.app {{
  display: grid;
  grid-template-rows: var(--row-h) minmax(0, 1fr) var(--dock-h) var(--status-h);
  height: 100dvh; min-height: 680px;
  background: var(--bg); overflow: hidden;
}}

/* Header (36px) */
.topbar {{
  display: flex; align-items: center; justify-content: space-between; gap: 8px;
  height: var(--row-h); padding: 0 10px;
  background: var(--surface); border-bottom: 1px solid var(--divider);
  box-shadow: inset 0 -1px 0 var(--border); user-select: none;
}}
.topbar__left, .topbar__center, .topbar__right {{ display: flex; align-items: center; gap: 4px; min-width: 0; }}
.brand {{
  display: inline-flex; align-items: center; gap: 7px; padding: 0 6px 0 2px;
  color: var(--text); font-size: 12px; font-weight: 600; text-decoration: none !important;
  background: transparent; border: 0;
}}
.brand img {{ width: 18px; height: 18px; object-fit: contain; }}
.brand__badge {{
  padding: 1px 6px; border-radius: var(--radius-xs);
  background: var(--brand-soft); border: 1px solid var(--brand-line);
  color: var(--brand); font-size: 10px; font-weight: 600;
}}
.vsep {{ width: 1px; height: 16px; background: var(--border-strong); margin: 0 3px; }}
.tb-btn {{
  display: inline-flex; align-items: center; justify-content: center; gap: 5px;
  height: 26px; padding: 0 8px; border-radius: var(--radius-sm);
  background: transparent; border: 1px solid transparent;
  color: var(--text-muted); font-size: 12px; font-weight: 500; white-space: nowrap;
  text-decoration: none !important;
  transition: background var(--dur-fast) ease, color var(--dur-fast) ease, border-color var(--dur-fast) ease;
}}
.tb-btn:hover {{ background: var(--surface-raised); color: var(--text); }}
.tb-btn[aria-pressed="true"], .tb-btn.is-active {{
  background: var(--surface-raised); color: var(--text); border-color: var(--border-strong);
}}
.tb-btn--brand {{ background: var(--brand-soft); border-color: var(--brand-line); color: var(--brand); }}
.tb-btn--brand:hover {{ background: var(--brand); border-color: var(--brand); color: #0e0e0f; }}
.doc-title {{
  display: inline-flex; align-items: center; gap: 8px;
  padding: 0 10px; height: 24px; border-radius: var(--radius-sm);
  background: var(--surface-sunken); border: 1px solid var(--border);
  font-size: 12px; color: var(--text); max-width: 340px;
}}
.doc-title__name {{ font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
.doc-title__mode {{ font-family: var(--font-mono); font-size: 11px; color: var(--brand); }}

/* Middle Workspace */
.workspace {{
  display: grid;
  grid-template-columns: var(--rail-w) minmax(0, 1fr) var(--inspector-w);
  min-height: 0; overflow: hidden;
}}
.rail {{
  display: flex; flex-direction: column; align-items: center; justify-content: space-between;
  padding: 6px 0; background: var(--surface);
  border-right: 1px solid var(--divider); box-shadow: inset -1px 0 0 var(--border);
}}
.rail__group {{ display: flex; flex-direction: column; align-items: center; gap: 4px; }}
.rail-btn {{
  display: grid; place-items: center; width: 30px; height: 30px;
  border-radius: var(--radius-sm); background: transparent; border: 1px solid transparent;
  color: var(--text-muted); transition: background var(--dur-instant) ease, color var(--dur-instant) ease;
}}
.rail-btn:hover {{ background: var(--surface-raised); color: var(--text); }}
.rail-btn[aria-pressed="true"] {{ background: var(--brand-soft); border-color: var(--brand-line); color: var(--brand); }}
.rail-sep {{ width: 22px; height: 1px; background: var(--border); margin: 3px 0; }}

/* Center Stage — directly displays the preview content (no fake window-inside-window chrome!) */
.canvas-wrap {{
  position: relative; display: flex; flex-direction: column;
  min-width: 0; min-height: 0;
  background-color: var(--bg);
  background-image: radial-gradient(rgba(255, 255, 255, 0.055) 1px, transparent 1px);
  background-size: 16px 16px;
  overflow: hidden;
}}
.stage-toolbar {{
  display: flex; align-items: center; justify-content: space-between; gap: 8px;
  min-height: 30px; padding: 0 10px;
  background: rgba(33, 33, 35, 0.9); border-bottom: 1px solid var(--border);
  font-size: 11px; color: var(--text-muted); flex: none;
}}
.stage-toolbar__left, .stage-toolbar__right {{ display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }}
.seg {{
  display: inline-flex; align-items: center;
  background: var(--surface-sunken); border: 1px solid var(--border);
  border-radius: var(--radius-sm); padding: 1px;
}}
.seg button {{
  height: 20px; padding: 0 8px; border: 0; border-radius: 3px;
  background: transparent; color: var(--text-muted); font-size: 11px; font-weight: 500;
  transition: background var(--dur-fast) ease, color var(--dur-fast) ease;
}}
.seg button:hover {{ color: var(--text); }}
.seg button[aria-pressed="true"] {{ background: var(--control-on); color: var(--text); }}
.chip {{
  display: inline-flex; align-items: center; gap: 5px; height: 20px; padding: 0 7px;
  border-radius: var(--radius-xs); background: var(--surface-sunken); border: 1px solid var(--border);
  font-family: var(--font-mono); font-size: 10px; color: var(--text-muted-lit);
}}
.chip--brand {{ color: var(--brand); border-color: var(--brand-line); background: var(--brand-soft); }}

/* Direct Preview Canvas (NO double window frame!) */
.artboard-area {{
  flex: 1 1 auto; min-height: 0;
  display: flex; align-items: center; justify-content: center;
  padding: 12px 16px; overflow: auto;
}}
.pane {{
  position: relative; isolation: isolate;
  width: auto; max-width: 100%; max-height: 100%;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border);
  background: #1c1c1c; overflow: hidden; line-height: 0;
}}
.pane img {{
  display: block; width: auto; height: auto;
  max-width: 100%;
  max-height: calc(100dvh - var(--row-h) - var(--dock-h) - var(--status-h) - 58px);
  object-fit: contain; pointer-events: none; user-select: none;
}}
.pane img + img {{
  position: absolute; inset: 0; width: 100%; height: 100%;
  clip-path: inset(0 calc(100% - var(--split, 38%)) 0 0);
}}
.pane.mode-a img + img {{ clip-path: inset(0 0 0 0); }}
.pane.mode-b img + img {{ clip-path: inset(0 100% 0 0); }}
.pane.mode-a .grip, .pane.mode-b .grip,
.pane.mode-a input[type="range"], .pane.mode-b input[type="range"] {{ display: none; }}
.pane input[type="range"] {{
  appearance: none; position: absolute; inset: 0; margin: 0;
  width: 100%; height: 100%; background: transparent; cursor: ew-resize; touch-action: pan-y;
}}
.pane input::-webkit-slider-thumb {{ appearance: none; width: 2px; height: 40px; background: transparent; }}
.pane input::-moz-range-thumb {{ width: 2px; height: 40px; background: transparent; border: 0; }}
.pane input::-moz-range-track {{ background: transparent; }}
.grip {{
  position: absolute; top: 0; bottom: 0; left: var(--split, 38%);
  width: 1.5px; background: var(--brand); pointer-events: none; transform: translateX(-50%);
  box-shadow: 0 0 10px rgba(47, 240, 180, 0.55);
}}
.grip::before {{
  content: ''; position: absolute; top: 0; left: 50%; transform: translateX(-50%);
  width: 10px; height: 9px; background: var(--brand); clip-path: polygon(0 0, 100% 0, 50% 100%);
}}
.grip::after {{
  content: '‹ ›'; position: absolute; white-space: pre; left: 50%; top: 50%;
  transform: translate(-50%, -50%); width: 28px; height: 28px; line-height: 26px;
  background: var(--surface); border: 1.5px solid var(--brand); color: var(--brand);
  font-size: 13px; font-weight: 700; text-align: center; border-radius: var(--radius-pill);
  box-shadow: var(--shadow-md);
}}

#closed {{
  display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 8px;
  width: min(100%, 480px); padding: 40px 24px; border-radius: var(--radius-md);
  background: var(--surface); border: 1px dashed var(--border-strong); text-align: center;
}}
#closed img {{ width: 44px; height: 44px; }}
#closed strong {{ font-size: 14px; color: var(--text); }}
#closed p {{ margin: 0; font-size: 12px; color: var(--text-muted); }}

/* Grid Mode (All 36 captures) */
.grid-board {{
  flex: 1 1 auto; min-height: 0; overflow-y: auto; padding: 14px;
  display: grid; grid-template-columns: repeat(auto-fill, minmax(215px, 1fr));
  gap: 10px; align-content: start;
}}
.grid-tile {{
  display: flex; flex-direction: column; padding: 0; border-radius: var(--radius-sm);
  background: var(--surface); border: 1px solid var(--border); overflow: hidden; text-align: left;
  transition: border-color var(--dur-instant) ease, background var(--dur-instant) ease;
}}
.grid-tile:hover {{ border-color: var(--brand-line); background: var(--surface-raised); }}
.grid-tile[aria-pressed="true"] {{ border-color: var(--brand); box-shadow: 0 0 0 1px var(--brand-line); }}
.grid-tile__img {{ aspect-ratio: 16 / 10; background: #141416; overflow: hidden; }}
.grid-tile__img img {{ width: 100%; height: 100%; object-fit: cover; object-position: top left; }}
.grid-tile__foot {{ display: flex; align-items: center; justify-content: space-between; gap: 6px; padding: 6px 8px; font-size: 11px; }}
.grid-tile__name {{ font-weight: 600; color: var(--text); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
.grid-tile__tag {{ font-family: var(--font-mono); font-size: 10px; color: var(--brand); }}

/* In-Workbench Full Documentation Views (NO GitHub redirects!) */
.doc-view {{
  flex: 1 1 auto; min-height: 0; overflow-y: auto;
  padding: 20px 24px 36px; background: var(--bg);
}}
.doc-inner {{ max-width: 980px; margin: 0 auto; }}
.doc-head {{
  display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between; gap: 12px;
  padding-bottom: 14px; margin-bottom: 18px; border-bottom: 1px solid var(--border);
}}
.doc-head h1 {{ margin: 0; font-size: 20px; font-weight: 700; color: var(--text); }}
.doc-head p {{ margin: 4px 0 0; font-size: 12px; color: var(--text-muted); max-width: 62ch; }}
.doc-search {{
  display: flex; align-items: center; gap: 6px; height: 28px; padding: 0 10px;
  border-radius: var(--radius-pill); background: var(--surface); border: 1px solid var(--border-strong);
  min-width: 240px;
}}
.doc-search input {{ width: 100%; border: 0; background: transparent; font-size: 12px; color: var(--text); outline: none; }}
.doc-group {{ margin-bottom: 22px; }}
.doc-group h3 {{
  margin: 0 0 8px; font-size: 12px; font-weight: 600; color: var(--brand);
  letter-spacing: 0.04em; text-transform: uppercase;
}}
.doc-table {{
  width: 100%; border-collapse: collapse; background: var(--surface);
  border: 1px solid var(--border); border-radius: var(--radius-sm); overflow: hidden;
}}
.doc-table th, .doc-table td {{
  padding: 8px 10px; border-bottom: 1px solid var(--border); text-align: left; vertical-align: top;
}}
.doc-table th {{ font-size: 11px; color: var(--text-muted); background: var(--surface-sunken); font-weight: 600; }}
.doc-table tr:last-child td {{ border-bottom: 0; }}
.fmt-ext {{ font-family: var(--font-mono); font-size: 11px; color: var(--text); width: 28%; }}
.fmt-views {{ font-size: 11px; color: var(--brand); font-weight: 500; width: 24%; }}
.fmt-desc {{ font-size: 12px; color: var(--text-muted-lit); }}

.doc-grid {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; margin-bottom: 16px; }}
.doc-card {{
  padding: 14px; border-radius: var(--radius-sm);
  background: var(--surface); border: 1px solid var(--border);
}}
.doc-card h3, .doc-card h4 {{ margin: 0 0 6px; font-size: 13px; font-weight: 600; color: var(--text); }}
.doc-card p, .doc-card li {{ margin: 0; font-size: 12px; color: var(--text-muted-lit); line-height: 1.5; }}
.doc-card ul {{ margin: 6px 0 0; padding-left: 16px; display: grid; gap: 4px; }}
.cl-grid {{ display: grid; gap: 12px; }}
.cl-card {{ padding: 14px; border-radius: var(--radius-sm); background: var(--surface); border: 1px solid var(--border); }}
.cl-card h4 {{ margin: 0 0 8px; font-size: 13px; color: var(--brand); }}
.cl-card ul {{ margin: 0; padding-left: 18px; display: grid; gap: 5px; font-size: 12px; color: var(--text-muted-lit); }}
.cmd-box {{
  position: relative; padding: 12px 14px; border-radius: var(--radius-sm);
  background: #121214; border: 1px solid var(--border-strong);
  font-family: var(--font-mono); font-size: 11px; line-height: 1.65; color: var(--text);
  margin: 8px 0 12px;
}}
.cmd-box pre {{ margin: 0; overflow-x: auto; }}
.cmd-box .ps {{ color: var(--brand); user-select: none; }}
.cmd-copy {{
  position: absolute; top: 8px; right: 8px; height: 24px; padding: 0 8px;
  border-radius: var(--radius-xs); background: var(--surface-raised);
  border: 1px solid var(--border-strong); color: var(--text); font-size: 11px; font-weight: 500;
}}
.cmd-copy:hover {{ border-color: var(--brand); color: var(--brand); }}

/* Right Inspector (316px) */
.inspector {{
  display: flex; flex-direction: column; background: var(--surface);
  border-left: 1px solid var(--divider); box-shadow: inset 1px 0 0 var(--border);
  min-height: 0; overflow: hidden;
}}
.panel-tabs {{
  display: flex; align-items: center; height: 30px; padding: 0 8px; gap: 4px;
  border-bottom: 1px solid var(--border); flex: none;
}}
.panel-tab {{
  height: 28px; padding: 0 8px; border: 0; border-bottom: 2px solid transparent;
  background: transparent; color: var(--text-faint); font-size: 11px; font-weight: 600;
}}
.panel-tab:hover {{ color: var(--text); }}
.panel-tab[aria-selected="true"] {{ color: var(--text); border-bottom-color: var(--brand); }}
.inspector__body {{ flex: 1 1 auto; overflow-y: auto; scrollbar-color: var(--control-on) var(--surface); }}
.prop-sec {{ border-bottom: 1px solid var(--border); }}
.prop-sec summary {{
  display: flex; align-items: center; justify-content: space-between;
  padding: 8px 10px; font-size: 11px; font-weight: 600; color: var(--text);
  cursor: pointer; list-style: none;
}}
.prop-sec summary::-webkit-details-marker {{ display: none; }}
.prop-sec summary::after {{ content: '▾'; font-size: 10px; color: var(--text-faint); }}
.prop-sec:not([open]) summary::after {{ transform: rotate(-90deg); }}
.prop-sec__content {{ padding: 2px 10px 10px; display: grid; gap: 6px; }}
.prop-row {{ display: grid; grid-template-columns: 78px minmax(0, 1fr); align-items: center; gap: 8px; min-height: 24px; }}
.prop-label {{ font-size: 11px; color: var(--text-muted); }}
.prop-val {{
  font-size: 12px; color: var(--text); background: var(--surface-sunken);
  border: 1px solid var(--border); border-radius: var(--radius-xs);
  padding: 3px 7px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}}
.prop-val--mono {{ font-family: var(--font-mono); font-size: 11px; }}
.prop-note {{ margin: 0; font-size: 12px; line-height: 1.45; color: var(--text-muted-lit); }}
.tag-list {{ display: flex; flex-wrap: wrap; gap: 4px; }}
.tag {{
  padding: 2px 6px; border-radius: var(--radius-xs);
  background: var(--surface-sunken); border: 1px solid var(--border);
  font-family: var(--font-mono); font-size: 10px; color: var(--brand);
}}
.scrubber-row {{ display: grid; grid-template-columns: 1fr auto; align-items: center; gap: 8px; }}
.scrubber-row input[type="range"] {{ width: 100%; accent-color: var(--brand); cursor: pointer; }}
.scrubber-pct {{ font-family: var(--font-mono); font-size: 11px; color: var(--brand); min-width: 34px; text-align: right; }}
.action-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 6px; }}
.act-btn {{
  display: inline-flex; align-items: center; justify-content: center; gap: 5px;
  height: 28px; padding: 0 8px; border-radius: var(--radius-sm);
  background: var(--surface-raised); border: 1px solid var(--border-strong);
  color: var(--text); font-size: 11px; font-weight: 500; text-decoration: none !important;
  transition: background var(--dur-instant) ease, border-color var(--dur-instant) ease;
}}
.act-btn:hover {{ background: var(--control-on); border-color: var(--control-line); }}
.act-btn--primary {{ background: var(--brand-soft); border-color: var(--brand-line); color: var(--brand); }}
.act-btn--primary:hover {{ background: var(--brand); border-color: var(--brand); color: #0e0e0f; }}

.file-tree {{ padding: 6px; display: flex; flex-direction: column; gap: 2px; }}
.tree-item {{
  display: flex; align-items: center; justify-content: space-between; gap: 6px;
  width: 100%; height: 26px; padding: 0 7px; border: 0; border-radius: var(--radius-xs);
  background: transparent; color: var(--text-muted-lit); font-size: 12px; text-align: left;
}}
.tree-item:hover {{ background: var(--surface-raised); color: var(--text); }}
.tree-item[aria-pressed="true"] {{ background: var(--selected); color: var(--text); box-shadow: inset 2px 0 0 var(--brand); }}
.tree-item__left {{ display: flex; align-items: center; gap: 7px; min-width: 0; }}
.tree-item__left img {{ width: 14px; height: 14px; object-fit: contain; flex: none; }}
.tree-item__name {{ overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
.tree-item__ext {{ font-family: var(--font-mono); font-size: 10px; color: var(--text-faint); flex: none; }}
.tree-item[aria-pressed="true"] .tree-item__ext {{ color: var(--brand); }}

/* Bottom Filmstrip Dock */
.dock {{
  display: grid; grid-template-rows: 28px minmax(0, 1fr);
  background: var(--surface); border-top: 1px solid var(--divider);
  box-shadow: inset 0 1px 0 var(--border); min-height: 0;
}}
.dock__bar {{
  display: flex; align-items: center; justify-content: space-between; gap: 10px;
  padding: 0 10px; border-bottom: 1px solid var(--border);
}}
.dock__tabs {{ display: flex; align-items: center; gap: 2px; overflow-x: auto; }}
.dock__tab {{
  height: 26px; padding: 0 10px; border: 0; border-bottom: 2px solid transparent;
  background: transparent; color: var(--text-muted); font-size: 11px; font-weight: 600; white-space: nowrap;
}}
.dock__tab:hover {{ color: var(--text); }}
.dock__tab[aria-selected="true"] {{ color: var(--text); border-bottom-color: var(--brand); }}
.dock__hint {{ font-family: var(--font-mono); font-size: 10px; color: var(--text-faint); white-space: nowrap; }}
.dock__panel {{ min-height: 0; overflow: hidden; }}

.filmstrip-layout {{ display: grid; grid-template-columns: 224px minmax(0, 1fr); height: 100%; min-height: 0; }}
.filmstrip-ctrl {{
  display: flex; flex-direction: column; gap: 6px; padding: 8px 10px;
  border-right: 1px solid var(--border); background: var(--surface-sunken); overflow-y: auto;
}}
.search-box {{
  display: flex; align-items: center; gap: 6px; height: 26px; padding: 0 8px;
  border-radius: var(--radius-pill); background: var(--surface); border: 1px solid var(--border-strong);
}}
.search-box input {{ width: 100%; border: 0; background: transparent; font-size: 12px; color: var(--text); outline: none; }}
.search-box input::placeholder {{ color: var(--text-faint); }}
.cat-grid {{ display: flex; flex-wrap: wrap; gap: 4px; }}
.cat-chip {{
  height: 21px; padding: 0 7px; border-radius: var(--radius-xs);
  background: var(--surface); border: 1px solid var(--border);
  color: var(--text-muted); font-size: 11px; font-weight: 500;
}}
.cat-chip:hover {{ color: var(--text); border-color: var(--border-strong); }}
.cat-chip[aria-pressed="true"] {{ background: var(--brand-soft); border-color: var(--brand-line); color: var(--brand); }}
.filmstrip-meta {{ margin-top: auto; font-size: 11px; color: var(--text-muted); display: flex; justify-content: space-between; }}
.filmstrip-meta strong {{ color: var(--brand); }}

.filmstrip-track-wrap {{ display: grid; grid-template-rows: 20px minmax(0, 1fr); min-width: 0; height: 100%; }}
.ruler {{
  display: flex; align-items: center; gap: 10px; padding: 0 12px;
  background: var(--surface); border-bottom: 1px solid var(--border);
  font-family: var(--font-mono); font-size: 10px; color: var(--text-faint); user-select: none; overflow: hidden;
}}
.ruler__mark {{ display: inline-flex; align-items: center; gap: 4px; }}
.ruler__dot {{ width: 5px; height: 5px; border-radius: 50%; background: var(--brand); }}
.filmstrip-track {{
  display: flex; align-items: center; gap: 8px; padding: 8px 12px;
  overflow-x: auto; overflow-y: hidden; scrollbar-color: var(--control-on) var(--surface);
}}
.thumb {{
  flex: none; width: 152px; display: flex; flex-direction: column; padding: 0;
  border-radius: var(--radius-sm); background: var(--surface-sunken); border: 1px solid var(--border);
  overflow: hidden; text-align: left;
}}
.thumb:hover {{ border-color: var(--control-line); }}
.thumb[aria-pressed="true"] {{ border-color: var(--brand); box-shadow: 0 0 0 1px var(--brand-line); }}
.thumb__img {{ height: 86px; background: #141416; overflow: hidden; }}
.thumb__img img {{ width: 100%; height: 100%; object-fit: cover; object-position: top left; }}
.thumb__bar {{ display: flex; align-items: center; justify-content: space-between; gap: 6px; padding: 4px 7px; background: var(--surface); font-size: 11px; }}
.thumb__name {{ color: var(--text); font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
.thumb[aria-pressed="true"] .thumb__name {{ color: var(--brand); font-weight: 600; }}
.thumb__idx {{ font-family: var(--font-mono); font-size: 10px; color: var(--text-faint); }}

.drawer-scroll {{ height: 100%; overflow: auto; padding: 10px 12px; }}
.fm-grid, .pipe-grid {{ display: grid; grid-template-columns: repeat(4, minmax(175px, 1fr)); gap: 8px; }}
.fm-card, .pipe-card {{ padding: 8px 10px; border-radius: var(--radius-sm); background: var(--surface-sunken); border: 1px solid var(--border); }}
.fm-card__top {{ display: flex; align-items: center; justify-content: space-between; gap: 6px; margin-bottom: 4px; }}
.fm-card__name, .pipe-card h4 {{ margin: 0 0 3px; font-size: 12px; font-weight: 600; color: var(--text); }}
.fm-card__key {{ font-family: var(--font-mono); font-size: 10px; color: var(--brand); background: var(--brand-soft); padding: 1px 5px; border-radius: var(--radius-xs); }}
.fm-card__desc, .pipe-card p {{ margin: 0; font-size: 11px; color: var(--text-muted); line-height: 1.4; }}
.pipe-card__step {{ font-family: var(--font-mono); font-size: 10px; color: var(--guide); margin-bottom: 3px; }}

/* Status Bar (26px) */
.statusbar {{
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  height: var(--status-h); padding: 0 10px;
  background: var(--surface); border-top: 1px solid var(--divider);
  box-shadow: inset 0 1px 0 var(--border); font-size: 11px; color: var(--text-muted);
}}
.statusbar__left, .statusbar__right {{ display: flex; align-items: center; gap: 10px; white-space: nowrap; overflow: hidden; }}
.status-dot {{ display: inline-block; width: 7px; height: 7px; border-radius: 50%; background: var(--success); margin-right: 4px; }}
.status-btn {{
  border: 0; background: transparent; padding: 0; font-size: 11px; color: var(--text-muted-lit);
}}
.status-btn:hover {{ color: var(--brand); }}

@media (max-width: 980px) {{
  .app {{ display: flex; flex-direction: column; height: auto; min-height: 100dvh; overflow: visible; }}
  .topbar {{ position: relative; height: auto; min-height: 40px; flex-wrap: wrap; padding: 6px 10px; row-gap: 6px; }}
  .topbar__left {{ flex-wrap: wrap; }}
  .topbar__center, .topbar__left [data-hide-mobile], .dock__hint {{ display: none; }}
  .workspace {{ display: flex; flex-direction: column; overflow: visible; }}
  .stage-toolbar {{ height: auto; min-height: 30px; padding: 5px 10px; flex-wrap: wrap; }}
  .stage-toolbar__right {{ display: none; }}
  .rail {{ flex-direction: row; width: 100%; padding: 4px 8px; border-right: 0; border-bottom: 1px solid var(--border); overflow-x: auto; }}
  .rail__group {{ flex-direction: row; }}
  .rail-sep {{ width: 1px; height: 18px; margin: 0 4px; }}
  .pane img {{ max-height: 52vh; }}
  .inspector {{ border-left: 0; border-top: 1px solid var(--border); }}
  .dock {{ display: block; height: auto; }}
  .filmstrip-layout, .fm-grid, .pipe-grid, .doc-grid {{ grid-template-columns: minmax(0, 1fr); height: auto; }}
  .filmstrip-ctrl {{ border-right: 0; border-bottom: 1px solid var(--border); }}
  .statusbar {{ height: auto; padding: 6px 10px; flex-wrap: wrap; }}
}}
@media (pointer: coarse) {{
  .tb-btn, .act-btn, .cat-chip {{ min-height: 32px; }}
  .rail-btn {{ width: 34px; height: 34px; }}
  .tree-item {{ height: 32px; }}
}}
@media (prefers-reduced-motion: reduce) {{
  *, *::before, *::after {{ transition-duration: 0.01ms !important; animation-duration: 0.01ms !important; }}
}}
@media (prefers-contrast: more) {{
  :root {{ --border: rgba(255,255,255,0.28); --border-strong: rgba(255,255,255,0.5); --text-muted: #c8c8cc; }}
}}
</style>
</head>
<body>
<a class="skip-link" href="#artboardArea">Skip to preview canvas</a>

<div class="app">
  <header class="topbar">
    <div class="topbar__left">
      <button type="button" class="brand" data-view="preview">
        <img src="../resources/icons/quickview.png" alt="">
        <span>Quick View</span>
        <span class="brand__badge">Linux</span>
      </button>
      <span class="vsep" aria-hidden="true"></span>
      <button type="button" class="tb-btn is-active" data-view="preview" aria-pressed="true">Preview</button>
      <button type="button" class="tb-btn" data-view="grid" aria-pressed="false">All 36</button>
      <button type="button" class="tb-btn" data-view="formats" aria-pressed="false">Formats</button>
      <button type="button" class="tb-btn" data-view="features" aria-pressed="false" data-hide-mobile="1">Features</button>
      <button type="button" class="tb-btn" data-view="sandbox" aria-pressed="false" data-hide-mobile="1">Sandboxing</button>
      <button type="button" class="tb-btn" data-view="install" aria-pressed="false">Install</button>
      <button type="button" class="tb-btn" data-view="changelog" aria-pressed="false" data-hide-mobile="1">Changelog</button>
    </div>

    <div class="topbar__center">
      <div class="doc-title" aria-live="polite">
        <span class="doc-title__name" id="topFileName">Ridge.gpx</span>
        <span class="doc-title__mode" id="topFileMode">Route / Details</span>
      </div>
    </div>

    <div class="topbar__right">
      <a class="tb-btn" href="demo.html">Editorial</a>
      <a class="tb-btn" href="https://github.com/deathrashed/QuickView" target="_blank" rel="noopener">GitHub</a>
      <button type="button" class="tb-btn tb-btn--brand" id="topSpace" aria-keyshortcuts="Space">Space</button>
    </div>
  </header>

  <div class="workspace">
    <aside class="rail" aria-label="Workbench views">
      <div class="rail__group">
        <button type="button" class="rail-btn" data-view="preview" aria-pressed="true" title="Preview canvas">
          <svg class="ico" viewBox="0 0 24 24"><path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/></svg>
        </button>
        <button type="button" class="rail-btn" data-view="grid" aria-pressed="false" title="All 36 samples grid">
          <svg class="ico" viewBox="0 0 24 24"><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/></svg>
        </button>
        <div class="rail-sep" aria-hidden="true"></div>
        <button type="button" class="rail-btn" data-view="formats" aria-pressed="false" title="Format encyclopedia">
          <svg class="ico" viewBox="0 0 24 24"><path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20"/></svg>
        </button>
        <button type="button" class="rail-btn" data-view="features" aria-pressed="false" title="Features, editing & shortcuts">
          <svg class="ico" viewBox="0 0 24 24"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/></svg>
        </button>
        <button type="button" class="rail-btn" data-view="sandbox" aria-pressed="false" title="Sandboxed rendering & file managers">
          <svg class="ico" viewBox="0 0 24 24"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10"/></svg>
        </button>
        <button type="button" class="rail-btn" data-view="install" aria-pressed="false" title="Install & packages">
          <svg class="ico" viewBox="0 0 24 24"><polyline points="4 17 10 11 4 5"/><line x1="12" y1="19" x2="20" y2="19"/></svg>
        </button>
        <button type="button" class="rail-btn" data-view="changelog" aria-pressed="false" title="Changelog & license">
          <svg class="ico" viewBox="0 0 24 24"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="8" y1="13" x2="16" y2="13"/><line x1="8" y1="17" x2="16" y2="17"/></svg>
        </button>
      </div>
      <div class="rail__group">
        <button type="button" class="rail-btn" id="prevBtn" title="Previous sample (↑)">
          <svg class="ico" viewBox="0 0 24 24"><polyline points="18 15 12 9 6 15"/></svg>
        </button>
        <button type="button" class="rail-btn" id="nextBtn" title="Next sample (↓)">
          <svg class="ico" viewBox="0 0 24 24"><polyline points="6 9 12 15 18 9"/></svg>
        </button>
      </div>
    </aside>

    <main class="canvas-wrap">
      <!-- Stage Toolbar (visible on Preview view) -->
      <div class="stage-toolbar" id="stageToolbar">
        <div class="stage-toolbar__left">
          <div class="seg" role="group" aria-label="Comparison view mode" id="compareSeg">
            <button type="button" data-compare="split" aria-pressed="true">Split</button>
            <button type="button" data-compare="a" aria-pressed="false" id="segA">Details</button>
            <button type="button" data-compare="b" aria-pressed="false" id="segB">Route</button>
          </div>
          <div class="seg" role="group" aria-label="Capture framing" id="frameSeg">
            <button type="button" data-framing="body" aria-pressed="true" title="Show pure preview content directly">Preview Content</button>
            <button type="button" data-framing="full" aria-pressed="false" title="Show full Qt desktop window">Full Window</button>
          </div>
          <span class="chip chip--brand" id="stageCat">Folders &amp; Maps</span>
        </div>
        <div class="stage-toolbar__right">
          <span class="chip" id="stageSplit">38% / 62%</span>
          <span class="chip" id="stageIndex">01 / 36</span>
        </div>
      </div>

      <!-- VIEW 1: DIRECT PREVIEW CANVAS (pure content, zero nested window!) -->
      <div class="artboard-area" id="artboardArea">
        <div class="pane" id="pane">
          <div id="photos"></div>
          <input type="range" id="paneRange" min="0" max="100" value="38" aria-label="Compare views">
          <span class="grip" id="grip" aria-hidden="true"></span>
        </div>
        <div id="closed" hidden>
          <img src="../resources/icons/quickview.png" alt="">
          <strong id="closedName">Ridge.gpx</strong>
          <p>Preview hidden. Press <kbd>Space</kbd> or click Space in the top bar to reopen.</p>
          <button type="button" class="act-btn act-btn--primary" id="reopenBtn">Open Preview</button>
        </div>
      </div>

      <!-- VIEW 2: ALL 36 SAMPLES GRID -->
      <div class="grid-board" id="view-grid" hidden aria-label="All 36 sample previews"></div>

      <!-- VIEW 3: SEARCHABLE FORMAT ENCYCLOPEDIA -->
      <div class="doc-view" id="view-formats" hidden>
        <div class="doc-inner">
          <div class="doc-head">
            <div>
              <h1>Supported Formats &amp; Views</h1>
              <p>Complete format reference for Quick View on Linux. Filter by extension, viewer mode or capability — everything runs locally.</p>
            </div>
            <div class="doc-search">
              <svg class="ico ico--sm" viewBox="0 0 24 24"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
              <input type="search" id="fmtSearch" placeholder="Filter extensions (.sqlite, .glb, .ics…)" aria-label="Filter formats">
            </div>
          </div>
          <div id="fmtContainer">{formats_html}</div>
        </div>
      </div>

      <!-- VIEW 4: FEATURES, EDITING & KEYBOARD SHORTCUTS -->
      <div class="doc-view" id="view-features" hidden>
        <div class="doc-inner">
          <div class="doc-head">
            <div>
              <h1>Features, Editing &amp; Shortcuts</h1>
              <p>Header preview actions, sidebar visuals, inline editing, two-file comparisons, Scratchpad, KDE Plasma 6 widget and keyboard workflow.</p>
            </div>
            <button type="button" class="act-btn act-btn--primary" data-view="preview">Back to Preview</button>
          </div>
          <div class="doc-grid">
            <div class="doc-card">
              <h3>Header Actions &amp; Sidebar Visuals</h3>
              <p>Preview actions sit in the header beside the icon+name view switch (Checkerboard, Rotate, Adjust, Export, Run Script, guarded Run Program). Sidebars add code/comment/blank bars, CSV column histograms, proportional image palettes, 12-week folder activity grids and type-specific hero cards for events, contacts and mail.</p>
            </div>
            <div class="doc-card">
              <h3>Compare Two Selections</h3>
              <p>Enable <strong>Compare Selections</strong> in Settings → Engines, select two compatible items and press Space: Split/Slider/Overlay/Difference for images, aligned side-by-side diffs for text/JSON, paired pages for PDFs, waveforms/frames for media, and directory diffs up to 2,000 entries per side.</p>
            </div>
            <div class="doc-card">
              <h3>Inline Editing &amp; Scratchpad</h3>
              <p>Choose <strong>Edit Inline</strong> on supported text/code files for live syntax colours, Ctrl+S Save and Ctrl+Shift+S Save As. Press <strong>Ctrl+N</strong> or use the optional KDE Plasma 6 panel widget to open Scratchpad — a single auto-saved draft shared between the panel popup and preview window.</p>
            </div>
            <div class="doc-card">
              <h3>Themes, Accessibility &amp; Settings</h3>
              <p>Starts on Quick View Dark or adapts live with <strong>Follow System</strong> (including light-theme syntax styles, tinted diffs and desktop accent). Tab escapes tables in one press, every control shows a clear focus outline, and Settings supports Ctrl+F instant search.</p>
            </div>
          </div>
          <section class="doc-group">
            <h3>Keyboard Shortcuts</h3>
            <table class="doc-table">
              <thead><tr><th>Key</th><th>Action</th></tr></thead>
              <tbody>{shortcuts_html}</tbody>
            </table>
          </section>
        </div>
      </div>

      <!-- VIEW 5: SANDBOXED RENDERING & FILE MANAGERS -->
      <div class="doc-view" id="view-sandbox" hidden>
        <div class="doc-inner">
          <div class="doc-head">
            <div>
              <h1>Sandboxed Rendering &amp; File Managers</h1>
              <p>How Quick View isolates untrusted decoders with bubblewrap and integrates with 8 Linux file managers on Wayland and X11.</p>
            </div>
            <button type="button" class="act-btn act-btn--primary" data-view="install">Install Guide</button>
          </div>
          <div class="doc-group">
            <h3>Bubblewrap Preview Pipeline</h3>
            <div class="pipe-grid">{pipe_cards}</div>
          </div>
          <div class="doc-grid">
            <div class="doc-card">
              <h3>Worker Boundaries</h3>
              <ul>
                <li>Ordinary single-file decoding receives an open file descriptor inside bubblewrap with network access disabled.</li>
                <li>HTML renders via Qt WebEngine with JavaScript and plugins disabled and requests limited to local file/data URLs (<code>QUICKVIEW_STRICT_SANDBOX=1</code> forces source view).</li>
                <li>Formatted Markdown reads up to 128 local images from the document folder, skipping symlinks, hidden paths and parent traversal.</li>
                <li>Optional <strong>Privacy Mode</strong> clears recent paths and disables preview caching and logging.</li>
              </ul>
            </div>
            <div class="doc-card">
              <h3>Service Diagnostics</h3>
              <p>Quick View runs as a per-user systemd service (or XDG autostart). Inspect status and logs anytime:</p>
              <div class="cmd-box"><pre><span class="ps">$ </span>systemctl --user status quickview.service
<span class="ps">$ </span>journalctl --user -u quickview.service -n 50 --no-pager
<span class="ps">$ </span>quickview --clear-cache</pre></div>
            </div>
          </div>
          <div class="doc-group">
            <h3>Supported Linux File Managers</h3>
            <div class="fm-grid">{fm_cards}</div>
          </div>
        </div>
      </div>

      <!-- VIEW 6: INSTALL & PACKAGES -->
      <div class="doc-view" id="view-install" hidden>
        <div class="doc-inner">
          <div class="doc-head">
            <div>
              <h1>Install Quick View on Linux</h1>
              <p>Wayland &amp; X11 · Requires Python 3.10+, Git and bubblewrap (<code>bwrap</code>). Reuses system PySide6 6.4+ when available.</p>
            </div>
            <button type="button" class="act-btn act-btn--primary" data-view="formats">Browse Formats</button>
          </div>
          <div class="doc-grid">
            <div class="doc-card">
              <h3>Install from Source</h3>
              <p>Links <code>~/.local/bin/quickview</code>, builds the Rust IPC client when <code>rustc</code> is installed, and registers your file manager shortcuts and user service.</p>
              <div class="cmd-box">
                <button type="button" class="cmd-copy" data-copy="install">Copy</button>
                <pre><span class="ps">$ </span>git clone https://github.com/deathrashed/QuickView.git
<span class="ps">$ </span>cd QuickView
<span class="ps">$ </span>./install.sh
<span class="ps">$ </span>./bin/quickview docs/guides/plugins.md</pre>
              </div>
              <p>If a system cleaner deletes <code>.venv</code>, the launcher rebuilds it automatically on next launch (or run <code>./install.sh --deps-only</code>).</p>
            </div>
            <div class="doc-card">
              <h3>Plasma 6 Widget, Uninstall &amp; Packages</h3>
              <p>Install the optional KDE Plasma 6 panel widget (shares your Scratchpad draft and quick shortcuts):</p>
              <div class="cmd-box">
                <button type="button" class="cmd-copy" data-copy="plasma">Copy</button>
                <pre><span class="ps">$ </span>kpackagetool6 -t Plasma/Applet -i "$PWD/resources/plasma"</pre>
              </div>
              <p><strong>Uninstall:</strong> <code>./uninstall.sh</code> restores managed integrations and keeps your Scratchpad draft (add <code>--purge</code> to also remove settings, cache and <code>.venv</code>).</p>
              <p style="margin-top:8px"><strong>Linux x86_64 package targets:</strong> Fedora <code>.rpm</code>, Debian/Ubuntu <code>.deb</code>, Arch <code>.pkg.tar.zst</code>, <code>AppImage</code> and <code>Flatpak</code> (<code>v0.1.0</code> release candidate in preparation).</p>
            </div>
          </div>
        </div>
      </div>

      <!-- VIEW 7: CHANGELOG & LICENSE -->
      <div class="doc-view" id="view-changelog" hidden>
        <div class="doc-inner">
          <div class="doc-head">
            <div>
              <h1>Changelog &amp; License</h1>
              <p>Recent highlights on <code>release/v0.1.0</code> and Quick View’s GNU GPL-3.0 licensing terms.</p>
            </div>
            <button type="button" class="act-btn act-btn--primary" data-view="preview">Back to Preview</button>
          </div>
          <div class="cl-grid">{changelog_html}</div>
          <div class="doc-card" style="margin-top:14px">
            <h3>GNU General Public License v3.0 (GPL-3.0)</h3>
            <p>Quick View is free software: you can redistribute it and/or modify it under the terms of the GNU General Public License version 3 as published by the Free Software Foundation. You are free to run, study, share and modify the source code; redistributed binaries and derivatives must preserve the same freedoms and provide matching source code. Portable AppImage and Flatpak bundles also include PyMuPDF under the AGPL.</p>
          </div>
        </div>
      </div>
    </main>

    <!-- RIGHT INSPECTOR (316px) -->
    <aside class="inspector" aria-label="Sample inspector">
      <div class="panel-tabs" role="tablist">
        <button type="button" class="panel-tab" role="tab" data-insp-tab="props" aria-selected="true">Inspector</button>
        <button type="button" class="panel-tab" role="tab" data-insp-tab="files" aria-selected="false">Samples (<span id="inspFileCount">36</span>)</button>
      </div>

      <div class="inspector__body" id="inspProps">
        <details class="prop-sec" open>
          <summary>Selection</summary>
          <div class="prop-sec__content">
            <div class="prop-row"><span class="prop-label">Sample</span><span class="prop-val prop-val--mono" id="propName">Ridge.gpx</span></div>
            <div class="prop-row"><span class="prop-label">Group</span><span class="prop-val" id="propCat">Folders &amp; Maps</span></div>
            <div class="prop-row"><span class="prop-label">Views</span><span class="prop-val" id="propViews">Route · Details</span></div>
          </div>
        </details>

        <details class="prop-sec" open id="compareSec">
          <summary>Comparison Scrubber</summary>
          <div class="prop-sec__content">
            <div class="scrubber-row">
              <input type="range" id="inspRange" min="0" max="100" value="38" aria-label="Split percentage">
              <span class="scrubber-pct" id="inspPct">38%</span>
            </div>
            <div class="action-grid">
              <button type="button" class="act-btn" data-set-split="0">Show Right</button>
              <button type="button" class="act-btn" data-set-split="50">50 / 50</button>
            </div>
          </div>
        </details>

        <details class="prop-sec" open>
          <summary>What Quick View Does</summary>
          <div class="prop-sec__content">
            <p class="prop-note" id="propNote"></p>
            <div class="tag-list" id="propTags"></div>
          </div>
        </details>

        <details class="prop-sec" open>
          <summary>Explore Inside Site</summary>
          <div class="prop-sec__content">
            <div class="action-grid">
              <button type="button" class="act-btn act-btn--primary" id="inspSpace">Toggle Space</button>
              <button type="button" class="act-btn" id="copyHashBtn">Copy Link</button>
              <button type="button" class="act-btn" data-view="formats">All Formats</button>
              <button type="button" class="act-btn" data-view="install">Install Guide</button>
            </div>
          </div>
        </details>
      </div>

      <div class="inspector__body" id="inspFiles" hidden>
        <div class="file-tree" id="fileTree" role="list"></div>
      </div>
    </aside>
  </div>

  <!-- BOTTOM WORKBENCH DOCK -->
  <section class="dock" aria-label="Sample filmstrip and quick reference">
    <div class="dock__bar">
      <div class="dock__tabs" role="tablist">
        <button type="button" class="dock__tab" role="tab" data-dock="filmstrip" aria-selected="true">Filmstrip · 36 Samples</button>
        <button type="button" class="dock__tab" role="tab" data-dock="managers" aria-selected="false">File Managers · 8</button>
        <button type="button" class="dock__tab" role="tab" data-dock="sandbox" aria-selected="false">Sandboxing</button>
      </div>
      <span class="dock__hint">↑ ↓ Browse · Space Toggle · Drag Scrubber</span>
    </div>

    <div class="dock__panel" id="dock-filmstrip">
      <div class="filmstrip-layout">
        <div class="filmstrip-ctrl">
          <div class="search-box">
            <svg class="ico ico--sm" viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
            <input type="search" id="filter" placeholder="Filter 36 files or formats…" aria-label="Filter files or formats">
          </div>
          <div class="cat-grid" role="group" aria-label="Filter by category">
            <button type="button" class="cat-chip" data-cat="all" aria-pressed="true">All</button>
            <button type="button" class="cat-chip" data-cat="code" aria-pressed="false">Code &amp; DB</button>
            <button type="button" class="cat-chip" data-cat="folders" aria-pressed="false">Folders</button>
            <button type="button" class="cat-chip" data-cat="images" aria-pressed="false">3D / Img</button>
            <button type="button" class="cat-chip" data-cat="documents" aria-pressed="false">Docs / Cards</button>
            <button type="button" class="cat-chip" data-cat="media" aria-pressed="false">Media</button>
          </div>
          <div class="filmstrip-meta">
            <span>Visible captures</span>
            <strong id="count">36 / 36</strong>
          </div>
        </div>
        <div class="filmstrip-track-wrap">
          <div class="ruler" aria-hidden="true">
            <span class="ruler__mark"><span class="ruler__dot"></span>SAMPLES</span>
            <span>01</span><span>06</span><span>12</span><span>18</span><span>24</span><span>30</span><span>36</span>
            <span>28 BEFORE/AFTER COMPARISONS · REAL OFFSCREEN QT CAPTURES</span>
          </div>
          <div class="filmstrip-track" id="filmstripTrack" role="listbox" aria-label="Sample files"></div>
        </div>
      </div>
    </div>

    <div class="dock__panel" id="dock-managers" hidden>
      <div class="drawer-scroll"><div class="fm-grid">{fm_cards}</div></div>
    </div>

    <div class="dock__panel" id="dock-sandbox" hidden>
      <div class="drawer-scroll"><div class="pipe-grid">{pipe_cards}</div></div>
    </div>
  </section>

  <footer class="statusbar">
    <div class="statusbar__left">
      <span><span class="status-dot" aria-hidden="true"></span>Quick View for Linux · Bubblewrap isolated</span>
      <span id="statusFile">Ridge.gpx</span>
    </div>
    <div class="statusbar__right">
      <a href="demo.html">Editorial View</a>
      <button type="button" class="status-btn" data-view="formats">All Formats</button>
      <button type="button" class="status-btn" data-view="features">Shortcuts</button>
      <button type="button" class="status-btn" data-view="sandbox">Sandboxing</button>
      <button type="button" class="status-btn" data-view="changelog">Changelog · GPL-3.0</button>
    </div>
  </footer>
</div>

<div id="samples" hidden>
{samples_html}
</div>

<script>
const $ = s => document.querySelector(s);
const $$ = s => Array.from(document.querySelectorAll(s));

const pane = $('#pane');
const paneRange = $('#paneRange');
const inspRange = $('#inspRange');
const grip = $('#grip');
const search = $('#filter');
const filmstripTrack = $('#filmstripTrack');
const fileTree = $('#fileTree');
const gridBoard = $('#view-grid');

const files = Array.from($('#samples').children, (el, index) => {{
  const d = el.dataset;
  const num = String(index + 1).padStart(2, '0');
  const thumb = document.createElement('button');
  thumb.type = 'button';
  thumb.className = 'thumb';
  thumb.setAttribute('role', 'option');
  thumb.innerHTML = `<div class="thumb__img"><img loading="lazy" src="${{d.rightBody}}" alt="${{d.name}}"></div>
    <div class="thumb__bar"><span class="thumb__name">${{d.name}}</span><span class="thumb__idx">${{num}}</span></div>`;
  filmstripTrack.append(thumb);

  const treeBtn = document.createElement('button');
  treeBtn.type = 'button';
  treeBtn.className = 'tree-item';
  treeBtn.innerHTML = `<span class="tree-item__left"><img src="${{d.icon}}" alt=""><span class="tree-item__name">${{d.name}}</span></span>
    <span class="tree-item__ext">${{d.rightAlt}}</span>`;
  fileTree.append(treeBtn);

  const gridTile = document.createElement('button');
  gridTile.type = 'button';
  gridTile.className = 'grid-tile';
  gridTile.innerHTML = `<div class="grid-tile__img"><img loading="lazy" src="${{d.rightBody}}" alt="${{d.name}}"></div>
    <div class="grid-tile__foot"><span class="grid-tile__name">${{d.name}}</span><span class="grid-tile__tag">${{d.rightAlt}}</span></div>`;
  gridBoard.append(gridTile);

  return {{
    index, num, key: d.key, cat: d.cat, catLabel: d.catLabel, name: d.name,
    types: d.types || '', note: d.note || '',
    rightBody: d.rightBody, rightFull: d.rightFull, rightAlt: d.rightAlt,
    leftBody: d.leftBody || null, leftFull: d.leftFull || null, leftAlt: d.leftAlt || null,
    thumb, treeBtn, gridTile
  }};
}});

let selected = 0;
let activeCat = 'all';
let visible = files;
let compareMode = 'split';
let framing = 'body';
let activeView = 'preview';
let previewOpen = true;

function makeImg(src, alt) {{
  const img = document.createElement('img');
  img.src = src;
  img.alt = alt;
  return img;
}}

function setSplit(val) {{
  const pct = Math.max(0, Math.min(100, Number(val)));
  paneRange.value = pct;
  inspRange.value = pct;
  pane.style.setProperty('--split', pct + '%');
  $('#inspPct').textContent = pct + '%';
  const f = files[selected];
  if (f.leftBody) {{
    $('#stageSplit').textContent = `${{pct}}% / ${{100 - pct}}%`;
    paneRange.setAttribute('aria-valuetext', `${{pct}}% ${{f.leftAlt}}, ${{100 - pct}}% ${{f.rightAlt}}`);
  }} else {{
    $('#stageSplit').textContent = 'Single view';
  }}
}}

function setCompareMode(mode) {{
  compareMode = mode;
  pane.classList.remove('mode-a', 'mode-b');
  if (mode === 'a') pane.classList.add('mode-a');
  if (mode === 'b') pane.classList.add('mode-b');
  $$('#compareSeg button').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.compare === mode)));
}}

function setFraming(mode) {{
  framing = mode;
  $$('#frameSeg button').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.framing === mode)));
  renderPhotos();
}}

function renderPhotos() {{
  const f = files[selected];
  const rightSrc = framing === 'body' ? f.rightBody : f.rightFull;
  const leftSrc = f.leftBody ? (framing === 'body' ? f.leftBody : f.leftFull) : null;
  const els = leftSrc ? [makeImg(rightSrc, f.rightAlt), makeImg(leftSrc, f.leftAlt)] : [makeImg(rightSrc, f.rightAlt)];
  $('#photos').replaceChildren(...els);
}}

function setView(view) {{
  activeView = view;
  const isPreview = view === 'preview';
  $('#stageToolbar').hidden = !isPreview;
  $('#artboardArea').hidden = !isPreview;
  ['grid', 'formats', 'features', 'sandbox', 'install', 'changelog'].forEach(id => {{
    $('#view-' + id).hidden = id !== view;
  }});
  $$('[data-view]').forEach(b => {{
    if (b.classList.contains('tb-btn') || b.classList.contains('rail-btn')) {{
      const on = b.dataset.view === view;
      b.setAttribute('aria-pressed', String(on));
      b.classList.toggle('is-active', on);
    }}
  }});
}}

function setDock(tab) {{
  $$('.dock__tab').forEach(b => b.setAttribute('aria-selected', String(b.dataset.dock === tab)));
  ['filmstrip', 'managers', 'sandbox'].forEach(id => {{
    $('#dock-' + id).hidden = id !== tab;
  }});
}}

function setInspectorTab(tab) {{
  $$('.panel-tab').forEach(b => b.setAttribute('aria-selected', String(b.dataset.inspTab === tab)));
  $('#inspProps').hidden = tab !== 'props';
  $('#inspFiles').hidden = tab !== 'files';
}}

function openPreview(open) {{
  previewOpen = open;
  if (open && activeView !== 'preview') setView('preview');
  pane.hidden = !open;
  $('#closed').hidden = open;
  $('#topSpace').setAttribute('aria-expanded', String(open));
}}

function select(index, updateHash = true) {{
  selected = index;
  const f = files[index];
  if (updateHash && location.hash !== '#' + f.key) {{
    history.replaceState(null, '', '#' + f.key);
  }}
  files.forEach(item => {{
    const active = item.index === index;
    item.thumb.setAttribute('aria-pressed', String(active));
    item.treeBtn.setAttribute('aria-pressed', String(active));
    item.gridTile.setAttribute('aria-pressed', String(active));
  }});
  const tr = f.thumb.getBoundingClientRect();
  const trackRect = filmstripTrack.getBoundingClientRect();
  if (tr.left < trackRect.left || tr.right > trackRect.right) {{
    filmstripTrack.scrollLeft += tr.left - trackRect.left - 12;
  }}

  const hasPair = Boolean(f.leftBody);
  $('#topFileName').textContent = f.name;
  $('#topFileMode').textContent = hasPair ? `${{f.leftAlt}} / ${{f.rightAlt}}` : f.rightAlt;
  $('#stageCat').textContent = f.catLabel;
  $('#stageIndex').textContent = `${{f.num}} / ${{files.length}}`;
  $('#propName').textContent = f.name;
  $('#propCat').textContent = f.catLabel;
  $('#propViews').textContent = hasPair ? `${{f.leftAlt}} · ${{f.rightAlt}}` : f.rightAlt;
  $('#propNote').textContent = f.note;
  $('#statusFile').textContent = `${{f.name}} — ${{hasPair ? f.leftAlt + ' vs ' + f.rightAlt : f.rightAlt}}`;
  $('#closedName').textContent = f.name;

  $('#propTags').replaceChildren(...(f.types ? f.types.split(' ').map(t => {{
    const s = document.createElement('span');
    s.className = 'tag';
    s.textContent = t;
    return s;
  }}) : []));

  renderPhotos();
  $('#segA').textContent = hasPair ? f.leftAlt : f.rightAlt;
  $('#segB').textContent = f.rightAlt;
  $('#compareSeg').hidden = !hasPair;
  $('#compareSec').hidden = !hasPair;
  paneRange.hidden = grip.hidden = !hasPair;
  if (hasPair) {{
    setCompareMode('split');
    setSplit(38);
  }} else {{
    setCompareMode('b');
    setSplit(0);
  }}
}}

function filter() {{
  const q = search.value.trim().toLowerCase().replace(/^\\./, '');
  visible = files.filter(f => {{
    const ok = (activeCat === 'all' || f.cat === activeCat)
      && (!q || [f.name, f.types, f.note, f.catLabel].join(' ').toLowerCase().includes(q));
    f.thumb.hidden = f.treeBtn.hidden = f.gridTile.hidden = !ok;
    return ok;
  }});
  $('#count').textContent = `${{visible.length}} / ${{files.length}}`;
  $('#inspFileCount').textContent = visible.length;
  if (visible.length && !visible.includes(files[selected])) select(visible[0].index, false);
}}

files.forEach(f => {{
  f.thumb.addEventListener('click', () => {{ select(f.index, true); setView('preview'); openPreview(true); }});
  f.treeBtn.addEventListener('click', () => {{ select(f.index, true); setView('preview'); openPreview(true); }});
  f.gridTile.addEventListener('click', () => {{ select(f.index, true); setView('preview'); openPreview(true); }});
}});

paneRange.addEventListener('input', e => setSplit(e.target.value));
inspRange.addEventListener('input', e => {{ if (compareMode !== 'split') setCompareMode('split'); setSplit(e.target.value); }});
$$('[data-set-split]').forEach(b => b.addEventListener('click', () => {{ setCompareMode('split'); setSplit(b.dataset.setSplit); }}));
$$('#compareSeg button').forEach(b => b.addEventListener('click', () => setCompareMode(b.dataset.compare)));
$$('#frameSeg button').forEach(b => b.addEventListener('click', () => setFraming(b.dataset.framing)));
$$('[data-view]').forEach(b => b.addEventListener('click', () => setView(b.dataset.view)));
$$('.dock__tab').forEach(b => b.addEventListener('click', () => setDock(b.dataset.dock)));
$$('.panel-tab').forEach(b => b.addEventListener('click', () => setInspectorTab(b.dataset.inspTab)));
$$('.cat-chip').forEach(b => b.addEventListener('click', () => {{
  activeCat = b.dataset.cat;
  $$('.cat-chip').forEach(c => c.setAttribute('aria-pressed', String(c === b)));
  filter();
}}));
search.addEventListener('input', filter);

// Format encyclopedia filter
$('#fmtSearch').addEventListener('input', e => {{
  const q = e.target.value.trim().toLowerCase().replace(/^\\./, '');
  $$('#fmtContainer .doc-group').forEach(group => {{
    let shown = 0;
    group.querySelectorAll('.fmt-row').forEach(row => {{
      const ok = !q || row.dataset.search.includes(q);
      row.hidden = !ok;
      if (ok) shown++;
    }});
    group.hidden = shown === 0;
  }});
}});

$('#topSpace').addEventListener('click', () => openPreview(!previewOpen));
$('#inspSpace').addEventListener('click', () => openPreview(!previewOpen));
$('#reopenBtn').addEventListener('click', () => openPreview(true));
$('#prevBtn').addEventListener('click', () => step(-1));
$('#nextBtn').addEventListener('click', () => step(1));

function step(delta) {{
  if (!visible.length) return;
  const pos = visible.indexOf(files[selected]);
  const target = visible[(pos + delta + visible.length) % visible.length];
  select(target.index, true);
  setView('preview');
  openPreview(true);
}}

document.addEventListener('keydown', e => {{
  if (['INPUT', 'TEXTAREA'].includes(e.target.tagName) || e.altKey || e.ctrlKey || e.metaKey) return;
  if (e.key === ' ' || e.key === 'Escape') {{
    if (activeView !== 'preview') {{ if (e.key === 'Escape') setView('preview'); return; }}
    e.preventDefault();
    if (!e.repeat) openPreview(e.key === ' ' && !previewOpen);
  }} else if (activeView === 'preview' && ['ArrowDown', 'ArrowRight', 'ArrowUp', 'ArrowLeft'].includes(e.key)) {{
    if (e.target === paneRange || e.target === inspRange) return;
    e.preventDefault();
    step(e.key === 'ArrowDown' || e.key === 'ArrowRight' ? 1 : -1);
  }}
}});

const COPY_MAP = {{
  install: 'git clone https://github.com/deathrashed/QuickView.git\\ncd QuickView\\n./install.sh\\n./bin/quickview docs/guides/plugins.md',
  plasma: 'kpackagetool6 -t Plasma/Applet -i "$PWD/resources/plasma"'
}};
$$('[data-copy]').forEach(btn => btn.addEventListener('click', async () => {{
  try {{
    await navigator.clipboard.writeText(COPY_MAP[btn.dataset.copy] || '');
    btn.textContent = 'Copied';
    setTimeout(() => {{ btn.textContent = 'Copy'; }}, 1500);
  }} catch {{}}
}}));

$('#copyHashBtn').addEventListener('click', async () => {{
  try {{
    await navigator.clipboard.writeText(location.href);
    $('#copyHashBtn').textContent = 'Copied';
    setTimeout(() => {{ $('#copyHashBtn').textContent = 'Copy Link'; }}, 1500);
  }} catch {{}}
}});

function fromHash() {{
  const hash = location.hash.slice(1);
  if (['grid', 'formats', 'features', 'sandbox', 'install', 'changelog'].includes(hash)) {{
    setView(hash);
    return;
  }}
  activeCat = 'all';
  $$('.cat-chip').forEach(c => c.setAttribute('aria-pressed', String(c.dataset.cat === 'all')));
  search.value = '';
  filter();
  const idx = files.findIndex(f => f.key === hash);
  select(idx >= 0 ? idx : 0, false);
  setView('preview');
}}
window.addEventListener('hashchange', fromHash);
fromHash();
</script>
</body>
</html>
"""
    (DOCS / "demo-linjal.html").write_text(page)
    print("Wrote docs/demo-linjal.html", len(page))


def build_editorial():
    samples_html = build_samples_html("../resources/")
    formats_html = build_format_cards_html("editorial")
    changelog_html = build_changelog_html()
    shortcuts_html = build_shortcuts_html()
    fm_rows = "\n".join(
        f'<div class="fm-row" role="row">'
        f'<span class="fm-row__name" role="cell">{esc(n)}</span>'
        f'<span class="fm-row__key" role="cell">{esc(k)}</span>'
        f'<span class="fm-row__menu" role="cell">{esc(d)}</span>'
        f'</div>'
        for n, k, d in FILE_MANAGERS
    )
    steps_html = "\n".join(
        f'<li><span class="steps__num">{esc(num)}</span><div><strong>{esc(t)}</strong><p>{esc(d)}</p></div></li>'
        for num, t, d in SANDBOX_STEPS
    )

    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Quick View — Instant Sandboxed File Previews for Linux</title>
<meta name="theme-color" content="#f4f4ed">
<meta name="description" content="Press Space in your Linux file manager to preview 36+ formats — routes, 3D meshes, Sunburst folders, SQLite, Jupyter, patches, fonts, code and audio — sandboxed with bubblewrap.">
<link rel="icon" href="../resources/icons/quickview.png">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Instrument+Serif:ital@0;1&family=Mona+Sans:ital,wght@0,200..900;1,200..900&display=swap" rel="stylesheet">
<style>
:root {{
  --color-bg-canvas: #f4f4ed;
  --color-cream: #efefe5;
  --color-grey-1: #ebeee0;
  --color-grey-2: #c8cbbd;
  --color-text-primary: #b9bbad;
  --color-text-secondary: #282c20;
  --color-text-muted: #535450;
  --color-text-inverse: #dde1d2;
  --color-accent: #d2ff00;
  --color-yellow-mid: #b2c73a;
  --color-bg-surface: #3b3c38;
  --color-dark-green: #282c20;
  --color-gray-deep: #111112;
  --color-gray-mid: #b4b8a5;
  --color-gray-deep-2: #000000;
  --font-display: "Mona Sans Variable", "Mona Sans", system-ui, -apple-system, Arial, sans-serif;
  --font-body: "Mona Sans Variable", "Mona Sans", system-ui, -apple-system, Arial, sans-serif;
  --font-editorial: "Instrument Serif", Georgia, "Times New Roman", serif;
  --font-mono: ui-monospace, "JetBrains Mono", "Fira Code", Menlo, Consolas, monospace;
  --radius-md: 7px;
  --radius-lg: 14px;
  --radius-xl: 20px;
  --radius-full: 9999px;
  --container-wide: 1340px;
  --container-mid: 1080px;
  --shadow-sm: 0 2px 12px rgba(0, 0, 0, 0.25);
  --shadow-xl: 0 18px 48px rgba(0, 0, 0, 0.45);
  --duration-instant: 100ms;
  --duration-base: 300ms;
  --duration-moderate: 600ms;
  --duration-slow: 750ms;
  --ease-default: cubic-bezier(0.65, 0.05, 0, 1);
}}
*, *::before, *::after {{ box-sizing: border-box; }}
html {{
  scroll-behavior: smooth;
  background: var(--color-bg-canvas); color: var(--color-text-secondary);
  font-family: var(--font-body); font-size: 16px; line-height: 1.38;
  -webkit-font-smoothing: antialiased;
}}
body {{ margin: 0; background: var(--color-bg-canvas); color: var(--color-text-secondary); overflow-x: clip; }}
section[id], div[id] {{ scroll-margin-top: 86px; }}
img {{ max-width: 100%; display: block; }}
a {{ color: inherit; text-decoration: none; }}
button {{ font: inherit; color: inherit; cursor: pointer; }}
kbd {{
  font-family: var(--font-mono); font-size: 12px; padding: 2px 6px;
  border-radius: 4px; background: var(--color-dark-green); color: var(--color-accent);
}}
[hidden] {{ display: none !important; }}
.skip-link {{
  position: fixed; top: -100px; left: 16px; z-index: 9999;
  background: var(--color-accent); color: var(--color-dark-green);
  padding: 12px 18px; border-radius: var(--radius-md); font-weight: 700;
}}
.skip-link:focus {{ top: 16px; outline: 3px solid var(--color-dark-green); outline-offset: 2px; }}
:focus-visible {{ outline: 2px solid var(--color-accent); outline-offset: 3px; }}
.band--light :focus-visible, .site-nav:not(.is-dark) :focus-visible {{ outline: 2px solid var(--color-dark-green); outline-offset: 3px; }}
.panel--dark :focus-visible {{ outline: 2px solid var(--color-accent); outline-offset: 3px; }}

.container {{ width: 100%; max-width: var(--container-wide); margin-inline: auto; padding-inline: clamp(16px, 3vw, 32px); }}
.container--mid {{ max-width: var(--container-mid); }}

.btn {{
  display: inline-flex; align-items: center; justify-content: center; gap: 8px;
  min-height: 44px; padding: 0 18px; border-radius: var(--radius-md);
  font-size: 14px; font-weight: 700; letter-spacing: -0.01em;
  border: 1px solid transparent; white-space: nowrap;
  transition: background-color var(--duration-base) var(--ease-default), color var(--duration-base) var(--ease-default), border-color var(--duration-base) var(--ease-default);
}}
.btn--primary {{ background: var(--color-accent); color: var(--color-dark-green); border-color: var(--color-accent); }}
.btn--primary:hover {{ background: var(--color-dark-green); color: var(--color-accent); border-color: var(--color-dark-green); }}
.band--dark .btn--primary:hover, .band--olive .btn--primary:hover, .panel--dark .btn--primary:hover {{
  background: var(--color-bg-canvas); color: var(--color-gray-deep); border-color: var(--color-bg-canvas);
}}
.btn--outline {{ background: transparent; color: var(--color-dark-green); border-color: var(--color-grey-2); }}
.btn--outline:hover {{ background: var(--color-dark-green); color: var(--color-bg-canvas); border-color: var(--color-dark-green); }}
.band--dark .btn--outline, .band--olive .btn--outline, .panel--dark .btn--outline {{
  color: var(--color-bg-canvas); border-color: rgba(221, 225, 210, 0.35);
}}
.band--dark .btn--outline:hover, .band--olive .btn--outline:hover, .panel--dark .btn--outline:hover {{
  background: var(--color-accent); color: var(--color-dark-green); border-color: var(--color-accent);
}}
.btn--pill {{ border-radius: var(--radius-full); }}

/* Top Nav */
.site-nav {{
  position: fixed; top: 0; left: 0; right: 0; z-index: 120; height: 74px;
  display: flex; align-items: center;
  background: rgba(244, 244, 237, 0.9); backdrop-filter: blur(14px);
  border-bottom: 1px solid rgba(40, 44, 32, 0.1); color: var(--color-dark-green);
  transition: background-color var(--duration-moderate) var(--ease-default), color var(--duration-moderate) var(--ease-default);
}}
.site-nav.is-dark {{
  background: rgba(17, 17, 18, 0.88); border-bottom-color: rgba(221, 225, 210, 0.12); color: var(--color-bg-canvas);
}}
.site-nav__inner {{ display: flex; align-items: center; justify-content: space-between; gap: 12px; }}
.brand {{ display: inline-flex; align-items: center; gap: 10px; font-weight: 800; line-height: 0.96; min-height: 44px; }}
.brand img {{ width: 32px; height: 32px; object-fit: contain; }}
.brand__stack {{ display: flex; flex-direction: column; text-transform: uppercase; font-size: 13px; letter-spacing: 0.02em; }}
.brand__stack span:last-child {{ font-weight: 500; opacity: 0.72; }}
.site-nav__links {{ display: flex; align-items: center; gap: 4px; }}
.nav-link {{
  display: inline-flex; align-items: center; min-height: 38px; padding: 0 12px;
  border-radius: var(--radius-full); font-size: 14px; font-weight: 600;
  transition: background-color var(--duration-base) var(--ease-default), color var(--duration-base) var(--ease-default);
}}
.nav-link:hover {{ background: var(--color-accent); color: var(--color-dark-green); }}
.site-nav__actions {{ display: flex; align-items: center; gap: 8px; }}

/* Hero Band */
.hero {{ padding: 104px 0 clamp(48px, 7vw, 90px); background: var(--color-bg-canvas); color: var(--color-dark-green); }}
.hero__top {{
  display: grid; grid-template-columns: minmax(0, 1.25fr) minmax(280px, 0.75fr);
  gap: clamp(24px, 4vw, 56px); align-items: end; margin-bottom: clamp(24px, 3.5vw, 44px);
}}
.hero__display {{
  margin: 0; font-family: var(--font-display); font-size: clamp(2.9rem, 7.6vw, 7.2rem);
  font-weight: 800; line-height: 0.9; letter-spacing: -0.045em; text-transform: uppercase;
}}
.hero__display .serif-shift {{
  font-family: var(--font-editorial); font-weight: 400; font-style: italic;
  text-transform: none; letter-spacing: -0.01em; color: var(--color-text-muted);
}}
.hero__aside {{ display: flex; flex-direction: column; gap: 18px; padding-bottom: 6px; }}
.hero__lead {{ margin: 0; font-size: clamp(16px, 1.35vw, 18px); line-height: 1.45; color: var(--color-text-muted); max-width: 40ch; }}
.hero__ctas {{ display: flex; flex-wrap: wrap; gap: 10px; }}

/* Hero Preview Triptych (clean direct body previews, zero fake chrome) */
.hero__media {{
  display: grid; grid-template-columns: minmax(0, 1.25fr) minmax(0, 0.75fr); gap: 14px; align-items: stretch;
}}
.hero__frame {{
  display: flex; flex-direction: column; border-radius: var(--radius-lg); overflow: hidden;
  background: #1c1c1c; border: 1px solid rgba(40, 44, 32, 0.16); box-shadow: var(--shadow-xl);
  transition: transform var(--duration-base) var(--ease-default), border-color var(--duration-base) var(--ease-default);
}}
.hero__frame:hover {{ border-color: var(--color-accent); transform: translateY(-2px); }}
.hero__frame img {{ width: 100%; flex: 1 1 auto; object-fit: contain; object-position: center; background: #1c1c1c; }}
.hero__frame-caption {{
  display: flex; align-items: center; justify-content: space-between;
  background: #141513; color: var(--color-bg-canvas);
  padding: 10px 14px; font-size: 13px; font-weight: 700;
  border-top: 1px solid rgba(221, 225, 210, 0.1);
}}
.hero__frame:hover .hero__frame-caption {{ background: var(--color-accent); color: var(--color-dark-green); }}
.hero__stack-col {{ display: grid; grid-template-rows: 1fr 1fr; gap: 14px; }}

.hero__facts {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin-top: 22px; }}
.fact {{ background: var(--color-cream); border: 1px solid var(--color-grey-2); border-radius: var(--radius-lg); padding: 16px 18px; }}
.fact__value {{ font-size: clamp(22px, 2.2vw, 28px); font-weight: 800; letter-spacing: -0.03em; line-height: 1; }}
.fact__label {{ margin-top: 6px; font-size: 13px; color: var(--color-text-muted); }}

/* Band 2: Manifesto */
.manifesto {{
  background: var(--color-dark-green); color: var(--color-bg-canvas);
  padding-block: clamp(68px, 10vw, 136px); text-align: center;
}}
.manifesto__mark {{ display: inline-flex; flex-direction: column; align-items: center; gap: 10px; margin-bottom: 28px; }}
.manifesto__mark img {{ width: 48px; height: 48px; }}
.manifesto__caption {{ font-size: 12px; font-weight: 700; letter-spacing: 0.14em; text-transform: uppercase; color: var(--color-text-primary); }}
.manifesto__statement {{
  margin: 0 auto; max-width: 19ch; font-size: clamp(2.1rem, 5.2vw, 4.5rem);
  font-weight: 800; line-height: 0.96; letter-spacing: -0.03em; text-transform: uppercase;
}}
.manifesto__statement .accent-serif {{ font-family: var(--font-editorial); font-weight: 400; color: var(--color-accent); }}
.manifesto__sub {{ margin: 28px auto 0; max-width: 58ch; font-size: clamp(15px, 1.3vw, 18px); line-height: 1.5; color: var(--color-text-inverse); }}

/* Band 3: Dark Interactive Studio + Hall of 36 Previews */
.studio {{ background: var(--color-gray-deep); color: var(--color-bg-canvas); padding-block: clamp(64px, 8vw, 108px); }}
.section-head {{
  display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 0.72fr);
  gap: 24px; align-items: end; margin-bottom: clamp(24px, 3.5vw, 44px);
}}
.section-head__title {{ margin: 0; font-size: clamp(2.3rem, 5.2vw, 4.3rem); font-weight: 800; line-height: 0.92; letter-spacing: -0.04em; }}
.section-head__title .serif-sub {{ display: block; font-family: var(--font-editorial); font-weight: 400; font-size: 0.92em; color: var(--color-accent); }}
.section-head__desc {{ margin: 0; font-size: 16px; line-height: 1.5; color: var(--color-text-inverse); max-width: 46ch; justify-self: end; }}

.filter-strip {{ display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 16px; }}
.cat-pills {{ display: flex; flex-wrap: wrap; gap: 8px; }}
.cat-pill {{
  min-height: 36px; padding: 0 14px; border-radius: var(--radius-full);
  background: var(--color-bg-surface); color: var(--color-text-inverse);
  border: 1px solid rgba(221, 225, 210, 0.14); font-size: 13px; font-weight: 600;
}}
.cat-pill:hover {{ border-color: var(--color-accent); color: var(--color-bg-canvas); }}
.cat-pill[aria-pressed="true"] {{ background: var(--color-accent); color: var(--color-dark-green); border-color: var(--color-accent); }}

.studio__right-tools {{ display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }}
.frame-toggle {{
  display: inline-flex; padding: 2px; border-radius: var(--radius-full);
  background: #1b1c1a; border: 1px solid rgba(221, 225, 210, 0.16);
}}
.frame-toggle button {{
  min-height: 30px; padding: 0 12px; border: 0; border-radius: var(--radius-full);
  background: transparent; color: var(--color-text-primary); font-size: 12px; font-weight: 700;
}}
.frame-toggle button[aria-pressed="true"] {{ background: var(--color-accent); color: var(--color-dark-green); }}

.desk {{
  display: grid; grid-template-columns: clamp(248px, 23%, 300px) minmax(0, 1fr);
  gap: 20px; align-items: start;
}}
.desk__sidebar {{
  display: flex; flex-direction: column; background: #181917;
  border: 1px solid rgba(221, 225, 210, 0.12); border-radius: var(--radius-lg); padding: 12px; min-width: 0;
}}
.desk__sidebar-head {{
  display: flex; align-items: center; justify-content: space-between;
  margin: 2px 4px 10px; font-size: 12px; font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase; color: var(--color-text-primary);
}}
#count {{ background: var(--color-dark-green); color: var(--color-accent); padding: 2px 9px; border-radius: var(--radius-full); font-size: 12px; }}
#filter {{
  width: 100%; min-height: 40px; border: 1px solid rgba(221, 225, 210, 0.18);
  border-radius: var(--radius-md); background: #121311; color: var(--color-bg-canvas);
  padding: 8px 12px; font: inherit; font-size: 14px; margin-bottom: 10px;
}}
#filter::placeholder {{ color: var(--color-text-primary); }}
.sample-list {{
  display: flex; flex-direction: column; gap: 3px;
  max-height: clamp(320px, 50vh, 520px); overflow-y: auto; padding: 2px;
  scrollbar-color: var(--color-yellow-mid) #181917;
}}
.sample-btn {{
  display: flex; align-items: center; gap: 10px; width: 100%; min-height: 38px;
  padding: 7px 10px; border-radius: var(--radius-md); background: transparent;
  border: 1px solid transparent; color: var(--color-text-inverse); font-size: 13px; font-weight: 500; text-align: left;
}}
.sample-btn img {{ width: 20px; height: 20px; object-fit: contain; flex: none; }}
.sample-btn:hover {{ background: var(--color-bg-surface); color: var(--color-bg-canvas); }}
.sample-btn[aria-pressed="true"] {{ background: var(--color-accent); color: var(--color-dark-green); font-weight: 700; }}
.desk__controls {{
  display: flex; align-items: center; justify-content: space-between; gap: 10px;
  margin-top: 10px; padding-top: 10px; border-top: 1px solid rgba(221, 225, 210, 0.12);
  font-size: 12px; color: var(--color-text-primary);
}}
#space {{
  min-height: 38px; padding: 0 16px; border-radius: var(--radius-md);
  background: var(--color-accent); color: var(--color-dark-green); border: 0;
  font-size: 13px; font-weight: 800; box-shadow: 0 3px 0 var(--color-yellow-mid);
}}
#space:active {{ transform: translateY(2px); box-shadow: none; }}

.desk__stage {{ margin: 0; min-width: 0; }}
.labels {{ display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 10px; font-size: 13px; font-weight: 700; }}
#left {{ color: var(--color-text-inverse); }}
#right {{ color: var(--color-accent); }}
.pane {{
  position: relative; isolation: isolate; border-radius: var(--radius-lg);
  border: 1px solid rgba(221, 225, 210, 0.16); background: #1c1c1c; overflow: hidden;
}}
.pane img {{ display: block; width: 100%; pointer-events: none; user-select: none; }}
.pane img + img {{ position: absolute; inset: 0; height: 100%; clip-path: inset(0 calc(100% - var(--split)) 0 0); }}
.pane input[type="range"] {{ appearance: none; position: absolute; inset: 0; margin: 0; width: 100%; height: 100%; background: transparent; cursor: ew-resize; touch-action: pan-y; }}
.pane input::-webkit-slider-thumb {{ appearance: none; width: 2px; height: 44px; background: transparent; }}
.pane input::-moz-range-thumb {{ width: 2px; height: 44px; background: transparent; border: 0; }}
.pane input::-moz-range-track {{ background: transparent; }}
.grip {{
  position: absolute; top: 0; bottom: 0; left: var(--split); width: 2px;
  background: var(--color-accent); pointer-events: none; transform: translateX(-50%);
}}
.grip::after {{
  content: '‹ ›'; position: absolute; white-space: pre; left: 50%; top: 50%; transform: translate(-50%, -50%);
  width: 42px; height: 42px; line-height: 42px; background: var(--color-accent); color: var(--color-dark-green);
  font-size: 19px; font-weight: 800; text-align: center; border-radius: 50%; box-shadow: var(--shadow-sm);
}}
.desk__meta {{ display: flex; flex-wrap: wrap; align-items: flex-start; justify-content: space-between; gap: 12px; margin-top: 14px; }}
.desk__stage figcaption {{ margin: 0; color: var(--color-text-inverse); font-size: 15px; line-height: 1.45; max-width: 64ch; }}
#types {{ margin: 0; font-size: 12px; font-weight: 700; color: var(--color-accent); background: var(--color-dark-green); padding: 6px 12px; border-radius: var(--radius-full); }}
#types:empty {{ display: none; }}
#closed {{
  display: flex; flex-direction: column; align-items: center; justify-content: center; text-align: center;
  min-height: 400px; padding: 40px 24px; border: 1px dashed rgba(210, 255, 0, 0.35); border-radius: var(--radius-lg); background: #141513;
}}
#closed img {{ width: 72px; margin-bottom: 14px; }}
#closed strong {{ font-size: 20px; color: var(--color-accent); }}

/* Hall of Previews */
.hall {{ margin-top: clamp(56px, 7vw, 92px); padding-top: clamp(44px, 6vw, 72px); border-top: 1px solid rgba(221, 225, 210, 0.14); }}
.hall__grid {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; }}
.hall-card {{
  display: flex; flex-direction: column; background: #141513; border: 1px solid rgba(221, 225, 210, 0.12);
  border-radius: var(--radius-lg); overflow: hidden; text-align: left; padding: 0;
  transition: border-color var(--duration-base) var(--ease-default), transform var(--duration-base) var(--ease-default);
}}
.hall-card:hover {{ border-color: var(--color-accent); transform: translateY(-3px); }}
.hall-card__media {{ aspect-ratio: 16 / 10; overflow: hidden; background: #181818; }}
.hall-card__media img {{ width: 100%; height: 100%; object-fit: cover; object-position: top left; }}
.hall-card__body {{
  display: flex; align-items: center; justify-content: space-between; gap: 8px;
  padding: 10px 12px; background: #141513; color: var(--color-bg-canvas);
}}
.hall-card:hover .hall-card__body {{ background: var(--color-accent); color: var(--color-dark-green); }}
.hall-card__name {{ font-size: 13px; font-weight: 700; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
.hall-card__tag {{ font-size: 11px; font-weight: 700; text-transform: uppercase; opacity: 0.78; flex: none; }}

/* Band 4: Searchable In-Site Format Guide & Features (#f4f4ed light canvas) */
.docs-band {{ background: var(--color-bg-canvas); color: var(--color-dark-green); padding-block: clamp(64px, 8vw, 112px); }}
.docs-band .section-head__title .serif-sub {{ color: var(--color-text-muted); }}
.docs-band .section-head__desc {{ color: var(--color-text-muted); }}

.fmt-toolbar {{ display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 24px; }}
.fmt-search {{
  min-width: min(100%, 360px); min-height: 44px; padding: 0 16px;
  border-radius: var(--radius-full); border: 1px solid var(--color-grey-2);
  background: var(--color-cream); color: var(--color-dark-green); font: inherit; font-size: 14px;
}}
.fmt-group {{ margin-bottom: 28px; }}
.fmt-group h3 {{
  margin: 0 0 10px; font-size: 13px; font-weight: 800; letter-spacing: 0.08em;
  text-transform: uppercase; color: var(--color-text-muted);
}}
.fmt-table {{ border-top: 1px solid var(--color-grey-2); }}
.fmt-row {{
  display: grid; grid-template-columns: minmax(180px, 1fr) minmax(160px, 0.85fr) minmax(0, 1.8fr);
  gap: 16px; padding: 14px 12px; border-bottom: 1px solid var(--color-grey-2);
  transition: background-color var(--duration-base) var(--ease-default);
}}
.fmt-row:hover {{ background: var(--color-accent); color: var(--color-gray-deep); }}
.fmt-row__ext {{ font-family: var(--font-mono); font-size: 13px; font-weight: 700; }}
.fmt-row__views {{ font-size: 13px; font-weight: 700; color: var(--color-dark-green); }}
.fmt-row__desc {{ font-size: 14px; color: var(--color-text-muted); line-height: 1.45; }}
.fmt-row:hover .fmt-row__desc {{ color: var(--color-dark-green); }}

/* Features & Shortcuts cards */
.feat-grid {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; margin-bottom: 36px; }}
.feat-card {{ background: var(--color-cream); border: 1px solid var(--color-grey-2); border-radius: var(--radius-lg); padding: 22px 24px; }}
.feat-card h3 {{ margin: 0 0 8px; font-size: 20px; font-weight: 800; letter-spacing: -0.02em; }}
.feat-card p {{ margin: 0; font-size: 14px; line-height: 1.5; color: var(--color-text-muted); }}

.shortcut-table {{ width: 100%; border-collapse: collapse; background: var(--color-cream); border: 1px solid var(--color-grey-2); border-radius: var(--radius-lg); overflow: hidden; }}
.shortcut-table th, .shortcut-table td {{ padding: 11px 16px; border-bottom: 1px solid var(--color-grey-2); text-align: left; font-size: 14px; }}
.shortcut-table th {{ font-size: 12px; text-transform: uppercase; letter-spacing: 0.08em; color: var(--color-text-muted); }}
.shortcut-table tr:last-child td {{ border-bottom: 0; }}

/* Band 5: File Managers, Sandbox, Install, Changelog & License */
.fm-list {{ border-top: 1px solid var(--color-grey-2); margin-bottom: clamp(48px, 6vw, 80px); }}
.fm-row {{
  display: grid; grid-template-columns: minmax(170px, 1.1fr) minmax(160px, 1fr) minmax(0, 1.4fr);
  gap: 16px; align-items: center; padding: 14px 12px; border-bottom: 1px solid var(--color-grey-2);
  transition: background-color var(--duration-base) var(--ease-default);
}}
.fm-row--head {{ font-size: 12px; font-weight: 800; letter-spacing: 0.08em; text-transform: uppercase; color: var(--color-text-muted); }}
.fm-row:not(.fm-row--head):hover {{ background: var(--color-accent); color: var(--color-gray-deep); }}
.fm-row__name {{ font-size: 16px; font-weight: 800; }}
.fm-row__key {{ font-family: var(--font-mono); font-size: 13px; font-weight: 700; }}
.fm-row__menu {{ font-size: 14px; color: var(--color-text-muted); }}
.fm-row:not(.fm-row--head):hover .fm-row__menu {{ color: var(--color-dark-green); }}

.split-grid {{ display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.05fr); gap: clamp(20px, 3.5vw, 40px); align-items: start; margin-bottom: 40px; }}
.panel {{ border-radius: var(--radius-xl); padding: clamp(24px, 3vw, 34px); }}
.panel--cream {{ background: var(--color-cream); border: 1px solid var(--color-grey-2); }}
.panel--dark {{ background: var(--color-dark-green); color: var(--color-bg-canvas); }}
.panel h3 {{ margin: 0 0 10px; font-size: clamp(24px, 2.5vw, 32px); font-weight: 800; line-height: 1.05; letter-spacing: -0.03em; }}
.panel__intro {{ margin: 0 0 20px; font-size: 15px; line-height: 1.5; color: var(--color-text-muted); }}
.panel--dark .panel__intro {{ color: var(--color-text-inverse); }}
.steps {{ list-style: none; margin: 0; padding: 0; display: grid; gap: 14px; }}
.steps li {{ display: grid; grid-template-columns: 36px minmax(0, 1fr); gap: 14px; align-items: start; padding-top: 14px; border-top: 1px solid var(--color-grey-2); }}
.steps li:first-child {{ padding-top: 0; border-top: 0; }}
.steps__num {{ width: 36px; height: 36px; display: grid; place-items: center; border-radius: var(--radius-full); background: var(--color-dark-green); color: var(--color-accent); font-size: 13px; font-weight: 800; }}
.steps strong {{ display: block; font-size: 15px; font-weight: 800; margin-bottom: 3px; }}
.steps p {{ margin: 0; font-size: 14px; line-height: 1.45; color: var(--color-text-muted); }}

.code-block {{ position: relative; background: var(--color-gray-deep); border: 1px solid rgba(221, 225, 210, 0.16); border-radius: var(--radius-lg); padding: 16px 18px; margin-bottom: 16px; }}
.code-block pre {{ margin: 0; overflow-x: auto; font-family: var(--font-mono); font-size: 13px; line-height: 1.65; color: var(--color-bg-canvas); }}
.code-block .cmd-prompt {{ color: var(--color-accent); user-select: none; }}
.copy-btn {{
  position: absolute; top: 10px; right: 10px; min-height: 34px; padding: 0 12px;
  border-radius: var(--radius-md); background: var(--color-accent); color: var(--color-dark-green);
  border: 0; font-size: 12px; font-weight: 800;
}}
.copy-btn:hover {{ background: var(--color-bg-canvas); }}
.pkg-badges {{ display: flex; flex-wrap: wrap; gap: 8px; margin: 14px 0 20px; }}
.pkg-badge {{ padding: 6px 12px; border-radius: var(--radius-full); background: var(--color-bg-surface); color: var(--color-bg-canvas); font-size: 12px; font-weight: 700; }}

/* Changelog & License inside page */
.cl-grid {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px; margin-bottom: 24px; }}
.cl-card {{ background: var(--color-cream); border: 1px solid var(--color-grey-2); border-radius: var(--radius-lg); padding: 20px; }}
.cl-card h4 {{ margin: 0 0 10px; font-size: 16px; font-weight: 800; }}
.cl-card ul {{ margin: 0; padding-left: 18px; display: grid; gap: 6px; font-size: 13px; line-height: 1.45; color: var(--color-text-muted); }}
.license-box {{ background: var(--color-cream); border: 1px solid var(--color-grey-2); border-radius: var(--radius-lg); padding: 22px 24px; }}
.license-box h3 {{ margin: 0 0 8px; font-size: 18px; font-weight: 800; }}
.license-box p {{ margin: 0; font-size: 14px; line-height: 1.55; color: var(--color-text-muted); }}

/* Footer */
.site-footer {{ background: var(--color-gray-deep); color: var(--color-bg-canvas); padding-block: clamp(56px, 8vw, 92px) 36px; }}
.footer__hero {{ display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between; gap: 24px; padding-bottom: 40px; border-bottom: 1px solid rgba(221, 225, 210, 0.14); }}
.footer__display {{ margin: 0; font-size: clamp(2.8rem, 8.5vw, 7rem); font-weight: 800; line-height: 0.88; letter-spacing: -0.045em; text-transform: uppercase; }}
.footer__display span {{ color: var(--color-accent); }}
.footer__bottom {{ display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 16px; padding-top: 24px; font-size: 14px; color: var(--color-text-primary); }}
.footer__links {{ display: flex; flex-wrap: wrap; gap: 18px; }}
.footer__links a {{ color: var(--color-text-inverse); font-weight: 600; }}
.footer__links a:hover {{ color: var(--color-accent); }}

@media (max-width: 991px) {{
  .hero__top, .section-head, .split-grid, .feat-grid, .cl-grid {{ grid-template-columns: minmax(0, 1fr); align-items: start; }}
  .section-head__desc {{ justify-self: start; }}
  .hero__media {{ grid-template-columns: minmax(0, 1fr); }}
  .hero__stack-col {{ grid-template-columns: 1fr 1fr; grid-template-rows: auto; }}
  .hero__facts {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
  .hall__grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
  .desk {{ grid-template-columns: minmax(0, 1fr); }}
  .sample-list {{ flex-direction: row; max-height: none; overflow-x: auto; overflow-y: hidden; padding-bottom: 6px; }}
  .sample-btn {{ width: auto; flex: none; white-space: nowrap; }}
}}
@media (max-width: 767px) {{
  .site-nav__links {{ display: none; }}
  .fm-row, .fmt-row {{ grid-template-columns: minmax(0, 1fr); gap: 4px; }}
  .fm-row--head {{ display: none; }}
  .hero__stack-col {{ grid-template-columns: minmax(0, 1fr); }}
  #filter {{ font-size: 16px; }}
}}
@media (max-width: 497px) {{
  .hero__facts, .hall__grid {{ grid-template-columns: minmax(0, 1fr); }}
  .site-nav .btn--outline {{ display: none; }}
}}
@media (prefers-reduced-motion: reduce) {{
  html {{ scroll-behavior: auto; }}
  *, *::before, *::after {{ animation-duration: 0.01ms !important; transition-duration: 0.01ms !important; }}
}}
</style>
</head>
<body>
<a class="skip-link" href="#studio">Skip to interactive studio</a>

<header class="site-nav" id="topNav">
  <div class="container site-nav__inner">
    <a class="brand" href="#top" aria-label="Quick View home">
      <img src="../resources/icons/quickview.png" alt="">
      <span class="brand__stack"><span>Quick View</span><span>for Linux</span></span>
    </a>
    <nav class="site-nav__links" aria-label="Primary navigation">
      <a class="nav-link" href="#studio">Live Studio</a>
      <a class="nav-link" href="#formats">Formats</a>
      <a class="nav-link" href="#features">Features</a>
      <a class="nav-link" href="#install">Install</a>
      <a class="nav-link" href="#changelog">Changelog</a>
    </nav>
    <div class="site-nav__actions">
      <a class="btn btn--outline btn--pill" href="demo-linjal.html">Workbench</a>
      <a class="btn btn--outline btn--pill" href="https://github.com/deathrashed/QuickView" target="_blank" rel="noopener">GitHub</a>
      <a class="btn btn--primary" href="#install">Install on Linux</a>
    </div>
  </div>
</header>

<main id="top">
  <!-- BAND 1: LIGHT HERO -->
  <section class="hero band--light">
    <div class="container">
      <div class="hero__top">
        <h1 class="hero__display">
          Quick View<br>
          <span class="serif-shift">Press Space.</span>
        </h1>
        <div class="hero__aside">
          <p class="hero__lead">
            Instant, sandboxed file previews for KDE Plasma and Linux file managers. Inspect routes, 3D meshes, Sunburst folders, SQLite databases, Jupyter notebooks, diffs, fonts, code and audio without leaving your files.
          </p>
          <div class="hero__ctas">
            <a class="btn btn--primary" href="#studio">Explore 36 Previews</a>
            <a class="btn btn--outline" href="#formats">Browse All Formats</a>
          </div>
        </div>
      </div>

      <div class="hero__media">
        <a class="hero__frame" href="#sunburst" data-jump="sunburst">
          <img src="../resources/documentation/screenshots/body/demo-sunburst.png" alt="Quick View Radial Sunburst folder storage breakdown">
          <span class="hero__frame-caption"><span>Fieldwork · Radial &amp; Linear Sunburst</span><span>Compare →</span></span>
        </a>
        <div class="hero__stack-col">
          <a class="hero__frame" href="#orbit" data-jump="orbit">
            <img src="../resources/documentation/screenshots/body/demo-orbit.png" alt="Quick View shaded 3D glTF model preview">
            <span class="hero__frame-caption"><span>Orbit.glb · Interactive 3D Mesh</span><span>Compare →</span></span>
          </a>
          <a class="hero__frame" href="#light" data-jump="light">
            <img src="../resources/documentation/screenshots/body/demo-light.png" alt="Quick View Light Breeze unified diff with red and green row tints">
            <span class="hero__frame-caption"><span>Trail.patch · Light &amp; Dark Themes</span><span>Compare →</span></span>
          </a>
        </div>
      </div>

      <div class="hero__facts">
        <div class="fact"><div class="fact__value">36 Captures</div><div class="fact__label">Real offscreen Qt renders with 28 live view comparisons</div></div>
        <div class="fact"><div class="fact__value">&lt; 1 ms IPC</div><div class="fact__label">Rust client hands file paths to the warm user daemon</div></div>
        <div class="fact"><div class="fact__value">Bubblewrap</div><div class="fact__label">Network-isolated worker processes decode untrusted files</div></div>
        <div class="fact"><div class="fact__value">8 File Managers</div><div class="fact__label">Dolphin, Nautilus, Nemo, Thunar, PCManFM, Caja, COSMIC, Pantheon</div></div>
      </div>
    </div>
  </section>

  <!-- BAND 2: DEEP OLIVE MANIFESTO -->
  <section class="manifesto band--olive" data-nav-dark="true">
    <div class="container container--mid">
      <div class="manifesto__mark">
        <img src="../resources/icons/quickview.png" alt="">
        <span class="manifesto__caption">Linux Quick Look · Wayland &amp; X11</span>
      </div>
      <h2 class="manifesto__statement">
        <span class="accent-serif">Instant</span> previews,
        built for <span class="accent-serif">depth</span>.
        Inspect code, <span class="accent-serif">3D meshes</span>,
        databases, folders and docs without launching a heavy app.
      </h2>
      <p class="manifesto__sub">
        Select a file, tap Space, compare views, edit inline or step through an entire folder with your arrow keys. Every parser runs off the UI thread and untrusted decoders stay inside bubblewrap.
      </p>
    </div>
  </section>

  <!-- BAND 3: DARK INTERACTIVE STUDIO + HALL OF 36 PREVIEWS -->
  <section class="studio band--dark" id="studio" data-nav-dark="true">
    <div class="container">
      <div class="section-head">
        <h2 class="section-head__title">Live Preview<span class="serif-sub">Interactive Studio</span></h2>
        <p class="section-head__desc">
          Pick any of the 36 real captures and drag the divider to compare views. Switch between pure <strong>Preview Content</strong> and <strong>Full Window</strong> at any time.
        </p>
      </div>

      <div class="filter-strip">
        <div class="cat-pills" role="group" aria-label="Filter samples by category">
          <button type="button" class="cat-pill" data-cat="all" aria-pressed="true">All 36</button>
          <button type="button" class="cat-pill" data-cat="code" aria-pressed="false">Code &amp; DB</button>
          <button type="button" class="cat-pill" data-cat="folders" aria-pressed="false">Folders &amp; Maps</button>
          <button type="button" class="cat-pill" data-cat="images" aria-pressed="false">3D &amp; Visuals</button>
          <button type="button" class="cat-pill" data-cat="documents" aria-pressed="false">Docs &amp; Cards</button>
          <button type="button" class="cat-pill" data-cat="media" aria-pressed="false">Audio &amp; Media</button>
        </div>
        <div class="studio__right-tools">
          <div class="frame-toggle" role="group" aria-label="Capture framing" id="frameSeg">
            <button type="button" data-framing="body" aria-pressed="true">Preview Content</button>
            <button type="button" data-framing="full" aria-pressed="false">Full Window</button>
          </div>
        </div>
      </div>

      <div class="desk">
        <aside class="desk__sidebar">
          <div class="desk__sidebar-head"><span>Sample Files</span><span id="count" aria-live="polite">36</span></div>
          <input type="search" id="filter" placeholder="Find a file or format (sqlite, ics, glb…)" aria-label="Find a file or format">
          <p id="empty" hidden style="font-size:13px;color:var(--color-text-primary);margin:6px 4px">No matches. Clear search or pick All 36.</p>
          <nav class="sample-list" id="sampleNav" aria-label="Sample files"></nav>
          <div class="desk__controls">
            <span>↑ ↓ Browse files</span>
            <button type="button" id="space" aria-controls="preview" aria-expanded="true" aria-keyshortcuts="Space">Space</button>
          </div>
        </aside>

        <figure class="desk__stage" id="preview">
          <div class="labels"><span id="left"></span><strong id="right"></strong></div>
          <div class="pane">
            <div id="photos"></div>
            <input type="range" min="0" max="100" value="36" aria-label="Compare views">
            <span class="grip" aria-hidden="true"></span>
          </div>
          <div class="desk__meta">
            <figcaption aria-live="polite"></figcaption>
            <p id="types"></p>
          </div>
        </figure>

        <div id="closed" hidden>
          <img src="../resources/icons/quickview.png" alt="">
          <strong></strong>
          <p>Press Space to reopen the preview for this file.</p>
        </div>
      </div>

      <div class="hall" id="gallery">
        <div class="section-head">
          <h2 class="section-head__title">Formats<span class="serif-sub">Hall of Previews</span></h2>
          <p class="section-head__desc">Click any capture to load it directly into the live comparison studio above.</p>
        </div>
        <div class="hall__grid" id="hallGrid"></div>
      </div>
    </div>
  </section>

  <!-- BAND 4: IN-SITE SEARCHABLE FORMAT GUIDE & FEATURES -->
  <section class="docs-band band--light" id="formats">
    <div class="container">
      <div class="section-head">
        <h2 class="section-head__title">All Formats<span class="serif-sub">Format Reference</span></h2>
        <p class="section-head__desc">Search any extension or capability right here — folders, code, databases, office documents, books, mail/calendar cards, 3D meshes, audio, video and binaries.</p>
      </div>
      <div class="fmt-toolbar">
        <input type="search" class="fmt-search" id="fmtSearch" placeholder="Search extensions or features (.sqlite, .ipynb, .ics, OCR…)" aria-label="Search supported formats">
        <a class="btn btn--outline btn--pill" href="#studio">Back to Live Studio</a>
      </div>
      <div id="fmtContainer">{formats_html}</div>

      <div id="features" style="margin-top:clamp(56px,7vw,92px)">
        <div class="section-head">
          <h2 class="section-head__title">Built for Flow<span class="serif-sub">Editing, Cards &amp; Shortcuts</span></h2>
          <p class="section-head__desc">Quick View goes beyond passive viewing: edit text inline, compare two selections, pin notes to a Plasma 6 widget and keep your hands on the keyboard.</p>
        </div>
        <div class="feat-grid">
          <div class="feat-card">
            <h3>Header Actions &amp; Sidebar Visuals</h3>
            <p>Action buttons sit in the header beside the icon+name view switch (Checkerboard, Rotate, Adjust, Export, Run Script, guarded Run Program). Sidebars render code/comment/blank bars, CSV histograms, 12-week folder activity grids and hero cards for calendars, contacts and email.</p>
          </div>
          <div class="feat-card">
            <h3>Compare Two Selections</h3>
            <p>Select two compatible items and open Quick View: Split, Slider, Overlay and Difference modes for images, side-by-side text/JSON diffs, paired PDF pages, audio waveforms/video frames and folder diffs up to 2,000 entries per side.</p>
          </div>
          <div class="feat-card">
            <h3>Inline Editing, Scratchpad &amp; Plasma Widget</h3>
            <p>Edit supported text/code files inline with live syntax highlighting and Ctrl+S saving. Press Ctrl+N or add the optional KDE Plasma 6 panel widget to share an auto-saved Scratchpad draft and clipboard preview shortcuts.</p>
          </div>
          <div class="feat-card">
            <h3>Follow System &amp; Keyboard Accessibility</h3>
            <p>Switch effortlessly between Quick View Dark and desktop Follow System light/dark themes. Tab leaves tables in one press, every control displays a clear focus ring, and narrow windows swap cleanly between preview and sidebar.</p>
          </div>
        </div>
        <table class="shortcut-table" aria-label="Keyboard shortcuts">
          <thead><tr><th>Shortcut</th><th>Action</th></tr></thead>
          <tbody>{shortcuts_html}</tbody>
        </table>
      </div>
    </div>
  </section>

  <!-- BAND 5: FILE MANAGERS, SANDBOX, INSTALL, CHANGELOG & LICENSE -->
  <section class="docs-band band--light" id="integrations" style="padding-top:0">
    <div class="container">
      <div class="section-head">
        <h2 class="section-head__title">File Managers<span class="serif-sub">&amp; Shortcuts</span></h2>
        <p class="section-head__desc">Pick Space, Ctrl+Shift+Space or context menus in setup. Follow Dolphin keeps your highlighted file and preview moving together across Icons and Details layouts.</p>
      </div>
      <div class="fm-list" role="table" aria-label="Supported Linux file managers">
        <div class="fm-row fm-row--head" role="row">
          <span role="columnheader">File Manager</span>
          <span role="columnheader">Shortcut</span>
          <span role="columnheader">Menu Action</span>
        </div>
        {fm_rows}
      </div>

      <div class="split-grid" id="install">
        <div class="panel panel--cream" id="sandbox">
          <h3>Sandboxed by design</h3>
          <p class="panel__intro">Untrusted image, document and archive decoders stay out of the main window process and off the network.</p>
          <ol class="steps">{steps_html}</ol>
        </div>

        <div class="panel panel--dark">
          <h3>Install on Linux</h3>
          <p class="panel__intro">Runs on Wayland &amp; X11 with Python 3.10+, Git and bubblewrap. Automatically rebuilds <code>.venv</code> if a system cleaner removes it.</p>
          <div class="code-block">
            <button type="button" class="copy-btn" data-copy="install">Copy</button>
            <pre><span class="cmd-prompt">$ </span>git clone https://github.com/deathrashed/QuickView.git
<span class="cmd-prompt">$ </span>cd QuickView
<span class="cmd-prompt">$ </span>./install.sh
<span class="cmd-prompt">$ </span>./bin/quickview docs/guides/plugins.md</pre>
          </div>
          <p class="panel__intro" style="margin-bottom:8px">Optional KDE Plasma 6 panel widget:</p>
          <div class="code-block">
            <button type="button" class="copy-btn" data-copy="plasma">Copy</button>
            <pre><span class="cmd-prompt">$ </span>kpackagetool6 -t Plasma/Applet -i "$PWD/resources/plasma"</pre>
          </div>
          <div class="pkg-badges">
            <span class="pkg-badge">Fedora .rpm</span>
            <span class="pkg-badge">Debian / Ubuntu .deb</span>
            <span class="pkg-badge">Arch .pkg.tar.zst</span>
            <span class="pkg-badge">AppImage</span>
            <span class="pkg-badge">Flatpak</span>
          </div>
          <div style="display:flex;flex-wrap:wrap;gap:10px">
            <a class="btn btn--primary" href="#changelog">Read Changelog</a>
            <a class="btn btn--outline" href="demo-linjal.html">Open Workbench View</a>
          </div>
        </div>
      </div>

      <div id="changelog" style="margin-top:clamp(44px,6vw,76px)">
        <div class="section-head">
          <h2 class="section-head__title">What’s New<span class="serif-sub">Release v0.1.0 Changelog</span></h2>
          <p class="section-head__desc">Highlights from the latest UI review passes, sidebar visual upgrades, new format readers and Linux packaging work.</p>
        </div>
        <div class="cl-grid">{changelog_html}</div>
        <div class="license-box" id="license">
          <h3>GNU General Public License v3.0 (GPL-3.0)</h3>
          <p>Quick View is free, open-source software licensed under the GNU GPL-3.0. You are free to run, inspect, share and modify it; redistributed copies and binaries must keep the same license and offer matching source code. Portable AppImage and Flatpak bundles also ship PyMuPDF under the AGPL.</p>
        </div>
      </div>
    </div>
  </section>
</main>

<footer class="site-footer band--dark" data-nav-dark="true">
  <div class="container">
    <div class="footer__hero">
      <p class="footer__display">Press <span>Space.</span></p>
      <a class="btn btn--primary" href="#studio">Try 36 Previews</a>
    </div>
    <div class="footer__bottom">
      <span>Quick View for Linux · 36 live samples · 28 comparisons · GNU GPL-3.0</span>
      <nav class="footer__links" aria-label="Footer navigation">
        <a href="#formats">All Formats</a>
        <a href="#features">Features &amp; Shortcuts</a>
        <a href="#sandbox">Sandboxing</a>
        <a href="#install">Install</a>
        <a href="#changelog">Changelog</a>
        <a href="#license">License</a>
        <a href="demo-linjal.html">Workbench View</a>
      </nav>
    </div>
  </div>
</footer>

<div id="samples" hidden>
{samples_html}
</div>

<script>
const find = s => document.querySelector(s);
const findAll = s => Array.from(document.querySelectorAll(s));
const range = find('.pane input[type="range"]');
const search = find('#filter');
const preview = find('#preview');
const space = find('#space');
const sampleNav = find('#sampleNav');
const hallGrid = find('#hallGrid');

const files = Array.from(find('#samples').children, (entry, index) => {{
  const d = entry.dataset;
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'sample-btn';
  const icon = document.createElement('img');
  icon.src = d.icon;
  icon.alt = '';
  button.append(icon, document.createTextNode(d.name));
  sampleNav.append(button);
  return {{
    index, button, key: d.key, cat: d.cat, name: d.name,
    types: d.types || '', note: d.note || '',
    rightBody: d.rightBody, rightFull: d.rightFull, rightAlt: d.rightAlt,
    leftBody: d.leftBody || null, leftFull: d.leftFull || null, leftAlt: d.leftAlt || null
  }};
}});

// Populate Hall of Previews with 16 standout captures (new + classic)
const hallKeys = [
  'sunburst', 'light', 'orbit', 'ridge',
  'db', 'csv', 'notebook', 'log',
  'event', 'contact', 'mail', 'env',
  'html', 'binary', 'loading', 'font'
];
hallKeys.forEach(key => {{
  const f = files.find(i => i.key === key);
  if (!f) return;
  const card = document.createElement('button');
  card.type = 'button';
  card.className = 'hall-card';
  card.innerHTML = `<div class="hall-card__media"><img loading="lazy" src="${{f.rightBody}}" alt="${{f.name}}"></div>
    <div class="hall-card__body"><span class="hall-card__name">${{f.name}}</span><span class="hall-card__tag">${{f.rightAlt}}</span></div>`;
  card.addEventListener('click', () => {{
    setCategory('all');
    search.value = '';
    filter();
    select(f.index, true);
    openPreview(true);
    find('#studio').scrollIntoView({{ behavior: 'smooth', block: 'start' }});
  }});
  hallGrid.append(card);
}});

let selected = 0;
let activeCat = 'all';
let framing = 'body';
let visible = files;

function makeImg(src, alt) {{
  const img = document.createElement('img');
  img.src = src;
  img.alt = alt;
  return img;
}}

function renderPhotos() {{
  const f = files[selected];
  const rightSrc = framing === 'body' ? f.rightBody : f.rightFull;
  const leftSrc = f.leftBody ? (framing === 'body' ? f.leftBody : f.leftFull) : null;
  find('#photos').replaceChildren(...(leftSrc ? [makeImg(rightSrc, f.rightAlt), makeImg(leftSrc, f.leftAlt)] : [makeImg(rightSrc, f.rightAlt)]));
}}

function split() {{
  const f = files[selected];
  if (!f.leftBody) return;
  find('.pane').style.setProperty('--split', range.value + '%');
  range.setAttribute('aria-valuetext', `${{range.value}}% ${{f.leftAlt}}, ${{100 - range.value}}% ${{f.rightAlt}}`);
}}

function select(index, updateHash = true) {{
  selected = index;
  const f = files[index];
  find('#types').textContent = f.types ? f.types.split(' ').join(' · ') : '';
  if (updateHash && location.hash !== '#' + f.key) history.replaceState(null, '', '#' + f.key);
  const box = f.button.getBoundingClientRect();
  const bounds = sampleNav.getBoundingClientRect();
  if (box.top < bounds.top || box.bottom > bounds.bottom) sampleNav.scrollTop += box.top - bounds.top - 6;
  if (box.left < bounds.left || box.right > bounds.right) sampleNav.scrollLeft += box.left - bounds.left - 6;
  files.forEach(item => item.button.setAttribute('aria-pressed', String(item.index === index)));
  find('#closed strong').textContent = f.name;
  renderPhotos();
  find('#left').textContent = f.leftAlt || f.name;
  find('#right').textContent = f.rightAlt;
  find('.desk__stage figcaption').textContent = `${{f.name}} — ${{f.note}}`;
  range.hidden = find('.grip').hidden = !f.leftBody;
  if (f.leftBody) {{
    range.value = 34;
    range.setAttribute('aria-label', `${{f.name}}: ${{f.leftAlt}} or ${{f.rightAlt}}`);
    split();
  }}
}}

function openPreview(open) {{
  if (!open && document.activeElement === range) files[selected].button.focus();
  preview.hidden = !open;
  find('#closed').hidden = open;
  space.setAttribute('aria-expanded', String(open));
}}

function setCategory(cat) {{
  activeCat = cat;
  findAll('.cat-pill').forEach(btn => btn.setAttribute('aria-pressed', String(btn.dataset.cat === cat)));
}}

function filter() {{
  const query = search.value.trim().toLowerCase().replace(/^\\./, '');
  visible = files.filter(f => {{
    const ok = (activeCat === 'all' || f.cat === activeCat)
      && (!query || [f.name, f.types, f.note].join(' ').toLowerCase().includes(query));
    f.button.hidden = !ok;
    return ok;
  }});
  find('#count').textContent = visible.length;
  find('#empty').hidden = !!visible.length;
  space.disabled = !visible.length;
  if (visible.length && !visible.includes(files[selected])) select(visible[0].index, false);
  openPreview(!!visible.length);
  find('#closed').hidden = true;
}}

files.forEach(f => f.button.addEventListener('click', () => {{ select(f.index, true); openPreview(true); }}));
findAll('.cat-pill').forEach(b => b.addEventListener('click', () => {{ setCategory(b.dataset.cat); filter(); }}));
findAll('#frameSeg button').forEach(b => b.addEventListener('click', () => {{
  framing = b.dataset.framing;
  findAll('#frameSeg button').forEach(x => x.setAttribute('aria-pressed', String(x === b)));
  renderPhotos();
}}));
findAll('[data-jump]').forEach(link => link.addEventListener('click', e => {{
  const target = files.find(i => i.key === link.dataset.jump);
  if (!target) return;
  e.preventDefault();
  setCategory('all');
  search.value = '';
  filter();
  select(target.index, true);
  openPreview(true);
  find('#studio').scrollIntoView({{ behavior: 'smooth', block: 'start' }});
}}));
range.addEventListener('input', split);
space.addEventListener('click', () => openPreview(preview.hidden));
search.addEventListener('input', filter);

find('#fmtSearch').addEventListener('input', e => {{
  const q = e.target.value.trim().toLowerCase().replace(/^\\./, '');
  findAll('#fmtContainer .fmt-group').forEach(group => {{
    let shown = 0;
    group.querySelectorAll('.fmt-row').forEach(row => {{
      const ok = !q || row.dataset.search.includes(q);
      row.hidden = !ok;
      if (ok) shown++;
    }});
    group.hidden = shown === 0;
  }});
}});

document.addEventListener('keydown', e => {{
  if (['INPUT', 'TEXTAREA'].includes(e.target.tagName) || !visible.length || e.altKey || e.ctrlKey || e.metaKey) return;
  const r = find('#studio').getBoundingClientRect();
  const near = r.top < window.innerHeight * 0.85 && r.bottom > 100;
  if (!near) return;
  if (e.key === ' ' || e.key === 'Escape') {{
    e.preventDefault();
    if (!e.repeat) openPreview(e.key === ' ' && preview.hidden);
  }} else if (e.target !== range && ['ArrowDown', 'ArrowUp'].includes(e.key)) {{
    e.preventDefault();
    const next = visible.indexOf(files[selected]) + (e.key === 'ArrowDown' ? 1 : -1);
    const target = visible[(next + visible.length) % visible.length];
    select(target.index, true);
    target.button.focus();
  }}
}});

const COPY_MAP = {{
  install: 'git clone https://github.com/deathrashed/QuickView.git\\ncd QuickView\\n./install.sh\\n./bin/quickview docs/guides/plugins.md',
  plasma: 'kpackagetool6 -t Plasma/Applet -i "$PWD/resources/plasma"'
}};
findAll('[data-copy]').forEach(btn => btn.addEventListener('click', async () => {{
  try {{
    await navigator.clipboard.writeText(COPY_MAP[btn.dataset.copy] || '');
    btn.textContent = 'Copied';
    setTimeout(() => {{ btn.textContent = 'Copy'; }}, 1600);
  }} catch {{}}
}}));

const topNav = find('#topNav');
const darkSections = findAll('[data-nav-dark="true"]');
function syncNav() {{
  const overDark = darkSections.some(s => {{ const r = s.getBoundingClientRect(); return r.top <= 42 && r.bottom >= 42; }});
  topNav.classList.toggle('is-dark', overDark);
}}
window.addEventListener('scroll', syncNav, {{ passive: true }});
window.addEventListener('resize', syncNav, {{ passive: true }});
syncNav();

function fromLink(shouldScroll = false) {{
  const hash = location.hash.slice(1);
  setCategory('all');
  search.value = '';
  filter();
  const idx = files.findIndex(f => f.key === hash);
  select(idx >= 0 ? idx : 0, false);
  if (idx >= 0 && shouldScroll) {{
    requestAnimationFrame(() => find('#studio').scrollIntoView({{ behavior: 'auto', block: 'start' }}));
  }}
}}
window.addEventListener('hashchange', () => fromLink(true));
fromLink(Boolean(location.hash && files.some(f => f.key === location.hash.slice(1))));
</script>
</body>
</html>
"""
    (DOCS / "demo.html").write_text(page)
    print("Wrote docs/demo.html", len(page))


if __name__ == "__main__":
    build_linjal()
    build_editorial()
