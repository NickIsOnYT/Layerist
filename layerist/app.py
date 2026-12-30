"""Main application window: toolbar, canvas, panels, keybinds."""

import os
import subprocess
import sys
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog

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
from .dialogs import NewCanvasDialog, ask_color, color_to_hex

ZOOMS = ["25%", "50%", "Fit", "100%", "200%", "400%"]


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
        self._drag = None
        self._transform = None
        self._play_after = None
        self.playing = False
        self.preview_window = None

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
        self.log.info("Layerist started (doc %dx%d, %d layers)",
                      self.doc.width, self.doc.height, len(self.doc.layers))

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
            style.configure("TLabel", background=pal["bg"], foreground=pal["text"])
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
            style.configure("TCheckbutton", background=pal["bg"],
                            foreground=pal["text"])
            style.map("TCheckbutton",
                      background=[("active", pal["panel"])])
            style.configure("TRadiobutton", background=pal["bg"],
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
        self.layer_panel.set_palette(pal)
        self.folder_panel.set_palette(pal)
        self.canvas_widget.configure(bg=pal["canvas"])
        if not self.settings.data.get("left_panel", True):
            if self._panel_added:
                self.paned.forget(self.folder_panel)
                self._panel_added = False
        elif not self._panel_added:
            pw = self.settings.data.get("pane_widths", {})
            self.paned.add(self.folder_panel, minsize=140,
                           width=pw.get("folder", 190),
                           before=self.center_frame, stretch="never")
            self._panel_added = True
        self.bind_keys()
        self.redraw()

    # ------------------------------------------------------------------
    # layout
    # ------------------------------------------------------------------
    def _build_menubar(self):
        # Menus are posted from toolbar buttons (native menubar is white)
        m_file = tk.Menu(self, tearoff=0)
        m_file.add_command(label="New Canvas...", command=self.new_canvas,
                           accelerator="Ctrl+N")
        m_file.add_command(label="Open XML...", command=self.open_project,
                           accelerator="Ctrl+O")
        m_file.add_command(label="Save", command=self.save_project,
                           accelerator="Ctrl+S")
        m_file.add_command(label="Save As...", command=self.save_project_as)
        m_file.add_separator()
        m_file.add_command(label="Export...", command=self.export_dialog,
                           accelerator="Ctrl+E")
        m_file.add_separator()
        m_file.add_command(label="Exit", command=self.on_close)

        m_edit = tk.Menu(self, tearoff=0)
        m_edit.add_command(label="Background Colour...",
                           command=self.choose_bg)
        m_edit.add_command(label="Canvas Size / Resolution...",
                           command=self.canvas_size_dialog)
        m_edit.add_command(label="Free Transform (Ctrl+T)",
                           command=self.toggle_free_transform)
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

        # resizable 3-pane layout (drag the sashes to resize panels)
        self.paned = tk.PanedWindow(body, orient="horizontal", bg=pal["bg"],
                                    sashwidth=5, bd=0, opaqueresize=True)
        self.paned.pack(fill="both", expand=True)

        self.folder_panel = FolderPanel(self.paned, self)
        self.center_frame = tk.Frame(self.paned, bg=pal["bg"])
        self.layer_panel = LayerPanel(self.paned, self)

        pw = self.settings.data.get("pane_widths", {})
        self.paned.add(self.folder_panel, minsize=140,
                       width=pw.get("folder", 190), stretch="never")
        self.paned.add(self.center_frame, minsize=320, stretch="always")
        self.paned.add(self.layer_panel, minsize=160,
                       width=pw.get("layers", 250), stretch="never")
        self._panel_added = True

        center = self.center_frame

        tb = tk.Frame(center, bg=pal["panel"], height=34)
        tb.pack(fill="x")
        tb.pack_propagate(False)
        ttk.Label(tb, text="Layerist").pack(side="left", padx=8)
        for label, menu in (("File", self.m_file), ("Edit", self.m_edit),
                            ("Add", self.m_add)):
            b = ttk.Button(tb, text=label, width=7)
            b.pack(side="left", padx=2)
            b.bind("<Button-1>",
                   lambda e, m=menu, w=b: self._post_menu(m, w))
        self.folder_btn = ttk.Button(tb, text="Folders",
                                     command=self.toggle_folder_panel)
        self.folder_btn.pack(side="left", padx=(0, 8))
        ttk.Label(tb, text="Zoom:").pack(side="left", padx=(12, 2))
        self.zoom_box = ttk.Combobox(tb, textvariable=self.zoom_var, width=6,
                                     values=ZOOMS, state="readonly")
        self.zoom_box.pack(side="left")
        self.zoom_box.bind("<<ComboboxSelected>>", self._zoom_changed)
        self.play_btn = ttk.Button(tb, text="Play", command=self.toggle_play)
        self.play_btn.pack(side="left", padx=10)
        self.status_lbl = ttk.Label(tb, text="")
        self.status_lbl.pack(side="right", padx=8)

        # canvas area with scrollbars
        self.canvas_frame = tk.Frame(center, bg=pal["canvas"])
        self.canvas_frame.pack(fill="both", expand=True)
        self.canvas_widget = tk.Canvas(self.canvas_frame, bg=pal["canvas"],
                                       highlightthickness=0)
        self.hsb = ttk.Scrollbar(self.canvas_frame, orient="horizontal",
                                 command=self.canvas_widget.xview)
        self.vsb = ttk.Scrollbar(self.canvas_frame, orient="vertical",
                                 command=self.canvas_widget.yview)
        self.canvas_widget.configure(xscrollcommand=self.hsb.set,
                                     yscrollcommand=self.vsb.set)
        self.canvas_widget.grid(row=0, column=0, sticky="nsew")
        self.hsb.grid(row=1, column=0, sticky="ew")
        self.vsb.grid(row=0, column=1, sticky="ns")
        self.canvas_frame.rowconfigure(0, weight=1)
        self.canvas_frame.columnconfigure(0, weight=1)

        self.canvas_widget.bind("<ButtonPress-1>", self.on_canvas_press)
        self.canvas_widget.bind("<B1-Motion>", self.on_canvas_drag)
        self.canvas_widget.bind("<ButtonRelease-1>", self.on_canvas_release)
        self.canvas_widget.bind("<Configure>", lambda e: self.redraw())
        self.canvas_widget.bind("<MouseWheel>", self.on_wheel)
        self.canvas_widget.bind("<Button-4>", self.on_wheel)
        self.canvas_widget.bind("<Button-5>", self.on_wheel)

    # ------------------------------------------------------------------
    # undo
    # ------------------------------------------------------------------
    def push_undo(self):
        self.undo_stack.append(self.doc.snapshot())
        if len(self.undo_stack) > 60:
            self.undo_stack.pop(0)
        self.redo_stack.clear()

    def undo(self):
        if not self.undo_stack:
            return
        self.redo_stack.append(self.doc.snapshot())
        self.doc.restore(self.undo_stack.pop())
        self._fixup_selection()
        self.layer_panel.refresh()
        self.redraw()

    def redo(self):
        if not self.redo_stack:
            return
        self.undo_stack.append(self.doc.snapshot())
        self.doc.restore(self.redo_stack.pop())
        self._fixup_selection()
        self.layer_panel.refresh()
        self.redraw()

    def _fixup_selection(self):
        if self.selected_layer and self.selected_layer not in list(
                self.doc.iter_layers()):
            self.selected_layer = None

    # ------------------------------------------------------------------
    # document ops used by panels / dialogs
    # ------------------------------------------------------------------
    def select_layer(self, layer):
        if self._transform is not None and layer is not self._transform["layer"]:
            self.cancel_transform()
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
        self.push_undo()
        name = simpledialog.askstring("Folder", "Folder name:",
                                      initialvalue="Folder", parent=self)
        layer = Layer(name=name or "Folder", kind="folder")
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
        if layer is None:
            messagebox.showinfo("Transform", "Select a layer first.",
                                parent=self)
            return
        if layer.is_folder:
            messagebox.showinfo("Transform", "Folders can't be transformed.",
                                parent=self)
            return
        TransformDialog(self, layer, self)

    def copy_layer(self, layer):
        self._clipboard = layer.clone(deep_images=True)
        self.status_lbl.configure(text=f"Copied {layer.name}")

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
        self.push_undo()
        self.doc.remove_layer(layer)
        if self.selected_layer is layer:
            self.selected_layer = None
        self.layer_panel.refresh()
        self.redraw()
        self.log.info("Deleted layer '%s'", layer.name)

    def move_layer_drag(self, drag_layer, target_layer, above=False):
        """Reorder drag-and-drop from the layer panel."""
        if drag_layer.locked or (target_layer and target_layer.locked):
            return
        self.push_undo()
        # find parent list containing drag_layer
        parent = self._parent_list(drag_layer)
        if parent is None:
            return
        parent.remove(drag_layer)
        if target_layer is not None and target_layer.is_folder:
            target_layer.children.append(drag_layer)
            target_layer.expanded = True
        elif target_layer is not None:
            tparent = self._parent_list(target_layer)
            if tparent is not None and tparent is parent:
                try:
                    idx = tparent.index(target_layer)
                    # 'above' visually => higher paint index (insert after);
                    # below => lower index (insert before)
                    parent.insert(idx + 1 if above else idx, drag_layer)
                except ValueError:
                    parent.append(drag_layer)
            else:
                parent.append(drag_layer)
        else:
            # dropped on empty space -> move to bottom of its parent
            parent.insert(0, drag_layer)
        self.layer_panel.refresh()
        self.redraw()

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
            args += ["--layers", ";".join(self.settings.data["default_layers"])]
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
        self.selected_layer = None
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.layer_panel.refresh()
        self.redraw()
        self.log.info("Opened project %s", path)

    def save_project(self):
        if not self.doc.path:
            self.save_project_as()
            return
        try:
            save_project(self.doc, self.doc.path)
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
        w = simpledialog.askinteger("Width", "Canvas width:",
                                    initialvalue=self.doc.width,
                                    parent=self, minvalue=1)
        if w is None:
            return
        h = simpledialog.askinteger("Height", "Canvas height:",
                                    initialvalue=self.doc.height,
                                    parent=self, minvalue=1)
        if h is None:
            return
        self.push_undo()
        self.doc.width, self.doc.height = w, h
        self.redraw()

    def scaling_dialog(self):
        mode = simpledialog.askstring(
            "Scaling mode",
            "Interpolation: 'nearest' or 'bilinear'", parent=self)
        if mode:
            self.doc_scale_mode = mode.strip().lower()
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

    def redraw(self):
        if self.zoom_var.get() == "Fit":
            self.zoom = self._fit_zoom()
        self.canvas_widget.delete("all")
        img = self.render_frame()
        mode = getattr(self, "doc_scale_mode", "nearest")
        resample = Image.NEAREST if mode != "bilinear" else Image.BILINEAR
        dw = max(1, int(img.width * self.zoom))
        dh = max(1, int(img.height * self.zoom))
        if dw != img.width or dh != img.height:
            img = img.resize((dw, dh), resample)
        self._photo = ImageTk.PhotoImage(img)
        self.canvas_widget.create_image(0, 0, image=self._photo, anchor="nw")
        self.canvas_widget.configure(scrollregion=(0, 0, dw, dh))
        self._draw_transform_overlay()
        self.canvas_widget.update_idletasks()
        self.status_lbl.configure(text=self._status_text())

    def _status_text(self):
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

    def toggle_free_transform(self):
        if self._transform is not None:
            self.commit_transform()
            return
        layer = self.selected_layer
        if layer is None or layer.is_folder:
            messagebox.showinfo("Free Transform",
                                "Select an image or animation layer.",
                                parent=self)
            return
        if layer.locked:
            messagebox.showinfo("Free Transform", "Layer is locked.",
                                parent=self)
            return
        if layer.current_frame() is None:
            return
        self.push_undo()
        img = layer.current_frame()
        self._transform = {
            "layer": layer,
            "orig": list(layer.frames) if layer.is_animation else layer.image,
            "orig_x": layer.x, "orig_y": layer.y,
            "orig_cx": layer.x + img.width / 2,
            "orig_cy": layer.y + img.height / 2,
            "mode": None, "move": (0.0, 0.0),
            "start": None, "anchor": None, "base": None,
            "params": {"sx": 1.0, "sy": 1.0, "angle": 0.0,
                       "fh": False, "fv": False},
        }
        self.status_lbl.configure(
            text="Free transform: drag handles to scale/rotate, "
                 "Enter=commit, Esc=cancel")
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

    def _transform_press(self, event):
        vx = self.canvas_widget.canvasx(event.x)
        vy = self.canvas_widget.canvasy(event.y)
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
            cursors = {"tl": "top_left_corner", "br": "bottom_right_corner",
                       "tr": "top_right_corner", "bl": "bottom_left_corner",
                       "t": "sb_v_double_arrow", "b": "sb_v_double_arrow",
                       "l": "sb_h_double_arrow", "r": "sb_h_double_arrow"}
            self.canvas_widget.configure(cursor=cursors.get(hit, "fleur"))

    def _transform_drag(self, event):
        t = self._transform
        if t is None or t["mode"] is None or t["start"] is None:
            return
        vx = self.canvas_widget.canvasx(event.x)
        vy = self.canvas_widget.canvasy(event.y)
        sx0, sy0 = t["start"]
        p = t["params"]
        base = t["base"]

        if t["mode"] == "move":
            mb = t.get("move_base", (0.0, 0.0))
            t["move"] = (mb[0] + (vx - sx0) / self.zoom,
                         mb[1] + (vy - sy0) / self.zoom)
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
            ax, ay = t["anchor"]
            h = t["handle"]
            corner = h in ("tl", "tr", "bl", "br")
            uniform = corner and not (event.state & 0x1)  # Shift = free
            edge = h in ("l", "r", "t", "b")

            def ratio(mx, my, hx, hy):
                dx, dy = hx - ax, hy - ay
                if abs(dx) < 1e-6 or abs(dy) < 1e-6:
                    return None
                rx = (mx - ax) / dx
                ry = (my - ay) / dy
                return rx, ry

            pts = self._handles()
            hx, hy = pts[h]
            r = ratio(vx, vy, hx, hy)
            if r is None:
                return
            rx, ry = r
            if corner and uniform:
                # distance-based uniform scale
                import math
                d0 = math.hypot(hx - ax, hy - ay)
                d1 = math.hypot(vx - ax, vy - ay)
                s = d1 / d0 if d0 > 1e-6 else 1.0
                p["sx"] = base["sx"] * s
                p["sy"] = base["sy"] * s
                p["fh"] = p["fv"] = False
            elif corner:
                p["sx"] = base["sx"] * rx
                p["sy"] = base["sy"] * ry
                p["fh"], p["fv"] = rx < 0, ry < 0
            elif h in ("l", "r"):
                p["sx"] = base["sx"] * rx
                p["fh"] = rx < 0
            else:  # t / b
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
        x0, y0, x1, y1 = box[0] * z, box[1] * z, box[2] * z, box[3] * z
        c.create_rectangle(x0, y0, x1, y1, outline="#0af", width=1)
        # rotate stem + handle
        rx, ry = pts["rot"]
        tx, ty = pts["t"]
        c.create_line(tx, ty, rx, ry, fill="#0af")
        c.create_oval(rx - self.ROT_R, ry - self.ROT_R,
                      rx + self.ROT_R, ry + self.ROT_R,
                      outline="#0af", fill="#0af")
        for name in ("tl", "tr", "bl", "br", "t", "b", "l", "r"):
            hx, hy = pts[name]
            c.create_rectangle(hx - self.HANDLE, hy - self.HANDLE,
                               hx + self.HANDLE, hy + self.HANDLE,
                               fill="#0af", outline="white")

    # ------------------------------------------------------------------
    # canvas interaction
    # ------------------------------------------------------------------
    def _canvas_point(self, event):
        """Canvas coords -> document coords."""
        cx = self.canvas_widget.canvasx(event.x)
        cy = self.canvas_widget.canvasy(event.y)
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
            self._transform_press(event)
            return
        dx, dy = self._canvas_point(event)
        hit = self._hit_layer(dx, dy)
        if hit and not hit.locked:
            self.selected_layer = hit
            self.layer_panel.refresh()
            img = hit.current_frame()
            self._drag = {"layer": hit, "ox": dx - hit.x, "oy": dy - hit.y,
                          "start": (hit.x, hit.y), "moved": False}
            self.push_undo()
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
            nx, ny = self._snap(layer, nx, ny)
        layer.x, layer.y = int(nx), int(ny)
        self._drag["moved"] = True
        self.redraw()

    def _shift_held(self, event):
        return (event.state & 0x1) != 0

    def _snap(self, layer, nx, ny):
        thr = self.settings.data.get("snap_threshold", 6) / self.zoom
        img = layer.current_frame()
        if img is None:
            return nx, ny
        w, h = img.width, img.height
        # candidate x positions for layer left/center/right
        xs = [nx, nx + w / 2, nx + w]
        targets_x = [0, self.doc.width / 2, self.doc.width]
        for other in self.doc.iter_drawables():
            if other is layer or not other.visible or other.current_frame() is None:
                continue
            oi = other.current_frame()
            targets_x += [other.x, other.x + oi.width / 2,
                          other.x + oi.width]
        best = None
        for cand in xs:
            for t in targets_x:
                d = abs(cand - t)
                if d <= thr and (best is None or d < best[0]):
                    best = (d, t - (cand - nx))
        if best:
            nx = best[1]
        ys = [ny, ny + h / 2, ny + h]
        targets_y = [0, self.doc.height / 2, self.doc.height]
        for other in self.doc.iter_drawables():
            if other is layer or not other.visible or other.current_frame() is None:
                continue
            oi = other.current_frame()
            targets_y += [other.y, other.y + oi.height / 2,
                          other.y + oi.height]
        best = None
        for cand in ys:
            for t in targets_y:
                d = abs(cand - t)
                if d <= thr and (best is None or d < best[0]):
                    best = (d, t - (cand - ny))
        if best:
            ny = best[1]
        return nx, ny

    def on_canvas_release(self, event):
        if self._transform is not None:
            t = self._transform
            t["mode"] = None
            t["start"] = None
            t["handle"] = None
            self.canvas_widget.configure(cursor="")
            return
        self._drag = None

    def on_wheel(self, event):
        # Ctrl+wheel zooms; plain wheel scrolls
        if getattr(event, "state", 0) & 0x4:
            direction = 1 if (getattr(event, "delta", 0) > 0 or
                              getattr(event, "num", 0) == 4) else -1
            idx = ZOOMS.index(self.zoom_var.get()) \
                if self.zoom_var.get() in ZOOMS else 2
            idx = max(0, min(len(ZOOMS) - 1, idx + direction))
            self.zoom_var.set(ZOOMS[idx])
            self._zoom_changed()
        else:
            steps = -1 * (event.delta // 120) if hasattr(event, "delta") \
                else (1 if event.num == 4 else -1)
            self.canvas_widget.yview_scroll(steps, "units")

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
                self.bind_all(seq, lambda e, a=action: self._run_action(a))
                self._bound_seqs.append(seq)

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
            "duplicate_layer": lambda: self.selected_layer and
                                       self.copy_layer(self.selected_layer) or
                                       self.paste_layer(),
        }.get(action)

    def _on_escape(self):
        if self._transform is not None:
            self.cancel_transform()
        else:
            self.stop_play()

    def _on_enter(self):
        if self._transform is not None:
            self.commit_transform()

    def _run_action(self, action):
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
        delay = 100
        if anims:
            delay = int(min(l.frame_duration() for l in anims) * 1000)
            for l in anims:
                l.frame_idx = (l.frame_idx + 1) % len(l.frames)
            self.redraw()
        self._play_after = self.after(max(30, delay), self._play_tick)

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
        # persist panel widths for next launch
        try:
            self.settings.data["pane_widths"] = {
                "folder": self.folder_panel.winfo_width(),
                "layers": self.layer_panel.winfo_width(),
            }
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
        except ValueError:
            pass
    # default layer folders (names, '/' nests)
    for fpath in settings.data.get("default_folders", []):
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
