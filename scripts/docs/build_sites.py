#!/usr/bin/env python3
"""Build standalone Quick View Linjal Workbench website into docs/demo.html."""
import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"

# 42 real offscreen Quick View samples spanning 95+ interactive views & modes.
# Format: (key, cat, cat_label, name, types, note, icon, [(view_label, filename), ...], default_split)
SAMPLES = [
    ("git-repo", "code", "Git & Code", "TrailKit (Git Repo)", "Git Repo Diff Blame History",
     "Inspect repository branch, stats, modified files with live inline diffs, commit graph, worktrees and parsed dependencies.",
     "code.png", [
         ("Overview", "demo-git-repo.png"),
         ("Changes & Diff", "demo-git-repo-changes.png"),
         ("Commit History", "demo-git-repo-history.png"),
         ("Dependencies", "demo-git-repo-deps.png"),
     ], False),
    ("script", "code", "Git & Code", "deploy.sh (Bash + Git)", "Bash Shell Script Git Blame",
     "Highlight scripts with Run Script in the header, inspect function Structure, view Git Changes/Blame/History and 80/120 line rulers.",
     "code.png", [
         ("Formatted", "demo-script.png"),
         ("Structure", "demo-script-structure.png"),
         ("Git Changes", "demo-script-changes.png"),
         ("Git Blame", "demo-script-blame.png"),
         ("Git History", "demo-script-history.png"),
     ], False),
    ("db", "code", "Data & Logs", "Survey.sqlite", "SQLite DB Schema ForeignKeys",
     "Browse paginated table rows (100 rows on page), inspect column indexes & DDL Schema, and visualize Foreign Key Relationships.",
     "code.png", [
         ("Data (145 rows)", "demo-db.png"),
         ("Schema", "demo-db-alt.png"),
         ("Relationships", "demo-db-rels.png"),
     ], False),
    ("csv", "code", "Data & Logs", "Metrics.csv", "CSV TSV Chart Histogram",
     "Inspect column types, value ranges and inline histograms, switch to live Bar/Line/Area/Heatmap/Box Plot charts, or inspect Source.",
     "code.png", [
         ("Table", "demo-csv.png"),
         ("Bar Chart", "demo-csv-chart.png"),
         ("Line Chart", "demo-csv-line.png"),
         ("Source", "demo-csv-alt.png"),
     ], False),
    ("log", "code", "Data & Logs", "Service.log", "LOG Errors Warnings Density",
     "Filter application logs by Errors, Warnings, Info or Debug with a colour-coded 32-bin Log Density bar and one-click error jumps.",
     "code.png", [
         ("All Levels", "demo-log.png"),
         ("Errors Only", "demo-log-errors.png"),
         ("Warnings Only", "demo-log-warnings.png"),
     ], False),
    ("video", "media", "Audio & Video", "TrailReel.mp4", "MP4 MKV WebM Storyboard",
     "Scrub video playback with frame stepping, inspect Streams with live Loudness & Scene cut detection, or browse a 3×3 Storyboard grid.",
     "media.png", [
         ("Play", "demo-video-play.png"),
         ("Streams & Loudness", "demo-video-streams.png"),
         ("Storyboard (3×3)", "demo-video-storyboard.png"),
     ], False),
    ("audio", "media", "Audio & Video", "SummitTheme.mp3", "MP3 FLAC OGG Loudness Tags",
     "Play audio with cover art, seekable waveform and temporary Cue Points + Clip, measure LUFS Loudness, inspect Spectrogram or Edit Tags.",
     "media.png", [
         ("Play & Cue Points", "demo-audio-play.png"),
         ("Streams & Loudness", "demo-audio-streams.png"),
         ("Spectrogram", "demo-audio-spectrogram.png"),
         ("Edit Tags", "demo-audio-tags.png"),
     ], False),
    ("photo", "images", "Images & 3D", "AlpineRidge.jpg", "JPG PNG WebP EXIF Histogram",
     "Inspect images with Print Size (300/240/150 PPI), HEX/RGB/HSL Palette swatches, RGB+Luma Histogram, EXIF camera metadata and Channels.",
     "images.png", [
         ("Image", "demo-photo.png"),
         ("Histogram", "demo-photo-hist.png"),
         ("EXIF", "demo-photo-exif.png"),
         ("Channels", "demo-photo-channels.png"),
     ], False),
    ("svg", "images", "Images & 3D", "trail-badge.svg", "SVG Vector Layers XML",
     "Preview vector artwork with Checkerboard transparency, inspect interactive SVG Layers (Copy Layer / Export Layers) or view highlighted XML.",
     "images.png", [
         ("Image", "demo-svg.png"),
         ("Layers", "demo-svg-layers.png"),
         ("Source", "demo-svg-source.png"),
     ], False),
    ("compare", "images", "Images & 3D", "Compare Two Images", "Split Slider Overlay Difference",
     "Select two images and press Space to compare them side-by-side with Split, Slider, Overlay and pixel Difference modes.",
     "images.png", [
         ("Split", "demo-compare-split.png"),
         ("Slider", "demo-compare-slider.png"),
         ("Overlay", "demo-compare-overlay.png"),
         ("Difference", "demo-compare-diff.png"),
     ], False),
    ("folder", "folders", "Folders & Maps", "Fieldwork (7 Views)", "Folder Sunburst Treemap Filmstrip",
     "Explore any folder across 7 layouts — Treemap, Radial & Linear Sunburst, Grid, Tree, List and Filmstrip — with Kind/Age/Type sidebar filters.",
     "folders.png", [
         ("Sunburst (Radial)", "demo-sunburst.png"),
         ("Sunburst (Linear)", "demo-sunburst-alt.png"),
         ("Treemap", "demo-folder.png"),
         ("Filmstrip", "demo-folder-filmstrip.png"),
         ("Grid", "demo-folder-grid.png"),
         ("Tree", "demo-folder-tree.png"),
         ("List", "demo-folder-alt.png"),
     ], False),
    ("md", "documents", "Docs & Cards", "TrailGuide.md", "Markdown Outline Tables",
     "Switch seamlessly between Formatted Markdown (alerts, tables, checklists), highlighted Source and an interactive collapsible Outline tree.",
     "documents.png", [
         ("Formatted", "demo-md.png"),
         ("Outline", "demo-md-outline.png"),
         ("Source", "demo-md-source.png"),
     ], False),
    ("env", "code", "Data & Logs", "App.env", "ENV Secrets Masked Groups",
     "Keep tokens, database URLs and webhook secrets masked by default, reveal a single selected key on demand, or jump to Source.",
     "code.png", [
         ("Masked", "demo-env.png"),
         ("Revealed Key", "demo-env-revealed.png"),
         ("Source", "demo-env-source.png"),
     ], False),
    ("binsample", "code", "Data & Logs", "snapshot.dat (Binary)", "Binary ByteSample Hex Text",
     "Inspect non-executable binary files with a 0–255 Byte Sample frequency histogram, ASCII vs Other breakdown, Hex dump and extracted Text.",
     "code.png", [
         ("Overview & Bytes", "demo-binsample.png"),
         ("Hex Dump", "demo-binsample-hex.png"),
         ("Extracted Text", "demo-binsample-text.png"),
     ], False),
    ("gitignore", "code", "Git & Code", ".gitignore", "GitIgnore Patterns Blame",
     "Inspect ignore rules vs exceptions, searchable Patterns outline and file-level Git Changes / Blame / History.",
     "code.png", [
         ("Formatted", "demo-gitignore.png"),
         ("Git Changes", "demo-gitignore-changes.png"),
     ], False),
    ("light", "code", "Git & Code", "Trail.patch (Themes)", "Light Dark Breeze FollowSystem",
     "Follow System adapts panels, syntax styles, chart greys and red/green patch tints to your desktop light or dark theme automatically.",
     "code.png", [
         ("Light Theme", "demo-light.png"),
         ("Dark Theme", "demo-light-alt.png"),
     ], True),
    ("orbit", "images", "Images & 3D", "Orbit.glb", "GLB glTF FBX 3MF OBJ STL",
     "Compare shaded lighting with wireframe geometry. In Quick View, drag to rotate the mesh and inspect material colours.",
     "images.png", [
         ("Lighting On", "demo-orbit.png"),
         ("Wireframe", "demo-orbit-alt.png"),
     ], True),
    ("ridge", "folders", "Folders & Maps", "Ridge.gpx", "GPX KML KMZ TCX",
     "Follow the elevation profile along the trail. The linked marker connects distance and altitude to a point on the offline route.",
     "folders.png", [
         ("Route", "demo-ridge.png"),
         ("Details", "demo-ridge-alt.png"),
     ], True),
    ("loading", "code", "Data & Logs", "Loading.har", "HAR Waterfall Network",
     "Spot overlapping requests and slowest durations in an offline waterfall. Query strings are omitted from the waterfall view.",
     "code.png", [
         ("Waterfall", "demo-loading.png"),
         ("Tree", "demo-loading-alt.png"),
     ], True),
    ("patch", "code", "Git & Code", "Trail.patch", "PATCH DIFF SideBySide",
     "Match removed lines on the left to their replacements on the right with synced line numbers and red/green row tints.",
     "code.png", [
         ("Changes", "demo-patch.png"),
         ("Source", "demo-patch-alt.png"),
     ], True),
    ("binary", "code", "Data & Logs", "runner.bin (ELF)", "ELF Binary RunProgram Hex",
     "Executable binaries open on an Overview page with permissions, ELF architecture and a guarded Run Program button — Hex is one tab away.",
     "code.png", [
         ("Overview", "demo-binary.png"),
         ("Hex", "demo-binary-alt.png"),
     ], False),
    ("html", "documents", "Docs & Cards", "Report.html", "HTML HTM Sandboxed",
     "Render local web pages with JavaScript disabled and network requests blocked, using the same header, tabs and sidebar as other docs.",
     "documents.png", [
         ("Rendered", "demo-html.png"),
         ("Source", "demo-html-alt.png"),
     ], True),
    ("notebook", "code", "Data & Logs", "Analysis.ipynb", "Jupyter IPYNB",
     "Read Markdown headings, shaded code cells and saved outputs without executing cells or loading remote embeds.",
     "code.png", [
         ("Notebook", "demo-notebook.png"),
     ], False),
    ("event", "documents", "Docs & Cards", "Summit.ics", "ICS iCalendar Card",
     "Read calendar invitations alongside a dated sidebar hero card with one-click Copy Event and Copy Location actions.",
     "documents.png", [
         ("Event", "demo-event.png"),
         ("Source", "demo-event-alt.png"),
     ], False),
    ("contact", "documents", "Docs & Cards", "Guide.vcf", "VCF vCard Contact",
     "Inspect contact details with a round-initials sidebar hero card and instant Copy Email or Write Email actions.",
     "documents.png", [
         ("Contact", "demo-contact.png"),
         ("Source", "demo-contact-alt.png"),
     ], False),
    ("mail", "documents", "Docs & Cards", "Dispatch.eml", "EML MBOX Headers",
     "Read email messages, inspect full RFC headers or save individual attachments locally without opening a mail client.",
     "documents.png", [
         ("Message", "demo-mail.png"),
         ("Headers", "demo-mail-alt.png"),
     ], False),
    ("font", "documents", "Docs & Cards", "Cantarell.otf", "OTF TTF WOFF2 VariableFont",
     "Type custom specimen text, inspect glyph counts and language coverage, and scrub variable font axes live.",
     "documents.png", [
         ("Weight 740", "demo-font.png"),
         ("Weight 200", "demo-font-alt.png"),
     ], True),
    ("walk", "media", "Audio & Video", "Walk.srt", "SRT VTT ASS SSA",
     "Read timed dialogue cleanly without formatting tags and scrub the timeline to jump to any cue.",
     "media.png", [
         ("Formatted", "demo-walk.png"),
         ("Source", "demo-walk-alt.png"),
     ], True),
    ("loop", "folders", "Folders & Maps", "Loop.geojson", "GeoJSON Map",
     "Trace named points, lines and polygons completely offline, then switch to the geometry and property tree.",
     "folders.png", [
         ("Map", "demo-loop.png"),
         ("Tree", "demo-loop-alt.png"),
     ], True),
    ("atlas", "images", "Images & 3D", "Atlas.sketch", "Sketch Procreate DWF",
     "Inspect embedded design artwork alongside page and layer records without launching the creative suite.",
     "images.png", [
         ("Preview", "demo-atlas.png"),
         ("Details", "demo-atlas-alt.png"),
     ], True),
    ("zip", "folders", "Folders & Maps", "Survey.zip", "ZIP RAR 7Z TAR",
     "Check compression savings, largest files and unusual expansion ratio warnings before extracting an archive.",
     "folders.png", [
         ("Tree", "demo-zip.png"),
     ], False),
    ("theme", "code", "Data & Logs", "Theme.json5", "JSON5 JSONC",
     "Expand typed configuration values in JSON files with comments, single quotes and trailing commas.",
     "code.png", [
         ("Tree", "demo-theme.png"),
         ("Source", "demo-theme-alt.png"),
     ], True),
    ("readings", "code", "Data & Logs", "Readings.jsonl", "JSONL NDJSON",
     "Expand individual newline-delimited sensor records into a structured tree while preserving raw Source.",
     "code.png", [
         ("Tree", "demo-readings-alt.png"),
         ("Source", "demo-readings.png"),
     ], True),
    ("crash", "code", "Data & Logs", "Report.ips", "IPS CRASH",
     "Locate the process, exception signal, termination reason and faulting thread stack frames immediately.",
     "code.png", [
         ("Details", "demo-crash.png"),
         ("Source", "demo-crash-alt.png"),
     ], True),
    ("journal", "documents", "Docs & Cards", "Journal.textpack", "TextPack TextBundle",
     "Read bundled Markdown field notes with tables and checklists while external resources stay unloaded.",
     "documents.png", [
         ("Preview", "demo-journal.png"),
         ("Source", "demo-journal-alt.png"),
     ], True),
    ("survey", "documents", "Docs & Cards", "Survey.rst", "RST reStructuredText",
     "Preview formatted reStructuredText with file inclusion and raw directives safely disabled.",
     "documents.png", [
         ("Preview", "demo-survey.png"),
         ("Source", "demo-survey-alt.png"),
     ], True),
    ("distance", "documents", "Docs & Cards", "Distance.tex", "TeX LaTeX",
     "Read LaTeX sections, prose and mathematical symbols cleanly without invoking a TeX compiler.",
     "documents.png", [
         ("Preview", "demo-distance.png"),
         ("Source", "demo-distance-alt.png"),
     ], True),
    ("scratchpad.py", "code", "Git & Code", "scratchpad.py", "Python EditInline",
     "Jump through functions in the symbol outline or switch straight into Edit Inline with Ctrl+S saving.",
     "code.png", [
         ("Formatted", "python.png"),
         ("Edit Inline", "inline.png"),
     ], True),
    ("complete.oga", "media", "Audio & Video", "complete.oga", "OGG FLAC WAV",
     "Compare audio playback controls and seekable waveform against an FFmpeg frequency spectrogram.",
     "media.png", [
         ("Spectrogram", "spectrum.png"),
         ("Play", "audio.png"),
     ], True),
    ("quickview.png", "images", "Images & 3D", "quickview.png", "PNG Alpha Palette",
     "Inspect image dimensions, alpha channel transparency, proportional colour palette swatches and zoom controls.",
     "images.png", [
         ("Image", "owl.png"),
     ], False),
    ("metadata.json", "code", "Data & Logs", "metadata.json", "JSON TOML",
     "Expand nested JSON objects into a typed tree, search keys, copy JSON paths or pinpoint syntax errors.",
     "code.png", [
         ("Tree", "json.png"),
     ], False),
    ("pdf", "documents", "Docs & Cards", "pigz.pdf", "PDF AI OCR",
     "Scroll multi-page PDF manuals with bookmarks, Page Grid, text extraction and optional Tesseract OCR.",
     "documents.png", [
         ("Pages", "pdf.png"),
     ], False),
]

TOTAL_SAMPLES = len(SAMPLES)
TOTAL_VIEWS = sum(len(s[7]) for s in SAMPLES)
MULTI_VIEW_COUNT = sum(1 for s in SAMPLES if len(s[7]) >= 2)

FORMAT_GROUPS = [
    ("Folders, Git Repositories & Archives", [
        ("Folder & Git Repository", "Overview, Changes, Blame, History, Worktrees, Dependencies · Grid, List, Tree, Treemap, Sunburst (Radial/Linear), Filmstrip", "Project stats, live working-tree diffs, commit graph, parsed pyproject/package dependencies, recursive folder totals, Kind/Age (12-week grid)/Type filters, SHA-256 duplicate finder, Copy Tree & Export Listing."),
        (".zip .rar .7z .tar .tgz .tbz .txz .gz .bz2 .xz", "Tree, Flat List", "Built-in ZIP/TAR readers, expansion-ratio warnings, top-5 largest files, Enter to preview members privately, Backspace to return."),
        (".jar .war .apk .aab .ipa", "Tree, Flat List", "Browse package entries and preview bundled resources safely."),
        (".iso .dmg .img .vhd .vhdx .vdi .vmdk .qcow2", "Tree, Flat List", "Browse disk image contents without mounting when archive tools are installed."),
        (".deb .rpm .AppImage .flatpak .app", "Package Details / Contents", "Inspect package metadata, Type 2 AppImage icons/contents (unsquashfs) and Apple .app bundles."),
    ]),
    ("Code, Git History, Notes & Web Pages", [
        (".py .js .ts .rs .go .sh .bash .c .cpp .java .kt .sql .rb .php .lua …", "Formatted, Structure, Changes (Diff / Blame / History), Edit Inline", "Pygments or Shiki (VS Code themes), light-theme auto-switch, symbol Structure tree, Longest Symbols bars, 80/120 line gauge, Code/Comments/Blank bar, Run Script & Ctrl+S inline editing."),
        (".md .markdown .textpack .textbundle .canvas .mermaid", "Formatted, Outline, Source, Graph", "Tables, GitHub alerts, checklists, local images, collapsible heading Outline, Longest Sections bars, Obsidian Canvas & optional Mermaid/KaTeX."),
        (".gitignore .env .ini .cfg .toml .xml .desktop .service", "Formatted, Changes / Masked / Revealed / Source", "Git Ignore pattern breakdown & Blame/History; masked .env secret tables with Search Keys, Groups bars and single-key Reveal toggle."),
        (".log", "All / Errors / Warnings / Info / Debug", "32-bin colour-coded Log Density bar, clickable severity filter pills, byte-range paging and Next/Previous Error jump."),
        (".html .htm", "Rendered, Source", "Qt WebEngine render with JavaScript & plugins disabled and network blocked, sharing the standard header, tabs & sidebar."),
        (".diff .patch .rst .tex .crash .ips", "Changes / Preview / Details, Source", "Side-by-side unified diff with red/green row tints in light & dark themes, Docutils RST, LaTeX math and Apple IPS crash threads."),
    ]),
    ("Tables, Charts & Databases", [
        (".csv .tsv .tab .psv", "Table, Chart (Bars / Area / Line / Heatmap / Histogram / Box Plot / Scatter), Source", "Column type chips, min/max ranges, inline distribution histograms & sparklines, interactive multi-style column charts, row filtering & JSON export."),
        (".sqlite .sqlite3 .db .db3 .parquet", "Data (100 rows/page), Schema, Relationships (Foreign Keys)", "Read-only SQLite snapshot (up to 64 MiB, 200 tables) with Index Coverage bar, table switcher, Primary/Foreign Key badges and visual Foreign Key Relationships graph."),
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
        (".eml .mbox .ics .vcf .vcard", "Message / Event / Contact, Headers, Source", "Type-specific sidebar hero cards (dated tile for events, round initials for contacts) with Copy Email / Write Email / Copy Location actions."),
    ]),
    ("Images, Vector Layers, 3D & Comparisons", [
        (".png .jpg .webp .avif .gif .ico .tif .bmp .qoi", "Image, Histogram, EXIF, Channels", "Zoom, Checkerboard, Print Size (300/240/150 PPI Metric/Imperial), HEX/RGB/HSL Palette + Pick eyedropper, RGB+Luma Histogram, EXIF camera data & RGBA Channels."),
        (".svg", "Image, Layers, Source", "Interactive multi-layer element tree (Fill/Stroke/Opacity), Copy Layer, Copy Artwork, Export Layers, Copy ViewBox & highlighted XML."),
        ("Compare Two Selections", "Split, Slider, Overlay, Difference", "Select two images, text/JSON files, PDFs, media clips or folders and press Space to inspect differences inline."),
        (".arw .cr2 .cr3 .dng .nef .orf .raf .rw2 .x3f", "Developed / Embedded, EXIF", "Compare RAW photo renderings against embedded camera previews."),
        (".psd .psb .kra .ora .sketch .procreate .dwf .dwg", "Composite / Package Details", "Flattened artwork, Sketch page/layer counts, Procreate layer opacity records, DWF sheets & optional ArtCraft readers."),
        (".glb .gltf .obj .stl .fbx .3mf", "Interactive 3D Mesh (Shaded / Wireframe)", "Drag to rotate, scroll to zoom, toggle Wireframe / Materials & studio lighting (up to 4,000 triangles via Assimp)."),
        (".otf .ttf .ttc .woff .woff2 .gpl .pal .ggr", "Specimen, Characters, Axes", "Custom sample text, glyph counts, Fontconfig languages, live variable font axis sliders, GIMP/JASC palettes."),
    ]),
    ("Video, Audio, Subtitles & Binaries", [
        (".mp4 .mkv .webm .mov .avi .m4v", "Play, Streams (Loudness & Scenes), Storyboard (3×3), Transcript", "Frame stepping, seek bar, loop/speed/mute, Artwork selector, LUFS Loudness & Scene cut detection, 3×3 Storyboard grid, Save Frame & 1–15s GIF export."),
        (".flac .mp3 .ogg .oga .wav .opus .aac .m4a", "Play (Waveform & Cue Points), Streams (Loudness), Spectrogram, Edit Tags", "Seekable waveform with temporary Cue Points & Clip scissor, live LUFS Loudness & True Peak, log-scale Spectrogram and Edit Tags modal dialog."),
        (".srt .vtt .ass .ssa", "Formatted, Source", "Scrubbable cue timeline for up to 5,000 subtitle entries alongside raw timing markup."),
        ("ELF Executables & Non-Executable Binaries", "Overview, Hex, Text, Byte Sample", "Executables show permissions, ELF arch & guarded Run Program; raw binaries add a 0–255 Byte Sample frequency histogram, ASCII vs Other bar & extracted Text."),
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
    ("Multi-View Depth & Interactions", [
        "Git Repository views (Overview, Changes + inline Diff, Commit History, Worktrees, Dependencies) plus file-level Changes / Blame / History on tracked code and .gitignore files.",
        "CSV Column Charts (Bars, Area, Line, Heatmap, Histogram, Box Plot, Scatter), SQLite Foreign Key Relationships graphs & Index Coverage, and 32-bin Log Density bars with Errors/Warnings filters.",
        "Video 3×3 Storyboards, Artwork selector, LUFS Loudness & Scene cut detection; Audio Cue Points + Clip, live Loudness, log-scale Spectrogram and Edit Tags modal dialog.",
        "SVG interactive Layers tree, Image Histogram / EXIF / Channels / Print Size / HEX-RGB-HSL Palette, Binary 0–255 Byte Sample histograms, and Compare Two Selections (Split / Slider / Overlay / Difference).",
    ]),
    ("UI & Accessibility Polish", [
        "Tab leaves tables in one press and moves top-to-bottom across every control with clear focus outlines.",
        "Light themes automatically switch default syntax styles, tint patch diffs red/green, brighten chart greys, make log-level buttons readable, and align Follow System with your desktop accent.",
        "Narrow windows give space to the preview first and let the sidebar button swap between preview and sidebar.",
        "Rendered HTML, books, text-only slides and GIFs share the standard header, tabs and sidebar; .ico files decode their largest frame; damaged files hide unavailable actions.",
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


def samples_json(prefix="../resources/"):
    data = []
    for (key, cat, cat_label, name, types, note, icon, views, default_split) in SAMPLES:
        data.append({
            "key": key,
            "cat": cat,
            "catLabel": cat_label,
            "name": name,
            "types": types,
            "note": note,
            "icon": f"{prefix}icons/peek/{icon}",
            "defaultSplit": default_split,
            "views": [
                {
                    "label": v_label,
                    "body": f"{prefix}documentation/screenshots/body/{v_file}",
                    "full": f"{prefix}documentation/screenshots/{v_file}",
                }
                for v_label, v_file in views
            ],
        })
    return json.dumps(data).replace("</", "<\\/")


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
    data_json = samples_json("../resources/")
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
<meta name="description" content="Quick View for Linux — {TOTAL_SAMPLES} sandboxed file samples across {TOTAL_VIEWS} real interactive views (Git, SQLite, CSV charts, Logs, Video Storyboards, Audio Cue Points & Loudness, SVG Layers, Photo EXIF/Histogram, Binary Byte Samples and more).">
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
  --brand: #febb02;
  --brand-soft: #febb021c;
  --brand-line: #febb0266;
  --accent: #2476d6;
  --selected: #473c1f;
  --focus-ring: #febb02;
  --blue-mid: #febb02;
  --guide: #fe9702;
  --amber: #ffb224;
  --success: #febb02;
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
.app.dock-collapsed {{ --dock-h: 28px; }}
.app.dock-collapsed .dock {{ grid-template-rows: 28px; }}
.app.dock-collapsed .dock__bar {{ border-bottom: 0; }}
.app.dock-collapsed .dock__panel {{ display: none !important; }}
.app.dock-collapsed .dock__toggle svg {{ transform: rotate(180deg); }}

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
  font-size: 12px; color: var(--text); max-width: 360px;
}}
.doc-title__name {{ font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
.doc-title__mode {{ font-family: var(--font-mono); font-size: 11px; color: var(--brand); white-space: nowrap; }}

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

/* Center Stage — directly displays the preview content */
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
  min-height: 32px; padding: 3px 10px;
  background: rgba(33, 33, 35, 0.94); border-bottom: 1px solid var(--border);
  font-size: 11px; color: var(--text-muted); flex: none; flex-wrap: wrap;
}}
.stage-toolbar__left, .stage-toolbar__right {{ display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }}
.seg {{
  display: inline-flex; align-items: center; flex-wrap: wrap;
  background: var(--surface-sunken); border: 1px solid var(--border);
  border-radius: var(--radius-sm); padding: 1px; gap: 1px;
}}
.seg button {{
  height: 21px; padding: 0 8px; border: 0; border-radius: 3px;
  background: transparent; color: var(--text-muted); font-size: 11px; font-weight: 500;
  transition: background var(--dur-fast) ease, color var(--dur-fast) ease;
}}
.seg button:hover {{ color: var(--text); }}
.seg button[aria-pressed="true"] {{ background: var(--control-on); color: var(--text); }}
.seg--views button[aria-pressed="true"] {{ background: var(--brand-soft); color: var(--brand); box-shadow: inset 0 0 0 1px var(--brand-line); }}
.split-toggle {{
  height: 23px; padding: 0 9px; border-radius: var(--radius-sm);
  background: var(--surface-sunken); border: 1px solid var(--border-strong);
  color: var(--text-muted-lit); font-size: 11px; font-weight: 600;
}}
.split-toggle:hover {{ color: var(--text); border-color: var(--control-line); }}
.split-toggle[aria-pressed="true"] {{ background: var(--brand); color: #0e0e0f; border-color: var(--brand); }}
.chip {{
  display: inline-flex; align-items: center; gap: 5px; height: 21px; padding: 0 7px;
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
  max-height: calc(100dvh - var(--row-h) - var(--dock-h) - var(--status-h) - 64px);
  object-fit: contain; pointer-events: none; user-select: none;
}}
.pane img + img {{
  position: absolute; inset: 0; width: 100%; height: 100%;
  clip-path: inset(0 calc(100% - var(--split, 38%)) 0 0);
}}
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
  box-shadow: 0 0 10px rgba(254, 187, 2, 0.55);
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

/* Grid Mode (All samples) */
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
.grid-tile__tag {{ font-family: var(--font-mono); font-size: 10px; color: var(--brand); flex: none; }}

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
.fmt-ext {{ font-family: var(--font-mono); font-size: 11px; color: var(--text); width: 26%; }}
.fmt-views {{ font-size: 11px; color: var(--brand); font-weight: 500; width: 26%; }}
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
.prop-row {{ display: grid; grid-template-columns: 74px minmax(0, 1fr); align-items: center; gap: 8px; min-height: 24px; }}
.prop-label {{ font-size: 11px; color: var(--text-muted); }}
.prop-val {{
  font-size: 12px; color: var(--text); background: var(--surface-sunken);
  border: 1px solid var(--border); border-radius: var(--radius-xs);
  padding: 3px 7px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}}
.prop-val--mono {{ font-family: var(--font-mono); font-size: 11px; }}
.prop-note {{ margin: 0; font-size: 12px; line-height: 1.45; color: var(--text-muted-lit); }}
.view-pills {{ display: flex; flex-wrap: wrap; gap: 4px; }}
.view-pill {{
  height: 23px; padding: 0 8px; border-radius: var(--radius-xs);
  background: var(--surface-sunken); border: 1px solid var(--border);
  color: var(--text-muted-lit); font-size: 11px; font-weight: 500;
}}
.view-pill:hover {{ border-color: var(--control-line); color: var(--text); }}
.view-pill[aria-pressed="true"] {{ background: var(--brand-soft); border-color: var(--brand-line); color: var(--brand); font-weight: 600; }}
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
.dock__right {{ display: flex; align-items: center; gap: 8px; }}
.dock__hint {{ font-family: var(--font-mono); font-size: 10px; color: var(--text-faint); white-space: nowrap; }}
.dock__toggle {{
  display: inline-flex; align-items: center; gap: 4px; height: 20px; padding: 0 7px;
  border-radius: var(--radius-xs); background: var(--surface-sunken); border: 1px solid var(--border);
  color: var(--text-muted); font-size: 10px; font-weight: 600;
}}
.dock__toggle:hover {{ color: var(--brand); border-color: var(--brand-line); }}
.dock__toggle svg {{ transition: transform var(--dur-fast) ease; }}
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
  flex: none; width: 156px; display: flex; flex-direction: column; padding: 0;
  border-radius: var(--radius-sm); background: var(--surface-sunken); border: 1px solid var(--border);
  overflow: hidden; text-align: left;
}}
.thumb:hover {{ border-color: var(--control-line); }}
.thumb[aria-pressed="true"] {{ border-color: var(--brand); box-shadow: 0 0 0 1px var(--brand-line); }}
.thumb__img {{ height: 86px; background: #141416; overflow: hidden; position: relative; }}
.thumb__img img {{ width: 100%; height: 100%; object-fit: cover; object-position: top left; }}
.thumb__count {{
  position: absolute; top: 4px; right: 4px; padding: 1px 5px; border-radius: var(--radius-xs);
  background: rgba(14, 14, 16, 0.85); border: 1px solid var(--brand-line);
  color: var(--brand); font-family: var(--font-mono); font-size: 9px; font-weight: 600;
}}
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
.status-btn {{ border: 0; background: transparent; padding: 0; font-size: 11px; color: var(--text-muted-lit); }}
.status-btn:hover {{ color: var(--brand); }}

@media (max-width: 980px) {{
  .app {{ display: flex; flex-direction: column; height: auto; min-height: 100dvh; overflow: visible; }}
  .topbar {{ position: relative; height: auto; min-height: 40px; flex-wrap: wrap; padding: 6px 10px; row-gap: 6px; }}
  .topbar__left {{ flex-wrap: wrap; }}
  .topbar__center, .topbar__left [data-hide-mobile], .dock__hint {{ display: none; }}
  .workspace {{ display: flex; flex-direction: column; overflow: visible; }}
  .stage-toolbar {{ height: auto; min-height: 30px; padding: 5px 10px; }}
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
      <button type="button" class="tb-btn" data-view="grid" aria-pressed="false">All {TOTAL_SAMPLES}</button>
      <button type="button" class="tb-btn" data-view="formats" aria-pressed="false">Formats</button>
      <button type="button" class="tb-btn" data-view="features" aria-pressed="false" data-hide-mobile="1">Features</button>
      <button type="button" class="tb-btn" data-view="sandbox" aria-pressed="false" data-hide-mobile="1">Sandboxing</button>
      <button type="button" class="tb-btn" data-view="install" aria-pressed="false">Install</button>
      <button type="button" class="tb-btn" data-view="changelog" aria-pressed="false" data-hide-mobile="1">Changelog</button>
    </div>

    <div class="topbar__center">
      <div class="doc-title" aria-live="polite">
        <span class="doc-title__name" id="topFileName">TrailKit (Git Repo)</span>
        <span class="doc-title__mode" id="topFileMode">Overview</span>
      </div>
    </div>

    <div class="topbar__right">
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
        <button type="button" class="rail-btn" data-view="grid" aria-pressed="false" title="All {TOTAL_SAMPLES} samples grid">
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
      <!-- Stage Toolbar (multi-view tabs + Split Compare + Framing toggle) -->
      <div class="stage-toolbar" id="stageToolbar">
        <div class="stage-toolbar__left">
          <div class="seg seg--views" role="group" aria-label="Sample views" id="viewTabs"></div>
          <button type="button" class="split-toggle" id="splitToggle" aria-pressed="false" title="Compare two views side-by-side">Split Compare</button>
          <div class="seg" role="group" aria-label="Capture framing" id="frameSeg">
            <button type="button" data-framing="body" aria-pressed="true" title="Show pure preview content directly">Preview Content</button>
            <button type="button" data-framing="full" aria-pressed="false" title="Include Quick View sidebar and header">With Sidebar</button>
          </div>
        </div>
        <div class="stage-toolbar__right">
          <span class="chip chip--brand" id="stageCat">Git &amp; Code</span>
          <span class="chip" id="stageSplit">4 views</span>
          <span class="chip" id="stageIndex">01 / {TOTAL_SAMPLES}</span>
        </div>
      </div>

      <!-- VIEW 1: DIRECT PREVIEW CANVAS -->
      <div class="artboard-area" id="artboardArea">
        <div class="pane" id="pane">
          <div id="photos"></div>
          <input type="range" id="paneRange" min="0" max="100" value="40" aria-label="Compare views">
          <span class="grip" id="grip" aria-hidden="true"></span>
        </div>
        <div id="closed" hidden>
          <img src="../resources/icons/quickview.png" alt="">
          <strong id="closedName">TrailKit (Git Repo)</strong>
          <p>Preview hidden. Press <kbd>Space</kbd> or click Space in the top bar to reopen.</p>
          <button type="button" class="act-btn act-btn--primary" id="reopenBtn">Open Preview</button>
        </div>
      </div>

      <!-- VIEW 2: ALL SAMPLES GRID -->
      <div class="grid-board" id="view-grid" hidden aria-label="All {TOTAL_SAMPLES} sample previews"></div>

      <!-- VIEW 3: SEARCHABLE FORMAT ENCYCLOPEDIA -->
      <div class="doc-view" id="view-formats" hidden>
        <div class="doc-inner">
          <div class="doc-head">
            <div>
              <h1>Supported Formats &amp; Views</h1>
              <p>Complete format reference for Quick View on Linux — covering Git repositories, code blame/structure, databases, charts, logs, video storyboards, audio cue points/loudness/tags, SVG layers, EXIF/histograms, 3D and binaries.</p>
            </div>
            <div class="doc-search">
              <svg class="ico ico--sm" viewBox="0 0 24 24"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
              <input type="search" id="fmtSearch" placeholder="Filter extensions (.sqlite, .mp4, .svg, git…)" aria-label="Filter formats">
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
              <h1>Features, Views &amp; Shortcuts</h1>
              <p>Multi-tab inspectors, Git blame &amp; history, CSV charts, SQLite foreign key graphs, audio cue points &amp; loudness, video storyboards, inline editing and keyboard workflow.</p>
            </div>
            <button type="button" class="act-btn act-btn--primary" data-view="preview">Back to Preview</button>
          </div>
          <div class="doc-grid">
            <div class="doc-card">
              <h3>Git, Code &amp; Logs</h3>
              <p>Preview Git repositories (Overview, Changes + inline diff, Commit History, Worktrees, Dependencies), file-level Changes / Blame / History on tracked files, bash Run Script &amp; Structure trees, and 32-bin Log Density bars with Errors/Warnings filter pills.</p>
            </div>
            <div class="doc-card">
              <h3>Databases, CSV Charts &amp; .env</h3>
              <p>Inspect SQLite Data (100 rows/page), Index Coverage, DDL Schema and visual Foreign Key Relationships graphs. Turn CSV tables into live Bar, Line, Area, Heatmap, Histogram or Box Plot charts, and keep .env secrets masked until revealed one key at a time.</p>
            </div>
            <div class="doc-card">
              <h3>Video, Audio, Vector &amp; Photo Tools</h3>
              <p>Browse 3×3 Video Storyboards, Artwork, Scene Cuts and LUFS Loudness. Drop temporary Cue Points on Audio waveforms, clip segments, inspect Spectrograms or open Edit Tags. Inspect Photo Histograms, EXIF, Channels, Print Size, Palettes and SVG Layers.</p>
            </div>
            <div class="doc-card">
              <h3>Compare Selections, Inline Edit &amp; Scratchpad</h3>
              <p>Select two items and press Space for Split / Slider / Overlay / Difference image comparisons, side-by-side diffs or folder diffs. Edit code inline with Ctrl+S, or press Ctrl+N / use the KDE Plasma 6 widget for an auto-saved Scratchpad.</p>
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
        <button type="button" class="panel-tab" role="tab" data-insp-tab="files" aria-selected="false">Samples (<span id="inspFileCount">{TOTAL_SAMPLES}</span>)</button>
      </div>

      <div class="inspector__body" id="inspProps">
        <details class="prop-sec" open>
          <summary>Selection</summary>
          <div class="prop-sec__content">
            <div class="prop-row"><span class="prop-label">Sample</span><span class="prop-val prop-val--mono" id="propName">TrailKit (Git Repo)</span></div>
            <div class="prop-row"><span class="prop-label">Group</span><span class="prop-val" id="propCat">Git &amp; Code</span></div>
            <div class="prop-row"><span class="prop-label">Active View</span><span class="prop-val prop-val--mono" id="propViews">Overview</span></div>
          </div>
        </details>

        <details class="prop-sec" open id="viewsSec">
          <summary><span>Views &amp; Interactions (<span id="propViewCount">4</span>)</span></summary>
          <div class="prop-sec__content">
            <div class="view-pills" id="inspViewPills"></div>
          </div>
        </details>

        <details class="prop-sec" open id="compareSec">
          <summary>Split Comparison</summary>
          <div class="prop-sec__content">
            <div class="scrubber-row">
              <input type="range" id="inspRange" min="0" max="100" value="40" aria-label="Split percentage">
              <span class="scrubber-pct" id="inspPct">40%</span>
            </div>
            <div class="action-grid">
              <button type="button" class="act-btn" id="inspSplitBtn">Enable Split</button>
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
        <button type="button" class="dock__tab" role="tab" data-dock="filmstrip" aria-selected="true">Filmstrip · {TOTAL_SAMPLES} Samples ({TOTAL_VIEWS} Views)</button>
        <button type="button" class="dock__tab" role="tab" data-dock="managers" aria-selected="false">File Managers · 8</button>
        <button type="button" class="dock__tab" role="tab" data-dock="sandbox" aria-selected="false">Sandboxing</button>
      </div>
      <div class="dock__right">
        <span class="dock__hint">↑ ↓ Browse · 1-7 Switch View · Space Toggle · Drag Split</span>
        <button type="button" class="dock__toggle" id="dockToggle" aria-expanded="true" title="Collapse or expand bottom bar">
          <svg class="ico ico--sm" viewBox="0 0 24 24"><polyline points="6 9 12 15 18 9"/></svg>
          <span id="dockToggleLabel">Hide</span>
        </button>
      </div>
    </div>

    <div class="dock__panel" id="dock-filmstrip">
      <div class="filmstrip-layout">
        <div class="filmstrip-ctrl">
          <div class="search-box">
            <svg class="ico ico--sm" viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
            <input type="search" id="filter" placeholder="Filter {TOTAL_SAMPLES} files (git, sql, csv, mp4…)" aria-label="Filter files or formats">
          </div>
          <div class="cat-grid" role="group" aria-label="Filter by category">
            <button type="button" class="cat-chip" data-cat="all" aria-pressed="true">All</button>
            <button type="button" class="cat-chip" data-cat="code" aria-pressed="false">Git / Data</button>
            <button type="button" class="cat-chip" data-cat="media" aria-pressed="false">Video / Audio</button>
            <button type="button" class="cat-chip" data-cat="images" aria-pressed="false">Images / 3D</button>
            <button type="button" class="cat-chip" data-cat="folders" aria-pressed="false">Folders</button>
            <button type="button" class="cat-chip" data-cat="documents" aria-pressed="false">Docs / Cards</button>
          </div>
          <div class="filmstrip-meta">
            <span>Visible captures</span>
            <strong id="count">{TOTAL_SAMPLES} / {TOTAL_SAMPLES}</strong>
          </div>
        </div>
        <div class="filmstrip-track-wrap">
          <div class="ruler" aria-hidden="true">
            <span class="ruler__mark"><span class="ruler__dot"></span>SAMPLES</span>
            <span>01</span><span>08</span><span>16</span><span>24</span><span>32</span><span>{TOTAL_SAMPLES}</span>
            <span>{TOTAL_VIEWS} REAL OFFSCREEN QT VIEWS · MULTI-TAB &amp; SPLIT COMPARE</span>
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
      <span><span class="status-dot" aria-hidden="true"></span>Quick View for Linux · {TOTAL_VIEWS} live views · Bubblewrap isolated</span>
      <span id="statusFile">TrailKit (Git Repo)</span>
    </div>
    <div class="statusbar__right">
      <button type="button" class="status-btn" data-view="formats">All Formats</button>
      <button type="button" class="status-btn" data-view="features">Shortcuts</button>
      <button type="button" class="status-btn" data-view="sandbox">Sandboxing</button>
      <button type="button" class="status-btn" data-view="changelog">Changelog · GPL-3.0</button>
    </div>
  </footer>
</div>

<script>
const SAMPLE_DATA = {data_json};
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
const viewTabs = $('#viewTabs');
const inspViewPills = $('#inspViewPills');
const splitToggle = $('#splitToggle');

const files = SAMPLE_DATA.map((d, index) => {{
  const num = String(index + 1).padStart(2, '0');
  const vCount = d.views.length;
  const badge = vCount > 1 ? `<span class="thumb__count">${{vCount}} views</span>` : '';
  const thumb = document.createElement('button');
  thumb.type = 'button';
  thumb.className = 'thumb';
  thumb.setAttribute('role', 'option');
  thumb.innerHTML = `<div class="thumb__img"><img loading="lazy" src="${{d.views[0].body}}" alt="${{d.name}}">${{badge}}</div>
    <div class="thumb__bar"><span class="thumb__name">${{d.name}}</span><span class="thumb__idx">${{num}}</span></div>`;
  filmstripTrack.append(thumb);

  const treeBtn = document.createElement('button');
  treeBtn.type = 'button';
  treeBtn.className = 'tree-item';
  treeBtn.innerHTML = `<span class="tree-item__left"><img src="${{d.icon}}" alt=""><span class="tree-item__name">${{d.name}}</span></span>
    <span class="tree-item__ext">${{vCount > 1 ? vCount + ' views' : d.views[0].label}}</span>`;
  fileTree.append(treeBtn);

  const gridTile = document.createElement('button');
  gridTile.type = 'button';
  gridTile.className = 'grid-tile';
  gridTile.innerHTML = `<div class="grid-tile__img"><img loading="lazy" src="${{d.views[0].body}}" alt="${{d.name}}"></div>
    <div class="grid-tile__foot"><span class="grid-tile__name">${{d.name}}</span><span class="grid-tile__tag">${{vCount > 1 ? vCount + ' views' : d.views[0].label}}</span></div>`;
  gridBoard.append(gridTile);

  return {{ ...d, index, num, thumb, treeBtn, gridTile }};
}});

let selected = 0;
let activeViewIdx = 0;
let splitEnabled = false;
let activeCat = 'all';
let visible = files;
let framing = 'body';
let activePage = 'preview';
let previewOpen = true;

function makeImg(src, alt) {{
  const img = document.createElement('img');
  img.src = src;
  img.alt = alt;
  return img;
}}

function comparePairIndices(f) {{
  if (f.views.length < 2) return [0, 0];
  const rightIdx = activeViewIdx;
  const leftIdx = activeViewIdx === 0 ? 1 : 0;
  return [rightIdx, leftIdx];
}}

function setSplit(val) {{
  const pct = Math.max(0, Math.min(100, Number(val)));
  paneRange.value = pct;
  inspRange.value = pct;
  pane.style.setProperty('--split', pct + '%');
  $('#inspPct').textContent = pct + '%';
  const f = files[selected];
  if (splitEnabled && f.views.length >= 2) {{
    const [rIdx, lIdx] = comparePairIndices(f);
    $('#stageSplit').textContent = `${{f.views[lIdx].label}} ${{pct}}% · ${{f.views[rIdx].label}}`;
    paneRange.setAttribute('aria-valuetext', `${{pct}}% ${{f.views[lIdx].label}}, ${{100 - pct}}% ${{f.views[rIdx].label}}`);
  }} else {{
    $('#stageSplit').textContent = f.views.length > 1 ? `${{f.views.length}} views` : 'Single view';
  }}
}}

function renderPhotos() {{
  const f = files[selected];
  const hasMulti = f.views.length >= 2;
  const useSplit = splitEnabled && hasMulti;
  const [rIdx, lIdx] = comparePairIndices(f);
  const vRight = f.views[rIdx];
  const vLeft = f.views[lIdx];
  const rightSrc = framing === 'body' ? vRight.body : vRight.full;
  const leftSrc = framing === 'body' ? vLeft.body : vLeft.full;

  const els = useSplit ? [makeImg(rightSrc, vRight.label), makeImg(leftSrc, vLeft.label)] : [makeImg(rightSrc, vRight.label)];
  $('#photos').replaceChildren(...els);
  paneRange.hidden = grip.hidden = !useSplit;
  splitToggle.hidden = !hasMulti;
  splitToggle.setAttribute('aria-pressed', String(useSplit));
  $('#compareSec').hidden = !hasMulti;
  $('#inspSplitBtn').textContent = useSplit ? 'Exit Split' : 'Split Compare';

  const modeTitle = useSplit ? `${{vLeft.label}} / ${{vRight.label}}` : vRight.label;
  $('#topFileMode').textContent = modeTitle;
  $('#propViews').textContent = modeTitle;
  $('#statusFile').textContent = `${{f.name}} — ${{modeTitle}}`;
  setSplit(paneRange.value);
}}

function renderViewButtons() {{
  const f = files[selected];
  $('#propViewCount').textContent = f.views.length;
  const makeBtns = (cls) => f.views.map((v, i) => {{
    const b = document.createElement('button');
    b.type = 'button';
    if (cls) b.className = cls;
    b.textContent = v.label;
    b.setAttribute('aria-pressed', String(i === activeViewIdx));
    b.addEventListener('click', () => {{
      activeViewIdx = i;
      renderViewButtons();
      renderPhotos();
    }});
    return b;
  }});
  viewTabs.replaceChildren(...makeBtns(''));
  inspViewPills.replaceChildren(...makeBtns('view-pill'));
}}

function setFraming(mode) {{
  framing = mode;
  $$('#frameSeg button').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.framing === mode)));
  renderPhotos();
}}

function setPage(view) {{
  activePage = view;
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

const appShell = $('.app');
const dockToggle = $('#dockToggle');
function setDockCollapsed(collapsed) {{
  appShell.classList.toggle('dock-collapsed', collapsed);
  dockToggle.setAttribute('aria-expanded', String(!collapsed));
  $('#dockToggleLabel').textContent = collapsed ? 'Show' : 'Hide';
}}
dockToggle.addEventListener('click', () => setDockCollapsed(!appShell.classList.contains('dock-collapsed')));

function setDock(tab) {{
  if (appShell.classList.contains('dock-collapsed')) setDockCollapsed(false);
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
  if (open && activePage !== 'preview') setPage('preview');
  pane.hidden = !open;
  $('#closed').hidden = open;
  $('#topSpace').setAttribute('aria-expanded', String(open));
}}

function select(index, updateHash = true) {{
  selected = index;
  activeViewIdx = 0;
  const f = files[index];
  splitEnabled = Boolean(f.defaultSplit && f.views.length >= 2);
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

  $('#topFileName').textContent = f.name;
  $('#stageCat').textContent = f.catLabel;
  $('#stageIndex').textContent = `${{f.num}} / ${{files.length}}`;
  $('#propName').textContent = f.name;
  $('#propCat').textContent = f.catLabel;
  $('#propNote').textContent = f.note;
  $('#closedName').textContent = f.name;

  $('#propTags').replaceChildren(...(f.types ? f.types.split(' ').map(t => {{
    const s = document.createElement('span');
    s.className = 'tag';
    s.textContent = t;
    return s;
  }}) : []));

  paneRange.value = 40;
  inspRange.value = 40;
  renderViewButtons();
  renderPhotos();
}}

function filter() {{
  const q = search.value.trim().toLowerCase().replace(/^\\./, '');
  visible = files.filter(f => {{
    const viewLabels = f.views.map(v => v.label).join(' ');
    const ok = (activeCat === 'all' || f.cat === activeCat)
      && (!q || [f.name, f.types, f.note, f.catLabel, viewLabels].join(' ').toLowerCase().includes(q));
    f.thumb.hidden = f.treeBtn.hidden = f.gridTile.hidden = !ok;
    return ok;
  }});
  $('#count').textContent = `${{visible.length}} / ${{files.length}}`;
  $('#inspFileCount').textContent = visible.length;
  if (visible.length && !visible.includes(files[selected])) select(visible[0].index, false);
}}

files.forEach(f => {{
  f.thumb.addEventListener('click', () => {{ select(f.index, true); setPage('preview'); openPreview(true); }});
  f.treeBtn.addEventListener('click', () => {{ select(f.index, true); setPage('preview'); openPreview(true); }});
  f.gridTile.addEventListener('click', () => {{ select(f.index, true); setPage('preview'); openPreview(true); }});
}});

paneRange.addEventListener('input', e => setSplit(e.target.value));
inspRange.addEventListener('input', e => {{
  if (!splitEnabled && files[selected].views.length >= 2) {{ splitEnabled = true; renderPhotos(); }}
  setSplit(e.target.value);
}});
splitToggle.addEventListener('click', () => {{ splitEnabled = !splitEnabled; renderPhotos(); }});
$('#inspSplitBtn').addEventListener('click', () => {{ splitEnabled = !splitEnabled; renderPhotos(); }});
$$('[data-set-split]').forEach(b => b.addEventListener('click', () => {{
  if (files[selected].views.length < 2) return;
  splitEnabled = true;
  renderPhotos();
  setSplit(b.dataset.setSplit);
}}));
$$('#frameSeg button').forEach(b => b.addEventListener('click', () => setFraming(b.dataset.framing)));
$$('[data-view]').forEach(b => b.addEventListener('click', () => setPage(b.dataset.view)));
$$('.dock__tab').forEach(b => b.addEventListener('click', () => setDock(b.dataset.dock)));
$$('.panel-tab').forEach(b => b.addEventListener('click', () => setInspectorTab(b.dataset.inspTab)));
$$('.cat-chip').forEach(b => b.addEventListener('click', () => {{
  activeCat = b.dataset.cat;
  $$('.cat-chip').forEach(c => c.setAttribute('aria-pressed', String(c === b)));
  filter();
}}));
search.addEventListener('input', filter);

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
  setPage('preview');
  openPreview(true);
}}

document.addEventListener('keydown', e => {{
  if (['INPUT', 'TEXTAREA'].includes(e.target.tagName) || e.altKey || e.ctrlKey || e.metaKey) return;
  if (e.key === ' ' || e.key === 'Escape') {{
    if (activePage !== 'preview') {{ if (e.key === 'Escape') setPage('preview'); return; }}
    e.preventDefault();
    if (!e.repeat) openPreview(e.key === ' ' && !previewOpen);
  }} else if (activePage === 'preview' && e.key >= '1' && e.key <= '9') {{
    const idx = Number(e.key) - 1;
    if (idx < files[selected].views.length) {{
      activeViewIdx = idx;
      renderViewButtons();
      renderPhotos();
    }}
  }} else if (activePage === 'preview' && ['ArrowDown', 'ArrowRight', 'ArrowUp', 'ArrowLeft'].includes(e.key)) {{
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
    setPage(hash);
    return;
  }}
  activeCat = 'all';
  $$('.cat-chip').forEach(c => c.setAttribute('aria-pressed', String(c.dataset.cat === 'all')));
  search.value = '';
  filter();
  const idx = files.findIndex(f => f.key === hash);
  select(idx >= 0 ? idx : 0, false);
  setPage('preview');
}}
window.addEventListener('hashchange', fromHash);
fromHash();
</script>
</body>
</html>
"""
    (DOCS / "demo.html").write_text(page)
    print("Wrote docs/demo.html", len(page))



if __name__ == "__main__":
    build_linjal()
    print(f"Summary: {TOTAL_SAMPLES} samples, {TOTAL_VIEWS} total views, {MULTI_VIEW_COUNT} multi-view samples")
