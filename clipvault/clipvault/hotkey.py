"""System-wide hotkey (default Ctrl+Shift+V) that brings the window up."""

from __future__ import annotations

import ctypes
import threading

from .clipboard_win import IS_WINDOWS

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
WM_HOTKEY, WM_QUIT = 0x0312, 0x0012
HOTKEY_ID = 0xC1F

_MODIFIERS = {
    "alt": MOD_ALT, "ctrl": MOD_CONTROL, "control": MOD_CONTROL,
    "shift": MOD_SHIFT, "win": MOD_WIN, "super": MOD_WIN,
}
_KEYS = {
    "space": 0x20, "enter": 0x0D, "return": 0x0D, "tab": 0x09, "esc": 0x1B,
    "escape": 0x1B, "insert": 0x2D, "delete": 0x2E, "home": 0x24, "end": 0x23,
    "pageup": 0x21, "pagedown": 0x22, "up": 0x26, "down": 0x28,
    "left": 0x25, "right": 0x27, "backquote": 0xC0,
}
_KEYS.update({f"f{n}": 0x6F + n for n in range(1, 13)})   # VK_F1 == 0x70


def parse(spec: str) -> tuple[int, int] | None:
    """"ctrl+shift+v" -> (modifier mask, virtual key code)."""
    parts = [p.strip().lower() for p in (spec or "").split("+") if p.strip()]
    if not parts:
        return None
    modifiers = 0
    key = None
    for part in parts:
        if part in _MODIFIERS:
            modifiers |= _MODIFIERS[part]
        elif part in _KEYS:
            key = _KEYS[part]
        elif len(part) == 1 and (part.isalnum()):
            key = ord(part.upper())
        else:
            return None
    if key is None or modifiers == 0:
        return None          # a bare key would swallow it from every other app
    return modifiers, key


class HotkeyListener(threading.Thread):
    """Owns its own message loop; RegisterHotKey posts WM_HOTKEY to this thread."""

    def __init__(self, spec: str, callback):
        super().__init__(name="clipvault-hotkey", daemon=True)
        self.spec = spec
        self.callback = callback
        self.registered = False
        self._thread_id = 0

    def run(self) -> None:
        if not IS_WINDOWS:
            return
        combo = parse(self.spec)
        if combo is None:
            return
        modifiers, key = combo
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._thread_id = kernel32.GetCurrentThreadId()

        if not user32.RegisterHotKey(None, HOTKEY_ID, modifiers | MOD_NOREPEAT, key):
            return       # already taken by another app - not fatal, the tray still works
        self.registered = True
        message = wintypes.MSG()
        try:
            while True:
                result = user32.GetMessageW(ctypes.byref(message), None, 0, 0)
                if result in (0, -1):
                    break
                if message.message == WM_HOTKEY:
                    try:
                        self.callback()
                    except Exception:
                        pass
        finally:
            user32.UnregisterHotKey(None, HOTKEY_ID)
            self.registered = False

    def stop(self) -> None:
        if not IS_WINDOWS or not self._thread_id:
            return
        ctypes.WinDLL("user32").PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
