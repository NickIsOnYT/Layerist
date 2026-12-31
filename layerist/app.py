"""Main application window: toolbar, canvas, panels, keybinds."""

import os
import subprocess
import sys
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from PIL import Image, ImageTk, ImageDraw

from .model import (Document, Layer, composite, save_project, load_project,
                    fit_to_canvas, transform_image)
from .transform import TransformDialog
from .settings import Settings
from . import debug as dbg
from .layer_panel import LayerPanel
from .folder_panel import FolderPanel
from .layer_dialog import LayerDialog
from .anim_dialog import AnimationDialog, SpriteSheetDialog
from .settings_dialog import SettingsDialog
from .export import ExportDialog
from .dialogs import (AskDialog, ChoiceDialog, NewCanvasDialog, SizeDialog,
                      ask_color, color_to_hex)

ZOOMS = ["25%", "50%", "Fit", "100%", "200%", "400%"]
SCALE_MODES = ("nearest", "bilinear", "bicubic", "lanczos",
               "hamming", "box")


class LayeristApp(tk.Tk):
    def __init__(self, doc=None, settings=None):
        super().__init__()
        self.settings = settings or Settings()
        self.log = dbg.get_logger()
        self.doc = doc or Document()
        self.selected_layer = None
        self.undo_stack = []
        self.redo_stack = []
        self._clipboard = None
        self.zoom = 1.0
        self._off = (0.0, 0.0)  # canvas-px offset of doc origin (centering)
        self._pan = None
        self._snap_guides = (None, None)
        self._composite = None
        self._composite_key = None
        self._dirty = False  # unsaved-changes flag for close warning
        self._drag = None
        self._transform = None
        self._tf_mode = False
        self._play_after = None
        self.playing = False
        self.preview_window = None
        self._anim_next = {}        # layer -> next frame time (playback)
        self._wheel_acc = 0.0       # coalesced wheel-zoom steps
        self._wheel_pos = None      # last cursor pos for wheel zoom
        self._wheel_job = None      # pending flush after() id
        self._content_imgs = []     # pins image ids used by _content_key
        self.doc_scale_mode = self.settings.data.get("doc_scale_mode",
                                                     "nearest")

        # route Tk callback exceptions into the log too (sys.excepthook
        # never sees them — Tk reports via bgerror/report*_exception)
        for _attr in ("report_callback_exception", "reportCallbackException"):
            try:
                _orig = getattr(self, _attr)

                def _make_rce(orig):
                    def _rce(exc, val, tb):
                        try:
                            self.log.critical("Tk callback exception",
                                              exc_info=(exc, val, tb))
                        except Exception:
                            pass
                        orig(exc, val, tb)
                    return _rce
                setattr(self, _attr, _make_rce(_orig))
            except Exception:
                pass

        self.title("Layerist")
        self.geometry("1280x800")
        if self.settings.data.get("start_maximized"):
            self.state("zoomed")
        self.update_idletasks()
        from .dialogs import enable_dark_titlebar
        enable_dark_titlebar(self, dark=self.palette()["dark"])

        self._build_menubar()
        self._build_layout()
        self.apply_settings()
        self.bind_keys()
        self.redraw()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(50, self._center_window)
        self.log.info("Layerist started (doc %dx%d, %d layers)",
                      self.doc.width, self.doc.height, len(self.doc.layers))

    def _center_window(self):
        if self.state() == "zoomed":
            return
        self.update_idletasks()
        w = self.winfo_width()
        h = self.winfo_height()
        if w <= 1 or h <= 1:
            w, h = 1280, 800
        x = max(0, (self.winfo_screenwidth() - w) // 2)
        y = max(0, (self.winfo_screenheight() - h) // 2)
        self.geometry("+%d+%d" % (x, y))

    # ------------------------------------------------------------------
    # palette / theme
    # ------------------------------------------------------------------
    def palette(self):
        dark = self.settings.data.get("theme", "dark") != "light"
        if not dark:
            return {"bg": "#f2f2f2", "panel": "#e4e4e4", "text": "#222",
                    "canvas": "#d8d8d8", "dark": False}
        return {"bg": "#161616", "panel": "#1f1f1f", "text": "#e8e8e8",
                "canvas": "#0c0c0c", "dark": True}

    def apply_settings(self):
        pal = self.palette()
        from .dialogs import enable_dark_titlebar
        enable_dark_titlebar(self, dark=pal["dark"])
        self.configure(bg=pal["bg"])
        try:
            style = ttk.Style(self)
            style.theme_use("clam")
            style.configure(".", background=pal["panel"], foreground=pal["text"],
                            fieldbackground=pal["panel"])
            style.configure("TFrame", background=pal["panel"])
            style.configure("TLabel", background=pal["panel"],
                            foreground=pal["text"])
            style.configure("TButton", background=pal["panel"],
                            foreground=pal["text"], padding=(8, 3))
            style.map("TButton",
                      background=[("active", "#333"), ("pressed", "#3a3a3a")],
                      foreground=[("disabled", "#777")])
            style.configure("TEntry", fieldbackground=pal["panel"],
                            foreground=pal["text"], insertcolor=pal["text"])
            style.configure("TCombobox", fieldbackground=pal["panel"],
                            foreground=pal["text"], arrowcolor=pal["text"])
            style.map("TCombobox",
                      fieldbackground=[("readonly", pal["panel"])],
                      foreground=[("readonly", pal["text"])])
            style.configure("TSpinbox", fieldbackground=pal["panel"],
                            foreground=pal["text"], arrowcolor=pal["text"])
            style.configure("TCheckbutton", background=pal["panel"],
                            foreground=pal["text"])
            style.map("TCheckbutton",
                      background=[("active", pal["panel"])])
            style.configure("TRadiobutton", background=pal["panel"],
                            foreground=pal["text"])
            style.map("TRadiobutton",
                      background=[("active", pal["panel"])])
            style.configure("TLabelframe", background=pal["panel"],
                            foreground=pal["text"], bordercolor="#444")
            style.configure("TLabelframe.Label", background=pal["panel"],
                            foreground=pal["text"])
            style.configure("TNotebook", background=pal["bg"],
                            bordercolor="#444")
            style.configure("TNotebook.Tab", background=pal["panel"],
                            foreground=pal["text"], padding=(10, 4))
            style.map("TNotebook.Tab",
                      background=[("selected", pal["bg"])],
                      foreground=[("selected", pal["text"])])
            style.configure("TScrollbar", background=pal["panel"],
                            troughcolor=pal["bg"], bordercolor=pal["bg"],
                            arrowcolor=pal["text"], lightcolor=pal["panel"],
                            darkcolor=pal["panel"], relief="flat")
            style.map("TScrollbar",
                      background=[("active", "#3a3a3a")])
            style.configure("TScale", background=pal["bg"])
            style.configure("TMenubutton", background=pal["panel"],
                            foreground=pal["text"], arrowcolor=pal["text"])
            style.configure("TSeparator", background="#444")
        except tk.TclError:
            pass

        # tk (non-ttk) widget defaults for dialogs created later
        self.option_add("*Frame.background", pal["bg"])
        self.option_add("*Label.background", pal["bg"])
        self.option_add("*Label.foreground", pal["text"])
        self.option_add("*Button.background", pal["panel"])
        self.option_add("*Button.foreground", pal["text"])
        self.option_add("*Button.activeBackground", "#333")
        self.option_add("*Button.activeForeground", pal["text"])
        self.option_add("*Listbox.background", pal["panel"])
        self.option_add("*Listbox.foreground", pal["text"])
        self.option_add("*Listbox.selectBackground", "#0af")
        self.option_add("*Listbox.selectForeground", "#000")
        self.option_add("*Listbox.highlightBackground", pal["panel"])
        self.option_add("*Text.background", pal["panel"])
        self.option_add("*Text.foreground", pal["text"])
        self.option_add("*Text.insertBackground", pal["text"])
        self.option_add("*Text.selectBackground", "#0af")
        self.option_add("*Text.selectForeground", "#000")
        self.option_add("*Entry.background", pal["panel"])
        self.option_add("*Entry.foreground", pal["text"])
        self.option_add("*Entry.insertBackground", pal["text"])
        self.option_add("*Canvas.background", pal["canvas"])
        self.option_add("*Menu.background", pal["panel"])
        self.option_add("*Menu.foreground", pal["text"])
        self.option_add("*Menu.activeBackground", "#0af")
        self.option_add("*Menu.activeForeground", "#000")
        self.option_add("*Menubutton.background", pal["panel"])
        self.option_add("*Menubutton.foreground", pal["text"])
        self.option_add("*Checkbutton.background", pal["bg"])
        self.option_add("*Checkbutton.foreground", pal["text"])
        self.option_add("*Radiobutton.background", pal["bg"])
        self.option_add("*Radiobutton.foreground", pal["text"])
        self.option_add("*Spinbox.background", pal["panel"])
        self.option_add("*Spinbox.foreground", pal["text"])
        self.option_add("*Scale.background", pal["bg"])
        # dropdown menus created before this pass need explicit colors
        for m in (self.m_file, self.m_edit, self.m_add):
            m.configure(background=pal["panel"], foreground=pal["text"],
                        activebackground="#0af", activeforeground="#000",
                        disabledforeground="#777", bd=0, relief="flat")
        self.layer_panel.set_palette(pal)
        self.folder_panel.set_palette(pal)
        self.canvas_widget.configure(bg=pal["canvas"])
        # capture live pane widths before any forget/re-add so toggles
        # and re-layouts don't revert to stale startup values
        # (skip until panes are actually mapped — pre-layout widths are 1)
        try:
            if hasattr(self, "paned"):
                pw = self.settings.data.setdefault("pane_widths", {})
                if getattr(self, "_panel_added", False) and \
                        self.folder_panel.winfo_ismapped():
                    fw = self.folder_panel.winfo_width()
                    if fw >= 140:
                        pw["folder"] = fw
                if self.layer_panel.winfo_ismapped():
                    lw = self.layer_panel.winfo_width()
                    if lw >= 160:
                        pw["layers"] = lw
        except Exception:
            pass
        if not self.settings.data.get("left_panel", True):
            if self._panel_added:
                self.paned.forget(self.folder_panel)
                self._panel_added = False
        elif not self._panel_added:
            pw = self.settings.data.get("pane_widths", {})
            self.paned.add(self.folder_panel, minsize=140,
                           width=max(140, pw.get("folder", 190)),
                           before=self.center_frame, stretch="never")
            self._panel_added = True
        # keep the toolbar Folders button in sync with the panel setting
        show_f = self.settings.data.get("left_panel", True)
        if show_f and not self.folder_btn.winfo_ismapped():
            self.folder_btn.pack(side="left", padx=(0, 8),
                                 before=self._zoom_lbl)
        elif not show_f and self.folder_btn.winfo_ismapped():
            self.folder_btn.pack_forget()
        # restore persisted transform mode
        tf = bool(self.settings.data.get("transform_mode", False))
        if tf != self._tf_mode:
            self._set_tf_mode(tf)
            if tf:
                self.status_lbl.configure(
                    text="Transform mode: click a layer for handles — "
                         "Enter=done, Esc=exit")
        self.bind_keys()
        self.redraw()

    # ------------------------------------------------------------------
    # layout
    # ------------------------------------------------------------------
    def _build_menubar(self):
        # Menus are posted from toolbar buttons (native menubar is white)
        m_file = tk.Menu(self, tearoff=0)
        m_file.add_command(label="New Canvas...", command=self.new_canvas)
        m_file.add_command(label="Open XML...", command=self.open_project)
        m_file.add_command(label="Save", command=self.save_project,
                           accelerator="Ctrl+S")
        m_file.add_command(label="Save As...", command=self.save_project_as)
        m_file.add_separator()
        m_file.add_command(label="Export...", command=self.export_dialog)
        m_file.add_separator()
        m_file.add_command(label="Exit", command=self.on_close)

        m_edit = tk.Menu(self, tearoff=0)
        m_edit.add_command(label="Background Colour...",
                           command=self.choose_bg)
        m_edit.add_command(label="Canvas Size / Resolution...",
                           command=self.canvas_size_dialog)
        m_edit.add_command(label="Free Transform (Ctrl+T)",
                           command=self.toggle_free_transform)
        self._tf_idx = m_edit.index("end")
        m_edit.add_command(label="Transform Layer...",
                           command=self.transform_selected_layer)
        m_edit.add_command(label="Scaling Mode...", command=self.scaling_dialog)
        m_edit.add_separator()
        m_edit.add_command(label="Debug Console...",
                           command=self.open_debug_console)
        m_edit.add_command(label="Settings...", command=self.open_settings)

        m_add = tk.Menu(self, tearoff=0)
        m_add.add_command(label="Layer...", command=self.add_image_layer_dialog)
        m_add.add_command(label="Animation...", command=self.add_animation_layer)
        m_add.add_command(label="Folder", command=self.add_folder_layer)
        m_add.add_command(label="Sprite Sheet...", command=self.add_sprite_sheet)

        self.m_file, self.m_edit, self.m_add = m_file, m_edit, m_add

        # zoom control on the right of the toolbar row
        self.zoom_var = tk.StringVar(value="Fit")

    def _post_menu(self, menu, widget):
        menu.tk_popup(widget.winfo_rootx(),
                      widget.winfo_rooty() + widget.winfo_height())

    def _build_layout(self):
        pal = self.palette()
        body = tk.Frame(self, bg=pal["bg"])
        body.pack(fill="both", expand=True)

        # toolbar spans the full window width so panel toggles never
        # shift the toolbar items
        tb = tk.Frame(body, bg=pal["panel"], height=34)
        tb.pack(fill="x", side="top")
        tb.pack_propagate(False)
        for label, menu in (("File", self.m_file), ("Edit", self.m_edit),
                            ("Add", self.m_add)):
            # command= fires on ButtonRelease so the button doesn't stick
            b = ttk.Button(tb, text=label, width=7)
            b.configure(command=lambda m=menu, w=b: self._post_menu(m, w))
            b.pack(side="left", padx=2)
        self.folder_btn = ttk.Button(tb, text="Folders",
                                     command=self.toggle_folder_panel)
        self.folder_btn.pack(side="left", padx=(0, 8))
        self._zoom_lbl = ttk.Label(tb, text="Zoom:")
        self._zoom_lbl.pack(side="left", padx=(12, 2))
        self.zoom_box = ttk.Combobox(tb, textvariable=self.zoom_var, width=6,
                                     values=ZOOMS, state="readonly")
        self.zoom_box.pack(side="left")
        self.zoom_box.bind("<<ComboboxSelected>>", self._zoom_changed)
        self.play_btn = ttk.Button(tb, text="Play", command=self.toggle_play)
        self.play_btn.pack(side="left", padx=10)
        self.transform_btn = ttk.Button(tb, text="Transform",
                                        command=self.toggle_free_transform)
        self.transform_btn.pack(side="left", padx=2)
        self.status_lbl = ttk.Label(tb, text="")
        self.status_lbl.pack(side="right", padx=8)

        # resizable 3-pane layout below the toolbar
        self.paned = tk.PanedWindow(body, orient="horizontal", bg=pal["bg"],
                                    sashwidth=5, bd=0, opaqueresize=True)
        self.paned.pack(fill="both", expand=True)

        self.folder_panel = FolderPanel(self.paned, self)
        self.center_frame = tk.Frame(self.paned, bg=pal["bg"])
        self.layer_panel = LayerPanel(self.paned, self)

        pw = self.settings.data.get("pane_widths", {})
        self.paned.add(self.folder_panel, minsize=140,
                       width=max(140, pw.get("folder", 190)),
                       stretch="never")
        self.paned.add(self.center_frame, minsize=320, stretch="always")
        self.paned.add(self.layer_panel, minsize=160,
                       width=max(160, pw.get("layers", 250)),
                       stretch="never")
        self._panel_added = True

        center = self.center_frame

        # canvas area with scrollbars
        self.canvas_frame = tk.Frame(center, bg=pal["canvas"])
        self.canvas_frame.pack(fill="both", expand=True)
        self.canvas_widget = tk.Canvas(self.canvas_frame, bg=pal["canvas"],
                                       highlightthickness=0)
        self.hsb = ttk.Scrollbar(self.canvas_frame, orient="horizontal",
                                 command=self._x_scroll)
        self.vsb = ttk.Scrollbar(self.canvas_frame, orient="vertical",
                                 command=self._y_scroll)
        self.canvas_widget.configure(xscrollcommand=self.hsb.set,
                                     yscrollcommand=self.vsb.set)
        self.canvas_widget.grid(row=0, column=0, sticky="nsew")
        self.hsb.grid(row=1, column=0, sticky="ew")
        self.vsb.grid(row=0, column=1, sticky="ns")
        self._last_view = None
        self._img_rect = None
        self.after(50, self._watch_view)
        self.canvas_frame.rowconfigure(0, weight=1)
        self.canvas_frame.columnconfigure(0, weight=1)

        self.canvas_widget.bind("<ButtonPress-1>", self.on_canvas_press)
        self.canvas_widget.bind("<B1-Motion>", self.on_canvas_drag)
        self.canvas_widget.bind("<ButtonRelease-1>", self.on_canvas_release)
        self.canvas_widget.bind("<Configure>", lambda e: self.redraw())
        self.canvas_widget.bind("<MouseWheel>", self.on_wheel)
        self.canvas_widget.bind("<Button-4>", self.on_wheel)
        self.canvas_widget.bind("<Button-5>", self.on_wheel)
        # middle-mouse drag pans the canvas
        self.canvas_widget.bind("<ButtonPress-2>", self.on_pan_press)
        self.canvas_widget.bind("<B2-Motion>", self.on_pan_drag)
        self.canvas_widget.bind("<ButtonRelease-2>", self.on_pan_release)

    # ------------------------------------------------------------------
    # undo
    # ------------------------------------------------------------------
    def push_undo(self):
        self._dirty = True
        self.undo_stack.append(self.doc.snapshot())
        if len(self.undo_stack) > 60:
            self.undo_stack.pop(0)
        self.redo_stack.clear()

    def undo(self):
        if not self.undo_stack:
            return
        self.redo_stack.append(self.doc.snapshot())
        self.doc.restore(self.undo_stack.pop())
        self._clear_gestures()
        self._fixup_selection()
        self.layer_panel.refresh()
        self.redraw()

    def redo(self):
        if not self.redo_stack:
            return
        self.undo_stack.append(self.doc.snapshot())
        self.doc.restore(self.redo_stack.pop())
        self._clear_gestures()
        self._fixup_selection()
        self.layer_panel.refresh()
        self.redraw()

    def _clear_gestures(self):
        """Drop in-flight interaction state (transform preview writes into
        layer objects that a doc restore replaces with clones)."""
        self._transform = None
        self._drag = None
        self._pan = None
        self._snap_guides = (None, None)
        self._anim_next.clear()

    def _fixup_selection(self):
        if self.selected_layer and self.selected_layer not in list(
                self.doc.iter_layers()):
            self.selected_layer = None

    # ------------------------------------------------------------------
    # document ops used by panels / dialogs
    # ------------------------------------------------------------------
    def select_layer(self, layer):
        t = self._transform
        if t is not None and layer is not t["layer"]:
            if self._tf_mode:
                self.commit_transform()
            else:
                self.cancel_transform()
        if self._tf_mode and layer is not None and not layer.is_folder:
            t2 = self._transform
            if (t2 is None or t2["layer"] is not layer) and \
                    not layer.locked and layer.current_frame() is not None:
                self._start_transform(layer)
                return
        self.selected_layer = layer
        self.layer_panel.set_selection()
        self.redraw()

    def add_image_layer(self, path):
        try:
            img = Image.open(path)
            img.load()
        except Exception as exc:
            self.log.exception("Could not open image %s", path)
            messagebox.showerror("Error", f"Could not open {path}:\n{exc}",
                                 parent=self)
            return
        if img.mode != "RGBA":
            img = img.convert("RGBA")
        img = fit_to_canvas(img, self.doc)
        name = os.path.splitext(os.path.basename(path))[0]
        self.push_undo()
        layer = Layer(name=name, kind="image", image=img,
                      x=max(0, (self.doc.width - img.width) // 2),
                      y=max(0, (self.doc.height - img.height) // 2))
        self.doc.layers.append(layer)
        self.selected_layer = layer
        self.layer_panel.refresh()
        self.redraw()
        self.status_lbl.configure(text=f"Added {name}")
        self.log.info("Added image layer '%s' from %s", name, path)

    def add_image_layer_dialog(self):
        paths = filedialog.askopenfilenames(
            parent=self, title="Add image layer(s)",
            filetypes=[("Images", " ".join("*." + e for e in
                                          ("png", "jpg", "jpeg", "bmp", "gif",
                                           "webp", "tga")))])
        for p in paths:
            self.add_image_layer(p)

    def add_folder_layer(self):
        dlg = AskDialog(self, "Folder", "Folder name:",
                        initialvalue="Folder")
        name = dlg.result
        if name is None:
            return
        self.push_undo()
        layer = Layer(name=name.strip() or "Folder", kind="folder")
        self.doc.layers.append(layer)
        self.selected_layer = layer
        self.layer_panel.refresh()
        self.redraw()
        self.log.info("Added folder '%s'", layer.name)

    def add_animation_layer(self):
        AnimationDialog(self, self)

    def add_sprite_sheet(self):
        SpriteSheetDialog(self, self)

    def add_animation_layer_from(self, frames, fps=10.0, frame_ms=0,
                                 name="Animation"):
        if not frames:
            return
        frames = [fit_to_canvas(f, self.doc) for f in frames]
        self.push_undo()
        layer = Layer(name=name, kind="animation", frames=frames, fps=fps,
                      frame_ms=frame_ms,
                      x=max(0, (self.doc.width - frames[0].width) // 2),
                      y=max(0, (self.doc.height - frames[0].height) // 2))
        self.doc.layers.append(layer)
        self.selected_layer = layer
        self.layer_panel.refresh()
        self.redraw()
        self.log.info("Added animation layer '%s' (%d frames, fps=%s, ms=%s)",
                      name, len(frames), fps, frame_ms)

    def add_layer_object(self, layer):
        """Used by sprite separation: add an already-built layer."""
        self.push_undo()
        self.doc.layers.append(layer)
        self.selected_layer = layer
        self.layer_panel.refresh()
        self.redraw()
        self.log.info("Added layer object '%s'", layer.name)

    def edit_layer(self, layer):
        LayerDialog(self, layer, self)

    def transform_selected_layer(self):
        layer = self.selected_layer
        if layer is not None and not layer.is_folder:
            TransformDialog(self, layer, self)
            return
        # nothing transformable selected: arm free-transform mode so the
        # user can click a layer on the canvas instead of erroring out
        if not self._tf_mode:
            self.toggle_free_transform()
        else:
            self.status_lbl.configure(
                text="Transform mode: click a layer for handles — "
                     "Enter=done, Esc=exit")

    def copy_layer(self, layer):
        self._clipboard = layer.clone(deep_images=True)
        self.status_lbl.configure(text=f"Copied {layer.name}")

    def duplicate_layer(self):
        if self.selected_layer is None:
            return
        self.copy_layer(self.selected_layer)
        self.paste_layer()

    def paste_layer(self):
        if not self._clipboard:
            return
        self.push_undo()
        clone = self._clipboard.clone(deep_images=True)
        clone.name = clone.name + " copy"
        clone.x += 10
        clone.y += 10
        self.doc.layers.append(clone)
        self.selected_layer = clone
        self.layer_panel.refresh()
        self.redraw()

    def delete_layer(self, layer):
        if layer.locked:
            messagebox.showinfo("Locked", "This layer is locked.", parent=self)
            return
        # an in-flight transform/drag on this layer would keep writing to
        # an orphaned object after removal
        if self._transform is not None and self._transform["layer"] is layer:
            self._transform = None
        if self._drag is not None and self._drag["layer"] is layer:
            self._drag = None
        self.push_undo()
        self.doc.remove_layer(layer)
        self._fixup_selection()
        if self.selected_layer is layer:
            self.selected_layer = None
        self.layer_panel.refresh()
        self.redraw()
        self.log.info("Deleted layer '%s'", layer.name)

    def move_layer_drag(self, drag_layer, target_layer, above=False):
        """Reorder drag-and-drop from the layer panel."""
        if drag_layer.locked or (target_layer and target_layer.locked):
            return
        if target_layer is drag_layer:
            return
        # dropping a folder into its own subtree would create a cycle
        if drag_layer.is_folder and target_layer is not None and \
                self._is_within(drag_layer, target_layer):
            return
        # find parent list containing drag_layer
        parent = self._parent_list(drag_layer)
        if parent is None:
            return
        self.push_undo()
        parent.remove(drag_layer)
        if target_layer is not None and target_layer.is_folder:
            target_layer.children.append(drag_layer)
            target_layer.expanded = True
        elif target_layer is not None:
            tparent = self._parent_list(target_layer)
            if tparent is not None:
                # 'above' visually => higher paint index (insert after);
                # below => lower index (insert before). Works across
                # parents too — the layer lands next to its target.
                try:
                    idx = tparent.index(target_layer)
                    tparent.insert(idx + 1 if above else idx, drag_layer)
                except ValueError:
                    parent.append(drag_layer)
            else:
                parent.append(drag_layer)
        else:
            # dropped on empty space -> move to bottom of its parent
            parent.insert(0, drag_layer)
        self.layer_panel.refresh()
        self.redraw()

    def _is_within(self, root, node):
        """True if `node` is `root` or inside root's folder subtree."""
        if node is root:
            return True
        for c in root.children:
            if c is node or (c.is_folder and self._is_within(c, node)):
                return True
        return False

    def _parent_list(self, layer):
        if layer in self.doc.layers:
            return self.doc.layers
        for l in self.doc.iter_layers():
            if l.is_folder and layer in l.children:
                return l.children
        return None

    # ------------------------------------------------------------------
    # project IO
    # ------------------------------------------------------------------
    def new_canvas(self):
        dlg = NewCanvasDialog(self, self.settings, self._create_canvas)
        self.wait_window(dlg)

    def _create_canvas(self, opts):
        # "opens the new canvas as a separate process"
        args = [sys.executable, "-m", "layerist",
                "--width", str(opts["width"]),
                "--height", str(opts["height"]),
                "--bg", ",".join(str(c) for c in opts["bg"])]
        if opts.get("default_layers"):
            # abspath: the child process runs with the repo as cwd
            layers = self.settings.data["default_layers"]
            args += ["--layers",
                     ";".join(os.path.abspath(p) for p in layers)]
            folders = self.settings.data.get("default_folders", [])
            args += ["--folders", ";".join(folders)]
        else:
            # explicitly suppress folder defaults for this canvas
            args += ["--folders", ""]
        subprocess.Popen(args, cwd=os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))))
        # remember defaults
        self.settings.data["new_canvas"]["width"] = opts["width"]
        self.settings.data["new_canvas"]["height"] = opts["height"]
        self.settings.data["new_canvas"]["bg"] = list(opts["bg"])
        self.settings.save()

    def open_project(self):
        path = filedialog.askopenfilename(
            parent=self, title="Open project",
            filetypes=[("Layerist project", "*.xml"), ("All files", "*.*")])
        if not path:
            return
        try:
            self.doc = load_project(path)
        except Exception as exc:
            self.log.exception("Open failed for %s", path)
            messagebox.showerror("Open failed", str(exc), parent=self)
            return
        self.stop_play()
        self._clear_gestures()
        self.selected_layer = None
        self.undo_stack.clear()
        self.redo_stack.clear()
        self._dirty = False
        if self.preview_window and self.preview_window.winfo_exists():
            self.preview_window.destroy()
            self.preview_window = None
        self.layer_panel.refresh()
        self.redraw()
        self.log.info("Opened project %s", path)

    def save_project(self):
        if not self.doc.path:
            self.save_project_as()
            return
        try:
            save_project(self.doc, self.doc.path)
            self._dirty = False
            self.status_lbl.configure(text=f"Saved {self.doc.path}")
            self.log.info("Saved project %s", self.doc.path)
        except Exception as exc:
            self.log.exception("Save failed for %s", self.doc.path)
            messagebox.showerror("Save failed", str(exc), parent=self)

    def save_project_as(self):
        path = filedialog.asksaveasfilename(
            parent=self, defaultextension=".xml",
            filetypes=[("Layerist project", "*.xml")])
        if not path:
            return
        self.doc.path = path
        self.save_project()

    def export_dialog(self):
        self.log.info("Export dialog opened")
        ExportDialog(self, self)

    # ------------------------------------------------------------------
    # edit menu actions
    # ------------------------------------------------------------------
    def choose_bg(self):
        c = ask_color(self, "Canvas background", color_to_hex(self.doc.bg))
        if c:
            self.push_undo()
            self.doc.bg = c
            self.redraw()

    def canvas_size_dialog(self):
        size = SizeDialog(self, "Canvas size / resolution",
                          initial=(self.doc.width, self.doc.height)).result
        if size is None:
            return
        w, h = size
        self.push_undo()
        self.doc.width, self.doc.height = w, h
        self.redraw()

    def scaling_dialog(self):
        mode = ChoiceDialog(self, "Scaling mode",
                            "Interpolation:", SCALE_MODES,
                            initialvalue=self.doc_scale_mode).result
        if not mode or mode == self.doc_scale_mode:
            return
        self.doc_scale_mode = mode
        self.settings.data["doc_scale_mode"] = mode
        self.settings.save()
        self.redraw()

    def open_settings(self):
        SettingsDialog(self, self)

    def toggle_folder_panel(self):
        self.settings.data["left_panel"] = not self.settings.data.get(
            "left_panel", True)
        self.settings.save()
        self.apply_settings()

    def open_debug_console(self):
        dbg.DebugConsole(self)

    # ------------------------------------------------------------------
    # rendering
    # ------------------------------------------------------------------
    def render_frame(self, frame_idx=None):
        if frame_idx is None:
            return composite(self.doc)
        # temporarily override animation frames
        anims = [l for l in self.doc.iter_drawables() if l.is_animation]
        old = {l: l.frame_idx for l in anims}
        for l in anims:
            l.frame_idx = frame_idx
        try:
            return composite(self.doc)
        finally:
            for l, v in old.items():
                l.frame_idx = v

    def _fit_zoom(self):
        """Compute zoom so the whole canvas fits the view."""
        w = self.canvas_widget.winfo_width()
        h = self.canvas_widget.winfo_height()
        if w < 10 or h < 10 or self.doc.width < 1 or self.doc.height < 1:
            return 1.0
        return min(w / self.doc.width, h / self.doc.height, 8.0)

    def _watch_view(self):
        """The canvas bitmap only covers the visible region, so any scroll
        requires a re-crop. Poll the view fractions and redraw on change."""
        try:
            v = (self.canvas_widget.xview(), self.canvas_widget.yview())
        except Exception:
            v = None
        if v != self._last_view:
            self._last_view = v
            self._maybe_recrop()
        self.after(50, self._watch_view)

    def _x_scroll(self, *args):
        r = self.canvas_widget.xview(*args)
        self._maybe_recrop()
        return r

    def _y_scroll(self, *args):
        r = self.canvas_widget.yview(*args)
        self._maybe_recrop()
        return r

    def _maybe_recrop(self):
        """The canvas bitmap only covers the visible region plus margin.
        Tk scrolls it natively, so only re-rasterize when the viewport
        would move outside the covered area."""
        r = self._img_rect
        cw = self.canvas_widget
        if r is None or not cw.winfo_ismapped():
            return
        w = max(1, cw.winfo_width())
        h = max(1, cw.winfo_height())
        try:
            x0, y0 = cw.canvasx(0), cw.canvasy(0)
            x1, y1 = cw.canvasx(w), cw.canvasy(h)
        except Exception:
            return
        if x0 < r[0] - 4 or y0 < r[1] - 4 or \
                x1 > r[2] + 4 or y1 > r[3] + 4:
            self.redraw()

    def _content_key(self):
        """Fingerprint of everything that affects the composite, so we can
        cache the doc-resolution render between redraws."""
        doc = self.doc
        bg = doc.bg
        bgk = tuple(bg) if isinstance(bg, (list, tuple)) else bg
        key = [doc.width, doc.height, bgk]
        imgs = []
        for l in doc.iter_layers():
            try:
                img = l.current_frame()
            except Exception:
                img = None
            imgs.append(img)
            key.append((l.x, l.y, l.opacity, l.visible, l.preview,
                        l.blend, getattr(l, "frame_idx", 0) or 0,
                        id(img),
                        tuple(sorted(l.channels.items()))))
        # keep the images alive so their ids can't be recycled by the
        # allocator and collide with a *different* image's key entry
        self._content_imgs = imgs
        return tuple(key)

    def redraw(self):
        if self.zoom_var.get() == "Fit":
            self.zoom = self._fit_zoom()
        self.canvas_widget.delete("all")
        key = self._content_key()
        if key != self._composite_key:
            self._composite = self.render_frame()
            self._composite_key = key
        full = self._composite
        z = self.zoom
        dw = max(1, int(full.width * z))
        dh = max(1, int(full.height * z))
        mode = getattr(self, "doc_scale_mode", "nearest")
        resample = getattr(Image, str(mode).upper(), Image.NEAREST)
        cw = self.canvas_widget
        w = max(1, cw.winfo_width())
        h = max(1, cw.winfo_height())
        # center the content when it fits; scrollregion always covers
        # at least the viewport so scrollbars don't glitch
        srw, srh = max(dw, w), max(dh, h)
        self._off = ((srw - dw) / 2.0, (srh - dh) / 2.0)
        ox, oy = self._off
        # only rasterize the visible doc region (+margin) so the bitmap
        # stays ~screen-sized even at extreme zoom
        try:
            vx0, vy0 = cw.canvasx(0), cw.canvasy(0)
            vx1, vy1 = cw.canvasx(w), cw.canvasy(h)
        except Exception:
            vx0, vy0, vx1, vy1 = 0, 0, dw, dh
        dx0 = (vx0 - ox) / z
        dy0 = (vy0 - oy) / z
        dx1 = (vx1 - ox) / z
        dy1 = (vy1 - oy) / z
        # margin is half a viewport per side: enough pan room before a
        # recrop, but keeps the raster ~2x viewport instead of ~3x
        # (each PhotoImage conversion costs tens of ms at 10+ MP)
        mx = max(32.0, (dx1 - dx0) * 0.5)
        my = max(32.0, (dy1 - dy0) * 0.5)
        cx0 = max(0, int(dx0 - mx))
        cy0 = max(0, int(dy0 - my))
        cx1 = min(full.width, int(dx1 + mx) + 1)
        cy1 = min(full.height, int(dy1 + my) + 1)
        cx1 = max(cx0 + 1, cx1)
        cy1 = max(cy0 + 1, cy1)
        crop = full.crop((cx0, cy0, cx1, cy1))
        out_w = max(1, int(round((cx1 - cx0) * z)))
        out_h = max(1, int(round((cy1 - cy0) * z)))
        if out_w != crop.width or out_h != crop.height:
            crop = crop.resize((out_w, out_h), resample)
        self._photo = ImageTk.PhotoImage(crop)
        bx, by = cx0 * z + ox, cy0 * z + oy
        self.canvas_widget.create_image(bx, by, image=self._photo,
                                        anchor="nw")
        self._img_rect = (bx, by, bx + out_w, by + out_h)
        self.canvas_widget.configure(scrollregion=(0, 0, srw, srh))
        # snap guides (Photoshop-style magenta lines)
        gx, gy = getattr(self, "_snap_guides", (None, None))
        if gx is not None:
            x = gx * self.zoom + ox
            self.canvas_widget.create_line(
                x, 0, x, srh, fill="#f0f", width=1)
        if gy is not None:
            y = gy * self.zoom + oy
            self.canvas_widget.create_line(
                0, y, srw, y, fill="#f0f", width=1)
        self._draw_transform_overlay()
        self.canvas_widget.update_idletasks()
        self.status_lbl.configure(text=self._status_text())

    def _status_text(self):
        # keep contextual hints alive — redraw() rewrites this label on
        # every repaint, which used to erase them immediately
        if self._transform is not None:
            return ("Free transform: drag handles to scale/rotate — "
                    "Enter=commit, Esc=exit")
        if self._tf_mode:
            return ("Transform mode: click a layer for handles — "
                    "Enter=done, Esc=exit")
        sel = self.selected_layer
        if sel:
            return f"{sel.name} — {sel.kind}"
        return f"{self.doc.width}x{self.doc.height}"

    def _zoom_changed(self, event=None):
        z = self.zoom_var.get()
        if z == "Fit":
            self.zoom = self._fit_zoom()
        else:
            try:
                self.zoom = float(z.rstrip("%")) / 100.0
            except ValueError:
                self.zoom = 1.0
        self.redraw()

    # ------------------------------------------------------------------
    # free transform (on-canvas handles, Photoshop style)
    # ------------------------------------------------------------------
    HANDLE = 8        # px half-size of scale handles
    ROT_R = 10        # px radius of rotate handle hit area
    ROT_OFF = 26      # px above box for rotate handle

    def _set_tf_mode(self, on):
        self._tf_mode = on
        self.settings.data["transform_mode"] = on
        try:
            self.settings.save()
        except Exception:
            pass
        btn = getattr(self, "transform_btn", None)
        if btn is not None:
            btn.configure(text="✓ Transform" if on else "Transform")
        idx = getattr(self, "_tf_idx", None)
        if idx is not None:
            # menu checkmarks render in a fixed dark color on Windows,
            # so use a text check mark instead of a checkbutton item
            self.m_edit.entryconfig(
                idx, label=("✓ " if on else "") +
                "Free Transform (Ctrl+T)")

    def toggle_free_transform(self):
        """Toggle transform mode. While armed, clicking a layer shows the
        transform handles on it; Enter commits, Esc exits the mode."""
        if self._tf_mode:
            if self._transform is not None:
                self.commit_transform()
            self._set_tf_mode(False)
            self.status_lbl.configure(text=self._status_text())
            self.redraw()
            return
        self._set_tf_mode(True)
        layer = self.selected_layer
        if layer is not None and not layer.is_folder and not layer.locked \
                and layer.current_frame() is not None:
            self._start_transform(layer)
        else:
            self.status_lbl.configure(
                text="Transform mode: click a layer for handles — "
                     "Enter=done, Esc=exit")
            self.redraw()

    def _start_transform(self, layer):
        img = layer.current_frame()
        self._transform = {
            "layer": layer,
            "orig": list(layer.frames) if layer.is_animation else layer.image,
            "orig_x": layer.x, "orig_y": layer.y,
            "orig_cx": layer.x + img.width / 2,
            "orig_cy": layer.y + img.height / 2,
            "mode": None, "move": (0.0, 0.0), "pushed": False,
            "undo_snap": None,
            "start": None, "anchor": None, "base": None,
            "params": {"sx": 1.0, "sy": 1.0, "angle": 0.0,
                       "fh": False, "fv": False},
        }
        self.selected_layer = layer
        self.layer_panel.refresh()
        self.status_lbl.configure(
            text="Free transform: drag handles to scale/rotate, "
                 "Enter=commit, Esc=exit")
        self.redraw()

    def commit_transform(self):
        if self._transform is not None:
            self.log.info("Committed transform on '%s'",
                          self._transform["layer"].name)
        self._transform = None
        self.layer_panel.refresh()
        self.redraw()
        self.status_lbl.configure(text=self._status_text())

    def cancel_transform(self):
        t = self._transform
        if t is not None:
            layer = t["layer"]
            if layer.is_animation:
                layer.frames = t["orig"]
            else:
                layer.image = t["orig"]
            layer.x, layer.y = t["orig_x"], t["orig_y"]
            # if a drag pushed an undo snapshot and we restored the same
            # state, drop the now-redundant entry
            snap = t.get("undo_snap")
            if snap is not None and self.undo_stack and \
                    self.undo_stack[-1] is snap:
                self.undo_stack.pop()
            self.log.info("Cancelled transform on '%s'", layer.name)
        self._transform = None
        self.layer_panel.refresh()
        self.redraw()
        self.status_lbl.configure(text=self._status_text())

    def _tbox(self):
        """Transform bounding box in doc coords: (x0,y0,x1,y1)."""
        t = self._transform
        if t is None:
            return None
        layer = t["layer"]
        img = layer.current_frame()
        if img is None:
            return None
        return (layer.x, layer.y, layer.x + img.width, layer.y + img.height)

    def _handles(self):
        """Handle positions in view (canvas) coords."""
        box = self._tbox()
        if box is None:
            return {}
        x0, y0, x1, y1 = box
        z = self.zoom
        mx, my = (x0 + x1) / 2 * z, (y0 + y1) / 2 * z
        return {
            "tl": (x0 * z, y0 * z), "tr": (x1 * z, y0 * z),
            "bl": (x0 * z, y1 * z), "br": (x1 * z, y1 * z),
            "t": (mx, y0 * z), "b": (mx, y1 * z),
            "l": (x0 * z, my), "r": (x1 * z, my),
            "rot": (mx, y0 * z - self.ROT_OFF),
        }

    _ANCHOR = {"tl": "br", "tr": "bl", "bl": "tr", "br": "tl",
               "t": "b", "b": "t", "l": "r", "r": "l"}

    def _transform_hit(self, vx, vy):
        """Return handle name, 'move', or None. vx,vy in view coords."""
        pts = self._handles()
        if not pts:
            return None
        # rotate handle first (it's outside the box)
        rx, ry = pts["rot"]
        if (vx - rx) ** 2 + (vy - ry) ** 2 <= self.ROT_R ** 2:
            return "rot"
        for name in ("tl", "tr", "bl", "br", "t", "b", "l", "r"):
            hx, hy = pts[name]
            if abs(vx - hx) <= self.HANDLE and abs(vy - hy) <= self.HANDLE:
                return name
        # inside box -> move
        box = self._tbox()
        z = self.zoom
        if box and box[0] * z <= vx <= box[2] * z and \
                box[1] * z <= vy <= box[3] * z:
            return "move"
        return None

    def _view_point(self, event):
        """Event position in view coords (doc*zoom, origin at doc 0,0)."""
        return (self.canvas_widget.canvasx(event.x) - self._off[0],
                self.canvas_widget.canvasy(event.y) - self._off[1])

    def _transform_press(self, event):
        vx, vy = self._view_point(event)
        hit = self._transform_hit(vx, vy)
        t = self._transform
        if hit is None:
            # clicking empty canvas commits the transform
            self.commit_transform()
            return
        t["start"] = (vx, vy)
        t["base"] = dict(t["params"])
        t["move_base"] = t.get("move", (0.0, 0.0))
        if hit == "rot":
            t["mode"] = "rotate"
            self.canvas_widget.configure(cursor="crosshair")
        elif hit == "move":
            t["mode"] = "move"
            self.canvas_widget.configure(cursor="fleur")
        else:
            t["mode"] = "scale"
            t["handle"] = hit
            pts = self._handles()
            t["anchor"] = pts[self._ANCHOR[hit]]
            t["anchor_name"] = self._ANCHOR[hit]
            # press-time positions in view coords: scale ratios are
            # computed against these so the handle tracks the cursor
            # absolutely instead of compounding each motion event
            t["press_handle"] = pts[hit]
            t["anchor_doc"] = (t["anchor"][0] / self.zoom,
                               t["anchor"][1] / self.zoom)
            cursors = {"tl": "top_left_corner", "br": "bottom_right_corner",
                       "tr": "top_right_corner", "bl": "bottom_left_corner",
                       "t": "sb_v_double_arrow", "b": "sb_v_double_arrow",
                       "l": "sb_h_double_arrow", "r": "sb_h_double_arrow"}
            self.canvas_widget.configure(cursor=cursors.get(hit, "fleur"))

    def _transform_drag(self, event):
        t = self._transform
        if t is None or t["mode"] is None or t["start"] is None:
            return
        if not t.get("pushed"):
            self.push_undo()
            t["pushed"] = True
            t["undo_snap"] = self.undo_stack[-1]
        vx, vy = self._view_point(event)
        sx0, sy0 = t["start"]
        p = t["params"]
        base = t["base"]
        if t["mode"] != "move":
            self._snap_guides = (None, None)

        if t["mode"] == "move":
            mb = t.get("move_base", (0.0, 0.0))
            mx = mb[0] + (vx - sx0) / self.zoom
            my = mb[1] + (vy - sy0) / self.zoom
            layer = t["layer"]
            img = layer.current_frame()
            if img is not None and self.settings.data.get("snapping", True):
                # prospective layer pos matches _apply_transform_preview
                px = int(round(t["orig_cx"] - img.width / 2)) + mx
                py = int(round(t["orig_cy"] - img.height / 2)) + my
                nx, ny, gx, gy = self._snap_geom(
                    img.width, img.height, px, py, layer)
                self._snap_guides = (gx, gy)
                mx += nx - px
                my += ny - py
            else:
                self._snap_guides = (None, None)
            t["move"] = (mx, my)
        elif t["mode"] == "rotate":
            # angle around box center, view coords
            box = self._tbox()
            z = self.zoom
            cx = (box[0] + box[2]) / 2 * z
            cy = (box[1] + box[3]) / 2 * z
            import math
            a0 = math.atan2(sy0 - cy, sx0 - cx)
            a1 = math.atan2(vy - cy, vx - cx)
            p["angle"] = base["angle"] + (a1 - a0) * 180.0 / math.pi
        elif t["mode"] == "scale":
            import math
            ax, ay = t["anchor"]
            h = t["handle"]
            corner = h in ("tl", "tr", "bl", "br")
            uniform = corner and not (event.state & 0x1)  # Shift = free

            # ratios are absolute from the press position — using the
            # live handle position would compound the scale every event
            hp = t.get("press_handle")
            if hp is None:
                return
            hx, hy = hp
            dx, dy = hx - ax, hy - ay
            # per-axis ratios; edge handles have one degenerate axis
            rx = (vx - ax) / dx if abs(dx) > 1e-6 else None
            ry = (vy - ay) / dy if abs(dy) > 1e-6 else None
            if corner and uniform:
                # distance-based uniform scale
                d0 = math.hypot(dx, dy)
                d1 = math.hypot(vx - ax, vy - ay)
                s = d1 / d0 if d0 > 1e-6 else 1.0
                p["sx"] = base["sx"] * s
                p["sy"] = base["sy"] * s
                p["fh"] = p["fv"] = False
            elif corner:
                if rx is None or ry is None:
                    return
                p["sx"] = base["sx"] * rx
                p["sy"] = base["sy"] * ry
                p["fh"], p["fv"] = rx < 0, ry < 0
            elif h in ("l", "r"):
                if rx is None:
                    return
                p["sx"] = base["sx"] * rx
                p["fh"] = rx < 0
            else:  # t / b
                if ry is None:
                    return
                p["sy"] = base["sy"] * ry
                p["fv"] = ry < 0
        self._apply_transform_preview()
        self.redraw()

    def _apply_transform_preview(self):
        t = self._transform
        layer = t["layer"]
        p = t["params"]

        def tr(img):
            return transform_image(img, p["sx"] * 100, p["sy"] * 100,
                                   p["angle"], p["fh"], p["fv"])

        if layer.is_animation:
            layer.frames = [tr(f) for f in t["orig"]]
        else:
            layer.image = tr(t["orig"])
        img = layer.current_frame()
        layer.x = int(round(t["orig_cx"] - img.width / 2)) + int(t["move"][0])
        layer.y = int(round(t["orig_cy"] - img.height / 2)) + int(t["move"][1])
        # pin the anchor point: the drag math assumes scaling happens
        # around the opposite handle, but transform_image scales around
        # the center — shift the layer so the anchor stays put
        if t["mode"] == "scale":
            ad = t.get("anchor_doc")
            an = t.get("anchor_name")
            if ad is not None and an and img is not None:
                w, hh = img.width, img.height
                if an == "tl":
                    cx, cy = layer.x, layer.y
                elif an == "tr":
                    cx, cy = layer.x + w, layer.y
                elif an == "bl":
                    cx, cy = layer.x, layer.y + hh
                elif an == "br":
                    cx, cy = layer.x + w, layer.y + hh
                elif an == "t":
                    cx, cy = layer.x + w / 2, layer.y
                elif an == "b":
                    cx, cy = layer.x + w / 2, layer.y + hh
                elif an == "l":
                    cx, cy = layer.x, layer.y + hh / 2
                else:  # "r"
                    cx, cy = layer.x + w / 2, layer.y + hh / 2
                layer.x = int(round(layer.x + ad[0] - cx))
                layer.y = int(round(layer.y + ad[1] - cy))

    def _draw_transform_overlay(self):
        t = self._transform
        if t is None:
            return
        c = self.canvas_widget
        pts = self._handles()
        if not pts:
            return
        box = self._tbox()
        z = self.zoom
        ox, oy = self._off
        x0, y0 = box[0] * z + ox, box[1] * z + oy
        x1, y1 = box[2] * z + ox, box[3] * z + oy
        c.create_rectangle(x0, y0, x1, y1, outline="#0af", width=1)
        # rotate stem + handle
        rx, ry = pts["rot"][0] + ox, pts["rot"][1] + oy
        tx, ty = pts["t"][0] + ox, pts["t"][1] + oy
        c.create_line(tx, ty, rx, ry, fill="#0af")
        c.create_oval(rx - self.ROT_R, ry - self.ROT_R,
                      rx + self.ROT_R, ry + self.ROT_R,
                      outline="#0af", fill="#0af")
        for name in ("tl", "tr", "bl", "br", "t", "b", "l", "r"):
            hx, hy = pts[name]
            hx, hy = hx + ox, hy + oy
            c.create_rectangle(hx - self.HANDLE, hy - self.HANDLE,
                               hx + self.HANDLE, hy + self.HANDLE,
                               fill="#0af", outline="white")

    # ------------------------------------------------------------------
    # canvas interaction
    # ------------------------------------------------------------------
    def _canvas_point(self, event):
        """Canvas coords -> document coords."""
        cx, cy = self._view_point(event)
        return cx / self.zoom, cy / self.zoom

    def _hit_layer(self, dx, dy):
        """Topmost drawable layer containing doc point."""
        for layer in reversed(list(self.doc.iter_drawables())):
            if not layer.preview or not layer.visible:
                continue
            img = layer.current_frame()
            if img is None:
                continue
            if layer.x <= dx < layer.x + img.width and \
               layer.y <= dy < layer.y + img.height:
                return layer
        return None

    def on_canvas_press(self, event):
        if self._transform is not None:
            vx, vy = self._view_point(event)
            if self._transform_hit(vx, vy) is not None:
                self._transform_press(event)
                return
            # clicked outside the transform box: finish this layer's
            # transform, then (in transform mode) fall through to pick
            # a new target or just deselect
            self.commit_transform()
            if not self._tf_mode:
                return
        if self._tf_mode:
            dx, dy = self._canvas_point(event)
            hit = self._hit_layer(dx, dy)
            if hit is not None and not hit.is_folder:
                if hit.locked or hit.current_frame() is None:
                    self.selected_layer = hit
                    self.layer_panel.refresh()
                    self.redraw()
                else:
                    self._start_transform(hit)
            else:
                self.selected_layer = None
                self.layer_panel.refresh()
                self.redraw()
            return
        dx, dy = self._canvas_point(event)
        hit = self._hit_layer(dx, dy)
        if hit is not None and hit.current_frame() is not None:
            # click selects; dragging only works on an already-selected
            # layer, so a stray press can't move anything by accident
            already = self.selected_layer is hit
            self.selected_layer = hit
            self.layer_panel.refresh()
            if already and not hit.locked:
                img = hit.current_frame()
                self._drag = {"layer": hit, "ox": dx - hit.x,
                              "oy": dy - hit.y,
                              "start": (hit.x, hit.y), "moved": False,
                              "pushed": False}
        else:
            self.selected_layer = None
            self.layer_panel.refresh()
        self.redraw()

    def on_canvas_drag(self, event):
        if self._transform is not None:
            self._transform_drag(event)
            return
        if not self._drag:
            return
        dx, dy = self._canvas_point(event)
        layer = self._drag["layer"]
        nx = dx - self._drag["ox"]
        ny = dy - self._drag["oy"]
        step = 10 if self._shift_held(event) else 1
        if step != 1:
            nx, ny = round(nx / step) * step, round(ny / step) * step
        if self.settings.data.get("snapping", True):
            nx, ny, gx, gy = self._snap(layer, nx, ny)
            self._snap_guides = (gx, gy)
        else:
            self._snap_guides = (None, None)
        tx, ty = int(nx), int(ny)
        if tx == layer.x and ty == layer.y:
            return
        # undo is pushed lazily on the first real move, not on press —
        # a click without a drag leaves no undo entry and keeps redo
        if not self._drag.get("pushed"):
            self.push_undo()
            self._drag["pushed"] = True
        layer.x, layer.y = tx, ty
        self._drag["moved"] = True
        self.redraw()

    def _shift_held(self, event):
        return (event.state & 0x1) != 0

    def _snap(self, layer, nx, ny):
        img = layer.current_frame()
        if img is None:
            return nx, ny, None, None
        return self._snap_geom(img.width, img.height, nx, ny, layer)

    def _snap_geom(self, w, h, nx, ny, skip):
        """Snap rect (w,h) at (nx,ny) to doc edges/center/other layers.
        Returns (nx, ny, guide_x, guide_y)."""
        thr = max(0.0, self.settings.data.get("snap_threshold", 6)) / self.zoom
        # candidate x positions for layer left/center/right
        xs = [nx, nx + w / 2, nx + w]
        targets_x = [0, self.doc.width / 2, self.doc.width]
        for other in self.doc.iter_drawables():
            if other is skip or not other.visible or other.current_frame() is None:
                continue
            oi = other.current_frame()
            targets_x += [other.x, other.x + oi.width / 2,
                          other.x + oi.width]
        best = None
        for cand in xs:
            for t in targets_x:
                d = abs(cand - t)
                if d <= thr and (best is None or d < best[0]):
                    best = (d, t - (cand - nx), t)
        gx = None
        if best:
            nx = best[1]
            gx = best[2]
        ys = [ny, ny + h / 2, ny + h]
        targets_y = [0, self.doc.height / 2, self.doc.height]
        for other in self.doc.iter_drawables():
            if other is skip or not other.visible or other.current_frame() is None:
                continue
            oi = other.current_frame()
            targets_y += [other.y, other.y + oi.height / 2,
                          other.y + oi.height]
        best = None
        for cand in ys:
            for t in targets_y:
                d = abs(cand - t)
                if d <= thr and (best is None or d < best[0]):
                    best = (d, t - (cand - ny), t)
        gy = None
        if best:
            ny = best[1]
            gy = best[2]
        return nx, ny, gx, gy

    def on_canvas_release(self, event):
        if self._transform is not None:
            t = self._transform
            t["mode"] = None
            t["start"] = None
            t["handle"] = None
            self.canvas_widget.configure(cursor="")
            if self._snap_guides != (None, None):
                self._snap_guides = (None, None)
                self.redraw()
            return
        self._drag = None
        self._snap_guides = (None, None)
        self.redraw()

    def on_wheel(self, event):
        # scroll wheel zooms about the cursor. Events are coalesced:
        # each redraw costs tens of ms at high zoom, and wheel repeats
        # arrive faster than that — rendering per-notch queued up and
        # made zooming lag. Accumulate the delta and render once.
        if hasattr(event, "delta"):
            steps = event.delta / 120.0
        else:
            steps = 1 if event.num == 4 else -1
        if steps == 0:
            return
        self._wheel_acc += steps
        self._wheel_pos = (event.x, event.y)
        if self._wheel_job is None:
            self._wheel_job = self.after(40, self._flush_wheel)

    def _flush_wheel(self):
        self._wheel_job = None
        acc, pos = self._wheel_acc, self._wheel_pos
        self._wheel_acc = 0.0
        self._wheel_pos = None
        if acc and pos is not None and self.winfo_exists():
            self._zoom_at(acc, *pos)

    def _zoom_at(self, steps, x, y):
        cw = self.canvas_widget
        old = self._fit_zoom() if self.zoom_var.get() == "Fit" else self.zoom
        new = max(0.02, min(16.0, old * (1.15 ** steps)))
        w = max(1, cw.winfo_width())
        h = max(1, cw.winfo_height())
        # doc point under the cursor (view coords -> doc coords)
        cw = self.canvas_widget
        vx = cw.canvasx(x) - self._off[0]
        vy = cw.canvasy(y) - self._off[1]
        dx, dy = vx / old, vy / old
        # canvas-space position of that point after zooming
        dw = self.doc.width * new
        dh = self.doc.height * new
        srw, srh = max(dw, w), max(dh, h)
        nox, noy = (srw - dw) / 2.0, (srh - dh) / 2.0
        px = dx * new + nox
        py = dy * new + noy
        # scroll offsets that keep the point under the cursor
        left = px - x
        top = py - y
        # Tk canvas xview fraction f puts the left edge at f*scrollregion_w
        fx = max(0.0, min((srw - w) / srw, left / srw)) if srw > w else 0.0
        fy = max(0.0, min((srh - h) / srh, top / srh)) if srh > h else 0.0
        # apply the new scrollregion + scroll position BEFORE redraw:
        # redraw() ends with update_idletasks(), which flushes Tk's idle
        # redisplay — doing it after redraw painted an intermediate
        # "new scrollregion, old scroll offset" frame (the sideways
        # jump on zoom). Cropping for the final view also means the
        # bitmap is correct on the first paint.
        cw.configure(scrollregion=(0, 0, srw, srh))
        cw.xview_moveto(fx)
        cw.yview_moveto(fy)
        self.zoom = new
        self.zoom_var.set(f"{new * 100:.0f}%")
        self.redraw()
        self._maybe_recrop()

    # ------------------------------------------------------------------
    # middle-mouse pan
    # ------------------------------------------------------------------
    def _scroll_info(self):
        cw = self.canvas_widget
        try:
            parts = cw.cget("scrollregion").split()
            srw, srh = float(parts[2]), float(parts[3])
        except Exception:
            srw = srh = 0.0
        return srw, srh, max(1, cw.winfo_width()), max(1, cw.winfo_height())

    def on_pan_press(self, event):
        cw = self.canvas_widget
        srw, srh, _, _ = self._scroll_info()
        self._pan = {"x": event.x, "y": event.y,
                     "fx": cw.xview()[0], "fy": cw.yview()[0],
                     "sx": srw, "sy": srh}
        cw.configure(cursor="fleur")

    def on_pan_drag(self, event):
        p = getattr(self, "_pan", None)
        if p is None:
            return
        cw = self.canvas_widget
        dx = event.x - p["x"]
        dy = event.y - p["y"]
        # Tk canvas: left/top edge = fraction * scrollregion size
        fx = p["fx"] - dx / p["sx"] if p["sx"] > 0 else p["fx"]
        fy = p["fy"] - dy / p["sy"] if p["sy"] > 0 else p["fy"]
        _, _, w, h = self._scroll_info()
        if p["sx"] > w:
            fx = max(0.0, min((p["sx"] - w) / p["sx"], fx))
        else:
            fx = 0.0
        if p["sy"] > h:
            fy = max(0.0, min((p["sy"] - h) / p["sy"], fy))
        else:
            fy = 0.0
        cw.xview_moveto(fx)
        cw.yview_moveto(fy)
        self._maybe_recrop()

    def on_pan_release(self, event):
        self._pan = None
        self.canvas_widget.configure(cursor="")

    # ------------------------------------------------------------------
    # keyboard
    # ------------------------------------------------------------------
    def bind_keys(self):
        # unbind previously bound dynamic sequences to avoid stacking
        for seq in getattr(self, "_bound_seqs", []):
            try:
                self.unbind_all(seq)
            except Exception:
                pass
        self._bound_seqs = []
        skip = {"nudge_fast"}  # informational only (Shift modifier)
        arrows = {"move_up": "Up", "move_down": "Down",
                  "move_left": "Left", "move_right": "Right"}
        for action, keyspec in self.settings.data.get("keybinds", {}).items():
            if not keyspec or action in skip:
                continue
            # arrow-bound actions are already handled below; only bind
            # them here if the user remapped them to a different key
            if action in arrows and keyspec == arrows[action]:
                continue
            seq = "<" + keyspec + ">"
            if self._key_command(action):
                try:
                    self.bind_all(seq, lambda e, a=action:
                                  self._run_action(a))
                    self._bound_seqs.append(seq)
                except tk.TclError:
                    self.log.warning("Invalid keybind %r for action %s",
                                     keyspec, action)

        # arrows always bound for nudging
        for seq, fn in (("<Up>", lambda e: self._nudge(0, -1, e)),
                        ("<Down>", lambda e: self._nudge(0, 1, e)),
                        ("<Left>", lambda e: self._nudge(-1, 0, e)),
                        ("<Right>", lambda e: self._nudge(1, 0, e)),
                        ("<Escape>", lambda e: self._on_escape()),
                        ("<Return>", lambda e: self._on_enter()),
                        ("<KP_Enter>", lambda e: self._on_enter())):
            self.unbind_all(seq)
            self.bind_all(seq, fn)

    def _key_command(self, action):
        return {
            "save": self.save_project,
            "undo": self.undo,
            "redo": self.redo,
            "move_up": lambda: self._nudge_step(0, -1),
            "move_down": lambda: self._nudge_step(0, 1),
            "move_left": lambda: self._nudge_step(-1, 0),
            "move_right": lambda: self._nudge_step(1, 0),
            "delete_layer": lambda: self.selected_layer and
                                   self.delete_layer(self.selected_layer),
            "copy_layer": lambda: self.selected_layer and
                                  self.copy_layer(self.selected_layer),
            "paste_layer": self.paste_layer,
            "free_transform": self.toggle_free_transform,
            "duplicate_layer": self.duplicate_layer,
        }.get(action)

    def _app_keys_ok(self):
        """Global keybinds must not fire while a dialog/entry has focus —
        e.g. Delete in a rename box would otherwise delete the layer."""
        try:
            fw = self.focus_get()
        except Exception:
            return True
        if fw is None:
            return True
        try:
            # tk.Tk == this main window; Toplevel dialogs are not Tk
            return isinstance(fw.winfo_toplevel(), tk.Tk)
        except Exception:
            return True

    def _on_escape(self):
        if not self._app_keys_ok():
            return
        if self._transform is not None or self._tf_mode:
            if self._transform is not None:
                self.cancel_transform()
            self._set_tf_mode(False)
            self.status_lbl.configure(text=self._status_text())
            self.redraw()
        else:
            self.stop_play()

    def _on_enter(self):
        if not self._app_keys_ok():
            return
        if self._transform is not None or self._tf_mode:
            if self._transform is not None:
                self.commit_transform()
            self._set_tf_mode(False)
            self.status_lbl.configure(text=self._status_text())
            self.redraw()

    def _run_action(self, action):
        if not self._app_keys_ok():
            return
        cmd = self._key_command(action)
        if cmd:
            cmd()

    def _nudge_step(self, dx, dy, fast=False):
        if not self.selected_layer or self.selected_layer.locked:
            return
        step = 10 if fast else 1
        self.push_undo()
        self.selected_layer.x += dx * step
        self.selected_layer.y += dy * step
        self.redraw()

    def _nudge(self, dx, dy, event):
        if not self._app_keys_ok():
            return
        if not self.selected_layer or self.selected_layer.locked:
            return
        step = 10 if (event.state & 0x1) else 1
        self.push_undo()
        self.selected_layer.x += dx * step
        self.selected_layer.y += dy * step
        self.redraw()

    # ------------------------------------------------------------------
    # animation playback
    # ------------------------------------------------------------------
    def toggle_play(self):
        self.playing = not self.playing
        self.play_btn.configure(text="Pause" if self.playing else "Play")
        if self.playing:
            self._anim_next.clear()
            self._play_tick()
        elif self._play_after:
            self.after_cancel(self._play_after)
            self._play_after = None

    def stop_play(self):
        self.playing = False
        self.play_btn.configure(text="Play")
        if self._play_after:
            self.after_cancel(self._play_after)
            self._play_after = None

    def _play_tick(self):
        if not self.playing:
            return
        anims = [l for l in self.doc.iter_drawables()
                 if l.is_animation and l.frames]
        now = time.monotonic()
        changed = False
        next_in = None
        for l in anims:
            # each layer advances on its own clock — a 2fps layer must
            # not play at a sibling's 10fps
            nt = self._anim_next.get(l)
            if nt is None:
                nt = now
            if now >= nt:
                l.frame_idx = (l.frame_idx + 1) % len(l.frames)
                self._anim_next[l] = nt + l.frame_duration()
                changed = True
            else:
                self._anim_next[l] = nt
            rem = self._anim_next[l] - now
            next_in = rem if next_in is None else min(next_in, rem)
        if changed:
            self.redraw()
        delay = max(0.03, next_in if next_in is not None else 0.1)
        self._play_after = self.after(int(delay * 1000), self._play_tick)

    # ------------------------------------------------------------------
    # folder preview
    # ------------------------------------------------------------------
    def show_folder_preview(self, img, name):
        if self.preview_window and self.preview_window.winfo_exists():
            self.preview_window.destroy()
        win = tk.Toplevel(self)
        self.preview_window = win
        win.title(name)
        win.transient(self)
        pal = self.palette()
        win.configure(bg=pal["bg"])
        disp = img.copy()
        disp.thumbnail((900, 700))
        photo = ImageTk.PhotoImage(disp)
        lbl = tk.Label(win, image=photo, bg=pal["bg"])
        lbl.image = photo
        lbl.pack(padx=8, pady=8)
        from .dialogs import show_centered
        show_centered(win)
        info = tk.Label(win, text=f"{name} — {img.width}x{img.height} "
                               f"(double-click to add as layer)",
                        bg=pal["bg"], fg=pal["text"])
        info.pack(pady=(0, 8))
        path = getattr(self, "_preview_path", None)
        lbl.bind("<Double-Button-1>", lambda e: self._preview_add(win))
        info.bind("<Double-Button-1>", lambda e: self._preview_add(win))
        self._preview_img = img
        self._preview_name = name

    def _preview_add(self, win):
        img = getattr(self, "_preview_img", None)
        if img is not None:
            # save to temp and reuse add path? add directly:
            if img.mode != "RGBA":
                img = img.convert("RGBA")
            img = fit_to_canvas(img, self.doc)
            self.push_undo()
            layer = Layer(name=self._preview_name, kind="image", image=img,
                          x=max(0, (self.doc.width - img.width) // 2),
                          y=max(0, (self.doc.height - img.height) // 2))
            self.doc.layers.append(layer)
            self.selected_layer = layer
            self.layer_panel.refresh()
            self.redraw()
        win.destroy()

    # ------------------------------------------------------------------
    def on_close(self):
        if self._dirty:
            ans = messagebox.askyesnocancel(
                "Unsaved changes",
                "Save changes to the project before closing?",
                parent=self)
            if ans is None:
                return
            if ans:
                self.save_project()
                if self._dirty:
                    # save failed or was cancelled — don't close
                    return
        # persist panel widths for next launch
        try:
            pw = {}
            if self.settings.data.get("left_panel", True):
                pw["folder"] = self.folder_panel.winfo_width()
            pw["layers"] = self.layer_panel.winfo_width()
            self.settings.data["pane_widths"] = pw
        except Exception:
            pass
        self.settings.save()
        self.stop_play()
        self.destroy()


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--width", type=int)
    parser.add_argument("--height", type=int)
    parser.add_argument("--bg")
    parser.add_argument("--layers")
    parser.add_argument("--folders")
    args, _ = parser.parse_known_args()

    settings = Settings()
    dbg.get_logger()
    dbg.set_debug(settings.data.get("debug_mode", False))
    dbg.install_crash_hooks()

    # start from the configured default canvas
    nc = settings.data.get("new_canvas", {})
    doc = Document(width=nc.get("width", 800),
                   height=nc.get("height", 600),
                   bg=tuple(nc.get("bg", [255, 255, 255, 255])))
    if args.width:
        doc.width = args.width
    if args.height:
        doc.height = args.height
    if args.bg:
        try:
            doc.bg = tuple(int(c) for c in args.bg.split(","))
            if len(doc.bg) == 3:
                doc.bg = doc.bg + (255,)
        except ValueError:
            pass
    # default layer folders (names, '/' nests). --folders overrides the
    # saved list ("" suppresses them for a "no defaults" new canvas);
    # without the flag the saved defaults still apply at startup.
    folder_paths = settings.data.get("default_folders", [])
    if args.folders is not None:
        folder_paths = [p for p in args.folders.split(";") if p.strip()]
    for fpath in folder_paths:
        parts = [p for p in fpath.replace("\\", "/").split("/") if p]
        if not parts:
            continue
        coll = doc.layers
        for part in parts:
            found = next((l for l in coll
                          if l.is_folder and l.name == part), None)
            if found is None:
                found = Layer(name=part, kind="folder")
                coll.append(found)
            coll = found.children

    if args.layers:
        IMG_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp",
                    ".tga", ".ppm"}
        paths = []
        for p in args.layers.split(";"):
            p = p.strip()
            if not p:
                continue
            if os.path.isdir(p):
                # default "layers" entries may be folders -> add contents
                for root, _dirs, files in os.walk(p):
                    for f in files:
                        if os.path.splitext(f)[1].lower() in IMG_EXTS:
                            paths.append(os.path.join(root, f))
            elif os.path.exists(p):
                paths.append(p)
        for p in paths:
            try:
                img = Image.open(p)
                img.load()
                if img.mode != "RGBA":
                    img = img.convert("RGBA")
                img = fit_to_canvas(img, doc)
                doc.layers.append(Layer(
                    name=os.path.splitext(os.path.basename(p))[0],
                    kind="image", image=img,
                    x=max(0, (doc.width - img.width) // 2),
                    y=max(0, (doc.height - img.height) // 2)))
            except Exception:
                pass

    app = LayeristApp(doc=doc, settings=settings)
    app.mainloop()


if __name__ == "__main__":
    main()
