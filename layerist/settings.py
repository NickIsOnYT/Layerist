"""Settings persisted in %APPDATA%/Layerist/settings.json."""

import json
import os

APP_NAME = "Layerist"


def _settings_dir():
    base = os.environ.get("APPDATA") or os.path.expanduser("~/.config")
    path = os.path.join(base, APP_NAME)
    os.makedirs(path, exist_ok=True)
    return path


def settings_path():
    return os.path.join(_settings_dir(), "settings.json")


DEFAULTS = {
    "theme": "dark",               # 'dark' | 'light'
    "debug_mode": False,           # verbose logging to layerist.log
    "start_maximized": False,      # launch window maximized
    "snapping": True,
    "left_panel": False,
    "snap_threshold": 6,
    # keybinds: action -> keyspec string like "Control-s"
    "keybinds": {
        "save": "Control-s",
        "undo": "Control-z",
        "redo": "Control-y",
        "move_up": "Up",
        "move_down": "Down",
        "move_left": "Left",
        "move_right": "Right",
        "delete_layer": "Delete",
        "copy_layer": "Control-c",
        "paste_layer": "Control-v",
        "duplicate_layer": "Control-d",
        "free_transform": "Control-t",
        "nudge_fast": "Shift",    # modifier while moving = 10px
    },
    "keybind_presets": {},          # name -> {action: keyspec}
    # defaults for new canvas
    "new_canvas": {"width": 800, "height": 600, "bg": [255, 255, 255, 255]},
    "default_layers": [],           # file paths added on new canvas
    "default_folders": [],          # layer folder names added on new canvas
    # defaults for animation dialog
    "animation_defaults": {"fps": 10.0, "frame_ms": 0, "bg": [0, 0, 0, 255]},
}


class Settings:
    def __init__(self):
        self.data = json.loads(json.dumps(DEFAULTS))
        self.load()

    def load(self):
        path = settings_path()
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    stored = json.load(f)
                self._merge(self.data, stored)
                self._sanitize()
            except Exception:
                pass

    def _sanitize(self):
        """Reset keys whose stored type doesn't match the schema — a
        hand-edited/corrupt settings.json shouldn't crash the app later."""
        d = self.data
        for k in ("keybinds", "keybind_presets", "new_canvas",
                  "animation_defaults", "anim_presets", "pane_widths"):
            if not isinstance(d.get(k), dict):
                if k in DEFAULTS:
                    d[k] = json.loads(json.dumps(DEFAULTS[k]))
                else:
                    d[k] = {}
        for k in ("default_layers", "default_folders"):
            if not isinstance(d.get(k), list):
                d[k] = []

    def _merge(self, base, stored):
        for k, v in stored.items():
            if isinstance(v, dict) and isinstance(base.get(k), dict):
                self._merge(base[k], v)
            else:
                base[k] = v

    def save(self):
        with open(settings_path(), "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=2)

    def __getitem__(self, key):
        return self.data[key]

    def __setitem__(self, key, value):
        self.data[key] = value
        self.save()
