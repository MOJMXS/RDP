"""End-to-end capture logic with a stand-in for the Windows clipboard."""

import pytest

from clipvault import monitor as monitor_module
from clipvault.clipboard_win import Snapshot
from clipvault.config import Settings
from clipvault.images import to_png
from clipvault.storage import Store


class FakeClipboard:
    def __init__(self):
        self.snapshot = Snapshot()
        self.title = "Notepad"
        self.sequence = 1

    def read(self, want_text=True, want_image=True, respect_markers=True):
        snap = self.snapshot
        if snap.kind == "text" and not want_text:
            return Snapshot()
        if snap.kind == "image" and not want_image:
            return Snapshot()
        if snap.excluded and not respect_markers:
            return Snapshot(kind="text", text=snap.text)
        return snap

    def foreground_window_title(self):
        return self.title


@pytest.fixture
def rig(tmp_path, monkeypatch):
    fake = FakeClipboard()
    monkeypatch.setattr(monitor_module.clip, "read", fake.read)
    monkeypatch.setattr(monitor_module.clip, "foreground_window_title",
                        fake.foreground_window_title)
    store = Store(tmp_path / "vault")
    settings = Settings()
    seen = []
    mon = monitor_module.ClipboardMonitor(
        store, settings, on_new=lambda entry, is_new: seen.append((entry, is_new))
    )
    yield fake, store, settings, mon, seen
    store.close()


def test_text_copy_is_stored_with_its_source(rig):
    fake, store, _settings, mon, seen = rig
    fake.snapshot = Snapshot(kind="text", text="account number 42")
    fake.title = "Chrome"

    entry = mon.capture_once()
    assert entry is not None and entry.body == "account number 42"
    assert entry.source == "Chrome"
    assert mon.captured == 1
    assert seen == [(entry, True)]


def test_image_copy_is_stored_with_a_thumbnail(rig):
    from PIL import Image
    fake, store, _settings, mon, _seen = rig
    png, width, height = to_png(Image.new("RGB", (120, 60), (0, 128, 0)))
    fake.snapshot = Snapshot(kind="image", png=png, width=width, height=height)

    entry = mon.capture_once()
    assert entry.is_image and (entry.width, entry.height) == (120, 60)
    assert store.image_path(entry).exists()
    assert store.thumb_path(entry).exists()


def test_excluded_content_is_never_stored(rig):
    """A password manager marking the clipboard private must win."""
    fake, store, _settings, mon, _seen = rig
    fake.snapshot = Snapshot(excluded=True, kind="text", text="master-password")

    assert mon.capture_once() is None
    assert store.stats()["total"] == 0
    assert mon.skipped == 1


def test_copy_from_an_ignored_window_is_dropped(rig):
    fake, store, _settings, mon, _seen = rig
    fake.snapshot = Snapshot(kind="text", text="hunter2")
    fake.title = "Bitwarden - Chrome"

    assert mon.capture_once() is None
    assert store.stats()["total"] == 0


def test_regex_filtered_text_is_dropped(rig):
    fake, store, settings, mon, _seen = rig
    settings.ignore_patterns = [r"sk-\w+"]
    mon.filter.reload()
    fake.snapshot = Snapshot(kind="text", text="key sk-livesecret")

    assert mon.capture_once() is None
    assert store.stats()["total"] == 0


def test_repeat_copy_reports_no_new_entry_but_bumps_the_counter(rig):
    fake, store, _settings, mon, seen = rig
    fake.snapshot = Snapshot(kind="text", text="same thing")

    first = mon.capture_once()
    second = mon.capture_once()

    assert first is not None
    assert second is None                  # not a new entry
    assert store.stats()["total"] == 1
    assert store.get(first.id).copies == 2
    assert [is_new for _entry, is_new in seen] == [True, False]


def test_disabled_image_capture_skips_images(rig):
    from PIL import Image
    fake, store, settings, mon, _seen = rig
    settings.capture_images = False
    png, width, height = to_png(Image.new("RGB", (10, 10)))
    fake.snapshot = Snapshot(kind="image", png=png, width=width, height=height)

    assert mon.capture_once() is None
    assert store.stats()["total"] == 0


def test_retention_is_applied_after_each_capture(rig):
    fake, store, settings, mon, _seen = rig
    settings.max_entries = 3
    for i in range(6):
        fake.snapshot = Snapshot(kind="text", text=f"line {i}")
        mon.capture_once()

    assert store.stats()["total"] == 3
    assert [e.body for e in store.search()] == ["line 5", "line 4", "line 3"]


def test_pause_stops_nothing_by_itself_but_the_loop_respects_it(rig):
    _fake, _store, _settings, mon, _seen = rig
    assert mon.toggle_pause() is True
    assert mon.paused is True
    assert mon.toggle_pause() is False
