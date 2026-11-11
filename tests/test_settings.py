import json

from wrf import config, settings


def test_defaults_and_clamping(tmp_path):
    assert settings.Settings().board_size == 60
    assert settings.Settings(5).clamp().board_size == settings.MIN_BOARD_SIZE
    assert settings.Settings(9999).clamp().board_size == settings.MAX_BOARD_SIZE


def test_round_trip_and_bad_files(tmp_path):
    path = tmp_path / "sub" / "settings.json"
    settings.save(settings.Settings(90), path)
    assert settings.load(path).board_size == 90
    assert json.loads(path.read_text(encoding="utf-8")) == {"board_size": 90, "allow": [], "deep": False, "debug": True, "output_dir": "", "cache_dir": "", "cache_limit_mb": 2048, "cache_unit": "GB", "layout": "vertical", "intro_seen": False, "per_row": 8, "patents": "both", "history": [], "pdf": "save", "check_updates": True, "last_update_check": "", "skipped_version": "", "searxng_on": False, "searxng_url": "http://localhost:8888", "advanced_warned": False}
    assert settings.load(tmp_path / "missing.json").board_size == 60
    path.write_text("{broken", encoding="utf-8")
    assert settings.load(path).board_size == 60
    path.write_text('{"board_size": "lots", "unknown": 1}', encoding="utf-8")
    assert settings.load(path).board_size == 60
    path.write_text('{"board_size": 100000}', encoding="utf-8")
    assert settings.load(path).board_size == settings.MAX_BOARD_SIZE


def test_settings_file_is_local_and_ignored_by_git():
    assert config.SETTINGS_FILE.name == "settings.json"
    ignore = (config.PROJECT_ROOT / ".gitignore").read_text(encoding="utf-8").split()
    assert "settings.json" in ignore


def test_allowed_filters_round_trip_and_unknown_names_are_dropped(tmp_path):
    path = tmp_path / "settings.json"
    settings.save(settings.Settings(60, ["blurry", "nonsense", "graphic"]), path)
    assert settings.load(path).allow == ["graphic", "blurry"]  # known names, in filters.FILTERS order
    path.write_text('{"allow": "stock"}', encoding="utf-8")  # damaged type: back to all filters on
    assert settings.load(path).allow == []
    assert settings.Settings().allow == []  # every filter is ON by default


def test_a_fresh_install_starts_with_a_board_of_60(tmp_path):
    from wrf import settings

    assert settings.DEFAULT_BOARD_SIZE == 60
    assert settings.load(tmp_path / "does-not-exist.json").board_size == 60  # no saved file: the shipped default
    assert settings.load(tmp_path / "does-not-exist.json").deep is False and settings.load(tmp_path / "does-not-exist.json").allow == []


def test_searxng_and_advanced_warning_survive_a_restart(tmp_path):
    f = tmp_path / "settings.json"
    s = settings.Settings(searxng_on=True, searxng_url="http://localhost:9999", advanced_warned=True)
    settings.save(s, f)
    back = settings.load(f)
    assert back.searxng_on is True and back.searxng_url == "http://localhost:9999" and back.advanced_warned is True
