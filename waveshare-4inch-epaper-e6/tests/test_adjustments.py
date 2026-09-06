from __future__ import annotations

from epaper_slideshow.adjustments import (
    MAX_ZOOM,
    STORE_NAME,
    AdjustmentStore,
    Adjustments,
)


def test_defaults_are_the_tuning_a_photo_generally_wants():
    default = Adjustments()
    assert default.rotate is None          # auto
    assert default.fit == "contain"
    assert default.saturation > 1.0        # dithering drains colour
    assert default.dither == "diffusion"


def test_from_mapping_ignores_unknown_and_unparseable_fields():
    adjust = Adjustments.from_mapping({"zoom": "2.0", "colour": "puce", "contrast": "x"})
    assert adjust.zoom == 2.0
    assert adjust.contrast == Adjustments().contrast


def test_from_mapping_keeps_fields_the_form_did_not_post():
    base = Adjustments(saturation=1.9, dither="ordered")
    adjust = Adjustments.from_mapping({"zoom": "1.5"}, base=base)
    assert (adjust.saturation, adjust.dither, adjust.zoom) == (1.9, "ordered", 1.5)


def test_rotate_accepts_auto_and_the_four_quarter_turns():
    assert Adjustments.from_mapping({"rotate": "auto"}).rotate is None
    assert Adjustments.from_mapping({"rotate": ""}).rotate is None
    assert Adjustments.from_mapping({"rotate": "270"}).rotate == 270
    # Anything that is not a quarter turn falls back to auto rather than
    # leaving the renderer with a rotation it cannot use.
    assert Adjustments.from_mapping({"rotate": "45"}).rotate is None


def test_checkbox_strings_become_booleans():
    assert Adjustments.from_mapping({"autocontrast": "on"}).autocontrast is True
    assert Adjustments.from_mapping({"autocontrast": ""}).autocontrast is False


def test_values_are_clamped_rather_than_rejected():
    # One bad field must never stop a photo being displayed.
    wild = Adjustments(zoom=99, focus_x=-3, saturation=-1, fit="sideways", dither="x")
    safe = wild.sanitised()
    assert safe.zoom == MAX_ZOOM
    assert safe.focus_x == 0.0
    assert safe.saturation == 0.0
    assert safe.fit == "contain"
    assert safe.dither == "diffusion"


def test_store_round_trip(tmp_path):
    store = AdjustmentStore(tmp_path)
    store.set("a.png", Adjustments(fit="cover", zoom=2.0))
    assert AdjustmentStore(tmp_path).get("a.png") == Adjustments(fit="cover", zoom=2.0)


def test_store_returns_defaults_for_an_unknown_photo(tmp_path):
    assert AdjustmentStore(tmp_path).get("never-seen.png") == Adjustments()


def test_store_discard_removes_one_photo_and_leaves_the_rest(tmp_path):
    store = AdjustmentStore(tmp_path)
    store.set("a.png", Adjustments(zoom=2.0))
    store.set("b.png", Adjustments(zoom=3.0))
    store.discard("a.png")
    reloaded = AdjustmentStore(tmp_path)
    assert reloaded.get("a.png") == Adjustments()
    assert reloaded.get("b.png").zoom == 3.0


def test_a_corrupt_store_falls_back_to_defaults(tmp_path):
    (tmp_path / STORE_NAME).write_text("{ not json")
    assert AdjustmentStore(tmp_path).get("a.png") == Adjustments()


def test_store_leaves_no_temporary_file_behind(tmp_path):
    store = AdjustmentStore(tmp_path)
    store.set("a.png", Adjustments())
    assert [p.name for p in tmp_path.iterdir()] == [STORE_NAME]
