"""Settings and on-disk locations."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from . import APP_NAME

SETTINGS_FILE = "settings.json"


def data_dir() -> Path:
    """Where the database, images and settings live.

    CLIPVAULT_HOME overrides everything (used by the tests and by portable
    installs); otherwise %APPDATA%\\ClipVault on Windows, ~/.clipvault elsewhere.
    """
    override = os.environ.get("CLIPVAULT_HOME")
    if override:
        return Path(override).expanduser()
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / APP_NAME
    return Path.home() / ".clipvault"


@dataclass
class Settings:
    language: str = "ar"                  # "ar" or "en"
    poll_interval_ms: int = 400           # how often the clipboard is checked
    capture_text: bool = True
    capture_images: bool = True
    max_text_chars: int = 200_000         # skip absurdly large text blobs
    max_image_pixels: int = 40_000_000    # skip absurdly large images
    max_entries: int = 0                  # 0 = keep everything (permanent)
    retention_days: int = 0               # 0 = never expire
    hotkey: str = "ctrl+shift+v"          # empty string disables the hotkey
    ignore_patterns: list = field(default_factory=list)   # regexes -> never stored
    ignore_windows: list = field(         # window titles -> never captured
        default_factory=lambda: ["KeePass", "1Password", "Bitwarden", "Dashlane"]
    )
    respect_exclusion_markers: bool = True  # honour apps that opt out of history
    thumbnail_size: int = 360
    start_hidden: bool = True

    @classmethod
    def load(cls, directory: Path | None = None) -> "Settings":
        directory = directory or data_dir()
        path = Path(directory) / SETTINGS_FILE
        settings = cls()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return settings
        if not isinstance(raw, dict):
            return settings
        known = {f.name for f in fields(cls)}
        for key, value in raw.items():
            if key not in known:
                continue
            current = getattr(settings, key)
            # Only accept a value that matches the shape of the default.
            if isinstance(current, bool) and isinstance(value, bool):
                setattr(settings, key, value)
            elif isinstance(current, int) and not isinstance(current, bool) and isinstance(value, int):
                setattr(settings, key, max(0, value))
            elif isinstance(current, str) and isinstance(value, str):
                setattr(settings, key, value)
            elif isinstance(current, list) and isinstance(value, list):
                setattr(settings, key, [str(v) for v in value])
        settings.poll_interval_ms = max(100, settings.poll_interval_ms)
        settings.thumbnail_size = max(48, settings.thumbnail_size)
        return settings

    def save(self, directory: Path | None = None) -> Path:
        directory = Path(directory or data_dir())
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / SETTINGS_FILE
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
        return path
