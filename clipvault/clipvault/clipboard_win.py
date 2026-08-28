"""Windows clipboard access through ctypes - no pywin32 needed.

The module imports cleanly on any platform; every Win32 call is behind
IS_WINDOWS so the rest of the code (and the test suite) stays portable.
"""

from __future__ import annotations

import ctypes
import sys
import time
from dataclasses import dataclass

from . import images

IS_WINDOWS = sys.platform == "win32"

CF_TEXT = 1
CF_DIB = 8
CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002

# Formats an application sets to say "keep this out of clipboard history".
# Password managers rely on these, so they are honoured by default.
MARKER_EXCLUDE = "ExcludeClipboardContentFromMonitorProcessing"
MARKER_LEGACY = "Clipboard Viewer Ignore"
MARKER_HISTORY = "CanIncludeInClipboardHistory"

_user32 = None
_kernel32 = None
_formats: dict[str, int] = {}


@dataclass
class Snapshot:
    kind: str | None = None          # "text" | "image" | None
    text: str = ""
    png: bytes | None = None
    width: int = 0
    height: int = 0
    excluded: bool = False           # the source app opted out of history


def _init() -> bool:
    """Bind the Win32 entry points once, with explicit 64-bit-safe signatures."""
    global _user32, _kernel32
    if _user32 is not None:
        return True
    if not IS_WINDOWS:
        return False
    from ctypes import wintypes

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    _user32.OpenClipboard.argtypes = [wintypes.HWND]
    _user32.OpenClipboard.restype = wintypes.BOOL
    _user32.CloseClipboard.argtypes = []
    _user32.CloseClipboard.restype = wintypes.BOOL
    _user32.EmptyClipboard.argtypes = []
    _user32.EmptyClipboard.restype = wintypes.BOOL
    _user32.GetClipboardData.argtypes = [wintypes.UINT]
    _user32.GetClipboardData.restype = wintypes.HANDLE
    _user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    _user32.SetClipboardData.restype = wintypes.HANDLE
    _user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
    _user32.IsClipboardFormatAvailable.restype = wintypes.BOOL
    _user32.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
    _user32.RegisterClipboardFormatW.restype = wintypes.UINT
    _user32.GetClipboardSequenceNumber.argtypes = []
    _user32.GetClipboardSequenceNumber.restype = wintypes.DWORD
    _user32.GetForegroundWindow.argtypes = []
    _user32.GetForegroundWindow.restype = wintypes.HWND
    _user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    _user32.GetWindowTextLengthW.restype = ctypes.c_int
    _user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.GetWindowTextW.restype = ctypes.c_int

    _kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    _kernel32.GlobalLock.restype = wintypes.LPVOID
    _kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    _kernel32.GlobalUnlock.restype = wintypes.BOOL
    _kernel32.GlobalSize.argtypes = [wintypes.HGLOBAL]
    _kernel32.GlobalSize.restype = ctypes.c_size_t
    _kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    _kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    _kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]
    _kernel32.GlobalFree.restype = wintypes.HGLOBAL
    return True


def _format_id(name: str) -> int:
    if name not in _formats:
        _formats[name] = _user32.RegisterClipboardFormatW(name)
    return _formats[name]


def sequence_number() -> int:
    """Cheap change detector - it does not require opening the clipboard."""
    if not _init():
        return 0
    return int(_user32.GetClipboardSequenceNumber())


def foreground_window_title() -> str | None:
    """Best-effort name of the app that owned the screen when the copy happened."""
    if not _init():
        return None
    hwnd = _user32.GetForegroundWindow()
    if not hwnd:
        return None
    length = _user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return None
    buffer = ctypes.create_unicode_buffer(length + 1)
    _user32.GetWindowTextW(hwnd, buffer, length + 1)
    return buffer.value or None


def _open(attempts: int = 8, delay: float = 0.03) -> bool:
    """The clipboard is a single global lock; another app may hold it briefly."""
    for _ in range(attempts):
        if _user32.OpenClipboard(None):
            return True
        time.sleep(delay)
    return False


def _blob(handle) -> bytes | None:
    if not handle:
        return None
    pointer = _kernel32.GlobalLock(handle)
    if not pointer:
        return None
    try:
        size = _kernel32.GlobalSize(handle)
        if not size:
            return None
        return ctypes.string_at(pointer, size)
    finally:
        _kernel32.GlobalUnlock(handle)


def _is_excluded() -> bool:
    """True when the current clipboard content is flagged as private."""
    for marker in (MARKER_EXCLUDE, MARKER_LEGACY):
        fmt = _format_id(marker)
        if fmt and _user32.IsClipboardFormatAvailable(fmt):
            return True
    fmt = _format_id(MARKER_HISTORY)
    if fmt and _user32.IsClipboardFormatAvailable(fmt):
        raw = _blob(_user32.GetClipboardData(fmt))
        if raw and len(raw) >= 4:
            return int.from_bytes(raw[:4], "little") == 0
    return False


def read(want_text: bool = True, want_image: bool = True,
         respect_markers: bool = True) -> Snapshot:
    """Read the clipboard once. Text wins when an app offers both."""
    if not _init() or not _open():
        return Snapshot()
    try:
        if respect_markers and _is_excluded():
            return Snapshot(excluded=True)

        if want_text and _user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
            raw = _blob(_user32.GetClipboardData(CF_UNICODETEXT))
            if raw:
                text = raw.decode("utf-16-le", "ignore").split("\x00", 1)[0]
                if text:
                    return Snapshot(kind="text", text=text)

        if want_image:
            png_fmt = _format_id("PNG")
            if png_fmt and _user32.IsClipboardFormatAvailable(png_fmt):
                raw = _blob(_user32.GetClipboardData(png_fmt))
                if raw:
                    size = _png_size(raw)
                    if size:
                        return Snapshot(kind="image", png=raw, width=size[0], height=size[1])
            if _user32.IsClipboardFormatAvailable(CF_DIB):
                raw = _blob(_user32.GetClipboardData(CF_DIB))
                if raw:
                    converted = images.dib_to_png(raw)
                    if converted:
                        png, width, height = converted
                        return Snapshot(kind="image", png=png, width=width, height=height)
        return Snapshot()
    finally:
        _user32.CloseClipboard()


def _png_size(png_bytes: bytes) -> tuple[int, int] | None:
    if not images.PIL_AVAILABLE:
        return None
    import io
    try:
        with images.Image.open(io.BytesIO(png_bytes)) as image:
            return image.width, image.height
    except Exception:
        return None


def _write(pairs: list[tuple[int, bytes]]) -> bool:
    """Hand ownership of freshly allocated global memory to the clipboard."""
    if not _init() or not pairs or not _open():
        return False
    try:
        _user32.EmptyClipboard()
        wrote = False
        for fmt, blob in pairs:
            handle = _kernel32.GlobalAlloc(GMEM_MOVEABLE, len(blob))
            if not handle:
                continue
            pointer = _kernel32.GlobalLock(handle)
            if not pointer:
                _kernel32.GlobalFree(handle)
                continue
            ctypes.memmove(pointer, blob, len(blob))
            _kernel32.GlobalUnlock(handle)
            if _user32.SetClipboardData(fmt, handle):
                wrote = True          # the clipboard owns the handle now
            else:
                _kernel32.GlobalFree(handle)
        return wrote
    finally:
        _user32.CloseClipboard()


def set_text(text: str) -> bool:
    return _write([(CF_UNICODETEXT, text.encode("utf-16-le") + b"\x00\x00")])


def set_image(png_bytes: bytes) -> bool:
    """Publish both CF_DIB (universally understood) and PNG (keeps transparency)."""
    if not _init():
        return False
    pairs: list[tuple[int, bytes]] = []
    dib = images.png_to_dib(png_bytes)
    if dib:
        pairs.append((CF_DIB, dib))
    png_fmt = _format_id("PNG")
    if png_fmt:
        pairs.append((png_fmt, png_bytes))
    return _write(pairs)
