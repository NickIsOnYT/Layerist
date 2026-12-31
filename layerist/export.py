"""Export dialog: PNG / GIF / MP4."""

import os
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from PIL import Image

from .dialogs import palette_of, enable_dark_titlebar


def max_frames(doc):
    n = 1
    for layer in doc.iter_drawables():
        if layer.is_animation and layer.frames:
            n = max(n, len(layer.frames))
    return n


def _anim_duration_ms(doc):
    best = None
    for layer in doc.iter_drawables():
        if layer.is_animation and layer.frames:
            ms = layer.frame_duration() * 1000
            best = ms if best is None else min(best, ms)
    return best or 100


class ExportDialog(tk.Toplevel):
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.doc = app.doc
        self.title("Export")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        pal = palette_of(parent)
        self.configure(bg=pal["bg"])
        enable_dark_titlebar(self, dark=pal.get("dark", True))

        frm = ttk.Frame(self, padding=12)
        frm.pack(fill="both", expand=True)

        self.fmt = tk.StringVar(value="png")
        for i, f in enumerate(("png", "gif", "mp4")):
            ttk.Radiobutton(frm, text=f.upper(), value=f,
                            variable=self.fmt,
                            command=self._fmt_changed).grid(
                row=0, column=i, padx=8)

        # PNG frame picker
        self.frame_row = ttk.Frame(frm)
        self.frame_row.grid(row=1, column=0, columnspan=3, pady=6, sticky="w")
        ttk.Label(self.frame_row, text="Animation frame:").pack(side="left")
        self.frame_var = tk.StringVar(value="0")
        self.frame_entry = ttk.Entry(self.frame_row, textvariable=self.frame_var,
                                     width=6)
        self.frame_entry.pack(side="left", padx=4)
        self.frame_lbl = ttk.Label(self.frame_row, text="")
        self.frame_lbl.pack(side="left")

        self.scale_var = tk.IntVar(value=1)
        self.scale_row = ttk.Frame(frm)
        self.scale_row.grid(row=2, column=0, columnspan=3, pady=4, sticky="w")
        ttk.Label(self.scale_row, text="Scale:").pack(side="left")
        ttk.Spinbox(self.scale_row, from_=1, to=8, textvariable=self.scale_var,
                    width=4).pack(side="left", padx=4)
        ttk.Label(self.scale_row, text="x").pack(side="left")

        btns = ttk.Frame(frm)
        btns.grid(row=3, column=0, columnspan=3, pady=(12, 0))
        ttk.Button(btns, text="Export...", command=self._export).pack(
            side="left", padx=4)
        ttk.Button(btns, text="Cancel", command=self.destroy).pack(side="left")

        self._fmt_changed()
        self.protocol("WM_DELETE_WINDOW", self.destroy)

    def _fmt_changed(self):
        has_anim = max_frames(self.doc) > 1
        show_frame = self.fmt.get() == "png" and has_anim
        if show_frame:
            self.frame_row.grid()
            self.frame_lbl.configure(text=f"(0-{max_frames(self.doc)-1})")
        else:
            self.frame_row.grid_remove()
        self.scale_row.grid() if self.fmt.get() != "gif" else self.scale_row.grid_remove()

    def _export(self):
        fmt = self.fmt.get()
        exts = {"png": "PNG files (*.png)", "gif": "GIF files (*.gif)",
                "mp4": "MP4 files (*.mp4)"}
        path = filedialog.asksaveasfilename(
            parent=self, defaultextension="." + fmt,
            filetypes=[(exts[fmt], "*." + fmt), ("All files", "*.*")])
        if not path:
            return
        try:
            scale = max(1, int(self.scale_var.get()))
            if fmt == "png":
                idx = 0
                if max_frames(self.doc) > 1:
                    idx = int(self.frame_var.get() or 0)
                img = self.app.render_frame(idx)
                if scale != 1:
                    img = img.resize((img.width * scale, img.height * scale),
                                     Image.NEAREST)
                img.save(path, "PNG")
            elif fmt == "gif":
                n = max_frames(self.doc)
                frames = []
                for i in range(n):
                    img = self.app.render_frame(i).convert("RGB")
                    frames.append(img)
                dur = int(_anim_duration_ms(self.doc))
                frames[0].save(path, save_all=True, append_images=frames[1:],
                               duration=dur, loop=0, disposal=2)
            elif fmt == "mp4":
                self._export_mp4(path, n)
            messagebox.showinfo("Export", f"Saved to {path}", parent=self)
            self.destroy()
        except Exception as exc:
            messagebox.showerror("Export failed", str(exc), parent=self)

    def _export_mp4(self, path, n):
        duration = _anim_duration_ms(self.doc) / 1000.0
        fps = 1.0 / duration
        try:
            import imageio.v2 as imageio
            with imageio.get_writer(path, fps=fps, codec="libx264",
                                    quality=8) as writer:
                for i in range(n):
                    img = self.app.render_frame(i).convert("RGB")
                    writer.append_data(img)
            return
        except ImportError:
            pass
        # fallback: pipe PNG frames into a system ffmpeg
        import shutil
        import subprocess
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise RuntimeError(
                "MP4 export needs 'imageio' (pip install imageio "
                "imageio-ffmpeg) or ffmpeg on PATH")
        cmd = [ffmpeg, "-y", "-f", "image2pipe", "-framerate",
               f"{fps:.4f}", "-i", "pipe:0",
               "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags",
               "+faststart", path]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        try:
            for i in range(n):
                img = self.app.render_frame(i).convert("RGB")
                img.save(proc.stdin, "PNG")
            proc.stdin.close()
        except Exception:
            proc.kill()
            raise
        if proc.wait() != 0:
            raise RuntimeError("ffmpeg failed to encode the MP4")
