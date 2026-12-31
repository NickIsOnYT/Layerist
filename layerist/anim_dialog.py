"""Animation popup: import frames, reorder, FPS/ms, preview, sprite sheets."""

import os
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from PIL import Image, ImageTk, ImageDraw

IMG_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".tga"}


def _load(path):
    img = Image.open(path)
    img.load()
    return img.convert("RGBA")


class AnimationDialog(tk.Toplevel):
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.title("Add Animation")
        # clamp to the screen so buttons can't open off-screen
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry("%dx%d" % (min(820, max(400, sw - 60)),
                                 min(620, max(400, sh - 120))))
        self.transient(parent)
        from .dialogs import (palette_of, enable_dark_titlebar,
                              ScrollableFrame)
        pal = palette_of(parent)
        self.configure(bg=pal["bg"])
        enable_dark_titlebar(self, dark=pal.get("dark", True))

        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=6, pady=6)

        frames_holder = ScrollableFrame(self.nb, padding=4)
        self.nb.add(frames_holder, text=" Frames ")
        self.frames_tab = FramesTab(frames_holder.inner, self)
        self.frames_tab.pack(fill="both", expand=True)

        sheet_holder = ScrollableFrame(self.nb, padding=4)
        self.nb.add(sheet_holder, text=" Sprite Sheet ")
        self.sheet_tab = SpriteSheetTab(sheet_holder.inner, self)
        self.sheet_tab.pack(fill="both", expand=True)

        btns = ttk.Frame(self)
        btns.pack(fill="x", padx=6, pady=(0, 6))
        ttk.Button(btns, text="Add as Layer",
                   command=self._add_layer).pack(side="left", padx=4)
        ttk.Button(btns, text="Close", command=self.destroy).pack(side="right")

    def _add_layer(self):
        # use whichever tab is actually visible — a populated sprite
        # sheet must not hijack frames built in the Frames tab
        if self.nb.index(self.nb.select()) == 1:
            if not self.sheet_tab.produces_frames():
                messagebox.showinfo("Animation", "No frames defined on "
                                    "the Sprite Sheet tab.", parent=self)
                return
            frames, fps, ms = self.sheet_tab.get_animation()
        else:
            frames, fps, ms = self.frames_tab.get_animation()
        if not frames:
            messagebox.showinfo("Animation", "No frames to add.", parent=self)
            return
        self.app.add_animation_layer_from(frames, fps=fps, frame_ms=ms,
                                          name="Animation")
        self.destroy()


# ---------------------------------------------------------------------------
# Frames tab
# ---------------------------------------------------------------------------

class FramesTab(tk.Frame):
    def __init__(self, parent, dialog):
        super().__init__(parent)
        self.dialog = dialog
        self.paths = []
        self._photos = []
        self._after_id = None

        left = ttk.Frame(self)
        left.pack(side="left", fill="y", padx=4, pady=4)
        btns = ttk.Frame(left)
        btns.pack(fill="x", pady=4)
        ttk.Button(btns, text="Add Images...", command=self._add).pack(fill="x", pady=2)
        ttk.Button(btns, text="Remove", command=self._remove).pack(fill="x", pady=2)
        ttk.Button(btns, text="Up", command=lambda: self._move(-1)).pack(side="left", padx=2)
        ttk.Button(btns, text="Down", command=lambda: self._move(1)).pack(side="left", padx=2)

        self.listbox = tk.Listbox(left, width=34, height=20)
        self.listbox.pack(fill="both", expand=True)
        self.listbox.bind("<<ListboxSelect>>", lambda e: self._show_preview())

        # settings row
        setf = ttk.LabelFrame(self, text="Playback", padding=6)
        setf.pack(side="top", fill="x", padx=4, pady=4)
        ttk.Label(setf, text="FPS:").grid(row=0, column=0, sticky="w")
        self.fps_var = tk.StringVar(value="10")
        ttk.Entry(setf, textvariable=self.fps_var, width=8).grid(row=0, column=1)
        ttk.Label(setf, text="or ms/frame:").grid(row=0, column=2, padx=(12, 0))
        self.ms_var = tk.StringVar(value="")
        ttk.Entry(setf, textvariable=self.ms_var, width=8).grid(row=0, column=3)

        self.bg = tuple(dialog.app.settings["animation_defaults"]["bg"])
        bgf = ttk.Frame(setf)
        bgf.grid(row=1, column=0, columnspan=4, pady=(6, 0), sticky="w")
        ttk.Label(bgf, text="Preview bg:").pack(side="left")
        self.bg_btn = tk.Button(bgf, width=6, relief="raised",
                                command=self._pick_bg)
        self.bg_btn.pack(side="left", padx=4)
        self._update_bg_btn()
        self.play_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(bgf, text="Play preview",
                        variable=self.play_var,
                        command=self._toggle_play).pack(side="left", padx=8)

        # preview
        pv = ttk.LabelFrame(self, text="Preview", padding=4)
        pv.pack(side="left", fill="both", expand=True, padx=4, pady=4)
        self.preview = tk.Canvas(pv, bg="#333", highlightthickness=0)
        self.preview.pack(fill="both", expand=True)

        self._idx = 0
        self.preview.bind("<Configure>", lambda e: self._show_preview())

    # -- list management ---------------------------------------------------
    def _add(self):
        paths = filedialog.askopenfilenames(
            parent=self.dialog, title="Select frames",
            filetypes=[("Images", " ".join("*." + e for e in IMG_EXTS))])
        if not paths:
            return
        self.paths.extend(paths)
        self.listbox.delete(0, "end")
        self.listbox.insert("end", *[os.path.basename(p) for p in self.paths])
        self._show_preview()

    def _remove(self):
        sel = list(self.listbox.curselection())
        for i in reversed(sel):
            del self.paths[i]
        self.listbox.delete(0, "end")
        self.listbox.insert("end", *[os.path.basename(p) for p in self.paths])
        self._show_preview()

    def _move(self, delta):
        sel = self.listbox.curselection()
        if not sel:
            return
        i = sel[0]
        j = i + delta
        if 0 <= j < len(self.paths):
            self.paths[i], self.paths[j] = self.paths[j], self.paths[i]
            self.listbox.delete(0, "end")
            self.listbox.insert("end", *[os.path.basename(p) for p in self.paths])
            self.listbox.selection_clear(0, "end")
            self.listbox.selection_set(j)

    # -- preview -------------------------------------------------------------
    def _pick_bg(self):
        from .dialogs import ask_color, color_to_hex
        c = ask_color(self.dialog, "Preview background", color_to_hex(self.bg))
        if c:
            self.bg = c
            self._update_bg_btn()
            self._show_preview()

    def _update_bg_btn(self):
        from .dialogs import color_to_hex
        self.bg_btn.configure(bg=color_to_hex(self.bg))

    def _current(self):
        if not self.paths:
            return None
        sel = self.listbox.curselection()
        i = sel[0] if sel else self._idx
        i = max(0, min(i, len(self.paths) - 1))
        try:
            return _load(self.paths[i])
        except Exception:
            return None

    def _show_preview(self):
        self._stop_play()
        img = self._current()
        self.preview.delete("all")
        self._photos.clear()
        if img is None:
            return
        w = max(1, self.preview.winfo_width())
        h = max(1, self.preview.winfo_height())
        scale = min(w / img.width, h / img.height, 4.0)
        disp = img.resize((max(1, int(img.width * scale)),
                           max(1, int(img.height * scale))),
                          Image.NEAREST)
        bg = Image.new("RGBA", disp.size, self.bg)
        bg.alpha_composite(disp)
        photo = ImageTk.PhotoImage(bg)
        self._photos.append(photo)
        self.preview.create_image(w // 2, h // 2, image=photo)

    def _toggle_play(self):
        if self.play_var.get():
            self._tick()
        else:
            self._stop_play()

    def _tick(self):
        if not self.play_var.get():
            return
        try:
            fps = float(self.fps_var.get() or 10)
            ms = int(self.ms_var.get() or 0)
            delay = ms if ms > 0 else int(1000 / max(fps, 0.1))
        except ValueError:
            delay = 100
        if self.paths:
            self._idx = (self._idx + 1) % len(self.paths)
            self.listbox.selection_clear(0, "end")
            self.listbox.selection_set(self._idx)
            self._show_frame_only()
        self._after_id = self.after(delay, self._tick)

    def _show_frame_only(self):
        # like _show_preview but without stopping playback
        img = self._current()
        self.preview.delete("all")
        self._photos.clear()
        if img is None:
            return
        w = max(1, self.preview.winfo_width())
        h = max(1, self.preview.winfo_height())
        scale = min(w / img.width, h / img.height, 4.0)
        disp = img.resize((max(1, int(img.width * scale)),
                           max(1, int(img.height * scale))),
                          Image.NEAREST)
        bg = Image.new("RGBA", disp.size, self.bg)
        bg.alpha_composite(disp)
        photo = ImageTk.PhotoImage(bg)
        self._photos.append(photo)
        self.preview.create_image(w // 2, h // 2, image=photo)

    def _stop_play(self):
        if self._after_id:
            self.after_cancel(self._after_id)
            self._after_id = None

    def get_animation(self):
        frames = []
        for p in self.paths:
            try:
                frames.append(_load(p))
            except Exception:
                pass
        fps, ms = 10.0, 0
        try:
            fps = float(self.fps_var.get() or 10)
        except ValueError:
            pass
        try:
            ms = int(self.ms_var.get() or 0)
        except ValueError:
            ms = 0
        return frames, fps, ms


# ---------------------------------------------------------------------------
# Sprite sheet tab
# ---------------------------------------------------------------------------

class SpriteSheetTab(tk.Frame):
    """Grid-based frame cutting + manual box select + sprite separation."""

    PREVIEW_W, PREVIEW_H = 460, 340

    def __init__(self, parent, dialog):
        super().__init__(parent)
        self.dialog = dialog
        self.image = None          # PIL RGBA, full res
        self.photo = None
        self.scale = 1.0           # preview px per image px
        self.ox = self.oy = 0      # letterbox offset on canvas
        self.cols = tk.IntVar(value=4)
        self.rows = tk.IntVar(value=1)
        self.frames = []           # list of (x,y,w,h) in image coords; None entry = full
        self.sel_frame = None
        self._next_idx = 0         # next grid cell — survives deletions
        self.mode = "none"         # 'none' | 'edit_frame' | 'box' | 'polygon' | 'lasso'
        self.drag_start = None
        self.drag_rect = None
        self.poly_points = []      # image coords
        self.lasso_points = []
        self._photos = []

        left = ttk.Frame(self)
        left.pack(side="left", fill="y", padx=4, pady=4)

        ttk.Button(left, text="Open Sprite Sheet...",
                   command=self._open).pack(fill="x", pady=2)
        info = ttk.LabelFrame(left, text="Grid", padding=6)
        info.pack(fill="x", pady=4)
        ttk.Label(info, text="Columns:").grid(row=0, column=0, sticky="w")
        ttk.Spinbox(info, from_=1, to=64, textvariable=self.cols, width=5,
                    command=self._grid_changed).grid(row=0, column=1)
        ttk.Label(info, text="Rows:").grid(row=1, column=0, sticky="w")
        ttk.Spinbox(info, from_=1, to=64, textvariable=self.rows, width=5,
                    command=self._grid_changed).grid(row=1, column=1)
        ttk.Label(info, text="(grid lines are preview only)").grid(
            row=2, column=0, columnspan=2, sticky="w")

        fl = ttk.LabelFrame(left, text="Frames", padding=6)
        fl.pack(fill="both", expand=True, pady=4)
        self.frame_list = tk.Listbox(fl, width=24, height=10)
        self.frame_list.pack(fill="both", expand=True)
        self.frame_list.bind("<<ListboxSelect>>", self._frame_selected)
        bf = ttk.Frame(fl)
        bf.pack(fill="x", pady=4)
        ttk.Button(bf, text="+ Frame", command=self._add_frame).pack(side="left", padx=2)
        ttk.Button(bf, text="Edit", command=self._edit_frame).pack(side="left", padx=2)
        ttk.Button(bf, text="Del", command=self._del_frame).pack(side="left", padx=2)

        sep = ttk.LabelFrame(left, text="Separate Sprites", padding=6)
        sep.pack(fill="x", pady=4)
        self.tool = tk.StringVar(value="off")
        for name in ("off", "box", "polygon", "lasso"):
            ttk.Radiobutton(sep, text=name.title(), value=name,
                            variable=self.tool).grid(sticky="w")
        ttk.Label(sep, text="Draw on preview; each\nselection becomes a layer",
                  foreground="#888").grid(row=3, column=0, sticky="w", pady=4)
        ttk.Button(sep, text="Clear selection",
                   command=self._clear_poly).grid(row=4, column=0, pady=2)

        pv = ttk.LabelFrame(self, text="Preview (drag to box-select)", padding=4)
        pv.pack(side="left", fill="both", expand=True, padx=4, pady=4)
        self.canvas = tk.Canvas(pv, width=self.PREVIEW_W, height=self.PREVIEW_H,
                                bg="#2b2b2b", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda e: self._redraw())
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._motion)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.canvas.bind("<Double-Button-1>", self._double)

        # status
        self.status = tk.StringVar(value="Open a sprite sheet image to begin.")
        ttk.Label(self, textvariable=self.status).pack(side="bottom", anchor="w",
                                                     padx=6, pady=2)

    # -- image loading -------------------------------------------------------
    def _open(self):
        path = filedialog.askopenfilename(
            parent=self.dialog, title="Select sprite sheet",
            filetypes=[("Images", " ".join("*." + e for e in IMG_EXTS))])
        if not path:
            return
        try:
            self.image = _load(path)
        except Exception as exc:
            messagebox.showerror("Error", str(exc), parent=self.dialog)
            return
        # default grid guess
        self.cols.set(4)
        self.rows.set(max(1, round(self.image.height /
                                   max(1, self.image.width / 4))))
        self.frames = []
        self._next_idx = 0
        self.frame_list.delete(0, "end")
        self._redraw()
        self.status.set(f"{os.path.basename(path)} — {self.image.width}x{self.image.height}")

    # -- coordinate mapping ----------------------------------------------------
    def _img_to_canvas(self, x, y):
        return self.ox + x * self.scale, self.oy + y * self.scale

    def _canvas_to_img(self, cx, cy):
        return ((cx - self.ox) / self.scale, (cy - self.oy) / self.scale)

    # -- drawing ---------------------------------------------------------------
    def _redraw(self):
        self.canvas.delete("all")
        self._photos.clear()
        if self.image is None:
            return
        w = max(1, self.canvas.winfo_width())
        h = max(1, self.canvas.winfo_height())
        scale = min(w / self.image.width, h / self.image.height)
        self.scale = scale
        dw = max(1, int(self.image.width * scale))
        dh = max(1, int(self.image.height * scale))
        self.ox = (w - dw) / 2
        self.oy = (h - dh) / 2
        disp = self.image.resize((dw, dh), Image.NEAREST)
        photo = ImageTk.PhotoImage(disp)
        self._photos.append(photo)
        self.canvas.create_image(self.ox, self.oy, image=photo, anchor="nw")

        # grid lines
        cols, rows = self.cols.get(), self.rows.get()
        iw, ih = self.image.width, self.image.height
        cw, ch = iw / cols, ih / rows
        for i in range(1, cols):
            x = self.ox + i * cw * scale
            self.canvas.create_line(x, self.oy, x, self.oy + dh,
                                    fill="#ff0", dash=(3, 3))
        for j in range(1, rows):
            y = self.oy + j * ch * scale
            self.canvas.create_line(self.ox, y, self.ox + dw, y,
                                    fill="#ff0", dash=(3, 3))

        # frame rects
        for idx, fr in enumerate(self.frames):
            if fr is None:
                continue
            x, y, fw, fh = fr
            x0, y0 = self._img_to_canvas(x, y)
            x1, y1 = self._img_to_canvas(x + fw, y + fh)
            color = "#0f0" if idx == self.sel_frame else "#f0f"
            self.canvas.create_rectangle(x0, y0, x1, y1, outline=color, width=2)
            self.canvas.create_text(x0 + 4, y0 + 4, anchor="nw",
                                    text=str(idx + 1), fill=color,
                                    font=("TkDefaultFont", 8, "bold"))

        # drag rect
        if self.drag_rect:
            x0, y0, x1, y1 = self.drag_rect
            self.canvas.create_rectangle(x0, y0, x1, y1, outline="#0af",
                                         width=2, dash=(4, 2))

        # polygon / lasso in progress
        pts = self.poly_points or self.lasso_points
        if len(pts) > 1:
            cvs_pts = [self._img_to_canvas(x, y) for x, y in pts]
            if len(cvs_pts) > 2:
                self.canvas.create_polygon(cvs_pts, outline="#0af",
                                           fill="#0af33")
            else:
                self.canvas.create_line(cvs_pts, fill="#0af")

    def _grid_changed(self):
        self._redraw()

    # -- manual frames -----------------------------------------------------------
    def _frame_selected(self, event=None):
        sel = self.frame_list.curselection()
        self.sel_frame = sel[0] if sel else None
        self._redraw()

    def _add_frame(self):
        if self.image is None:
            self.status.set("Open a sprite sheet image first.")
            return
        # add next grid cell as a frame — a dedicated counter so deleting
        # a middle frame can't make the next add reuse an occupied cell
        cols, rows = self.cols.get(), self.rows.get()
        iw, ih = self.image.width, self.image.height
        idx = self._next_idx
        self._next_idx += 1
        c, r = idx % cols, idx // cols
        if c >= cols or r >= rows:
            # fall back to full image
            self.frames.append(None)
        else:
            cw, ch = iw / cols, ih / rows
            self.frames.append((c * cw, r * ch, cw, ch))
        self.frame_list.insert("end", f"Frame {len(self.frames)}")
        self.frame_list.selection_clear(0, "end")
        self.frame_list.selection_set(len(self.frames) - 1)
        self._frame_selected()

    def _edit_frame(self):
        if self.sel_frame is None:
            self.status.set("Select a frame first, then Edit to box-select it.")
            return
        self.mode = "edit_frame"
        self.status.set("Drag on the preview to set the frame box. "
                        "Click 'Frame' list to pick another.")

    def _del_frame(self):
        sel = self.frame_list.curselection()
        if not sel:
            return
        i = sel[0]
        del self.frames[i]
        self.frame_list.delete(i)
        for j in range(i, self.frame_list.size()):
            self.frame_list.delete(j)
            self.frame_list.insert(j, f"Frame {j + 1}")
        self.sel_frame = None
        self.mode = "none"
        self._redraw()

    # -- canvas mouse ---------------------------------------------------------
    def _press(self, event):
        if self.image is None:
            return
        ix, iy = self._canvas_to_img(event.x, event.y)
        ix, iy = int(ix), int(iy)
        if self.mode == "edit_frame":
            self._drag_kind = "frame"
            self.drag_start = (event.x, event.y)
            self.drag_rect = (event.x, event.y, event.x, event.y)
        elif self.tool.get() in ("box", "lasso"):
            self._drag_kind = "sprite"
            self.drag_start = (event.x, event.y)
            self.drag_rect = (event.x, event.y, event.x, event.y)
            if self.tool.get() == "lasso":
                self.lasso_points = [(ix, iy)]
        elif self.tool.get() == "polygon":
            self.poly_points.append((ix, iy))
            self._redraw()

    def _motion(self, event):
        if self.drag_start is None:
            return
        self.drag_rect = (self.drag_start[0], self.drag_start[1],
                          event.x, event.y)
        if self.tool.get() == "lasso":
            ix, iy = self._canvas_to_img(event.x, event.y)
            self.lasso_points.append((int(ix), int(iy)))
        self._redraw()

    def _release(self, event):
        if self.drag_start is None:
            return
        x0, y0 = self.drag_start
        x1, y1 = event.x, event.y
        kind = getattr(self, "_drag_kind", None)
        self._drag_kind = None
        self.drag_start = None
        self.drag_rect = None
        if kind == "sprite" and self.tool.get() == "box":
            self._finish_box(x0, y0, x1, y1)
        elif kind == "sprite" and self.tool.get() == "lasso":
            self._finish_lasso()
        elif kind == "frame" and self.sel_frame is not None:
            # convert drag rect to image coords
            ix0, iy0 = self._canvas_to_img(min(x0, x1), min(y0, y1))
            ix1, iy1 = self._canvas_to_img(max(x0, x1), max(y0, y1))
            ix0, iy0 = int(max(0, ix0)), int(max(0, iy0))
            ix1, iy1 = int(min(self.image.width, ix1)), int(
                min(self.image.height, iy1))
            if ix1 > ix0 and iy1 > iy0:
                self.frames[self.sel_frame] = (ix0, iy0, ix1 - ix0, iy1 - iy0)
                self.mode = "none"
                self.status.set("Frame updated.")
        self._redraw()

    def _double(self, event):
        if self.tool.get() == "polygon" and len(self.poly_points) >= 3:
            self._finish_polygon()

    def _finish_box(self, x0, y0, x1, y1):
        ix0, iy0 = self._canvas_to_img(min(x0, x1), min(y0, y1))
        ix1, iy1 = self._canvas_to_img(max(x0, x1), max(y0, y1))
        ix0, iy0 = int(max(0, ix0)), int(max(0, iy0))
        ix1, iy1 = int(min(self.image.width, ix1)), int(
            min(self.image.height, iy1))
        if ix1 - ix0 < 2 or iy1 - iy0 < 2:
            return
        self._add_sprite_layer((ix0, iy0, ix1 - ix0, iy1 - iy0), mask=None)
        self.status.set("Sprite added as layer.")

    def _finish_lasso(self):
        pts = self.lasso_points
        self.lasso_points = []
        if len(pts) < 3:
            return
        self._add_sprite_layer(None, points=pts, mask=True)
        self.status.set("Sprite added as layer.")

    def _finish_polygon(self):
        pts = list(self.poly_points)
        self.poly_points = []
        if len(pts) < 3:
            return
        self._add_sprite_layer(None, points=pts, mask=True)
        self.status.set("Sprite added as layer.")
        self._redraw()

    def _clear_poly(self):
        self.poly_points = []
        self.lasso_points = []
        self._redraw()

    # -- sprite extraction ------------------------------------------------------
    def _add_sprite_layer(self, rect, points=None, mask=False):
        iw, ih = self.image.width, self.image.height
        if rect is None:
            xs = [p[0] for p in points]
            ys = [p[1] for p in points]
            x0, y0 = max(0, min(xs)), max(0, min(ys))
            x1, y1 = min(iw, max(xs)), min(ih, max(ys))
            rect = (x0, y0, x1 - x0, y1 - y0)
        x, y, w, h = rect
        if w < 1 or h < 1:
            return
        crop = self.image.crop((x, y, x + w, y + h)).copy()
        if mask and points:
            # build mask in crop-local coords
            m = Image.new("L", (w, h), 0)
            d = ImageDraw.Draw(m)
            local = [(px - x, py - y) for px, py in points]
            d.polygon(local, fill=255)
            crop.putalpha(m)
        from .model import Layer
        layer = Layer(name=f"Sprite {len(self.dialog.app.doc.layers) + 1}",
                      kind="image", image=crop, x=x, y=y)
        self.dialog.app.add_layer_object(layer)

    # -- animation export ---------------------------------------------------------
    def produces_frames(self):
        return bool(self.frames) and self.image is not None

    def get_animation(self):
        frames = []
        iw, ih = self.image.width, self.image.height
        for fr in self.frames:
            if fr is None:
                frames.append(self.image.copy())
                continue
            x, y, w, h = fr
            x = int(max(0, min(x, iw - 1)))
            y = int(max(0, min(y, ih - 1)))
            w = int(max(1, min(w, iw - x)))
            h = int(max(1, min(h, ih - y)))
            frames.append(self.image.crop((x, y, x + w, y + h)).copy())
        try:
            fps = float(self.dialog.frames_tab.fps_var.get() or 10)
        except (ValueError, AttributeError):
            fps = 10.0
        try:
            ms = int(self.dialog.frames_tab.ms_var.get() or 0)
        except (ValueError, AttributeError):
            ms = 0
        return frames, fps, ms


# ---------------------------------------------------------------------------
# Standalone sprite sheet window
# ---------------------------------------------------------------------------

class SpriteSheetDialog(tk.Toplevel):
    """Dedicated sprite-sheet window (Add > Sprite Sheet)."""

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.title("Sprite Sheet")
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry("%dx%d" % (min(980, max(400, sw - 60)),
                                 min(700, max(400, sh - 120))))
        self.transient(parent)
        from .dialogs import (palette_of, enable_dark_titlebar,
                              ScrollableFrame)
        pal = palette_of(parent)
        self.configure(bg=pal["bg"])
        enable_dark_titlebar(self, dark=pal.get("dark", True))

        import types
        ad = app.settings["animation_defaults"]
        # SpriteSheetTab.get_animation() reads dialog.frames_tab for fps/ms
        self.frames_tab = types.SimpleNamespace(
            fps_var=tk.StringVar(value=str(ad.get("fps", 10))),
            ms_var=tk.StringVar(value=""))

        holder = ScrollableFrame(self, padding=6)
        holder.pack(fill="both", expand=True, padx=6, pady=6)
        self.tab = SpriteSheetTab(holder.inner, self)
        self.tab.pack(fill="both", expand=True)

        btns = ttk.Frame(self)
        btns.pack(fill="x", padx=6, pady=(0, 6))
        ttk.Button(btns, text="Add frames as animation layer",
                   command=self._add_anim).pack(side="left", padx=4)
        ttk.Button(btns, text="Close", command=self.destroy).pack(side="right")

    def _add_anim(self):
        if not self.tab.produces_frames():
            messagebox.showinfo("Sprite Sheet", "No frames defined.",
                                parent=self)
            return
        frames, fps, ms = self.tab.get_animation()
        self.app.add_animation_layer_from(frames, fps=fps, frame_ms=ms,
                                          name="Sprite Animation")
        self.destroy()
