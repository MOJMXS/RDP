"""Optional 'start with Windows' registration (HKCU Run key - no admin rights needed)."""

from __future__ import annotations

import sys
from pathlib import Path

from .clipboard_win import IS_WINDOWS

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "ClipVault"


def _launch_command() -> str:
    """pythonw.exe keeps the console window from flashing on every login."""
    executable = Path(sys.executable)
    windowless = executable.with_name("pythonw.exe")
    runner = windowless if windowless.exists() else executable
    script = Path(__file__).resolve().parent.parent / "run.pyw"
    return f'"{runner}" "{script}"'


def is_enabled() -> bool:
    if not IS_WINDOWS:
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, VALUE_NAME)
        return True
    except OSError:
        return False


def enable() -> str | None:
    if not IS_WINDOWS:
        return None
    import winreg
    command = _launch_command()
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, command)
    return command


def disable() -> bool:
    if not IS_WINDOWS:
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, VALUE_NAME)
        return True
    except OSError:
        return False
