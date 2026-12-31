"""Photoshop-style Free Transform dialog for a layer."""

import tkinter as tk
from tkinter import ttk

from .dialogs import palette_of, enable_dark_titlebar
from .model import transform_image


class TransformDialog(tk.Toplevel):
    def __init__(self, parent, layer, app):
        super().__init__(parent)
        self.layer = layer
        self.app = app
        self.title(f"Transform — {layer.name}")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        pal = palette_of(parent)
        self.configure(bg=pal["bg"])
        enable_dark_titlebar(self, dark=pal.get("dark", True))

        frm = ttk.Frame(self, padding=14)
        frm.pack(fill="both", expand=True)

        ttk.Label(frm, text="Scale X %:").grid(row=0, column=0, sticky="w",
                                               pady=3)
        self.sx_var = tk.StringVar(value="100")
        self.sx_entry = ttk.Entry(frm, textvariable=self.sx_var, width=8)
        self.sx_entry.grid(row=0, column=1, sticky="w")

        ttk.Label(frm, text="Scale Y %:").grid(row=1, column=0, sticky="w",
                                               pady=3)
        self.sy_var = tk.StringVar(value="100")
        self.sy_entry = ttk.Entry(frm, textvariable=self.sy_var, width=8)
        self.sy_entry.grid(row=1, column=1, sticky="w")

        self.uniform_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(frm, text="Constrain proportions",
                        variable=self.uniform_var,
                        command=self._uniform).grid(row=2, column=0,
                                                    columnspan=2, sticky="w")

        ttk.Label(frm, text="Rotate °:").grid(row=3, column=0, sticky="w",
                                              pady=3)
        self.angle_var = tk.StringVar(value="0")
        ttk.Entry(frm, textvariable=self.angle_var, width=8).grid(
            row=3, column=1, sticky="w")

        ttk.Label(frm, text="Flip:").grid(row=4, column=0, sticky="w", pady=3)
        flipf = ttk.Frame(frm)
        flipf.grid(row=4, column=1, sticky="w")
        self.fh_var = tk.BooleanVar()
        self.fv_var = tk.BooleanVar()
        ttk.Checkbutton(flipf, text="Horizontal", variable=self.fh_var).pack(
            side="left")
        ttk.Checkbutton(flipf, text="Vertical", variable=self.fv_var).pack(
            side="left", padx=6)

        btns = ttk.Frame(frm)
        btns.grid(row=5, column=0, columnspan=2, pady=(14, 0))
        ttk.Button(btns, text="Apply", command=self._apply).pack(side="left",
                                                                padx=4)
        ttk.Button(btns, text="Cancel", command=self.destroy).pack(side="left")

        # keep Y in sync while uniform is on
        self._last = {"sx": "100", "sy": "100"}
        self.sx_entry.bind("<KeyRelease>", self._sync_sy)
        self.sy_entry.bind("<KeyRelease>", self._sync_sx)
        self.protocol("WM_DELETE_WINDOW", self.destroy)

    def _uniform(self):
        if self.uniform_var.get():
            try:
                self.sy_var.set(self.sx_var.get())
            except Exception:
                pass

    def _sync_sy(self, event=None):
        if self.uniform_var.get():
            self.sy_var.set(self.sx_var.get())

    def _sync_sx(self, event=None):
        if self.uniform_var.get():
            self.sx_var.set(self.sy_var.get())

    def _apply(self):
        try:
            sx = float(self.sx_var.get() or 100)
            sy = float(self.sy_var.get() or 100)
            ang = float(self.angle_var.get() or 0)
        except ValueError:
            return
        self.app.push_undo()
        layer = self.layer
        targets = layer.frames if layer.is_animation and layer.frames else None
        old = None
        if targets:
            old = [transform_image(f, sx, sy, ang, self.fh_var.get(),
                                   self.fv_var.get()) for f in targets]
            # keep center anchored
            fw = targets[0].width
            cx, cy = layer.x + fw / 2, layer.y + targets[0].height / 2
            layer.frames = old
            layer.x = int(round(cx - old[0].width / 2))
            layer.y = int(round(cy - old[0].height / 2))
        elif layer.image is not None:
            ow, oh = layer.image.size
            cx, cy = layer.x + ow / 2, layer.y + oh / 2
            layer.image = transform_image(layer.image, sx, sy, ang,
                                          self.fh_var.get(), self.fv_var.get())
            layer.x = int(round(cx - layer.image.width / 2))
            layer.y = int(round(cy - layer.image.height / 2))
        self.app.layer_panel.refresh()
        self.app.redraw()
        self.app.log.info("Transformed layer '%s'", layer.name)
        self.destroy()
