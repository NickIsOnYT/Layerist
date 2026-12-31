"""Settings window: General, Keybinds, Defaults tabs."""

import tkinter as tk
from tkinter import ttk, messagebox, filedialog

from .dialogs import (AskDialog, ask_color, color_to_hex, palette_of,
                      enable_dark_titlebar, app_icon_image)


class SettingsDialog(tk.Toplevel):
    ACTION_LABELS = {
        "save": "Save project",
        "undo": "Undo",
        "redo": "Redo",
        "move_up": "Nudge up",
        "move_down": "Nudge down",
        "move_left": "Nudge left",
        "move_right": "Nudge right",
        "delete_layer": "Delete layer",
        "copy_layer": "Copy layer",
        "paste_layer": "Paste layer",
        "duplicate_layer": "Duplicate layer",
        "free_transform": "Free transform (Ctrl+T)",
        "nudge_fast": "Nudge x10 (hold while pressing arrows)",
    }

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.settings = app.settings
        self.title("Settings")
        self.geometry("560x480")
        self.transient(parent)
        pal = palette_of(parent)
        self.configure(bg=pal["bg"])
        enable_dark_titlebar(self, dark=pal.get("dark", True))

        icon = app_icon_image(40)
        if icon is not None:
            self._icon = icon
            hdr = tk.Frame(self, bg=pal["bg"])
            hdr.pack(fill="x", padx=8, pady=(8, 0))
            tk.Label(hdr, image=icon, bg=pal["bg"]).pack(side="left")
            tk.Label(hdr, text="Layerist", bg=pal["bg"],
                     fg=pal.get("text", "#e8e8e8"),
                     font=("Segoe UI", 14, "bold")).pack(
                side="left", padx=8)

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=6, pady=6)

        self._build_general(nb)
        self._build_keybinds(nb)
        self._build_defaults(nb)

        btns = ttk.Frame(self)
        btns.pack(fill="x", padx=6, pady=(0, 6))
        ttk.Button(btns, text="Save", command=self._save).pack(side="right", padx=4)
        ttk.Button(btns, text="Close", command=self.destroy).pack(side="right")

    # ------------------------------------------------------------------
    def _build_general(self, nb):
        tab = ttk.Frame(nb, padding=10)
        nb.add(tab, text=" General ")
        s = self.settings.data

        ttk.Label(tab, text="Theme:").grid(row=0, column=0, sticky="w", pady=4)
        self.theme_var = tk.StringVar(value=s.get("theme", "dark"))
        ttk.Combobox(tab, textvariable=self.theme_var, width=10,
                     values=["dark", "light"], state="readonly").grid(
            row=0, column=1, sticky="w")

        self.snap_var = tk.BooleanVar(value=s.get("snapping", True))
        ttk.Checkbutton(tab, text="Enable layer alignment snapping",
                        variable=self.snap_var).grid(row=1, column=0,
                                                     columnspan=2, sticky="w",
                                                     pady=4)
        ttk.Label(tab, text="Snap threshold (px):").grid(row=2, column=0,
                                                         sticky="w")
        self.snap_px = tk.StringVar(value=str(s.get("snap_threshold", 6)))
        ttk.Entry(tab, textvariable=self.snap_px, width=6).grid(row=2, column=1,
                                                               sticky="w")

        self.panel_var = tk.BooleanVar(value=s.get("left_panel", True))
        ttk.Checkbutton(tab, text="Show left folder panel",
                        variable=self.panel_var,
                        command=self._toggle_panel).grid(row=3, column=0,
                                                         columnspan=2,
                                                         sticky="w", pady=4)

        self.debug_var = tk.BooleanVar(value=s.get("debug_mode", False))
        ttk.Checkbutton(tab, text="Debug mode (verbose logging)",
                        variable=self.debug_var).grid(row=4, column=0,
                                                     columnspan=2, sticky="w")

    def _toggle_panel(self):
        self.app.settings.data["left_panel"] = self.panel_var.get()
        self.app.settings.save()
        self.app.apply_settings()

    # ------------------------------------------------------------------
    def _build_keybinds(self, nb):
        tab = ttk.Frame(nb, padding=10)
        nb.add(tab, text=" Keybinds ")

        top = ttk.Frame(tab)
        top.pack(fill="x", pady=(0, 6))
        ttk.Label(top, text="Preset:").pack(side="left")
        self.preset_var = tk.StringVar()
        self.preset_box = ttk.Combobox(top, textvariable=self.preset_var,
                                       width=18, state="readonly")
        self.preset_box.pack(side="left", padx=4)
        self._refresh_presets()
        ttk.Button(top, text="Load", command=self._load_preset).pack(side="left",
                                                                    padx=2)
        ttk.Button(top, text="Save preset...",
                   command=self._save_preset).pack(side="left", padx=2)

        pal = palette_of(self)
        canvas = tk.Canvas(tab, highlightthickness=0,
                           bg=pal.get("panel", "#1f1f1f"))
        vsb = ttk.Scrollbar(tab, orient="vertical", command=canvas.yview)
        inner = ttk.Frame(canvas)
        inner.bind("<Configure>", lambda e: canvas.configure(
            scrollregion=canvas.bbox("all")))
        win = canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.configure(yscrollcommand=vsb.set)
        canvas.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(
            win, width=e.width))

        self.key_vars = {}
        kb = self.settings.data.get("keybinds", {})
        for i, (action, label) in enumerate(self.ACTION_LABELS.items()):
            ttk.Label(inner, text=label).grid(row=i, column=0, sticky="w",
                                              padx=4, pady=2)
            var = tk.StringVar(value=kb.get(action, ""))
            ttk.Entry(inner, textvariable=var, width=18).grid(row=i, column=1,
                                                             padx=4)
            self.key_vars[action] = var

        ttk.Label(inner, text="Format: e.g. Control-s, Control-Shift-z, "
                              "Up, F5", foreground="#888").grid(
            row=len(self.ACTION_LABELS), column=0, columnspan=2, sticky="w",
            padx=4, pady=(8, 0))

    def _refresh_presets(self):
        presets = self.settings.data.get("keybind_presets", {})
        self.preset_box.configure(values=list(presets.keys()))

    def _load_preset(self):
        name = self.preset_var.get()
        presets = self.settings.data.get("keybind_presets", {})
        if name in presets:
            for action, var in self.key_vars.items():
                var.set(presets[name].get(action, ""))

    def _save_preset(self):
        name = AskDialog(self, "Preset name", "Name:").result
        if not name:
            return
        presets = self.settings.data.setdefault("keybind_presets", {})
        presets[name] = {a: v.get() for a, v in self.key_vars.items()}
        self.settings.save()
        self._refresh_presets()
        self.preset_var.set(name)

    # ------------------------------------------------------------------
    def _build_defaults(self, nb):
        tab = ttk.Frame(nb, padding=10)
        nb.add(tab, text=" Defaults ")
        s = self.settings.data
        nc = s.get("new_canvas", {})
        ad = s.get("animation_defaults", {})

        self.max_var = tk.BooleanVar(value=s.get("start_maximized", False))
        ttk.Checkbutton(tab, text="Start window maximized",
                        variable=self.max_var).grid(row=0, column=0,
                                                    columnspan=4, sticky="w",
                                                    pady=(0, 6))

        ttk.Label(tab, text="New canvas width:").grid(row=1, column=0,
                                                      sticky="w", pady=3)
        self.nc_w = tk.StringVar(value=str(nc.get("width", 800)))
        ttk.Entry(tab, textvariable=self.nc_w, width=8).grid(row=1, column=1,
                                                            sticky="w")
        ttk.Label(tab, text="height:").grid(row=1, column=2, sticky="w")
        self.nc_h = tk.StringVar(value=str(nc.get("height", 600)))
        ttk.Entry(tab, textvariable=self.nc_h, width=8).grid(row=1, column=3,
                                                            sticky="w")

        ttk.Label(tab, text="Background:").grid(row=2, column=0, sticky="w")
        self.nc_bg = tuple(nc.get("bg", [255, 255, 255, 255]))
        self.nc_bg_btn = tk.Button(tab, width=8, relief="raised",
                                   command=self._pick_nc_bg)
        self.nc_bg_btn.grid(row=2, column=1, sticky="w")
        self._update_nc_bg()

        dl = s.get("default_layers", [])
        self.dl_var = tk.StringVar(value="\n".join(dl))
        ttk.Label(tab, text="Default layers (one path per line):").grid(
            row=3, column=0, columnspan=4, sticky="w", pady=(10, 2))
        pal0 = palette_of(self)
        self.dl_text = tk.Text(tab, width=52, height=6,
                               bg=pal0.get("panel", "#1f1f1f"),
                               fg=pal0.get("text", "#e8e8e8"),
                               insertbackground=pal0.get("text", "#e8e8e8"),
                               selectbackground="#3a6ea5",
                               relief="flat", borderwidth=1,
                               highlightthickness=1,
                               highlightbackground="#444",
                               highlightcolor="#444")
        self.dl_text.grid(row=4, column=0, columnspan=4, sticky="w")
        self.dl_text.insert("1.0", "\n".join(dl))

        df = s.get("default_folders", [])
        ttk.Label(tab, text="Default folders (one per line, '/' nests):"
                  ).grid(row=5, column=0, columnspan=4, sticky="w",
                         pady=(10, 2))
        self.df_text = tk.Text(tab, width=52, height=4,
                               bg=pal0.get("panel", "#1f1f1f"),
                               fg=pal0.get("text", "#e8e8e8"),
                               insertbackground=pal0.get("text", "#e8e8e8"),
                               selectbackground="#3a6ea5",
                               relief="flat", borderwidth=1,
                               highlightthickness=1,
                               highlightbackground="#444",
                               highlightcolor="#444")
        self.df_text.grid(row=6, column=0, columnspan=4, sticky="w")
        self.df_text.insert("1.0", "\n".join(df))

        ttk.Label(tab, text="Animation default FPS:").grid(row=7, column=0,
                                                           sticky="w",
                                                           pady=(10, 3))
        self.ad_fps = tk.StringVar(value=str(ad.get("fps", 10)))
        ttk.Entry(tab, textvariable=self.ad_fps, width=8).grid(row=7, column=1,
                                                               sticky="w")

        presets = s.get("anim_presets", {})
        ttk.Label(tab, text="Animation presets:").grid(row=8, column=0,
                                                       sticky="w", pady=(10, 2))
        self.anim_preset_box = ttk.Combobox(tab, width=20, state="readonly")
        self.anim_preset_box.grid(row=8, column=1, sticky="w")
        ttk.Button(tab, text="Save anim preset",
                   command=self._save_anim_preset).grid(row=8, column=2,
                                                       padx=4)
        ttk.Button(tab, text="Load", command=self._load_anim_preset).grid(
            row=8, column=3)
        self._refresh_anim_presets()

    def _pick_nc_bg(self):
        c = ask_color(self, "Canvas background", color_to_hex(self.nc_bg))
        if c:
            self.nc_bg = c
            self._update_nc_bg()

    def _update_nc_bg(self):
        self.nc_bg_btn.configure(bg=color_to_hex(self.nc_bg))

    def _anim_preset_data(self):
        try:
            fps = float(self.ad_fps.get() or 10)
        except ValueError:
            fps = 10.0
        return {"fps": fps, "paths": [], "bg": list(self.nc_bg)}

    def _refresh_anim_presets(self):
        presets = self.settings.data.get("anim_presets", {})
        self.anim_preset_box.configure(values=list(presets.keys()))

    def _save_anim_preset(self):
        name = AskDialog(self, "Preset name", "Name:").result
        if not name:
            return
        presets = self.settings.data.setdefault("anim_presets", {})
        presets[name] = self._anim_preset_data()
        self.settings.save()
        self._refresh_anim_presets()

    def _load_anim_preset(self):
        name = self.anim_preset_box.get()
        presets = self.settings.data.get("anim_presets", {})
        if name in presets:
            try:
                self.ad_fps.set(str(presets[name].get("fps", 10)))
            except Exception:
                pass

    # ------------------------------------------------------------------
    def _save(self):
        s = self.settings.data
        s["theme"] = self.theme_var.get()
        s["debug_mode"] = self.debug_var.get()
        s["start_maximized"] = self.max_var.get()
        from . import debug as _dbg
        _dbg.set_debug(self.debug_var.get())
        s["snapping"] = self.snap_var.get()
        s["left_panel"] = self.panel_var.get()
        try:
            s["snap_threshold"] = int(self.snap_px.get())
        except ValueError:
            pass
        s["keybinds"] = {a: v.get() for a, v in self.key_vars.items()}
        try:
            s["new_canvas"]["width"] = int(self.nc_w.get())
            s["new_canvas"]["height"] = int(self.nc_h.get())
            s["new_canvas"]["bg"] = list(self.nc_bg)
        except ValueError:
            pass
        s["default_layers"] = [l.strip() for l in
                               self.dl_text.get("1.0", "end").splitlines()
                               if l.strip()]
        s["default_folders"] = [l.strip() for l in
                                self.df_text.get("1.0", "end").splitlines()
                                if l.strip()]
        try:
            s["animation_defaults"]["fps"] = float(self.ad_fps.get() or 10)
        except ValueError:
            pass
        self.settings.save()
        self.app.apply_settings()
        messagebox.showinfo("Settings", "Saved.", parent=self)
