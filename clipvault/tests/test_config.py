import json

from clipvault.config import Settings, data_dir


def test_defaults_are_sane():
    settings = Settings()
    assert settings.capture_text and settings.capture_images
    assert settings.max_entries == 0          # permanent by default
    assert settings.retention_days == 0
    assert settings.respect_exclusion_markers is True
    assert "1Password" in settings.ignore_windows


def test_save_and_load_round_trip(tmp_path):
    original = Settings(language="en", poll_interval_ms=250, hotkey="ctrl+alt+c",
                        ignore_patterns=[r"sk-\w+"], max_entries=500)
    original.save(tmp_path)

    loaded = Settings.load(tmp_path)
    assert loaded.language == "en"
    assert loaded.poll_interval_ms == 250
    assert loaded.hotkey == "ctrl+alt+c"
    assert loaded.ignore_patterns == [r"sk-\w+"]
    assert loaded.max_entries == 500


def test_missing_file_gives_defaults(tmp_path):
    assert Settings.load(tmp_path / "nope").language == Settings().language


def test_corrupt_file_gives_defaults(tmp_path):
    (tmp_path / "settings.json").write_text("{ this is not json", encoding="utf-8")
    assert Settings.load(tmp_path).poll_interval_ms == Settings().poll_interval_ms


def test_unknown_and_mistyped_keys_are_ignored(tmp_path):
    (tmp_path / "settings.json").write_text(json.dumps({
        "language": "en",
        "poll_interval_ms": "fast",     # wrong type -> keep the default
        "unknown_key": 123,             # unknown -> dropped
        "capture_images": False,
    }), encoding="utf-8")

    loaded = Settings.load(tmp_path)
    assert loaded.language == "en"
    assert loaded.poll_interval_ms == Settings().poll_interval_ms
    assert loaded.capture_images is False
    assert not hasattr(loaded, "unknown_key")


def test_poll_interval_has_a_floor(tmp_path):
    Settings(poll_interval_ms=1).save(tmp_path)
    assert Settings.load(tmp_path).poll_interval_ms == 100


def test_data_dir_follows_the_env_override(tmp_path, monkeypatch):
    monkeypatch.setenv("CLIPVAULT_HOME", str(tmp_path / "portable"))
    assert data_dir() == tmp_path / "portable"


def test_settings_file_is_utf8_readable(tmp_path):
    Settings(ignore_windows=["مدير كلمات المرور"]).save(tmp_path)
    raw = (tmp_path / "settings.json").read_text(encoding="utf-8")
    assert "مدير كلمات المرور" in raw
