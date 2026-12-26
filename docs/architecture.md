# QuickView Architecture

QuickView's Qt daemon owns the window and delegates format decoding to
workers. Use this guide when adding a preview format or moving presentation
code out of the window. Run the architecture checks from the repository root.

```sh
.venv/bin/python -m unittest tests.test_architecture tests.preview.test_host_protocol
```

## Package Map

| Package | Responsibility |
| --- | --- |
| `qv.app` | Daemon startup, request dispatch, the QuickView window, settings coordination, and worker lifecycle. |
| `qv.ipc` | Socket protocol and Python fallback client. Keep these independent of Qt, `qv.app`, and `qv.preview`. |
| `qv.preview` | Shared Qt widgets, preview routing, and format presenters. Pass window capabilities through `PreviewHost`. |
| `qv.documents`, `qv.images`, `qv.media`, `qv.artcraft` | Format-specific readers and UI adapters. Keep parser modules independent of widgets and host packages. |
| `qv.rendering` | Reusable rendering, conversion, and text processing. Return data for the host or worker to consume. |
| `qv.desktop` | Desktop integration, preferences, icons, and theme support. |
| `qv.workers` | Headless worker entry points and operations. QtCore, QtGui, and QtMultimedia are available for headless work. |

Keep dependencies pointed away from `qv.app`. Place shared format logic with
its decoder and pass live window state into UI code that needs it. The daemon
and the Python client share the [IPC protocol](../src/qv/ipc/protocol.py).

## Host and Worker Trust Boundary

The Qt host owns user-facing widgets, clipboard operations, external launches,
and response handling. [WorkerPool and SandboxJob](../src/qv/app/worker_pool.py)
start workers through Bubblewrap with an offscreen Qt platform, isolated
namespaces, dropped capabilities, read-only runtime mounts, and a private
temporary directory. The host opens input files and sends their descriptors
over the worker socket with `SCM_RIGHTS`. Workers stream framed results back
to the host. The host bounds frame sizes and watches for timeouts.

The worker pool refuses to launch without Bubblewrap unless the operator
explicitly sets `QUICKVIEW_ALLOW_UNSANDBOXED=1`. For new worker operations,
keep file parsing in the worker and pass decoded values to the host for
painting. Keep direct worker imports free of QtWidgets, `qv.app`, and
`qv.preview`.

## Extract a Presenter

1. Keep format selection and window lifecycle in the daemon. Move the
   selected format's widget construction and event handlers into
   `qv.preview.presenters`.
2. For a simple path-based presenter, take `(host: PreviewHost, path: str)`
   and return `None`. [PreviewPresenter](../src/qv/preview/host.py) describes
   this callable. If extraction starts after decoding, pass the decoded
   values as arguments.
3. Read palette and applied preferences from `host.theme` and
   `host._applied_settings`. Use `host._make_shell()` for rich views and
   `host._set_theme_style()` for styles that must follow live changes.
   Submit work through `host.render_request.start()` and use the active
   path or shell to identify callbacks that are still relevant.
4. Use [FakePreviewHost](../tests/support/fake_host.py) for presenter tests.
   It builds offscreen widgets, records calls such as notifications and
   clipboard writes, and exposes worker callbacks through the
   `render_request.start` mock.

## Maintain the Guardrails

[The architecture suite](../tests/test_architecture.py) runs under
`make test`. It checks ordinary and relative imports, including imports in
functions and `TYPE_CHECKING` blocks. The worker check covers direct imports.
Transitive imports and runtime loading require separate tests.

- When you remove an upward import, delete its exact target from
  `APP_IMPORT_BASELINE`. Delete the module entry when its set is empty.
  The test accepts any subset of the recorded targets.
- Add new UI-free document, image, and rendering modules to `PURE_MODULES`.
  Mixed UI and parsing modules such as `documents/source_info.py` can join
  once their widget code is extracted.
- Use the shared `ThemedDialog` when it is available in `qv.preview.views`.
  Reduce the per-file `DIALOG_BASELINE` count when a raw `QDialog` call is
  removed and delete the entry at zero.
