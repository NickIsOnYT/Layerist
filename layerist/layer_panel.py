"""Right-side layers panel."""

import tkinter as tk
import weakref
from tkinter import ttk, filedialog

from PIL import Image, ImageTk

from .model import Layer


class LayerPanel(tk.Frame):
    """Scrollable layer list with folders, drag reorder, context menu."""

    ROW_H = 26
    SEL_BG = "#1f5fbf"
    HOVER_BG = "#2a4a7a"
    BG = None  # resolved per palette

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.rows = {}          # id(layer) -> row frame
        self._drag = None       # {'layer': Layer, 'y0': int, 'moved': bool}
        self._thumb_cache = {}  # (id(layer), fidx, w, h) -> (PhotoImage, ref)

        top = tk.Frame(self, bg=app.palette()["panel"])
        top.pack(fill="x", padx=4, pady=4)
        for text, cmd in (("+Layer", app.add_image_layer_dialog),
                          ("+Anim", app.add_animation_layer),
                          ("+Folder", app.add_folder_layer)):
            ttk.Button(top, text=text, command=cmd).pack(side="left", padx=1)

        self.canvas = tk.Canvas(self, highlightthickness=0)
        self.vsb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = tk.Frame(self.canvas)
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(
            scrollregion=self.canvas.bbox("all")))
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self.vsb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.vsb.pack(side="right", fill="y")
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(
            self._win, width=e.width))
        self.canvas.bind_all("<MouseWheel>", self._on_wheel)

        # drop indicator line + folder highlight (created lazily packed)
        self._indicator = tk.Frame(self.inner, height=2, bg="#0af")
        self._highlight_row = None

        # paste target square, bottom-left
        pal = app.palette()
        bot = tk.Frame(self, bg=pal["panel"])
        bot.pack(fill="x", padx=4, pady=4)
        self.paste_btn = tk.Label(bot, text="[ paste ]", bg=pal["panel"],
                                  fg=pal["text"], width=10, anchor="center",
                                  cursor="hand2")
        self.paste_btn.pack(side="left")
        self.paste_btn.bind("<Button-1>", lambda e: app.paste_layer())
        ttk.Button(bot, text="Paste", command=app.paste_layer).pack(side="left", padx=4)

        self.refresh()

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
    def refresh(self):
        for w in self.inner.winfo_children():
            w.destroy()
        self.rows.clear()
        # indicator lives inside inner; recreate after clearing
        self._indicator = tk.Frame(self.inner, height=2, bg="#0af")
        self._highlight_row = None
        for layer in reversed(self.app.doc.layers):  # top-most first visually
            self._build_row(layer, 0)

    def _build_row(self, layer, depth):
        visible_top = [l for l in reversed(self.app.doc.layers)]
        # rows are built top-first; index within top-level list reversed
        row = tk.Frame(self.inner, height=self.ROW_H,
                       bg=self.app.palette()["panel"])
        row.pack(fill="x")
        row._layer = layer
        row._depth = depth
        self.rows[id(layer)] = row

        indent = "    " * depth
        # expand/collapse arrow for folders
        arrow = tk.Label(row, text="v" if (layer.is_folder and layer.expanded) else
                         (">" if layer.is_folder else " "), width=2,
                         anchor="center", cursor="hand2" if layer.is_folder else "")
        arrow.pack(side="left")
        if layer.is_folder:
            arrow.bind("<Button-1>", lambda e, l=layer: self._toggle(l))

        # eye / preview toggle
        eye = tk.Label(row, text="o" if layer.visible else "-", width=2,
                       anchor="center", fg="#7f7" if layer.visible else "#666")
        eye.pack(side="left")
        eye.bind("<Button-1>", lambda e, l=layer: self._toggle_visible(l))
        eye._is_eye = True

        # thumbnail (or folder glyph)
        thumb = self._thumb_for(layer)
        thumb_lbl = tk.Label(row, bg=row.cget("bg"), width=4, anchor="center")
        if thumb is not None:
            thumb_lbl.configure(image=thumb)
            thumb_lbl.image = thumb
        else:
            thumb_lbl.configure(text="[F]" if layer.is_folder else " ",
                                fg="#888")
        thumb_lbl.pack(side="left", padx=(2, 4))

        name = tk.Label(row, text=layer.name, anchor="w", bg=row.cget("bg"))
        name.pack(side="left", fill="x", expand=True)

        # interactions on the whole row
        for w in (row, arrow, eye, thumb_lbl, name):
            w.bind("<Button-1>", lambda e, l=layer: self._select(l))
            w.bind("<Double-Button-1>", lambda e, l=layer: self._rename(l))
            w.bind("<Button-3>", lambda e, l=layer: self._menu(e, l))
            w.bind("<B1-Motion>", self._drag_motion)
            w.bind("<ButtonRelease-1>", self._drag_release)
            w.bind("<Enter>", lambda e, r=row: self._hover(r, True))
            w.bind("<Leave>", lambda e, r=row: self._hover(r, False))

        if layer.is_folder and layer.expanded:
            for child in reversed(layer.children):
                self._build_row(child, depth + 1)

        self._style_row(row, layer)

    THUMB = 22

    def _thumb_for(self, layer):
        """Aspect-fit thumbnail letterboxed onto a THUMB x THUMB tile."""
        img = layer.current_frame()
        if img is None:
            return None
        # key on the layer + frame + size; the cached entry also stores a
        # weakref to the exact image so a same-size transform (which keeps
        # w/h identical) can't return a stale thumb, and id() reuse can't
        # either (a dead weakref never matches a new object)
        key = (id(layer), getattr(layer, "frame_idx", 0) or 0,
               img.width, img.height)
        ent = self._thumb_cache.get(key)
        if ent is not None:
            photo, ref = ent
            try:
                if ref() is img:
                    return photo
            except TypeError:
                pass
        t = img.copy()
        if t.mode != "RGBA":
            t = t.convert("RGBA")
        t.thumbnail((self.THUMB, self.THUMB), Image.LANCZOS)
        tile = Image.new("RGBA", (self.THUMB, self.THUMB), (0, 0, 0, 0))
        tile.alpha_composite(t, ((self.THUMB - t.width) // 2,
                                  (self.THUMB - t.height) // 2))
        photo = ImageTk.PhotoImage(tile)
        if len(self._thumb_cache) > 200:
            self._thumb_cache.clear()
        try:
            ref = weakref.ref(img)
        except TypeError:
            ref = lambda: img  # un-weakref-able image: pin it instead
        self._thumb_cache[key] = (photo, ref)
        return photo

    def _hover(self, row, on):
        row._hover = on
        self._style_row(row, row._layer)

    def _style_row(self, row, layer):
        pal = self.app.palette()
        selected = self.app.selected_layer is layer
        if selected:
            bg, fg = self.SEL_BG, "#ffffff"
        elif getattr(row, "_hover", False):
            bg, fg = self.HOVER_BG, pal["text"]
        else:
            bg, fg = pal["panel"], pal["text"]
        try:
            row.configure(bg=bg)
        except tk.TclError:
            pass
        for w in row.winfo_children():
            try:
                w.configure(bg=bg, fg=fg)
            except tk.TclError:
                pass
        # keep the eye icon dimmed/bright appropriately
        for w in row.winfo_children():
            if getattr(w, "_is_eye", False):
                try:
                    w.configure(fg="#7f7" if layer.visible else "#666")
                except tk.TclError:
                    pass

    # ------------------------------------------------------------------
    def _toggle(self, layer):
        # expand/collapse is a view preference, not a document edit
        layer.expanded = not layer.expanded
        self.refresh()
        self.app.redraw()

    def _toggle_visible(self, layer):
        self.app.push_undo()
        layer.visible = not layer.visible
        self.app.redraw()
        self.refresh()

    def set_selection(self):
        """Restyle rows for the current selection without rebuilding them
        (rebuilding mid-gesture breaks drag & drop)."""
        for row in self.rows.values():
            self._style_row(row, row._layer)

    def _select(self, layer):
        self.app.select_layer(layer)

    def _transform(self, layer):
        self.app.select_layer(layer)
        self.app.transform_selected_layer()

    def _rename(self, layer):
        from .dialogs import AskDialog
        new = AskDialog(self.app, "Rename", "Name:",
                        initialvalue=layer.name).result
        if new:
            self.app.push_undo()
            layer.name = new
            self.refresh()

    def _menu(self, event, layer):
        menu = tk.Menu(self, tearoff=0)
        menu.add_command(label="Edit", command=lambda: self.app.edit_layer(layer))
        menu.add_command(label="Transform",
                         command=lambda: self._transform(layer))
        menu.add_command(label="Copy", command=lambda: self.app.copy_layer(layer))
        menu.add_command(label="Rename", command=lambda: self._rename(layer))
        menu.add_command(label="Delete", command=lambda: self.app.delete_layer(layer))
        menu.add_separator()
        menu.add_command(label="Toggle visible",
                         command=lambda: self._toggle_visible(layer))
        menu.tk_popup(event.x_root, event.y_root)

    # ------------------------------------------------------------------
    # drag & drop reorder
    # ------------------------------------------------------------------
    def _drag_motion(self, event):
        row = event.widget
        while row is not None and not hasattr(row, "_layer"):
            row = row.master
        if row is None:
            return
        layer = row._layer
        if self._drag is None:
            self._drag = {"layer": layer, "y0": event.y_root, "moved": False}
        if abs(event.y_root - self._drag["y0"]) > 6:
            self._drag["moved"] = True
        if not self._drag["moved"]:
            return
        # find hovered row and show drop indicator
        target = self._row_at_y(event.y_root)
        self._update_indicator(target, event.y_root)

    def _row_at_y(self, y_root):
        for row in self.rows.values():
            if row.winfo_ismapped():
                x, yy = row.winfo_rootx(), row.winfo_rooty()
                if yy <= y_root < yy + self.ROW_H:
                    return row
        return None

    def _update_indicator(self, target_row, y_root):
        if target_row is None:
            self._indicator.pack_forget()
            self._clear_highlight()
            return
        tlayer = target_row._layer
        if tlayer.is_folder:
            # hovering a folder means "drop into folder" -> highlight it
            self._indicator.pack_forget()
            self._set_highlight(target_row)
        else:
            self._clear_highlight()
            mid = target_row.winfo_rooty() + self.ROW_H / 2
            if y_root < mid:
                self._indicator.pack(in_=self.inner, before=target_row,
                                     fill="x")
            else:
                self._indicator.pack(in_=self.inner, after=target_row,
                                     fill="x")

    def _set_highlight(self, row):
        self._clear_highlight()
        self._highlight_row = row
        for w in row.winfo_children():
            try:
                w.configure(bg="#0a5", fg="#fff")
            except tk.TclError:
                pass

    def _clear_highlight(self):
        if self._highlight_row is not None:
            self._style_row(self._highlight_row, self._highlight_row._layer)
            self._highlight_row = None

    def _drag_release(self, event):
        if self._drag is None:
            return
        drag = self._drag
        self._drag = None
        self._indicator.pack_forget()
        self._clear_highlight()
        if not drag["moved"]:
            return
        # releasing outside the list cancels the drag — otherwise the
        # layer would jump to the bottom of its parent
        iy = self.inner.winfo_rooty()
        if not (iy <= event.y_root < iy + self.inner.winfo_height()):
            return
        target = self._row_at_y(event.y_root)
        above = False
        if target is not None:
            above = event.y_root < target.winfo_rooty() + self.ROW_H / 2
        self.app.move_layer_drag(drag["layer"],
                                 target._layer if target else None, above)

    def set_palette(self, pal):
        self.configure(bg=pal["panel"])
        self.paste_btn.configure(bg=pal["panel"], fg=pal["text"])
        for child in self.winfo_children():
            if isinstance(child, tk.Frame):
                child.configure(bg=pal["panel"])
        for i, lb in enumerate(getattr(self, "_hdr_labels", [])):
            lb.configure(bg=pal["panel"],
                         fg=pal["text"] if i == 0 else "#888")
        self.canvas.configure(bg=pal["panel"])
        self.inner.configure(bg=pal["panel"])
        self._indicator.configure(bg="#0af")
        self.vsb.configure()
        for row in self.rows.values():
            self._style_row(row, row._layer)
