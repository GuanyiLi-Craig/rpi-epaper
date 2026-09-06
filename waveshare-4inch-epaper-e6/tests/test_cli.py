from __future__ import annotations

import pytest

from epaper_slideshow.cli import build_parser, main


def test_defaults():
    args = build_parser().parse_args([])
    assert args.interval == 600
    assert args.dir.name == "photos"
    assert not args.shuffle


def test_missing_folder_is_an_error(tmp_path, caplog):
    assert main(["--dir", str(tmp_path / "nope"), "--once"]) == 1
    assert "Not a folder" in caplog.text


def test_once_runs_and_closes_the_panel(monkeypatch, photos, panel):
    monkeypatch.setattr("epaper_slideshow.panel.EPaperPanel", lambda: panel)
    assert main(["--dir", str(photos), "--once", "--interval", "0"]) == 0
    assert len(panel.shown) == 2
    assert panel.closed == 1
    assert panel.cleared == 0


def test_clear_on_exit(monkeypatch, photos, panel):
    monkeypatch.setattr("epaper_slideshow.panel.EPaperPanel", lambda: panel)
    assert main(["--dir", str(photos), "--once", "--interval", "0", "--clear-on-exit"]) == 0
    assert panel.cleared == 1
    assert panel.closed == 1
