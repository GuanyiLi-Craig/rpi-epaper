from __future__ import annotations

from epaper_slideshow.settings import MAX_INTERVAL, MIN_INTERVAL, Settings, clamp_interval


def test_defaults_when_there_is_no_file(tmp_path):
    assert Settings.load(tmp_path / "missing.json") == Settings()


def test_round_trip(tmp_path):
    path = tmp_path / "settings.json"
    Settings(interval=300, shuffle=True).save(path)
    assert Settings.load(path) == Settings(interval=300, shuffle=True)


def test_a_corrupt_file_falls_back_to_the_defaults(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{ not json")
    assert Settings.load(path) == Settings()


def test_unknown_keys_are_ignored(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text('{"interval": 120, "colour": "puce"}')
    assert Settings.load(path) == Settings(interval=120)


def test_clamping():
    assert clamp_interval(0) == MIN_INTERVAL
    assert clamp_interval(10**9) == MAX_INTERVAL
    assert clamp_interval(300) == 300
