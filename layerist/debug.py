"""Logging + debug console window.

All logs go to %APPDATA%/Layerist/layerist.log (rotating). The debug
console tails that file, so it keeps working even if the GUI thread dies —
faulthandler and sys.excepthook write crashes to the same file.
"""

import logging
import logging.handlers
import os
import sys
import tkinter as tk
from tkinter import ttk

from .settings import settings_path

LOGGER_NAME = "layerist"


def log_path():
    return os.path.join(os.path.dirname(settings_path()), "layerist.log")


_logger = None
_faulthandler_file = None


def get_logger():
    global _logger
    if _logger is not None:
        return _logger
    _logger = logging.getLogger(LOGGER_NAME)
    _logger.setLevel(logging.INFO)
    _logger.propagate = False
    if not _logger.handlers:
        path = log_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fh = logging.handlers.RotatingFileHandler(
            path, maxBytes=1024 * 1024, backupCount=3,
            encoding="utf-8")
        fh.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)-7s %(message)s"))
        _logger.addHandler(fh)
        # mirror to stderr when a console exists (python.exe, not pythonw)
        if sys.stderr is not None:
            sh = logging.StreamHandler(sys.stderr)
            sh.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
            _logger.addHandler(sh)
    return _logger


def set_debug(enabled):
    get_logger().setLevel(logging.DEBUG if enabled else logging.INFO)


def install_crash_hooks():
    """Write uncaught exceptions and hard crashes (segfault etc.) to the log."""
    global _faulthandler_file
    log = get_logger()

    def excepthook(exc_type, exc, tb):
        log.critical("Uncaught exception", exc_info=(exc_type, exc, tb))
        for h in log.handlers:
            h.flush()
        sys.__excepthook__(exc_type, exc, tb)

    sys.excepthook = excepthook

    try:
        import faulthandler
        if _faulthandler_file is None:
            _faulthandler_file = open(log_path(), "ab", buffering=0)
        faulthandler.enable(file=_faulthandler_file)
    except Exception:
        pass


class DebugConsole(tk.Toplevel):
    """Live tail of layerist.log."""

    def __init__(self, parent):
        super().__init__(parent)
        self.title("Layerist Debug Console")
        self.geometry("720x420")
        self.transient(parent)
        from .dialogs import palette_of, enable_dark_titlebar
        pal = palette_of(parent)
        self.configure(bg=pal["bg"])
        enable_dark_titlebar(self, dark=pal.get("dark", True))

        bar = ttk.Frame(self)
        bar.pack(fill="x", padx=4, pady=4)
        ttk.Button(bar, text="Clear view", command=self._clear).pack(side="left")
        ttk.Button(bar, text="Open log file",
                   command=self._open_file).pack(side="left", padx=4)
        self.path_lbl = ttk.Label(bar, text=log_path(), foreground="#888")
        self.path_lbl.pack(side="right")

        self.text = tk.Text(self, wrap="none", state="disabled",
                            bg="#111", fg="#9f9", font=("Consolas", 9))
        vsb = ttk.Scrollbar(self, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=vsb.set)
        self.text.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        self._last_size = 0
        self._poll()
        self.protocol("WM_DELETE_WINDOW", self.destroy)

    def _poll(self):
        if not self.winfo_exists():
            return
        try:
            path = log_path()
            size = os.path.getsize(path) if os.path.exists(path) else 0
            if size != self._last_size:
                with open(path, "r", encoding="utf-8", errors="replace") as f:
                    data = f.read()
                # keep only the tail to bound memory
                if len(data) > 400_000:
                    data = data[-400_000:]
                self.text.configure(state="normal")
                self.text.delete("1.0", "end")
                self.text.insert("1.0", data)
                self.text.see("end")
                self.text.configure(state="disabled")
                self._last_size = size
        except Exception:
            pass
        self.after(800, self._poll)

    def _clear(self):
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.configure(state="disabled")

    def _open_file(self):
        os.startfile(log_path())
