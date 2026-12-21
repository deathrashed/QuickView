# QuickView Component Playground

Run the playground from the checkout with PySide6 installed.

```sh
python3 scripts/playground.py
```

For a temporary environment, run `uv run --no-project --with PySide6-Essentials python scripts/playground.py`.

## Browse Components

Choose **Component Library** in the sidebar. Press **Ctrl+K** and enter a library or component name. Use **Components** below the library list to jump between examples. Clear the search to see all libraries again. The **Open** button above **Live Preview** takes you to a related QuickView screen. Use **Back** to return to the library.

- In **Blueprint**, select file types and change the minimum size. The table, size meters and share of the folder update together.
- In **PyHuskarUI**, edit the watermark on the artwork. Try a different colour, opacity, position or image.
- In **Recharts**, **Tremor** or **BoardUI**, pick a file or move across a chart to follow it across the other plots. The funnel counts files above each size threshold independently.

Use **Replay** to reset the active page. Hover over a chart or focus it and use the arrow keys to inspect a value. For Magic UI and React Bits, choose **Style** → **Motion** → **Standard** to see the animations. **Reduced** and **Off** show the final frame.

The playground recreates these patterns with native PySide6 widgets, sample data and bundled artwork. The links lead to the design references. The examples run offline.

| Library | Examples |
| --- | --- |
| [Ant Design](https://github.com/ant-design/ant-design) | Cascader, Timeline, Tree Checkbox, Result, Import Batch |
| [Blueprint](https://blueprintjs.com/docs/#blueprint) | [Data Table](https://blueprintjs.com/docs/#table), [Multi Select](https://blueprintjs.com/docs/#select), [Numeric Input and Callout](https://blueprintjs.com/docs/#core/components), Column Chooser, Row Density, Selection Footer |
| [BoardUI](https://www.boardui.com/components) | Heatmap, Funnel, File Statistics, Stage Bars, Treemap, Progress Circle |
| [daisyUI](https://github.com/saadeghi/daisyui) | Carousel, Swap, Stat, Join, Image Diff |
| [Fluent UI](https://github.com/microsoft/fluentui) | Toolbar, Message Bar, Breadcrumb, Info Label, Closable Tabs, Recently Closed |
| [Headless UI](https://github.com/tailwindlabs/headlessui) | Combobox, Radio Group, Disclosure Group, Toggle Switch, File Popover |
| [HeroUI](https://heroui.com/en/docs/react/components) | Input OTP, Text Field, Meter, Checkbox Group, Metadata Card, Filename Validation |
| [Layui](https://github.com/layui/layui) | Transfer, Tree, Pagination, Rating, Sort Queue, Transfer Budget |
| [Magic UI](https://github.com/magicuidesign/magicui) | Animated Beam, Number Ticker, Shine Border, Typing Animation, Ripple, Marquee |
| [Mantine](https://github.com/mantinedev/mantine) | Tags Input, Date Picker, Time Input, Range Slider, Duration Filter, Date Presets |
| [MudBlazor](https://github.com/MudBlazor/MudBlazor/) | Stepper, Chip Set, Expansion Panels, Snackbar, Review Queue, Track Details |
| [PyHuskarUI](https://github.com/mengps/PyHuskarUI/tree/master) | Watermark, Image Preview, Colour Picker, Collapse, Stamp Size, Stamp Angle, Original Preview |
| [Radix Primitives](https://github.com/radix-ui/primitives) | Accordion, Tabs, Dropdown Menu, Alert Dialog, Aspect Ratio, Context Menu |
| [Radix Themes](https://github.com/radix-ui/themes) | Avatar, Badges, Segmented Control, Data List, Accent Swatches |
| [React Bits](https://github.com/DavidHDev/react-bits) | Split Text, Decrypted Text, Animated List, Waves, Blur Text, Pixel Reveal, Spotlight |
| [Recharts](https://github.com/recharts/recharts) | Composed Chart, Radar Chart, Scatter Plot, Radial Bar, Pie Chart, Waterfall |
| [shadcn/ui](https://github.com/shadcn-ui/ui) | Command, Keyboard Shortcut, Toggle Group, Empty State, Shortcut Recorder, Conflict Check |
| [Tremor](https://github.com/tremorlabs/tremor) | Bar List, Category Bar, Tracker, Spark Area, Delta Badge, Bullet Chart |
| [Vant](https://github.com/youzan/vant) | Quantity Input, Picker, Action Sheet, Notice Bar, Transfer Summary, Package Picker |
| [Vercel UI](https://github.com/vercel-labs/ui) | Search Field, Listbox, Toggle Button, Disclosure, File Preview, Recent Files |

## Live Preview

Choose **Live Preview** in the sidebar to open the checkout’s actual QuickView window in a separate process. The starting sample follows the selected study. Try **Blueprint** for the same inventory as a real CSV, **BoardUI** for JSON with Stage Bars or **PyHuskarUI** for an image. You can also run it directly with QuickView’s runtime dependencies installed.

```sh
python3 scripts/playground_live.py
```

Use the sample picker below the title bar. **Current** uses the original inspector. **Proposed** adds interactive charts to the live views. Switching designs reloads the sample and requests the same view. Scroll position and selection may reset.

- In **Afterglow.flac**, choose **Play** and Shift-click the waveform to mark a passage without seeking. Type a name next to the timestamp. Open **Spectrogram** and click the plot or drag across it to seek. The coloured lines mark the same cues in both views. The sample uses a generated recording and embedded artwork. If FFmpeg cannot encode the sample, Media Preview opens **Dawn.wav**.
- In **Fieldwork**, try Grid, List, Tree, Treemap, Sunburst, Icicle, Masonry and Filmstrip. Click a category in the proposed inspector to filter the files. You can also focus the chart, use Up or Down and press Enter. Scroll down to Storage for disk usage.
- In **Sunrise.png** or **Twilight.png**, choose **Palette** → **Pick** and move the magnifier over the image. Compare the sampled RGB histogram with QuickView’s full Histogram and Channels views.
- In **Fieldwork.zip**, compare packed content and compression savings for the listed entries.
- In **Survey.json**, select nodes to inspect value types. In **Readings.csv**, select a **Most Common** value to jump to the next matching row. Open **Inventory.csv** and switch from **Table** to **Chart** to explore the file sizes.

The live window uses real preview workers, generated temporary files and a temporary settings directory. It does not register a daemon. Closing it removes the samples. QuickView file actions are real, so changes saved elsewhere and clipboard writes persist. Assimp and the Fedora Cantarell variable font enable the extended gallery.

## Compare Designs

1. Start in **QuickView Screens**. Choose **Folder Preview** and select **Contents** under **Preview Tools**. Searching for a tool such as `Magnifier` also opens the matching preview.
2. Switch between **Current** and **Proposed**. Current approximates the existing layout with sample content. Both versions use QuickView’s preview shell and resizable inspector. Neither starts a preview worker.
3. Try **Donut**, **Stacked Bar**, **Bars**, **Stage Bars** and **Expandable**. Hover a category to see its percentage or click to keep it selected. Focus the chart and use Up, Down and Escape for keyboard review.
4. Use **Pin Reference** to keep a snapshot while changing designs. **PNG** exports the study area. **Style** opens the playground controls for appearance, spacing, timing and slider response. Switching studies or changing styles resets the sample.
5. **Ctrl+K** focuses the filter, **Ctrl+R** replays the active animation and **Ctrl+T** switches themes. **Save** and **Load** exchange validated JSON style presets. **Reset Style** restores the defaults.

## Review by Screen

These studies adapt ideas from the [Wensity component catalogue](https://ui.wensity.com/components) to native Qt controls.

| Screen | What to try |
| --- | --- |
| Folder Preview | Compare size breakdowns. Switch List, Grid and Tree to see the animated selector. Browse the Filmstrip or combine type filters with a filename. |
| Data Preview | Select a tile, drag across the Size chart in the inspector or click a row. Switch between Heatmap, Area and Box Plot to follow the same file. Live Preview opens Inventory.csv with the chosen Proposed chart. |
| Image Preview | Hover the histogram for sampled RGB counts, isolate channels, copy a swatch, scrub the cooler edit, inspect details through the magnifier or adjust zoom. |
| Media Preview | Keep the artwork, playback controls and tags in view. Name and revisit cues, inspect Streams or seek within the illustrated Spectrogram. Live Preview plays and analyses the generated recording. |
| Archive Preview | Compare packed size with savings. Run Simulate Extraction to see independent progress and savings rings. |
| Document Preview | Jump to a heading, use the reading toolbar or try the remote image prompt. |
| Code Preview | Switch Changes and Source, review line highlights and select a symbol. |
| Inspector | Compare independent storage limits, copy a sample path or open More Actions. |
| Notifications | Trigger success, error and dismissal. |
| Loading States | Replay progressive image loading or file list placeholders with Standard motion. |
| Settings | Try the theme control, profile descriptions and clickable shortcuts. |

**Motion Studies** in the library picker retains the original 17 standalone experiments, including editable code comparison, quick actions and the data explorer. The canvas paint time excludes layout and desktop compositing.

QuickView Screens, Component Library and Motion Studies use synthetic data and bundled artwork. No user folders are scanned. Playback, extraction, editing, permissions and profile changes are simulations. Copy controls write sample values to the clipboard. Export and Save write only to destinations you choose.

## Try the Components in QuickView

Open these examples in the app. The controls use native Qt widgets, drawing on [QtShadcn](https://github.com/BugCodeX/QtShadcn), the [shadcn component examples](https://ui.shadcn.com/docs/components/base/tabs) and the [ApexCharts demos](https://apexcharts.com/javascript-chart-demos/).

| Preview | What to try |
| --- | --- |
| Folder or Archive | Click a segment in **Contents** or toggle its labelled row. Move off the ring to read the selected types’ combined size and share. In Live Preview, choose **Current** to see this control. |
| Image | Choose **Palette** → **Pick**. Move the pointer or use the arrow keys to sample the decoded preview. Click or press Enter to copy the hex colour. Escape cancels. |
| Audio | With enhanced previews and media insights enabled, choose **Add Cue** or Shift-click the waveform. Name each cue, click its timestamp to jump back or use × to remove it. Cues last until the preview closes or reloads. They never modify the file. |
| Spectrogram | Hover for time, click to seek or focus the plot and use Left and Right to step five seconds. Home and End jump to the bounds of the displayed audio, up to ten minutes. |
| Numeric Column | In a CSV or TSV, drag across the small chart in the inspector to select a visible row. In **Chart** → **Heatmap**, each tile represents one visible row in reading order. A dash marks a missing value. |
| Folder | Widen the window to turn the view picker into buttons. Choose **Icicle** to compare file sizes across levels. Left and Right move between siblings, Up and Down change levels, and Enter opens the selection. |
| Filmstrip | Open a folder with at least two eligible photos. Use **Previous Photo** and **Next Photo** to step through the photos without starting the slideshow. |
| Workbook or Git | Narrow the window until the tabs overflow. Use **All Tabs** to jump to a page or focus the tab strip and press Home or End. |
| CSV or TSV | Choose **Chart** and a numeric column. Hover to inspect a value or click to select a source row. **Scatter** needs two numeric columns. **Histogram** selects the first visible row in a bin. **Box Plot** shows inclusive quartiles and whiskers at the minimum and maximum. |
| Inspector | Right-click a section heading to keep only that section open, expand all or collapse all. Focus the divider and use Left or Right to resize it. Home restores its initial width. |
| Quick Actions | Open **Quick Actions** from the preview menu. Search for a view or command, move through the results with the arrow keys and press Enter to run it. |
| Settings | Press Ctrl+F and type a section and an option, such as `images checker`. Open a long list to filter the choices by name. |

## Check Rendering

```sh
QT_QPA_PLATFORM=offscreen python3 scripts/playground_live.py --check
QT_QPA_PLATFORM=offscreen python3 scripts/playground.py --check
QT_QPA_PLATFORM=offscreen QT_SCALE_FACTOR=1.5 python3 scripts/playground.py --check
```

The checks render both themes, comparison modes, variants, standalone studies and component pages with motion off. Run `python3 -m unittest tests.test_playground` to check the interactive examples. Review animations on the target desktop before approving production changes.
