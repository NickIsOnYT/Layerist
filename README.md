# Layerist

A visually simple Python GUI for layering images — Photoshop-lite.

- Layer images, animations, and folders with drag-and-drop reordering
- Blend modes, opacity, RGB channel toggles, locking, and preview toggles
- On-canvas transform handles (scale / rotate / move), snapping, undo/redo
- Animation editor: frame lists or sprite sheets (grid cut + manual frames +
  lasso/polygon sprite separation)
- Export to PNG / GIF / MP4, save/load projects as XML
- Settings persisted in `%APPDATA%\Layerist` (theme, keybinds, defaults)

## Requirements

- Python 3.10+
- Pillow (`pip install pillow`)
- imageio + imageio-ffmpeg (only needed for MP4 export):
  `pip install imageio imageio-ffmpeg`

## Run

```
run.bat            # Windows: launches without a console
```

or directly:

```
python layerist.pyw
# or
python -m layerist
```

## Build / package (optional)

To produce a standalone `.exe` (no Python install needed):

```
pip install pyinstaller
pyinstaller --noconsole --onefile --name Layerist layerist.pyw
```

Output lands in `dist\Layerist.exe`.

## Project layout

```
layerist.pyw        # windowed entry point (used by run.bat)
run.bat             # launcher
layerist/
  app.py            # main window, canvas, toolbar, keybinds
  model.py          # layers, folders, compositing, XML project IO
  settings.py       # %APPDATA% settings
  layer_panel.py    # right-side layers GUI
  folder_panel.py   # left image-folder browser
  anim_dialog.py    # animation + sprite sheet editor
  layer_dialog.py   # edit layer popup
  transform.py      # numeric transform dialog
  settings_dialog.py
  export.py         # PNG/GIF/MP4 export
  debug.py          # debug console + crash-safe logging
  dialogs.py        # shared dialogs, dark titlebar helper
```
