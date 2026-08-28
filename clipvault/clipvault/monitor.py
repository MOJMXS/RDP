"""Background thread that watches the clipboard and files everything it sees."""

from __future__ import annotations

import threading
import traceback

from . import clipboard_win as clip
from . import images
from .filters import CaptureFilter
from .storage import Entry, Store


class ClipboardMonitor(threading.Thread):
    """Polls the clipboard sequence number; only reads content when it changed."""

    def __init__(self, store: Store, settings, on_new=None, on_error=None):
        super().__init__(name="clipvault-monitor", daemon=True)
        self.store = store
        self.settings = settings
        self.filter = CaptureFilter(settings)
        self.on_new = on_new
        self.on_error = on_error
        self.paused = False
        self.captured = 0
        self.skipped = 0
        self._stop = threading.Event()
        self._ignore_seq: int | None = None
        self._last_seq: int | None = None

    # ---------------------------------------------------------------- control
    def stop(self) -> None:
        self._stop.set()

    def toggle_pause(self) -> bool:
        self.paused = not self.paused
        return self.paused

    def note_self_copy(self) -> None:
        """Called after we put something on the clipboard, so we don't re-capture it."""
        self._ignore_seq = clip.sequence_number()

    # ------------------------------------------------------------------- loop
    def run(self) -> None:
        self._last_seq = clip.sequence_number()
        interval = max(0.1, self.settings.poll_interval_ms / 1000)
        while not self._stop.wait(interval):
            if self.paused:
                continue
            try:
                sequence = clip.sequence_number()
                if sequence == self._last_seq:
                    continue
                self._last_seq = sequence
                if sequence == self._ignore_seq:
                    self._ignore_seq = None
                    continue
                self.capture_once()
            except Exception:
                if self.on_error:
                    self.on_error(traceback.format_exc())

    # ---------------------------------------------------------------- capture
    def capture_once(self) -> Entry | None:
        """Read the clipboard and store it if the filters allow. Returns a new entry only."""
        source = clip.foreground_window_title()
        snapshot = clip.read(
            want_text=self.settings.capture_text,
            want_image=self.settings.capture_images,
            respect_markers=self.settings.respect_exclusion_markers,
        )
        if snapshot.excluded or snapshot.kind is None:
            self.skipped += 1
            return None

        if snapshot.kind == "text":
            accepted, _reason = self.filter.check_text(snapshot.text, source)
            if not accepted:
                self.skipped += 1
                return None
            entry, is_new = self.store.add_text(snapshot.text, source=source)
        else:
            accepted, _reason = self.filter.check_image(snapshot.width, snapshot.height, source)
            if not accepted or not snapshot.png:
                self.skipped += 1
                return None
            thumb = images.make_thumbnail(snapshot.png, self.settings.thumbnail_size)
            entry, is_new = self.store.add_image(
                snapshot.png, snapshot.width, snapshot.height, thumb_bytes=thumb, source=source
            )

        self.captured += 1
        if self.settings.max_entries or self.settings.retention_days:
            self.store.prune(self.settings.max_entries, self.settings.retention_days)
        if self.on_new:
            self.on_new(entry, is_new)
        return entry if is_new else None
