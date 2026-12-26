#!/usr/bin/env python3
"""Build the standalone Quick View Workbench website into docs/demo.html."""
import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"

# 42 real offscreen Quick View samples spanning 104 interactive views & modes.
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


def build_format_cards_html():
    out = []
    for group_title, rows in FORMAT_GROUPS:
        items_html = []
        for exts, views, desc in rows:
            search_blob = esc(f"{group_title} {exts} {views} {desc}".lower())
            items_html.append(
                f'<tr class="fmt-row" data-search="{search_blob}">'
                f'<td class="fmt-ext">{esc(exts)}</td>'
                f'<td class="fmt-views">{esc(views)}</td>'
                f'<td class="fmt-desc">{esc(desc)}</td>'
                f'</tr>'
            )
        out.append(
            f'<section class="doc-group" data-group="{esc(group_title.lower())}">'
            f'<h3>{esc(group_title)}</h3>'
            f'<table class="doc-table"><thead><tr><th>Formats</th><th>Views</th><th>Capabilities</th></tr></thead>'
            f'<tbody>{"".join(items_html)}</tbody></table></section>'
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


def build_workbench():
    data_json = samples_json("../resources/")
    formats_html = build_format_cards_html()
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
<title>Quick View — Instant Sandboxed File Previews for Linux</title>
<meta name="theme-color" content="#1c1c1c">
<meta name="color-scheme" content="dark">
<meta name="description" content="Quick View for Linux — {TOTAL_SAMPLES} sandboxed file samples across {TOTAL_VIEWS} real interactive views (Git, SQLite, CSV charts, Logs, Video Storyboards, Audio Cue Points & Loudness, SVG Layers, Photo EXIF/Histogram, Binary Byte Samples and more).">
<link rel="icon" href="../resources/icons/quickview.png">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap" rel="stylesheet">
<style>
:root {{
  /* Quick View native dark palette (src/qv/desktop/theme.py) + Linjal Workbench precision */
  --bg: #161617;
  --panel: #1c1c1c;
  --surface-sunken: #181819;
  --surface: #222224;
  --surface-raised: #2c2c2e;
  --control-on: #3b3b3e;
  --divider: #0e0e0f;
  --border: #ffffff14;
  --border-strong: #ffffff24;
  --line: #3b3b3b;
  --text-bright: #f5f5f5;
  --text: #ebebeb;
  --text-muted: #a6a6aa;
  --text-muted-lit: #bdbdc2;
  --text-faint: #78787e;
  --control-line: #68686e;

  /* Quick View signature Amber / Gold accent tokens */
  --accent: #febb02;
  --accent-gold: #fedb01;
  --accent-orange: #fe9702;
  --accent-text: #1c1c1c;
  --accent-tint: #473c1f;
  --accent-soft: rgba(254, 187, 2, 0.14);
  --accent-line: #866815;
  --accent-glow: rgba(254, 187, 2, 0.42);
  --success: #62cc94;

  --font-sans: "Inter Variable", "Inter", ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  --font-mono: "JetBrains Mono Variable", "JetBrains Mono", ui-monospace, "SF Mono", "Cascadia Code", Menlo, monospace;
  --radius-xs: 4px;
  --radius-sm: 6px;
  --radius-md: 8px;
  --radius-pill: 9999px;
  --shadow-md: rgba(0, 0, 0, 0.35) 0px 4px 18px 0px;
  --topbar-h: 44px;
  --left-w: 272px;
  --right-w: 292px;
  --status-h: 28px;
  --dur-fast: 90ms;
}}
*, *::before, *::after {{ box-sizing: border-box; }}
html, body {{
  margin: 0; height: 100%;
  background: var(--bg); color: var(--text);
  font-family: var(--font-sans); font-size: 13px; line-height: 1.45;
  -webkit-font-smoothing: antialiased;
}}
img {{ max-width: 100%; display: block; }}
a {{ color: var(--accent); text-decoration: none; }}
a:hover {{ text-decoration: underline; text-underline-offset: 3px; }}
button, input, select {{ font: inherit; color: inherit; }}
button {{ cursor: pointer; }}
kbd {{
  font-family: var(--font-mono); font-size: 11px; font-weight: 600;
  background: var(--surface-sunken); border: 1px solid var(--border-strong);
  border-radius: var(--radius-xs); padding: 1px 6px; color: var(--accent);
}}
code {{
  font-family: var(--font-mono); font-size: 11.5px;
  background: var(--surface-sunken); border: 1px solid var(--border);
  border-radius: var(--radius-xs); padding: 1px 5px; color: var(--accent-gold);
}}
[hidden] {{ display: none !important; }}
:focus-visible {{ outline: 2px solid var(--accent); outline-offset: 1px; }}
.skip-link {{
  position: fixed; top: -60px; left: 10px; z-index: 400;
  background: var(--accent); color: var(--accent-text); padding: 6px 12px;
  border-radius: var(--radius-sm); font-size: 12px; font-weight: 700;
}}
.skip-link:focus {{ top: 8px; }}
.ico {{ width: 15px; height: 15px; stroke: currentColor; stroke-width: 1.85; stroke-linecap: round; stroke-linejoin: round; fill: none; flex: none; }}
.ico--sm {{ width: 13px; height: 13px; }}

/* App Workbench Shell: spacious 3-pane desktop layout (no cramped bottom dock) */
.app {{
  display: grid;
  grid-template-rows: var(--topbar-h) minmax(0, 1fr) var(--status-h);
  height: 100dvh; min-height: 640px;
  background: var(--bg); overflow: hidden;
}}

/* Top Bar (44px) */
.topbar {{
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  height: var(--topbar-h); padding: 0 12px;
  background: var(--surface); border-bottom: 1px solid var(--divider);
  box-shadow: inset 0 -1px 0 var(--border); user-select: none;
}}
.topbar__left, .topbar__right {{ display: flex; align-items: center; gap: 4px; min-width: 0; }}
.topbar__nav {{ display: flex; align-items: center; gap: 3px; overflow-x: auto; scrollbar-width: none; }}
.topbar__nav::-webkit-scrollbar {{ display: none; }}
.brand {{
  display: inline-flex; align-items: center; gap: 8px; padding: 4px 8px 4px 2px;
  color: var(--text-bright); font-size: 13px; font-weight: 700;
  background: transparent; border: 0; border-radius: var(--radius-sm); white-space: nowrap;
}}
.brand:hover {{ background: var(--surface-raised); }}
.brand img {{ width: 22px; height: 22px; object-fit: contain; }}
.brand__badge {{
  padding: 1px 6px; border-radius: var(--radius-xs);
  background: var(--accent-tint); border: 1px solid var(--accent-line);
  color: var(--accent); font-size: 10px; font-weight: 700; letter-spacing: 0.02em;
}}
.vsep {{ width: 1px; height: 18px; background: var(--border-strong); margin: 0 4px; flex: none; }}
.nav-btn {{
  display: inline-flex; align-items: center; justify-content: center; gap: 6px;
  height: 29px; padding: 0 10px; border-radius: var(--radius-sm);
  background: transparent; border: 1px solid transparent;
  color: var(--text-muted); font-size: 12.5px; font-weight: 500; white-space: nowrap;
  text-decoration: none !important;
  transition: background var(--dur-fast) ease, color var(--dur-fast) ease, border-color var(--dur-fast) ease;
}}
.nav-btn:hover {{ background: var(--surface-raised); color: var(--text-bright); }}
.nav-btn[aria-pressed="true"], .nav-btn.is-active {{
  background: var(--accent-tint); color: var(--accent); border-color: var(--accent-line); font-weight: 600;
}}
.nav-btn--solid {{
  background: var(--accent); color: var(--accent-text); border-color: var(--accent); font-weight: 700;
}}
.nav-btn--solid:hover {{ background: var(--accent-gold); border-color: var(--accent-gold); color: var(--accent-text); }}
.nav-btn--outline {{
  background: var(--surface-raised); border-color: var(--border-strong); color: var(--text);
}}
.nav-btn--outline:hover {{ border-color: var(--accent-line); color: var(--accent); }}

/* Workspace Grid */
.workspace {{
  display: grid;
  grid-template-columns: var(--left-w) minmax(0, 1fr) var(--right-w);
  min-height: 0; overflow: hidden;
}}
.workspace.is-doc-mode {{
  grid-template-columns: minmax(0, 1fr);
}}
.workspace.is-doc-mode .explorer,
.workspace.is-doc-mode .inspector {{ display: none; }}

/* LEFT PANEL: Intuitive Quick View File Explorer (like Dolphin) */
.explorer {{
  display: flex; flex-direction: column; min-height: 0; overflow: hidden;
  background: var(--surface); border-right: 1px solid var(--divider);
  box-shadow: inset -1px 0 0 var(--border);
}}
.explorer__head {{
  padding: 10px 10px 8px; display: flex; flex-direction: column; gap: 8px;
  border-bottom: 1px solid var(--border); background: var(--surface-sunken);
}}
.explorer__title-row {{
  display: flex; align-items: center; justify-content: space-between; gap: 8px;
}}
.explorer__title {{
  font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.06em;
  color: var(--text-muted);
}}
.explorer__count {{
  font-family: var(--font-mono); font-size: 10.5px; color: var(--accent);
  background: var(--accent-tint); border: 1px solid var(--accent-line);
  padding: 1px 7px; border-radius: var(--radius-pill);
}}
.search-box {{
  display: flex; align-items: center; gap: 7px; height: 30px; padding: 0 9px;
  border-radius: var(--radius-sm); background: var(--panel); border: 1px solid var(--border-strong);
}}
.search-box:focus-within {{ border-color: var(--accent); }}
.search-box input {{
  width: 100%; border: 0; background: transparent; font-size: 12.5px; color: var(--text-bright); outline: none;
}}
.search-box input::placeholder {{ color: var(--text-faint); }}
.cat-grid {{ display: flex; flex-wrap: wrap; gap: 4px; }}
.cat-chip {{
  height: 23px; padding: 0 8px; border-radius: var(--radius-xs);
  background: var(--surface); border: 1px solid var(--border);
  color: var(--text-muted); font-size: 11px; font-weight: 500;
  transition: background var(--dur-fast) ease, color var(--dur-fast) ease, border-color var(--dur-fast) ease;
}}
.cat-chip:hover {{ color: var(--text-bright); border-color: var(--border-strong); }}
.cat-chip[aria-pressed="true"] {{
  background: var(--accent-tint); border-color: var(--accent-line); color: var(--accent); font-weight: 600;
}}

.explorer__list {{
  flex: 1 1 auto; overflow-y: auto; padding: 6px;
  display: flex; flex-direction: column; gap: 2px;
  scrollbar-color: var(--control-on) var(--surface);
}}
.file-row {{
  display: flex; align-items: center; justify-content: space-between; gap: 8px;
  width: 100%; min-height: 32px; padding: 5px 8px; border-radius: var(--radius-sm);
  background: transparent; border: 1px solid transparent;
  color: var(--text-muted-lit); font-size: 12.5px; text-align: left;
  transition: background var(--dur-fast) ease, color var(--dur-fast) ease;
}}
.file-row:hover {{ background: var(--surface-raised); color: var(--text-bright); }}
.file-row[aria-pressed="true"] {{
  background: var(--accent-tint); border-color: var(--accent-line);
  color: var(--text-bright); font-weight: 600;
  box-shadow: inset 3px 0 0 var(--accent);
}}
.file-row__left {{ display: flex; align-items: center; gap: 8px; min-width: 0; }}
.file-row__left img {{ width: 16px; height: 16px; object-fit: contain; flex: none; }}
.file-row__name {{ overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
.file-row__badge {{
  font-family: var(--font-mono); font-size: 10px; padding: 1px 6px;
  border-radius: var(--radius-pill); background: var(--surface-sunken);
  border: 1px solid var(--border); color: var(--text-faint); flex: none;
}}
.file-row[aria-pressed="true"] .file-row__badge {{
  background: rgba(254, 187, 2, 0.16); border-color: var(--accent-line); color: var(--accent);
}}
.explorer__empty {{
  padding: 20px 12px; text-align: center; color: var(--text-muted); font-size: 12px;
}}
.explorer__foot {{
  padding: 7px 10px; border-top: 1px solid var(--border); background: var(--surface-sunken);
  display: flex; align-items: center; justify-content: space-between; gap: 6px;
  font-size: 11px; color: var(--text-faint);
}}
.step-group {{ display: inline-flex; gap: 4px; }}
.icon-btn {{
  display: inline-grid; place-items: center; width: 24px; height: 24px;
  border-radius: var(--radius-xs); background: var(--surface); border: 1px solid var(--border);
  color: var(--text-muted);
}}
.icon-btn:hover {{ background: var(--surface-raised); color: var(--accent); border-color: var(--accent-line); }}

/* CENTER STAGE: Direct, Full-Height Preview Canvas */
.canvas-wrap {{
  position: relative; display: flex; flex-direction: column;
  min-width: 0; min-height: 0;
  background-color: var(--bg);
  background-image: radial-gradient(rgba(255, 255, 255, 0.045) 1px, transparent 1px);
  background-size: 18px 18px;
  overflow: hidden;
}}
.stage-toolbar {{
  display: flex; align-items: center; justify-content: space-between; gap: 10px;
  min-height: 40px; padding: 5px 12px;
  background: rgba(34, 34, 36, 0.96); border-bottom: 1px solid var(--border);
  flex: none; flex-wrap: wrap;
}}
.stage-toolbar__left, .stage-toolbar__right {{ display: flex; align-items: center; gap: 8px; flex-wrap: wrap; min-width: 0; }}
.stage-file {{
  display: inline-flex; align-items: center; gap: 7px; padding-right: 4px;
  font-size: 13px; font-weight: 700; color: var(--text-bright);
}}
.stage-file img {{ width: 16px; height: 16px; object-fit: contain; }}

.view-tabs {{
  display: inline-flex; align-items: center; flex-wrap: wrap; gap: 2px;
  background: var(--surface-sunken); border: 1px solid var(--border);
  border-radius: var(--radius-sm); padding: 2px;
}}
.view-tab {{
  display: inline-flex; align-items: center; gap: 5px;
  height: 24px; padding: 0 9px; border: 1px solid transparent; border-radius: var(--radius-xs);
  background: transparent; color: var(--text-muted); font-size: 12px; font-weight: 500;
  transition: background var(--dur-fast) ease, color var(--dur-fast) ease;
}}
.view-tab:hover {{ color: var(--text-bright); background: var(--surface-raised); }}
.view-tab[aria-pressed="true"] {{
  background: var(--accent-tint); border-color: var(--accent-line); color: var(--accent); font-weight: 600;
}}
.view-tab__num {{
  font-family: var(--font-mono); font-size: 10px; opacity: 0.65;
}}
.view-tab[aria-pressed="true"] .view-tab__num {{ opacity: 1; }}

.seg {{
  display: inline-flex; align-items: center;
  background: var(--surface-sunken); border: 1px solid var(--border);
  border-radius: var(--radius-sm); padding: 2px; gap: 2px;
}}
.seg button {{
  height: 24px; padding: 0 9px; border: 0; border-radius: var(--radius-xs);
  background: transparent; color: var(--text-muted); font-size: 11.5px; font-weight: 500;
}}
.seg button:hover {{ color: var(--text-bright); }}
.seg button[aria-pressed="true"] {{ background: var(--control-on); color: var(--text-bright); font-weight: 600; }}

.split-toggle {{
  display: inline-flex; align-items: center; gap: 5px;
  height: 28px; padding: 0 10px; border-radius: var(--radius-sm);
  background: var(--surface-sunken); border: 1px solid var(--border-strong);
  color: var(--text-muted-lit); font-size: 11.5px; font-weight: 600;
}}
.split-toggle:hover {{ color: var(--accent); border-color: var(--accent-line); }}
.split-toggle[aria-pressed="true"] {{
  background: var(--accent); color: var(--accent-text); border-color: var(--accent);
}}

/* Split Compare Sub-bar (appears only when Split Compare is turned on) */
.split-bar {{
  display: flex; align-items: center; justify-content: space-between; gap: 10px;
  padding: 5px 14px; background: rgba(71, 60, 31, 0.32);
  border-bottom: 1px solid var(--accent-line); font-size: 11.5px; flex: none; flex-wrap: wrap;
}}
.split-bar__side {{ display: inline-flex; align-items: center; gap: 6px; color: var(--text); }}
.split-bar__side strong {{ color: var(--accent); }}
.split-select {{
  height: 24px; padding: 0 8px; border-radius: var(--radius-xs);
  background: var(--panel); border: 1px solid var(--accent-line);
  color: var(--text-bright); font-size: 11.5px; outline: none;
}}
.split-bar__hint {{ font-family: var(--font-mono); font-size: 11px; color: var(--accent); }}

/* Direct Preview Canvas (NO double window frame!) */
.artboard-area {{
  flex: 1 1 auto; min-height: 0;
  display: flex; align-items: center; justify-content: center;
  padding: 16px 20px; overflow: auto;
}}
.pane {{
  position: relative; isolation: isolate;
  width: auto; max-width: 100%; max-height: 100%;
  border-radius: var(--radius-md);
  border: 1px solid var(--line);
  background: var(--panel); overflow: hidden; line-height: 0;
  box-shadow: var(--shadow-md);
}}
.pane img {{
  display: block; width: auto; height: auto;
  max-width: 100%;
  max-height: calc(100dvh - var(--topbar-h) - var(--status-h) - 86px);
  object-fit: contain; pointer-events: none; user-select: none;
}}
.pane.has-split-bar img {{
  max-height: calc(100dvh - var(--topbar-h) - var(--status-h) - 122px);
}}
.pane img + img {{
  position: absolute; inset: 0; width: 100%; height: 100%;
  clip-path: inset(0 calc(100% - var(--split, 42%)) 0 0);
}}
.pane input[type="range"] {{
  appearance: none; position: absolute; inset: 0; margin: 0;
  width: 100%; height: 100%; background: transparent; cursor: ew-resize; touch-action: pan-y;
}}
.pane input::-webkit-slider-thumb {{ appearance: none; width: 2px; height: 40px; background: transparent; }}
.pane input::-moz-range-thumb {{ width: 2px; height: 40px; background: transparent; border: 0; }}
.pane input::-moz-range-track {{ background: transparent; }}
.grip {{
  position: absolute; top: 0; bottom: 0; left: var(--split, 42%);
  width: 2px; background: var(--accent); pointer-events: none; transform: translateX(-50%);
  box-shadow: 0 0 12px var(--accent-glow);
}}
.grip::before {{
  content: ''; position: absolute; top: 0; left: 50%; transform: translateX(-50%);
  width: 12px; height: 9px; background: var(--accent); clip-path: polygon(0 0, 100% 0, 50% 100%);
}}
.grip::after {{
  content: '‹ ›'; position: absolute; white-space: pre; left: 50%; top: 50%;
  transform: translate(-50%, -50%); width: 32px; height: 32px; line-height: 30px;
  background: var(--accent); border: 2px solid var(--panel); color: var(--accent-text);
  font-size: 14px; font-weight: 800; text-align: center; border-radius: var(--radius-pill);
  box-shadow: var(--shadow-md);
}}

#closed {{
  display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 10px;
  width: min(100%, 460px); padding: 44px 28px; border-radius: var(--radius-md);
  background: var(--surface); border: 1px dashed var(--accent-line); text-align: center;
}}
#closed img {{ width: 52px; height: 52px; }}
#closed strong {{ font-size: 15px; color: var(--text-bright); }}
#closed p {{ margin: 0; font-size: 12.5px; color: var(--text-muted); }}

/* RIGHT INSPECTOR (292px) */
.inspector {{
  display: flex; flex-direction: column; min-height: 0; overflow: hidden;
  background: var(--surface); border-left: 1px solid var(--divider);
  box-shadow: inset 1px 0 0 var(--border);
}}
.inspector__head {{
  display: flex; align-items: center; justify-content: space-between;
  padding: 10px 12px; border-bottom: 1px solid var(--border);
  background: var(--surface-sunken);
}}
.inspector__title {{
  font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.06em;
  color: var(--text-muted);
}}
.inspector__pos {{ font-family: var(--font-mono); font-size: 11px; color: var(--text-faint); }}
.inspector__body {{
  flex: 1 1 auto; overflow-y: auto; scrollbar-color: var(--control-on) var(--surface);
}}
.insp-sec {{ padding: 12px; border-bottom: 1px solid var(--border); display: grid; gap: 8px; }}
.insp-sec__label {{
  display: flex; align-items: center; justify-content: space-between;
  font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.05em;
  color: var(--text-muted);
}}
.insp-sec__label span {{ color: var(--accent); font-family: var(--font-mono); }}
.insp-title {{ margin: 0; font-size: 15px; font-weight: 700; color: var(--text-bright); }}
.insp-cat {{
  display: inline-flex; width: fit-content; padding: 2px 8px; border-radius: var(--radius-pill);
  background: var(--accent-tint); border: 1px solid var(--accent-line);
  color: var(--accent); font-size: 11px; font-weight: 600;
}}
.insp-note {{ margin: 0; font-size: 12.5px; line-height: 1.5; color: var(--text-muted-lit); }}
.tag-list {{ display: flex; flex-wrap: wrap; gap: 4px; }}
.tag {{
  padding: 2px 7px; border-radius: var(--radius-xs);
  background: var(--surface-sunken); border: 1px solid var(--border);
  font-family: var(--font-mono); font-size: 10.5px; color: var(--accent-gold);
}}

.insp-views {{ display: flex; flex-direction: column; gap: 4px; }}
.insp-view-btn {{
  display: flex; align-items: center; justify-content: space-between; gap: 8px;
  width: 100%; height: 30px; padding: 0 9px; border-radius: var(--radius-sm);
  background: var(--surface-sunken); border: 1px solid var(--border);
  color: var(--text-muted-lit); font-size: 12px; font-weight: 500; text-align: left;
}}
.insp-view-btn:hover {{ border-color: var(--border-strong); color: var(--text-bright); background: var(--surface-raised); }}
.insp-view-btn[aria-pressed="true"] {{
  background: var(--accent-tint); border-color: var(--accent-line); color: var(--accent); font-weight: 600;
}}
.insp-view-btn kbd {{
  font-size: 10px; padding: 0 5px; background: rgba(0,0,0,0.28); border-color: var(--border);
}}

.scrubber-row {{ display: grid; grid-template-columns: 1fr auto; align-items: center; gap: 8px; }}
.scrubber-row input[type="range"] {{ width: 100%; accent-color: var(--accent); cursor: pointer; }}
.scrubber-pct {{ font-family: var(--font-mono); font-size: 11.5px; font-weight: 600; color: var(--accent); min-width: 36px; text-align: right; }}

.action-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 6px; }}
.act-btn {{
  display: inline-flex; align-items: center; justify-content: center; gap: 5px;
  height: 30px; padding: 0 9px; border-radius: var(--radius-sm);
  background: var(--surface-raised); border: 1px solid var(--border-strong);
  color: var(--text); font-size: 12px; font-weight: 500; text-decoration: none !important;
  transition: background var(--dur-fast) ease, border-color var(--dur-fast) ease, color var(--dur-fast) ease;
}}
.act-btn:hover {{ background: var(--control-on); border-color: var(--accent-line); color: var(--text-bright); }}
.act-btn--accent {{
  background: var(--accent-tint); border-color: var(--accent-line); color: var(--accent); font-weight: 600;
}}
.act-btn--accent:hover {{ background: var(--accent); border-color: var(--accent); color: var(--accent-text); }}
.act-btn--full {{ grid-column: 1 / -1; }}

/* FULL-WIDTH VIEWS (Gallery Grid + In-Site Docs — ZERO GitHub redirects!) */
.grid-page, .doc-view {{
  flex: 1 1 auto; min-height: 0; overflow-y: auto;
  padding: 22px 28px 44px; background: var(--bg);
}}
.doc-inner {{ max-width: 1120px; margin: 0 auto; }}
.doc-head {{
  display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between; gap: 14px;
  padding-bottom: 16px; margin-bottom: 20px; border-bottom: 1px solid var(--border);
}}
.doc-head h1 {{ margin: 0; font-size: 22px; font-weight: 700; color: var(--text-bright); }}
.doc-head p {{ margin: 5px 0 0; font-size: 13px; color: var(--text-muted); max-width: 66ch; }}
.doc-search {{
  display: flex; align-items: center; gap: 7px; height: 32px; padding: 0 11px;
  border-radius: var(--radius-pill); background: var(--surface); border: 1px solid var(--border-strong);
  min-width: 260px;
}}
.doc-search:focus-within {{ border-color: var(--accent); }}
.doc-search input {{ width: 100%; border: 0; background: transparent; font-size: 12.5px; color: var(--text-bright); outline: none; }}

.grid-board {{
  display: grid; grid-template-columns: repeat(auto-fill, minmax(235px, 1fr));
  gap: 12px; align-content: start;
}}
.grid-tile {{
  display: flex; flex-direction: column; padding: 0; border-radius: var(--radius-md);
  background: var(--surface); border: 1px solid var(--border); overflow: hidden; text-align: left;
  transition: border-color var(--dur-fast) ease, transform var(--dur-fast) ease;
}}
.grid-tile:hover {{ border-color: var(--accent); transform: translateY(-2px); }}
.grid-tile[aria-pressed="true"] {{ border-color: var(--accent); box-shadow: 0 0 0 1px var(--accent-line); }}
.grid-tile__img {{ aspect-ratio: 16 / 10; background: var(--panel); overflow: hidden; }}
.grid-tile__img img {{ width: 100%; height: 100%; object-fit: cover; object-position: top left; }}
.grid-tile__foot {{
  display: flex; align-items: center; justify-content: space-between; gap: 8px;
  padding: 8px 10px; font-size: 12px; border-top: 1px solid var(--border);
}}
.grid-tile__name {{ font-weight: 600; color: var(--text-bright); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
.grid-tile__tag {{
  font-family: var(--font-mono); font-size: 10.5px; color: var(--accent);
  background: var(--accent-tint); border: 1px solid var(--accent-line);
  padding: 1px 6px; border-radius: var(--radius-pill); flex: none;
}}

.doc-group {{ margin-bottom: 24px; }}
.doc-group h3 {{
  margin: 0 0 10px; font-size: 12px; font-weight: 700; color: var(--accent);
  letter-spacing: 0.05em; text-transform: uppercase;
}}
.doc-table {{
  width: 100%; border-collapse: collapse; background: var(--surface);
  border: 1px solid var(--border); border-radius: var(--radius-md); overflow: hidden;
}}
.doc-table th, .doc-table td {{
  padding: 10px 12px; border-bottom: 1px solid var(--border); text-align: left; vertical-align: top;
}}
.doc-table th {{ font-size: 11px; color: var(--text-muted); background: var(--surface-sunken); font-weight: 600; }}
.doc-table tr:last-child td {{ border-bottom: 0; }}
.fmt-ext {{ font-family: var(--font-mono); font-size: 11.5px; color: var(--text-bright); width: 26%; }}
.fmt-views {{ font-size: 12px; color: var(--accent); font-weight: 500; width: 26%; }}
.fmt-desc {{ font-size: 12.5px; color: var(--text-muted-lit); }}

.doc-grid {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; margin-bottom: 18px; }}
.doc-card {{
  padding: 16px 18px; border-radius: var(--radius-md);
  background: var(--surface); border: 1px solid var(--border);
}}
.doc-card h3, .doc-card h4 {{ margin: 0 0 8px; font-size: 14px; font-weight: 700; color: var(--text-bright); }}
.doc-card p, .doc-card li {{ margin: 0; font-size: 12.5px; color: var(--text-muted-lit); line-height: 1.55; }}
.doc-card ul {{ margin: 8px 0 0; padding-left: 18px; display: grid; gap: 5px; }}
.fm-grid, .pipe-grid {{ display: grid; grid-template-columns: repeat(4, minmax(180px, 1fr)); gap: 10px; }}
.fm-card, .pipe-card {{
  padding: 12px 14px; border-radius: var(--radius-md);
  background: var(--surface); border: 1px solid var(--border);
}}
.fm-card__top {{ display: flex; align-items: center; justify-content: space-between; gap: 6px; margin-bottom: 6px; }}
.fm-card__name, .pipe-card h4 {{ margin: 0 0 4px; font-size: 13px; font-weight: 600; color: var(--text-bright); }}
.fm-card__key {{
  font-family: var(--font-mono); font-size: 10.5px; color: var(--accent);
  background: var(--accent-tint); border: 1px solid var(--accent-line);
  padding: 1px 6px; border-radius: var(--radius-xs);
}}
.fm-card__desc, .pipe-card p {{ margin: 0; font-size: 12px; color: var(--text-muted); line-height: 1.45; }}
.pipe-card__step {{ font-family: var(--font-mono); font-size: 10.5px; font-weight: 700; color: var(--accent); margin-bottom: 4px; }}

.cl-grid {{ display: grid; gap: 14px; }}
.cl-card {{ padding: 16px 18px; border-radius: var(--radius-md); background: var(--surface); border: 1px solid var(--border); }}
.cl-card h4 {{ margin: 0 0 10px; font-size: 14px; color: var(--accent); }}
.cl-card ul {{ margin: 0; padding-left: 18px; display: grid; gap: 6px; font-size: 12.5px; color: var(--text-muted-lit); }}
.cmd-box {{
  position: relative; padding: 14px 16px; border-radius: var(--radius-sm);
  background: #121213; border: 1px solid var(--border-strong);
  font-family: var(--font-mono); font-size: 12px; line-height: 1.7; color: var(--text-bright);
  margin: 10px 0 14px;
}}
.cmd-box pre {{ margin: 0; overflow-x: auto; }}
.cmd-box .ps {{ color: var(--accent); user-select: none; }}
.cmd-copy {{
  position: absolute; top: 9px; right: 9px; height: 26px; padding: 0 10px;
  border-radius: var(--radius-xs); background: var(--accent-tint);
  border: 1px solid var(--accent-line); color: var(--accent); font-size: 11px; font-weight: 600;
}}
.cmd-copy:hover {{ background: var(--accent); color: var(--accent-text); }}

/* Status Bar (28px) */
.statusbar {{
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  height: var(--status-h); padding: 0 12px;
  background: var(--surface); border-top: 1px solid var(--divider);
  box-shadow: inset 0 1px 0 var(--border); font-size: 11.5px; color: var(--text-muted);
}}
.statusbar__left, .statusbar__right {{ display: flex; align-items: center; gap: 12px; white-space: nowrap; overflow: hidden; }}
.status-dot {{ display: inline-block; width: 7px; height: 7px; border-radius: 50%; background: var(--accent); margin-right: 6px; }}
.status-btn {{ border: 0; background: transparent; padding: 0; font-size: 11.5px; color: var(--text-muted-lit); }}
.status-btn:hover {{ color: var(--accent); }}

/* Responsive: Mobile & Narrow Viewports */
@media (max-width: 1080px) {{
  .app {{ display: flex; flex-direction: column; height: auto; min-height: 100dvh; overflow: visible; }}
  .topbar {{ height: auto; min-height: 44px; flex-wrap: wrap; padding: 7px 10px; gap: 6px; }}
  .topbar__left {{ width: 100%; justify-content: space-between; }}
  .topbar__right {{ width: 100%; justify-content: flex-end; }}
  .workspace {{ display: flex; flex-direction: column; overflow: visible; }}
  .explorer {{ border-right: 0; border-bottom: 1px solid var(--border); }}
  .explorer__list {{ flex-direction: row; overflow-x: auto; overflow-y: hidden; padding: 8px; gap: 6px; }}
  .file-row {{ width: auto; flex: none; padding: 6px 10px; border: 1px solid var(--border); }}
  .explorer__foot {{ display: none; }}
  .pane img {{ max-height: 54vh; }}
  .inspector {{ border-left: 0; border-top: 1px solid var(--border); }}
  .fm-grid, .pipe-grid, .doc-grid {{ grid-template-columns: minmax(0, 1fr); }}
  .statusbar {{ height: auto; padding: 7px 10px; flex-wrap: wrap; }}
}}
@media (prefers-reduced-motion: reduce) {{
  *, *::before, *::after {{ transition-duration: 0.01ms !important; animation-duration: 0.01ms !important; }}
}}
</style>
</head>
<body>
<a class="skip-link" href="#artboardArea">Skip to preview canvas</a>

<div class="app">
  <header class="topbar">
    <div class="topbar__left">
      <button type="button" class="brand" data-page="preview">
        <img src="../resources/icons/quickview.png" alt="">
        <span>Quick View</span>
        <span class="brand__badge">Linux</span>
      </button>
      <span class="vsep" aria-hidden="true"></span>
      <nav class="topbar__nav" aria-label="Main navigation">
        <button type="button" class="nav-btn is-active" data-page="preview" aria-pressed="true">Live Previews</button>
        <button type="button" class="nav-btn" data-page="grid" aria-pressed="false">All {TOTAL_SAMPLES} Gallery</button>
        <button type="button" class="nav-btn" data-page="formats" aria-pressed="false">Formats</button>
        <button type="button" class="nav-btn" data-page="features" aria-pressed="false">Features &amp; Shortcuts</button>
        <button type="button" class="nav-btn" data-page="sandbox" aria-pressed="false">Sandboxing</button>
        <button type="button" class="nav-btn" data-page="install" aria-pressed="false">Install</button>
        <button type="button" class="nav-btn" data-page="changelog" aria-pressed="false">Changelog</button>
      </nav>
    </div>

    <div class="topbar__right">
      <button type="button" class="nav-btn nav-btn--outline" id="topSpace" aria-keyshortcuts="Space" title="Simulate pressing Space in your file manager">Press Space</button>
      <a class="nav-btn nav-btn--solid" href="https://github.com/deathrashed/QuickView" target="_blank" rel="noopener">GitHub</a>
    </div>
  </header>

  <div class="workspace" id="workspace">
    <!-- LEFT FILE EXPLORER (Dolphin-style file list) -->
    <aside class="explorer" aria-label="Sample files">
      <div class="explorer__head">
        <div class="explorer__title-row">
          <span class="explorer__title">Sample Files</span>
          <span class="explorer__count" id="count">{TOTAL_SAMPLES} / {TOTAL_SAMPLES}</span>
        </div>
        <div class="search-box">
          <svg class="ico ico--sm" viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
          <input type="search" id="filter" placeholder="Search files or views (git, sql, mp4…)" aria-label="Filter files or views">
        </div>
        <div class="cat-grid" role="group" aria-label="Filter by category">
          <button type="button" class="cat-chip" data-cat="all" aria-pressed="true">All</button>
          <button type="button" class="cat-chip" data-cat="code" aria-pressed="false">Git &amp; Data</button>
          <button type="button" class="cat-chip" data-cat="media" aria-pressed="false">Video &amp; Audio</button>
          <button type="button" class="cat-chip" data-cat="images" aria-pressed="false">Images &amp; 3D</button>
          <button type="button" class="cat-chip" data-cat="folders" aria-pressed="false">Folders</button>
          <button type="button" class="cat-chip" data-cat="documents" aria-pressed="false">Docs &amp; Cards</button>
        </div>
      </div>

      <div class="explorer__list" id="fileList" role="listbox" aria-label="Sample file list"></div>
      <div class="explorer__empty" id="emptyMsg" hidden>No matching files. Clear search or click <strong>All</strong>.</div>

      <div class="explorer__foot">
        <span><kbd>↑</kbd> <kbd>↓</kbd> Browse · <kbd>1–7</kbd> Views</span>
        <div class="step-group">
          <button type="button" class="icon-btn" id="prevBtn" title="Previous file (↑)" aria-label="Previous file">
            <svg class="ico ico--sm" viewBox="0 0 24 24"><polyline points="18 15 12 9 6 15"/></svg>
          </button>
          <button type="button" class="icon-btn" id="nextBtn" title="Next file (↓)" aria-label="Next file">
            <svg class="ico ico--sm" viewBox="0 0 24 24"><polyline points="6 9 12 15 18 9"/></svg>
          </button>
        </div>
      </div>
    </aside>

    <!-- CENTER STAGE & FULL-WIDTH PAGES -->
    <main class="canvas-wrap">
      <!-- Preview Mode Toolbar -->
      <div class="stage-toolbar" id="stageToolbar">
        <div class="stage-toolbar__left">
          <span class="stage-file"><img id="stageIcon" src="../resources/icons/peek/code.png" alt=""><span id="stageName">TrailKit (Git Repo)</span></span>
          <div class="view-tabs" role="group" aria-label="Switch preview mode" id="viewTabs"></div>
        </div>
        <div class="stage-toolbar__right">
          <button type="button" class="split-toggle" id="splitToggle" aria-pressed="false" title="Drag a divider to compare two views side-by-side">Split Compare</button>
          <div class="seg" role="group" aria-label="Preview framing" id="frameSeg">
            <button type="button" data-framing="body" aria-pressed="true" title="Show the preview content directly">Preview Only</button>
            <button type="button" data-framing="full" aria-pressed="false" title="Show the full Quick View window with its inspector sidebar">Full App + Sidebar</button>
          </div>
        </div>
      </div>

      <!-- Contextual Split Compare Bar (visible only while comparing 2 views) -->
      <div class="split-bar" id="splitBar" hidden>
        <div class="split-bar__side">
          <span>◀ Left:</span>
          <select class="split-select" id="compareWithSelect" aria-label="Choose left view to compare"></select>
        </div>
        <span class="split-bar__hint" id="splitReadout">Drag divider · 42%</span>
        <div class="split-bar__side">
          <span>Right: <strong id="splitRightLabel">Overview</strong> ▶</span>
        </div>
      </div>

      <!-- VIEW 1: DIRECT PREVIEW CANVAS -->
      <div class="artboard-area" id="artboardArea">
        <div class="pane" id="pane">
          <div id="photos"></div>
          <input type="range" id="paneRange" min="0" max="100" value="42" aria-label="Compare views">
          <span class="grip" id="grip" aria-hidden="true"></span>
        </div>
        <div id="closed" hidden>
          <img src="../resources/icons/quickview.png" alt="">
          <strong id="closedName">TrailKit (Git Repo)</strong>
          <p>Preview hidden — just like pressing <kbd>Space</kbd> in Dolphin or Nautilus. Press <kbd>Space</kbd> again to reopen immediately.</p>
          <button type="button" class="act-btn act-btn--accent" id="reopenBtn">Reopen Preview</button>
        </div>
      </div>

      <!-- VIEW 2: ALL 42 GALLERY GRID -->
      <div class="grid-page" id="page-grid" hidden>
        <div class="doc-inner">
          <div class="doc-head">
            <div>
              <h1>All {TOTAL_SAMPLES} Live Captures ({TOTAL_VIEWS} Views)</h1>
              <p>Every capture comes from a real offscreen Quick View render. Click any card to open it in Live Previews and explore all of its views.</p>
            </div>
            <button type="button" class="act-btn act-btn--accent" data-page="preview">Back to Live Previews</button>
          </div>
          <div class="grid-board" id="gridBoard" aria-label="All {TOTAL_SAMPLES} sample previews"></div>
        </div>
      </div>

      <!-- VIEW 3: SEARCHABLE FORMAT ENCYCLOPEDIA -->
      <div class="doc-view" id="page-formats" hidden>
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

      <!-- VIEW 4: FEATURES & KEYBOARD SHORTCUTS -->
      <div class="doc-view" id="page-features" hidden>
        <div class="doc-inner">
          <div class="doc-head">
            <div>
              <h1>Features, Views &amp; Shortcuts</h1>
              <p>Multi-tab inspectors, Git blame &amp; history, CSV charts, SQLite foreign key graphs, audio cue points &amp; loudness, video storyboards, inline editing and keyboard workflow.</p>
            </div>
            <button type="button" class="act-btn act-btn--accent" data-page="preview">Back to Live Previews</button>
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
      <div class="doc-view" id="page-sandbox" hidden>
        <div class="doc-inner">
          <div class="doc-head">
            <div>
              <h1>Sandboxed Rendering &amp; File Managers</h1>
              <p>How Quick View isolates untrusted decoders with bubblewrap and integrates with 8 Linux file managers on Wayland and X11.</p>
            </div>
            <button type="button" class="act-btn act-btn--accent" data-page="install">Install Guide</button>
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
      <div class="doc-view" id="page-install" hidden>
        <div class="doc-inner">
          <div class="doc-head">
            <div>
              <h1>Install Quick View on Linux</h1>
              <p>Wayland &amp; X11 · Requires Python 3.10+, Git and bubblewrap (<code>bwrap</code>). Reuses system PySide6 6.4+ when available.</p>
            </div>
            <button type="button" class="act-btn act-btn--accent" data-page="formats">Browse Formats</button>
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
      <div class="doc-view" id="page-changelog" hidden>
        <div class="doc-inner">
          <div class="doc-head">
            <div>
              <h1>Changelog &amp; License</h1>
              <p>Recent highlights on <code>release/v0.1.0</code> and Quick View’s GNU GPL-3.0 licensing terms.</p>
            </div>
            <button type="button" class="act-btn act-btn--accent" data-page="preview">Back to Live Previews</button>
          </div>
          <div class="cl-grid">{changelog_html}</div>
          <div class="doc-card" style="margin-top:14px">
            <h3>GNU General Public License v3.0 (GPL-3.0)</h3>
            <p>Quick View is free software: you can redistribute it and/or modify it under the terms of the GNU General Public License version 3 as published by the Free Software Foundation. You are free to run, study, share and modify the source code; redistributed binaries and derivatives must preserve the same freedoms and provide matching source code. Portable AppImage and Flatpak bundles also include PyMuPDF under the AGPL.</p>
          </div>
        </div>
      </div>
    </main>

    <!-- RIGHT INSPECTOR: Clean, Scannable Context & Controls -->
    <aside class="inspector" aria-label="Preview details and controls">
      <div class="inspector__head">
        <span class="inspector__title">Preview Details</span>
        <span class="inspector__pos" id="inspPos">01 / {TOTAL_SAMPLES}</span>
      </div>

      <div class="inspector__body">
        <section class="insp-sec">
          <h2 class="insp-title" id="inspName">TrailKit (Git Repo)</h2>
          <span class="insp-cat" id="inspCat">Git &amp; Code</span>
          <p class="insp-note" id="inspNote"></p>
          <div class="tag-list" id="inspTags"></div>
        </section>

        <section class="insp-sec" id="inspViewsSec">
          <div class="insp-sec__label">Views for this file <span id="inspViewCount">4</span></div>
          <div class="insp-views" id="inspViews"></div>
        </section>

        <section class="insp-sec" id="compareSec">
          <div class="insp-sec__label">Side-by-Side Compare <span id="inspPct">42%</span></div>
          <div class="scrubber-row">
            <input type="range" id="inspRange" min="0" max="100" value="42" aria-label="Split percentage">
          </div>
          <div class="action-grid">
            <button type="button" class="act-btn act-btn--accent" id="inspSplitBtn">Split Compare</button>
            <button type="button" class="act-btn" data-set-split="50">Center 50 / 50</button>
          </div>
        </section>

        <section class="insp-sec">
          <div class="insp-sec__label">Quick Actions</div>
          <div class="action-grid">
            <button type="button" class="act-btn act-btn--full" id="inspFrameBtn">Show Full App + Sidebar</button>
            <button type="button" class="act-btn" id="inspSpace">Hide (Space)</button>
            <button type="button" class="act-btn" id="copyHashBtn">Copy Link</button>
            <button type="button" class="act-btn" data-page="formats">All Formats</button>
            <button type="button" class="act-btn act-btn--accent" data-page="install">Install</button>
          </div>
        </section>
      </div>
    </aside>
  </div>

  <footer class="statusbar">
    <div class="statusbar__left">
      <span><span class="status-dot" aria-hidden="true"></span>Quick View for Linux · {TOTAL_SAMPLES} samples · {TOTAL_VIEWS} real views · Bubblewrap isolated</span>
      <span id="statusFile">TrailKit (Git Repo) — Overview</span>
    </div>
    <div class="statusbar__right">
      <button type="button" class="status-btn" data-page="formats">Formats</button>
      <button type="button" class="status-btn" data-page="features">Shortcuts</button>
      <button type="button" class="status-btn" data-page="sandbox">Sandboxing</button>
      <button type="button" class="status-btn" data-page="install">Install</button>
      <button type="button" class="status-btn" data-page="changelog">GPL-3.0</button>
    </div>
  </footer>
</div>

<script>
const SAMPLE_DATA = {data_json};
const $ = s => document.querySelector(s);
const $$ = s => Array.from(document.querySelectorAll(s));

const workspace = $('#workspace');
const pane = $('#pane');
const paneRange = $('#paneRange');
const inspRange = $('#inspRange');
const grip = $('#grip');
const search = $('#filter');
const fileList = $('#fileList');
const gridBoard = $('#gridBoard');
const viewTabs = $('#viewTabs');
const inspViews = $('#inspViews');
const splitToggle = $('#splitToggle');
const splitBar = $('#splitBar');
const compareWithSelect = $('#compareWithSelect');

const files = SAMPLE_DATA.map((d, index) => {{
  const num = String(index + 1).padStart(2, '0');
  const vCount = d.views.length;

  const row = document.createElement('button');
  row.type = 'button';
  row.className = 'file-row';
  row.setAttribute('role', 'option');
  row.innerHTML = `<span class="file-row__left"><img src="${{d.icon}}" alt=""><span class="file-row__name">${{d.name}}</span></span>
    <span class="file-row__badge">${{vCount > 1 ? vCount + ' views' : d.views[0].label}}</span>`;
  fileList.append(row);

  const gridTile = document.createElement('button');
  gridTile.type = 'button';
  gridTile.className = 'grid-tile';
  gridTile.innerHTML = `<div class="grid-tile__img"><img loading="lazy" src="${{d.views[0].body}}" alt="${{d.name}}"></div>
    <div class="grid-tile__foot"><span class="grid-tile__name">${{d.name}}</span><span class="grid-tile__tag">${{vCount > 1 ? vCount + ' views' : d.views[0].label}}</span></div>`;
  gridBoard.append(gridTile);

  return {{ ...d, index, num, row, gridTile }};
}});

let selected = 0;
let activeViewIdx = 0;
let compareLeftIdx = 1;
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

function ensureValidCompareIdx(f) {{
  if (f.views.length < 2) {{ compareLeftIdx = 0; return; }}
  if (compareLeftIdx >= f.views.length || compareLeftIdx === activeViewIdx) {{
    compareLeftIdx = activeViewIdx === 0 ? 1 : 0;
  }}
}}

function setSplit(val) {{
  const pct = Math.max(0, Math.min(100, Number(val)));
  paneRange.value = pct;
  inspRange.value = pct;
  pane.style.setProperty('--split', pct + '%');
  $('#inspPct').textContent = pct + '%';
  const f = files[selected];
  if (splitEnabled && f.views.length >= 2) {{
    const l = f.views[compareLeftIdx].label;
    const r = f.views[activeViewIdx].label;
    $('#splitReadout').textContent = `Drag divider · ${{pct}}% ${{l}} / ${{100 - pct}}% ${{r}}`;
    paneRange.setAttribute('aria-valuetext', `${{pct}}% ${{l}}, ${{100 - pct}}% ${{r}}`);
  }}
}}

function syncCompareSelect(f) {{
  if (f.views.length < 2) return;
  compareWithSelect.replaceChildren(...f.views.map((v, i) => {{
    const opt = document.createElement('option');
    opt.value = i;
    opt.textContent = v.label;
    opt.disabled = i === activeViewIdx;
    opt.selected = i === compareLeftIdx;
    return opt;
  }}));
}}

function renderPhotos() {{
  const f = files[selected];
  const hasMulti = f.views.length >= 2;
  ensureValidCompareIdx(f);
  const useSplit = splitEnabled && hasMulti;
  const vRight = f.views[activeViewIdx];
  const vLeft = f.views[compareLeftIdx];
  const rightSrc = framing === 'body' ? vRight.body : vRight.full;
  const leftSrc = framing === 'body' ? vLeft.body : vLeft.full;

  const els = useSplit ? [makeImg(rightSrc, vRight.label), makeImg(leftSrc, vLeft.label)] : [makeImg(rightSrc, vRight.label)];
  $('#photos').replaceChildren(...els);

  pane.classList.toggle('has-split-bar', useSplit);
  paneRange.hidden = grip.hidden = !useSplit;
  splitBar.hidden = !useSplit;
  splitToggle.hidden = !hasMulti;
  splitToggle.setAttribute('aria-pressed', String(useSplit));
  $('#compareSec').hidden = !hasMulti;
  $('#inspSplitBtn').textContent = useSplit ? 'Exit Split' : 'Split Compare';
  $('#inspFrameBtn').textContent = framing === 'body' ? 'Show Full App + Sidebar' : 'Show Preview Only';

  if (useSplit) {{
    syncCompareSelect(f);
    $('#splitRightLabel').textContent = vRight.label;
  }}

  const modeTitle = useSplit ? `${{vLeft.label}} vs ${{vRight.label}}` : vRight.label;
  $('#statusFile').textContent = `${{f.name}} — ${{modeTitle}}`;
  setSplit(paneRange.value);
}}

function renderViewButtons() {{
  const f = files[selected];
  $('#inspViewCount').textContent = f.views.length;
  viewTabs.replaceChildren(...f.views.map((v, i) => {{
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'view-tab';
    b.innerHTML = `<span class="view-tab__num">${{i + 1}}</span><span>${{v.label}}</span>`;
    b.setAttribute('aria-pressed', String(i === activeViewIdx));
    b.addEventListener('click', () => {{
      activeViewIdx = i;
      renderViewButtons();
      renderPhotos();
    }});
    return b;
  }}));

  inspViews.replaceChildren(...f.views.map((v, i) => {{
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'insp-view-btn';
    b.innerHTML = `<span>${{v.label}}</span><kbd>${{i + 1}}</kbd>`;
    b.setAttribute('aria-pressed', String(i === activeViewIdx));
    b.addEventListener('click', () => {{
      activeViewIdx = i;
      renderViewButtons();
      renderPhotos();
    }});
    return b;
  }}));
}}

function setFraming(mode) {{
  framing = mode;
  $$('#frameSeg button').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.framing === mode)));
  renderPhotos();
}}

function setPage(page) {{
  activePage = page;
  const isPreview = page === 'preview';
  workspace.classList.toggle('is-doc-mode', !isPreview);
  $('#stageToolbar').hidden = !isPreview;
  splitBar.hidden = !isPreview || !splitEnabled || files[selected].views.length < 2;
  $('#artboardArea').hidden = !isPreview;
  ['grid', 'formats', 'features', 'sandbox', 'install', 'changelog'].forEach(id => {{
    $('#page-' + id).hidden = id !== page;
  }});
  $$('.topbar [data-page]').forEach(b => {{
    if (b.classList.contains('nav-btn')) {{
      const on = b.dataset.page === page;
      b.setAttribute('aria-pressed', String(on));
      b.classList.toggle('is-active', on);
    }}
  }});
}}

function openPreview(open) {{
  previewOpen = open;
  if (open && activePage !== 'preview') setPage('preview');
  pane.hidden = !open;
  $('#closed').hidden = open;
  $('#topSpace').setAttribute('aria-expanded', String(open));
  $('#topSpace').textContent = open ? 'Press Space' : 'Reopen (Space)';
  $('#inspSpace').textContent = open ? 'Hide (Space)' : 'Show (Space)';
}}

function select(index, updateHash = true) {{
  selected = index;
  activeViewIdx = 0;
  const f = files[index];
  compareLeftIdx = f.views.length >= 2 ? 1 : 0;
  splitEnabled = Boolean(f.defaultSplit && f.views.length >= 2);
  if (updateHash && location.hash !== '#' + f.key) {{
    history.replaceState(null, '', '#' + f.key);
  }}
  files.forEach(item => {{
    const active = item.index === index;
    item.row.setAttribute('aria-pressed', String(active));
    item.gridTile.setAttribute('aria-pressed', String(active));
  }});

  // Keep selected file visible inside explorer without scrolling the outer window
  const rRect = f.row.getBoundingClientRect();
  const lRect = fileList.getBoundingClientRect();
  if (window.innerWidth > 1080) {{
    if (rRect.top < lRect.top || rRect.bottom > lRect.bottom) {{
      fileList.scrollTop += rRect.top - lRect.top - 10;
    }}
  }} else {{
    if (rRect.left < lRect.left || rRect.right > lRect.right) {{
      fileList.scrollLeft += rRect.left - lRect.left - 10;
    }}
  }}

  $('#stageIcon').src = f.icon;
  $('#stageName').textContent = f.name;
  $('#inspPos').textContent = `${{f.num}} / ${{files.length}}`;
  $('#inspName').textContent = f.name;
  $('#inspCat').textContent = f.catLabel;
  $('#inspNote').textContent = f.note;
  $('#closedName').textContent = f.name;

  $('#inspTags').replaceChildren(...(f.types ? f.types.split(' ').map(t => {{
    const s = document.createElement('span');
    s.className = 'tag';
    s.textContent = t;
    return s;
  }}) : []));

  paneRange.value = 42;
  inspRange.value = 42;
  renderViewButtons();
  renderPhotos();
}}

function filter() {{
  const q = search.value.trim().toLowerCase().replace(/^\\./, '');
  visible = files.filter(f => {{
    const viewLabels = f.views.map(v => v.label).join(' ');
    const ok = (activeCat === 'all' || f.cat === activeCat)
      && (!q || [f.name, f.types, f.note, f.catLabel, viewLabels].join(' ').toLowerCase().includes(q));
    f.row.hidden = f.gridTile.hidden = !ok;
    return ok;
  }});
  $('#count').textContent = `${{visible.length}} / ${{files.length}}`;
  $('#emptyMsg').hidden = visible.length > 0;
  if (visible.length && !visible.includes(files[selected])) select(visible[0].index, false);
}}

files.forEach(f => {{
  f.row.addEventListener('click', () => {{ select(f.index, true); setPage('preview'); openPreview(true); }});
  f.gridTile.addEventListener('click', () => {{ select(f.index, true); setPage('preview'); openPreview(true); }});
}});

paneRange.addEventListener('input', e => setSplit(e.target.value));
inspRange.addEventListener('input', e => {{
  if (!splitEnabled && files[selected].views.length >= 2) {{ splitEnabled = true; renderPhotos(); }}
  setSplit(e.target.value);
}});
compareWithSelect.addEventListener('change', e => {{
  compareLeftIdx = Number(e.target.value);
  renderPhotos();
}});
splitToggle.addEventListener('click', () => {{ splitEnabled = !splitEnabled; renderPhotos(); }});
$('#inspSplitBtn').addEventListener('click', () => {{ splitEnabled = !splitEnabled; renderPhotos(); }});
$('#inspFrameBtn').addEventListener('click', () => setFraming(framing === 'body' ? 'full' : 'body'));
$$('[data-set-split]').forEach(b => b.addEventListener('click', () => {{
  if (files[selected].views.length < 2) return;
  splitEnabled = true;
  renderPhotos();
  setSplit(b.dataset.setSplit);
}}));
$$('#frameSeg button').forEach(b => b.addEventListener('click', () => setFraming(b.dataset.framing)));
$$('[data-page]').forEach(b => b.addEventListener('click', () => setPage(b.dataset.page)));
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
  if (['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName) || e.altKey || e.ctrlKey || e.metaKey) return;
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
    $('#copyHashBtn').textContent = 'Copied!';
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
    old_linjal = DOCS / "demo-linjal.html"
    if old_linjal.exists():
        old_linjal.unlink()
    print("Wrote docs/demo.html", len(page))
    print(f"Summary: {TOTAL_SAMPLES} samples, {TOTAL_VIEWS} total views (Quick View Amber Workbench)")


if __name__ == "__main__":
    build_workbench()
