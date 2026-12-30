"""Small shared dialogs: new canvas, color picker helpers."""

import os
import tkinter as tk
from tkinter import ttk, colorchooser

from PIL import Image, ImageTk, ImageDraw


def enable_dark_titlebar(widget, dark=True):
    """Ask Windows (DWM) to draw a dark/light title bar. Win10 1809+."""
    if os.name != "nt":
        return
    try:
        import ctypes
        hwnd = int(widget.wm_frame(), 16)
        value = ctypes.c_int(1 if dark else 0)
        # 20 = DWMWA_USE_IMMERSIVE_DARK_MODE (newer), 19 = legacy attr
        for attr in (20, 19):
            hr = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, attr, ctypes.byref(value), ctypes.sizeof(value))
            if hr == 0:
                break
    except Exception:
        pass


def palette_of(widget):
    """Find the app palette by walking up the widget hierarchy."""
    w = widget
    while w is not None:
        if hasattr(w, "palette"):
            return w.palette()
        w = getattr(w, "master", None)
    return {"bg": "#161616", "panel": "#1f1f1f", "text": "#e8e8e8",
            "canvas": "#0c0c0c"}


def ask_color(parent, title="Choose color", initial="#ffffff"):
    """Return (r,g,b,a) tuple or None."""
    color = colorchooser.askcolor(color=initial, parent=parent, title=title)
    if color is None or color[0] is None:
        return None
    r, g, b = color[0]
    # askcolor hex may include alpha rarely; default opaque
    return (r, g, b, 255)


def color_to_hex(c):
    r, g, b = c[0], c[1], c[2]
    return "#%02x%02x%02x" % (r, g, b)


class NewCanvasDialog(tk.Toplevel):
    def __init__(self, parent, settings, on_create):
        super().__init__(parent)
        self.title("New Canvas")
        self.resizable(False, False)
        self.result = None
        self.on_create = on_create
        self.transient(parent)
        self.grab_set()
        pal = palette_of(parent)
        self.configure(bg=pal["bg"])
        enable_dark_titlebar(self, dark=pal.get("dark", True))

        nc = settings["new_canvas"]
        frm = ttk.Frame(self, padding=12)
        frm.pack(fill="both", expand=True)

        ttk.Label(frm, text="Width:").grid(row=0, column=0, sticky="w")
        self.w_var = tk.StringVar(value=str(nc.get("width", 800)))
        ttk.Entry(frm, textvariable=self.w_var, width=10).grid(row=0, column=1)
        ttk.Label(frm, text="Height:").grid(row=1, column=0, sticky="w")
        self.h_var = tk.StringVar(value=str(nc.get("height", 600)))
        ttk.Entry(frm, textvariable=self.h_var, width=10).grid(row=1, column=1)

        ttk.Label(frm, text="Background:").grid(row=2, column=0, sticky="w")
        self.bg = tuple(nc.get("bg", [255, 255, 255, 255]))
        self.bg_btn = tk.Button(frm, width=8, relief="raised",
                                command=self._pick_bg)
        self.bg_btn.grid(row=2, column=1, sticky="w")
        self._update_bg_btn()

        ttk.Label(frm, text="Add default layers:").grid(row=3, column=0,
                                                       columnspan=2, sticky="w")
        self.layers_var = tk.BooleanVar(value=bool(settings["default_layers"]))
        ttk.Checkbutton(frm, text="Include saved default layers/folders",
                        variable=self.layers_var).grid(row=4, column=0,
                                                       columnspan=2, sticky="w")

        btns = ttk.Frame(frm)
        btns.grid(row=5, column=0, columnspan=2, pady=(10, 0))
        ttk.Button(btns, text="Create", command=self._ok).pack(side="left", padx=4)
        ttk.Button(btns, text="Cancel", command=self.destroy).pack(side="left")

        self.protocol("WM_DELETE_WINDOW", self.destroy)

    def _pick_bg(self):
        c = ask_color(self, "Canvas background", color_to_hex(self.bg))
        if c:
            self.bg = c
            self._update_bg_btn()

    def _update_bg_btn(self):
        self.bg_btn.configure(bg=color_to_hex(self.bg))

    def _ok(self):
        try:
            w = max(1, int(self.w_var.get()))
            h = max(1, int(self.h_var.get()))
        except ValueError:
            return
        self.result = {"width": w, "height": h, "bg": self.bg,
                       "default_layers": self.layers_var.get()}
        if self.on_create:
            self.on_create(self.result)
        self.destroy()


class ColorPatchDialog(tk.Toplevel):
    """Generic 'choose color' popup returning via callback."""

    def __init__(self, parent, title, initial, on_pick):
        super().__init__(parent)
        self.title(title)
        self.resizable(False, False)
        self.on_pick = on_pick
        self.transient(parent)
        self.grab_set()
        pal = palette_of(parent)
        self.configure(bg=pal["bg"])
        enable_dark_titlebar(self, dark=pal.get("dark", True))
        frm = ttk.Frame(self, padding=12)
        frm.pack(fill="both", expand=True)
        self.preview = tk.Canvas(frm, width=200, height=60, highlightthickness=1,
                                 highlightbackground="#666")
        self.preview.pack()
        self.hex_var = tk.StringVar()
        ttk.Entry(frm, textvariable=self.hex_var, width=10).pack(pady=6)
        ttk.Button(frm, text="Pick...", command=self._pick).pack()
        self._color = initial
        self._draw()

    def _draw(self):
        self.preview.delete("all")
        self.preview.create_rectangle(0, 0, 200, 60,
                                      fill=color_to_hex(self._color),
                                      outline="")

    def _pick(self):
        c = ask_color(self, "Color", color_to_hex(self._color))
        if c:
            self._color = c
            self.hex_var.set(color_to_hex(c))
            self._draw()
            self.on_pick(c)
