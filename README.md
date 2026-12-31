# Layerist

A visually simple Python GUI for layering images.

- Layer images & animations.
- Blend modes, opacity, RGB channel, locking.
- On-canvas transform handles (scale / rotate / move), snapping.
- Animation editor: frame lists or sprite sheets (grid cut + manual frames + lasso/polygon sprite separation)
- Export to PNG / GIF / MP4, save/load projects as XML

## Requirements

- Python 3.10+
- Pillow (`pip install pillow`)
- imageio + imageio-ffmpeg (only needed for MP4 export):
  `pip install imageio imageio-ffmpeg`

## Run

```powershell
run.bat
```

or directly:

```python
python layerist.pyw
```
```python
python -m layerist
```

## Build / package (optional)

To produce a standalone `.exe` (no Python install needed):

```python
pip install pyinstaller
pyinstaller --noconsole --onefile --name Layerist layerist.pyw
```

Output lands in `dist\Layerist.exe`.
