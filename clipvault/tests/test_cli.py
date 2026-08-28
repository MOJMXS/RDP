import json

from clipvault.cli import main
from clipvault.storage import Store


def seed(home):
    store = Store(home)
    store.add_text("first note", source="Notepad")
    pinned, _ = store.add_text("pinned note")
    store.set_pinned(pinned.id, True)
    store.close()


def test_list_prints_entries(tmp_path, capsys):
    seed(tmp_path)
    assert main(["--home", str(tmp_path), "list"]) == 0
    out = capsys.readouterr().out
    assert "first note" in out and "pinned note" in out


def test_list_can_filter(tmp_path, capsys):
    seed(tmp_path)
    main(["--home", str(tmp_path), "list", "--pinned"])
    out = capsys.readouterr().out
    assert "pinned note" in out and "first note" not in out

    main(["--home", str(tmp_path), "list", "first"])
    assert "first note" in capsys.readouterr().out


def test_list_on_an_empty_vault(tmp_path, capsys):
    assert main(["--home", str(tmp_path), "list"]) == 0
    assert "(empty)" in capsys.readouterr().out


def test_stats_reports_counts_and_folder(tmp_path, capsys):
    seed(tmp_path)
    main(["--home", str(tmp_path), "stats"])
    out = capsys.readouterr().out
    assert "entries : 2" in out and str(tmp_path) in out


def test_export_writes_json(tmp_path, capsys):
    seed(tmp_path)
    target = tmp_path / "backup.json"
    main(["--home", str(tmp_path), "export", str(target)])

    payload = json.loads(target.read_text(encoding="utf-8"))
    assert {item["text"] for item in payload} == {"first note", "pinned note"}


def test_purge_all_keeps_pinned_unless_asked(tmp_path, capsys):
    seed(tmp_path)
    main(["--home", str(tmp_path), "purge", "--all"])
    main(["--home", str(tmp_path), "list"])
    out = capsys.readouterr().out
    assert "pinned note" in out and "first note" not in out

    main(["--home", str(tmp_path), "purge", "--all", "--include-pinned"])
    main(["--home", str(tmp_path), "list"])
    assert "(empty)" in capsys.readouterr().out


def test_purge_respects_max_entries(tmp_path, capsys):
    store = Store(tmp_path)
    for i in range(5):
        store.add_text(f"line {i}")
    store.close()

    main(["--home", str(tmp_path), "purge", "--max-entries", "2"])
    assert "removed 3 entries" in capsys.readouterr().out
