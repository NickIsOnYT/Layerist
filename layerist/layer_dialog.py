"""Edit layer / folder popup."""

import tkinter as tk
from tkinter import ttk

from .model import BLEND_MODES
from .dialogs import palette_of, enable_dark_titlebar


class LayerDialog(tk.Toplevel):
    """Edit properties of a layer or folder."""

    def __init__(self, parent, layer, app):
        super().__init__(parent)
        self.layer = layer
        self.app = app
        self.title("Edit " + ("Folder" if layer.is_folder else "Layer"))
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        pal = palette_of(parent)
        self.configure(bg=pal["bg"])
        enable_dark_titlebar(self, dark=pal.get("dark", True))

        # snapshot for cancel + undo (values are applied live as edited)
        self._orig = self._capture()
        self._doc_snap = app.doc.snapshot()

        frm = ttk.Frame(self, padding=12)
        frm.pack(fill="both", expand=True)

        ttk.Label(frm, text="Name:").grid(row=0, column=0, sticky="w")
        self.name_var = tk.StringVar(value=layer.name)
        ttk.Entry(frm, textvariable=self.name_var, width=24).grid(
            row=0, column=1, sticky="w")

        self.locked_var = tk.BooleanVar(value=layer.locked)
        ttk.Checkbutton(frm, text="Locked (no move / reorder)",
                        variable=self.locked_var).grid(row=1, column=0,
                                                       columnspan=2, sticky="w")

        self._vars = [self.name_var, self.locked_var]
        if not layer.is_folder:
            ttk.Label(frm, text="Blend mode:").grid(row=2, column=0, sticky="w")
            self.blend_var = tk.StringVar(value=layer.blend)
            ttk.Combobox(frm, textvariable=self.blend_var, width=14,
                         values=BLEND_MODES, state="readonly").grid(
                row=2, column=1, sticky="w")

            ttk.Label(frm, text="Opacity:").grid(row=3, column=0, sticky="w")
            self.opacity_var = tk.IntVar(value=layer.opacity)
            self._op_label = ttk.Label(frm, text=f"{layer.opacity}%")
            ttk.Scale(frm, from_=0, to=100, variable=self.opacity_var,
                      orient="horizontal", length=160,
                      command=lambda v: self._op_label.configure(
                          text=f"{int(float(v))}%")).grid(
                row=3, column=1, sticky="w")
            self._op_label.grid(row=3, column=2)

            ttk.Label(frm, text="Channels:").grid(row=4, column=0, sticky="w")
            chfrm = ttk.Frame(frm)
            chfrm.grid(row=4, column=1, sticky="w")
            self.ch_vars = {}
            for i, key in enumerate(("r", "g", "b")):
                var = tk.BooleanVar(value=layer.channels.get(key, True))
                self.ch_vars[key] = var
                ttk.Checkbutton(chfrm, text=key.upper(), variable=var).grid(
                    row=0, column=i)

            self.preview_var = tk.BooleanVar(value=layer.preview)
            ttk.Checkbutton(frm, text="Preview (eye toggle)",
                            variable=self.preview_var).grid(row=5, column=0,
                                                           columnspan=2,
                                                           sticky="w")

            if layer.is_animation:
                ttk.Label(frm, text="FPS:").grid(row=6, column=0, sticky="w")
                self.fps_var = tk.StringVar(value=str(layer.fps))
                ttk.Entry(frm, textvariable=self.fps_var, width=8).grid(
                    row=6, column=1, sticky="w")
                ttk.Label(frm, text="or ms/frame:").grid(row=6, column=2,
                                                        sticky="w")
                self.ms_var = tk.StringVar(value=str(layer.frame_ms or ""))
                ttk.Entry(frm, textvariable=self.ms_var, width=8).grid(
                    row=6, column=3, sticky="w")

            self._vars += [self.blend_var, self.opacity_var,
                           self.preview_var, *self.ch_vars.values()]
            if layer.is_animation:
                self._vars += [self.fps_var, self.ms_var]

        for var in self._vars:
            var.trace_add("write", lambda *a: self._live())

        btns = ttk.Frame(frm)
        btns.grid(row=10, column=0, columnspan=4, pady=(12, 0))
        ttk.Button(btns, text="OK", command=self._ok).pack(side="left", padx=4)
        ttk.Button(btns, text="Cancel", command=self._cancel).pack(
            side="left")
        self.protocol("WM_DELETE_WINDOW", self._cancel)

    # ------------------------------------------------------------------
    def _capture(self):
        l = self.layer
        d = {"name": l.name, "locked": l.locked}
        if not l.is_folder:
            d.update(blend=l.blend, opacity=l.opacity,
                     channels=dict(l.channels), preview=l.preview)
            if l.is_animation:
                d.update(fps=l.fps, frame_ms=l.frame_ms)
        return d

    def _restore(self):
        l = self.layer
        o = self._orig
        l.name, l.locked = o["name"], o["locked"]
        if not l.is_folder:
            l.blend, l.opacity = o["blend"], o["opacity"]
            l.channels, l.preview = dict(o["channels"]), o["preview"]
            if l.is_animation:
                l.fps, l.frame_ms = o["fps"], o["frame_ms"]

    def _live(self):
        """Apply current widget values to the layer and repaint."""
        layer = self.layer
        layer.name = self.name_var.get() or layer.name
        layer.locked = self.locked_var.get()
        if not layer.is_folder:
            layer.blend = self.blend_var.get()
            layer.opacity = self.opacity_var.get()
            layer.channels = {k: v.get() for k, v in self.ch_vars.items()}
            layer.preview = self.preview_var.get()
            if layer.is_animation:
                try:
                    layer.fps = float(self.fps_var.get())
                except ValueError:
                    pass
                try:
                    layer.frame_ms = int(self.ms_var.get() or 0)
                except ValueError:
                    layer.frame_ms = 0
        self.app.layer_panel.refresh()
        self.app.redraw()

    def _ok(self):
        # values were applied live; record the pre-edit snapshot for undo
        # (skip if nothing actually changed)
        if self._capture() != self._orig:
            self.app.undo_stack.append(self._doc_snap)
            if len(self.app.undo_stack) > 60:
                self.app.undo_stack.pop(0)
            self.app.redo_stack.clear()
            self.app._dirty = True
        self.destroy()

    def _cancel(self):
        self._restore()
        self.app.layer_panel.refresh()
        self.app.redraw()
        self.destroy()
