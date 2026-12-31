"""Left collapsible folder browser panel."""

import os
import tkinter as tk
from tkinter import ttk, filedialog

from PIL import Image, ImageTk

IMG_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".tga", ".ppm"}
THUMB = 64


class FolderPanel(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, width=180)
        self.app = app
        self.root_path = None
        self.folder_states = {}   # abspath -> expanded bool
        self._thumbs = []         # keep refs
        self._thumb_cache = {}    # (path, mtime, size) -> PhotoImage
        self._pal = app.palette()

        self._bar = tk.Frame(self, bg=self._pal["panel"])
        self._bar.pack(fill="x", padx=4, pady=4)
        ttk.Button(self._bar, text="Open Folder",
                   command=self.open_folder).pack(side="left")
        self.path_lbl = tk.Label(self, text="", anchor="w", wraplength=160,
                                 fg="#888", bg=self._pal["bg"])
        self.path_lbl.pack(fill="x", padx=4)

        self.canvas = tk.Canvas(self, highlightthickness=0)
        vsb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = tk.Frame(self.canvas)
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(
            scrollregion=self.canvas.bbox("all")))
        win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=vsb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(
            win, width=e.width))
        self.canvas.bind_all("<MouseWheel>", self._on_wheel)

        self._empty = tk.Label(self.inner, text="Open a folder to browse images",
                               fg="#888", anchor="w", bg=self._pal["panel"])
        self._empty.pack(fill="x", padx=4, pady=4)

    def _on_wheel(self, e):
        # bind_all fires app-wide; only scroll when pointer is over us
        c = self.canvas
        if not c.winfo_viewable():
            return
        x0, y0 = c.winfo_rootx(), c.winfo_rooty()
        if x0 <= e.x_root < x0 + c.winfo_width() and \
                y0 <= e.y_root < y0 + c.winfo_height():
            c.yview_scroll(-1 * (e.delta // 120), "units")

    # ------------------------------------------------------------------
    def open_folder(self):
        path = filedialog.askdirectory(parent=self.app, title="Select image folder")
        if path:
            self.root_path = path
            self.path_lbl.configure(text=path)
            self.folder_states = {}
            self._thumb_cache.clear()
            self.refresh()

    def refresh(self):
        for w in self.inner.winfo_children():
            w.destroy()
        self._thumbs.clear()
        if not self.root_path:
            self._empty = tk.Label(self.inner, text="Open a folder to browse images",
                                   fg="#888", anchor="w",
                                   bg=self._pal["panel"])
            self._empty.pack(fill="x", padx=4, pady=4)
            return
        self._scan(self.root_path, 0)

    def _scan(self, path, depth, _seen=None):
        """Render folders (collapsible) then images at this level."""
        if _seen is None:
            _seen = set()
        # guard against symlink/junction cycles
        rp = os.path.realpath(path)
        if rp in _seen:
            return
        _seen = _seen | {rp}
        pal = self.app.palette()
        try:
            entries = sorted(os.listdir(path), key=lambda s: s.lower())
        except OSError:
            return
        dirs = [e for e in entries
                if os.path.isdir(os.path.join(path, e))]
        files = [e for e in entries
                 if os.path.splitext(e)[1].lower() in IMG_EXTS]

        for d in dirs:
            full = os.path.join(path, d)
            expanded = self.folder_states.get(full, depth == 0)
            self.folder_states[full] = expanded
            row = tk.Frame(self.inner, cursor="hand2",
                           bg=self._pal["panel"])
            row.pack(fill="x")
            tk.Label(row, text="v" if expanded else ">", width=2,
                     bg=self._pal["panel"], fg=pal["text"]).pack(side="left")
            tk.Label(row, text=d, anchor="w", fg=pal["text"],
                     bg=self._pal["panel"]).pack(
                side="left", fill="x", expand=True)
            row.bind("<Button-1>", lambda e, p=full: self._toggle_folder(p))
            for w in row.winfo_children():
                w.bind("<Button-1>", lambda e, p=full: self._toggle_folder(p))
            if expanded:
                self._scan(full, depth + 1, _seen)

        for f in files:
            full = os.path.join(path, f)
            item = tk.Frame(self.inner, cursor="hand2",
                            bg=self._pal["panel"])
            item.pack(fill="x", padx=(16 + depth * 12, 2), pady=1)
            thumb = self._make_thumb(full)
            if thumb is not None:
                lbl = tk.Label(item, image=thumb, bg=self._pal["panel"])
                lbl.image = thumb
                lbl.pack(side="left")
            name = tk.Label(item, text=f, anchor="w", fg=pal["text"],
                            bg=self._pal["panel"])
            name.pack(side="left", fill="x", expand=True)
            for w in item.winfo_children():
                w.bind("<Double-Button-1>",
                       lambda e, p=full: self.app.add_image_layer(p))
                w.bind("<Button-1>", lambda e, p=full, n=f: self._preview(p, n))

    def _toggle_folder(self, path):
        self.folder_states[path] = not self.folder_states.get(path, True)
        self.refresh()

    def _preview(self, path, name):
        try:
            img = Image.open(path)
            img.load()
            self.app.show_folder_preview(img, name)
        except Exception:
            pass

    def _make_thumb(self, path):
        # cache by path+mtime+size so palette changes / panel toggles
        # don't re-decode every image in the tree
        try:
            st = os.stat(path)
            key = (path, st.st_mtime, st.st_size)
        except OSError:
            key = (path, None, None)
        ent = self._thumb_cache.get(key)
        if ent is not None:
            return ent
        try:
            img = Image.open(path)
            img.thumbnail((THUMB, THUMB))
            if img.mode != "RGBA":
                img = img.convert("RGBA")
            photo = ImageTk.PhotoImage(img)
            self._thumbs.append(photo)
            if len(self._thumb_cache) > 1000:
                self._thumb_cache.clear()
            self._thumb_cache[key] = photo
            return photo
        except Exception:
            return None

    def set_palette(self, pal):
        self._pal = pal
        self.configure(bg=pal["panel"])
        self.path_lbl.configure(bg=pal["bg"])
        self._bar.configure(bg=pal["panel"])
        self.canvas.configure(bg=pal["panel"])
        self.inner.configure(bg=pal["panel"])
        self.refresh()
