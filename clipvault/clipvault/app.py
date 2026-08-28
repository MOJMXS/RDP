"""Wires the store, the monitor, the tray icon, the hotkey and the window together."""

from __future__ import annotations

import os
import queue
import subprocess
import sys
from pathlib import Path

from . import clipboard_win as clip
from . import tray as tray_module
from .config import Settings, data_dir
from .hotkey import HotkeyListener
from .monitor import ClipboardMonitor
from .storage import Store
from .strings import translator


class ClipVaultApp:
    """Tk owns the main thread; the monitor, tray and hotkey talk to it via a queue."""

    def __init__(self, directory: Path | None = None):
        self.dir = Path(directory or data_dir())
        self.dir.mkdir(parents=True, exist_ok=True)
        self.settings = Settings.load(self.dir)
        self.settings.save(self.dir)          # write defaults out so they can be edited
        self.t = translator(self.settings.language)
        self.store = Store(self.dir)
        self.queue: queue.Queue = queue.Queue()
        self._stopping = False

        from .ui import MainWindow                     # imported late: needs a display
        self.window = MainWindow(
            self.store, self.settings,
            on_copy=self.copy_entry, on_quit=self.quit,
            on_toggle_pause=self.toggle_pause,
        )
        self.monitor = ClipboardMonitor(self.store, self.settings, on_new=self._on_new)
        self.hotkey = HotkeyListener(
            self.settings.hotkey, lambda: self.post(self.window.toggle_visibility)
        )
        self.tray = tray_module.Tray(
            self.t,
            on_show=lambda: self.post(self.window.show),
            on_toggle_pause=self.toggle_pause,
            on_open_folder=self.open_folder,
            on_quit=lambda: self.post(self.quit),
        )

    # ------------------------------------------------------------ thread bridge
    def post(self, callback) -> None:
        """Schedule a callback on the Tk thread from anywhere."""
        self.queue.put(callback)

    def _drain(self) -> None:
        while True:
            try:
                callback = self.queue.get_nowait()
            except queue.Empty:
                break
            try:
                callback()
            except Exception:
                pass
        if not self._stopping:
            self.window.after(120, self._drain)

    def _on_new(self, entry, is_new: bool) -> None:
        if is_new:
            self.post(self.window.notify_new_entry)

    # ----------------------------------------------------------------- actions
    def copy_entry(self, entry) -> bool:
        """Put a stored entry back on the real clipboard."""
        if entry.is_image:
            path = self.store.image_path(entry)
            if path is None or not path.exists():
                return False
            ok = clip.set_image(path.read_bytes())
        else:
            ok = clip.set_text(entry.body)
        if ok:
            self.monitor.note_self_copy()
        return ok

    def toggle_pause(self) -> bool:
        paused = self.monitor.toggle_pause()
        self.tray.set_paused(paused)
        self.post(lambda: self.window.set_paused(paused))
        return paused

    def open_folder(self) -> None:
        if sys.platform == "win32":
            os.startfile(self.dir)                       # noqa: S606 - Windows only
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(self.dir)])
        else:
            subprocess.Popen(["xdg-open", str(self.dir)])

    # --------------------------------------------------------------- lifecycle
    def run(self) -> int:
        self.monitor.start()
        if self.settings.hotkey:
            self.hotkey.start()
        self.tray.start()
        if self.settings.start_hidden and self.tray.available:
            self.window.withdraw()
        else:
            self.window.show()
        self.window.after(120, self._drain)
        try:
            self.window.mainloop()
        finally:
            self.shutdown()
        return 0

    def quit(self) -> None:
        self._stopping = True
        try:
            self.window.destroy()
        except Exception:
            pass

    def shutdown(self) -> None:
        self._stopping = True
        self.monitor.stop()
        self.hotkey.stop()
        self.tray.stop()
        self.store.close()
