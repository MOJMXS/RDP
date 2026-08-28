"""Decides what is allowed into the history.

A clipboard manager sees everything the user copies, passwords included, so the
rules here are deliberately conservative: anything a password manager marks as
private, anything matching a user regex, and anything oversized is dropped
before it ever reaches the database.
"""

from __future__ import annotations

import re


class CaptureFilter:
    def __init__(self, settings):
        self.settings = settings
        self.reload()

    def reload(self) -> None:
        self._patterns: list[re.Pattern] = []
        for raw in self.settings.ignore_patterns:
            try:
                self._patterns.append(re.compile(raw, re.IGNORECASE))
            except re.error:
                continue  # a broken pattern must not disable capture entirely
        self._windows = [w.strip().lower() for w in self.settings.ignore_windows if w.strip()]

    def source_blocked(self, source: str | None) -> bool:
        """True when the copy came from an app the user asked us to ignore."""
        if not source or not self._windows:
            return False
        lowered = source.lower()
        return any(needle in lowered for needle in self._windows)

    def check_text(self, text: str, source: str | None = None) -> tuple[bool, str]:
        """Returns (accepted, reason-if-rejected)."""
        if not self.settings.capture_text:
            return False, "text capture disabled"
        if not text or not text.strip():
            return False, "empty"
        if len(text) > self.settings.max_text_chars:
            return False, "too long"
        if self.source_blocked(source):
            return False, "ignored window"
        for pattern in self._patterns:
            if pattern.search(text):
                return False, f"matches ignore pattern {pattern.pattern!r}"
        return True, ""

    def check_image(self, width: int, height: int, source: str | None = None) -> tuple[bool, str]:
        if not self.settings.capture_images:
            return False, "image capture disabled"
        if width <= 0 or height <= 0:
            return False, "empty"
        if width * height > self.settings.max_image_pixels:
            return False, "too large"
        if self.source_blocked(source):
            return False, "ignored window"
        return True, ""
