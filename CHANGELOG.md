# Changelog

All notable changes to Layerist since v1.0.0.

## [Unreleased]

### Added

- **Flutter port (`layerist_app/`)** — early alpha of a cross-platform
  rewrite of the desktop app (Android/Windows targets scaffolded).
- **`build.bat`** — one-step PyInstaller build producing a standalone
  Windows executable (`builds/`).
- **Branding** — `Logo v1.png` / `Logo v1.ico` used for the window icon,
  taskbar icon, dark title bar, and app icon in dialogs.
- **Themed dialog suite** (`dialogs.py`) — dark-mode `AskDialog`,
  `ChoiceDialog` (dropdown), `SizeDialog` (width × height), all centered
  over the parent window before first paint.
- **Crash logging** (`debug.py`) — exceptions are written to
  `layerist.log`, including Tkinter callback errors via
  `report_callback_exception` (Python 3.14) / `reportCallbackException`.
- **Magenta snap guides** — snapping now shows Photoshop-style guide
  lines at canvas edges, center, and other layers' edges/centers.
- **Free transform mode** — Ctrl+T / toolbar toggle arms a persistent
  mode: click any layer to show scale/rotate/move handles; Enter commits,
  Esc cancels, second toggle commits and exits. State persists across
  restarts.
- **Click-to-select-then-drag** — clicking a layer selects it; a second
  press-and-drag moves it. Prevents accidental moves and keeps the undo
  stack clean (undo is only pushed on an actual drag).
- **Layer edit live preview** — the layer dialog applies name, blend
  mode, opacity, RGB channels, lock, and FPS changes to the canvas
  instantly; Cancel restores the original state.
- **Six scaling modes** — nearest, bilinear, bicubic, lanczos, hamming,
  and box, selectable from a dropdown (persisted in settings).
- **`--folders` CLI flag** — `python -m layerist --folders ...` seeds a
  new canvas with default folder layers.
- **MP4 export fallback** — when `imageio` isn't installed, export pipes
  PNG frames to a system `ffmpeg` instead of failing.

### Fixed

**Canvas & performance**
- High-zoom lag: the composite is now cached by a content fingerprint
  and only the *visible* doc region (+margin) is rasterized, keeping the
  bitmap ~screen-sized at any zoom.
- Scroll flicker: the bitmap is treated as a scrollable cache surface —
  it only re-crops when the viewport nears its edge, and scrollbar/pan
  trigger the check synchronously.
- Zoom sideways-jump: scrollregion + scroll position are applied *before*
  redraw so Tk never paints an intermediate "new scrollregion, old
  offset" frame.
- Zoom lag: wheel events are coalesced (~40 ms) and the raster margin
  was halved — redraws went from ~90 ms to ~24 ms at high zoom.
- Panning the canvas no longer scrolls the layer/folder panels (wheel
  events are now bounds-checked per panel).

**Transform**
- Edge transform handles (t/b/l/r) work — the aspect-ratio calculation
  no longer dies on the zero axis delta.
- Scale handles track the cursor correctly (ratios are computed
  absolute-from-press instead of compounding each motion event), and the
  opposite anchor point stays pinned.
- Transform state is cleaned up on undo/redo/delete/open-project — no
  more ghost transforms writing to orphaned layers.
- Transform cancel after a drag no longer leaves a duplicate undo entry.
- Snapping now works while transform handles are visible.

**Undo / layers / folders**
- Click-without-drag no longer pushes undo or clears the redo stack.
- Folder expand/collapse no longer pollutes undo; the visibility eye
  toggle now *does* (it changes the composite).
- Locked layers are selectable on the canvas (they just can't be dragged).
- Dragging a folder into its own descendant is rejected (was an
  infinite-recursion crash).
- Cross-parent drops land next to the target instead of the old parent's
  end; releasing a drag outside the panel cancels instead of moving the
  layer to the bottom.
- Layer thumbnails can't go stale — the cache validates the exact image
  object via weakref instead of relying on `id()` reuse.
- Folder-panel thumbnails are cached (no re-decode on theme change) and
  symlink cycles can't recurse forever.
- Duplicate layer / copy-paste edge cases fixed; `Ctrl+D` no longer
  pastes when nothing is selected.

**Dialogs & settings**
- All `tk.simpledialog` popups replaced with themed dark dialogs
  (folder creation, canvas size, scaling mode, layer rename, preset
  names) — previously they rendered light-themed.
- Folder "New Folder" cancel no longer creates a folder anyway.
- Canvas Size / Resolution is a single width×height dialog.
- Settings window dark patches fixed (labels/checkboxes/radios/text
  widgets now use the panel color, not the darker canvas color).
- Menu checkmark indicators are invisible on dark menus — the transform
  menu item now uses a visible `✓` label prefix, and the toolbar button
  shows `✓ Transform` while armed.
- Toolbar dropdown buttons no longer stay visually pressed after the
  menu closes.
- "Show left sidebar" off now also hides the Folders toolbar button.
- Keybinds can't fire inside dialogs/text fields (Delete in a rename
  box no longer deletes the layer, etc.).
- Invalid keybind entries are skipped with a log warning instead of
  crashing; settings.json is schema-sanitized on load.
- Animation preset save can't crash on a bad FPS value; the sprite-grid
  "add frame" cell counter survives deletions; "Add as Layer" uses the
  visible tab.
- Opacity percentage label updates correctly (`int + str` TypeError
  fixed); "ms/frame" garbage input no longer silently resets timing.
- Per-layer animation timing — each layer advances on its own clock
  during playback and export instead of sharing the fastest FPS.
- Fake menu accelerators (Ctrl+N/O/E) removed; `doc_scale_mode` and
  `transform_mode` are now persisted.
- Snap threshold is clamped to ≥0; canvas background tuples are
  normalized on load.
- `new_canvas` only applies default layers/folders when the checkbox is
  on, and `--layers` paths are resolved absolutely for the spawned
  process.
