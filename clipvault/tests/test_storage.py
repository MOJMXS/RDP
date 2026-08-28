import time

import pytest

from clipvault.storage import IMAGE, TEXT, Store, make_preview


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "vault")
    yield s
    s.close()


def png_bytes(color=(200, 30, 30), size=(20, 12)):
    from PIL import Image
    from clipvault.images import to_png
    return to_png(Image.new("RGB", size, color))


def test_add_text_returns_new_entry(store):
    entry, is_new = store.add_text("hello clipboard", source="Notepad")
    assert is_new is True
    assert entry.kind == TEXT
    assert entry.body == "hello clipboard"
    assert entry.source == "Notepad"
    assert entry.copies == 1


def test_repeated_text_is_not_duplicated_but_moves_to_top(store):
    first, _ = store.add_text("alpha")
    store.add_text("beta")
    again, is_new = store.add_text("alpha")

    assert is_new is False
    assert again.id == first.id
    assert again.copies == 2
    assert store.stats()["total"] == 2
    assert [e.body for e in store.search()] == ["alpha", "beta"]


def test_pinned_entries_sort_first(store):
    old, _ = store.add_text("pin me")
    store.add_text("newer")
    store.set_pinned(old.id, True)

    results = store.search()
    assert results[0].body == "pin me"
    assert results[0].pinned is True


def test_search_matches_words_and_filters(store):
    store.add_text("invoice number 4417")
    store.add_text("unrelated note")
    png, w, h = png_bytes()
    store.add_image(png, w, h, source="Snipping Tool")

    assert [e.body for e in store.search("invoice")] == ["invoice number 4417"]
    assert [e.body for e in store.search("4417")] == ["invoice number 4417"]
    assert store.search("", kind=IMAGE)[0].kind == IMAGE
    assert len(store.search("", kind=TEXT)) == 2
    assert store.search("nothing-here") == []


def test_search_handles_arabic_text(store):
    store.add_text("رقم الحساب 12345")
    store.add_text("ملاحظة أخرى")

    assert len(store.search("الحساب")) == 1      # whole word
    assert len(store.search("الحس")) == 1        # prefix
    assert len(store.search("12345")) == 1       # digits inside Arabic text
    assert len(store.search("رقم الحساب")) == 1  # every token must match
    assert store.search("غائب") == []


@pytest.mark.parametrize("hostile", ['"', '*', 'a AND', 'NEAR(', 'x" OR "y', '((', '^%$#'])
def test_search_never_raises_on_hostile_input(store, hostile):
    store.add_text("something")
    assert isinstance(store.search(hostile), list)


def test_image_is_written_to_disk_and_removed_on_delete(store):
    png, w, h = png_bytes()
    entry, is_new = store.add_image(png, w, h, thumb_bytes=png, source="Chrome")

    assert is_new and entry.kind == IMAGE and entry.width == w
    image_file = store.image_path(entry)
    thumb_file = store.thumb_path(entry)
    assert image_file.exists() and thumb_file.exists()

    store.delete(entry.id)
    assert not image_file.exists()
    assert not thumb_file.exists()
    assert store.get(entry.id) is None


def test_identical_image_is_deduplicated(store):
    png, w, h = png_bytes()
    first, new_one = store.add_image(png, w, h)
    second, new_two = store.add_image(png, w, h)
    assert new_one is True and new_two is False
    assert first.id == second.id
    assert store.stats()["images"] == 1


def test_clear_keeps_pinned_entries(store):
    keep, _ = store.add_text("keep")
    store.add_text("drop")
    store.set_pinned(keep.id, True)

    removed = store.clear(keep_pinned=True)
    assert removed == 1
    assert [e.body for e in store.search()] == ["keep"]

    store.clear(keep_pinned=False)
    assert store.search() == []


def test_prune_by_count_never_touches_pinned(store):
    pinned, _ = store.add_text("pinned")
    store.set_pinned(pinned.id, True)
    for i in range(5):
        store.add_text(f"entry {i}")

    removed = store.prune(max_entries=2)
    assert removed == 3
    bodies = [e.body for e in store.search()]
    assert "pinned" in bodies
    assert len(bodies) == 3


def test_prune_by_age(store):
    old, _ = store.add_text("ancient")
    store._db.execute("UPDATE entries SET used_at = ? WHERE id = ?",
                      (time.time() - 40 * 86400, old.id))
    store._db.commit()
    store.add_text("fresh")

    assert store.prune(retention_days=30) == 1
    assert [e.body for e in store.search()] == ["fresh"]


def test_touch_moves_entry_to_the_top(store):
    first, _ = store.add_text("one")
    store.add_text("two")
    store.touch(first.id)
    assert store.search()[0].body == "one"
    assert store.get(first.id).copies == 2


def test_stats_and_export(store, tmp_path):
    store.add_text("a")
    png, w, h = png_bytes()
    store.add_image(png, w, h)

    stats = store.stats()
    assert stats["total"] == 2 and stats["texts"] == 1 and stats["images"] == 1
    assert stats["db_bytes"] > 0 and stats["image_bytes"] > 0

    target = tmp_path / "dump.json"
    assert store.export_json(target) == 2
    assert '"kind": "image"' in target.read_text(encoding="utf-8")


def test_preview_is_single_line_and_bounded():
    assert make_preview("  line one\n\tline two  ") == "line one line two"
    assert len(make_preview("x" * 5000)) == 300


def test_store_survives_reopen(tmp_path):
    first = Store(tmp_path / "v")
    first.add_text("persisted")
    first.close()

    second = Store(tmp_path / "v")
    assert [e.body for e in second.search()] == ["persisted"]
    second.close()
