from __future__ import annotations

from PIL import Image

from epaper_slideshow.images import fit_to_panel, list_images


def test_list_images_skips_non_images_and_sorts(photos):
    assert [p.name for p in list_images(photos)] == ["a_portrait.png", "b_landscape.jpg"]


def test_portrait_is_scaled_to_the_panel(photos):
    frame = fit_to_panel(photos / "a_portrait.png", 400, 600)
    assert frame.size == (400, 600)
    assert frame.mode == "RGB"


def test_landscape_is_rotated_to_fill_the_panel():
    # A 3:2 landscape source becomes 2:3 portrait, so it fills the full width
    # rather than sitting in a letterboxed strip.
    frame = fit_to_panel(Image.new("RGB", (900, 600), "blue"), 400, 600)
    assert frame.size == (400, 600)
    assert frame.getpixel((200, 300)) == (0, 0, 255)
    assert frame.getpixel((0, 0)) == (0, 0, 255)


def test_unfilled_area_is_padded_white():
    # A square source can only cover the middle of a 2:3 panel.
    frame = fit_to_panel(Image.new("RGB", (500, 500), "red"), 400, 600)
    assert frame.size == (400, 600)
    assert frame.getpixel((200, 300)) == (255, 0, 0)
    assert frame.getpixel((200, 5)) == (255, 255, 255)
    assert frame.getpixel((200, 595)) == (255, 255, 255)


def test_aspect_ratio_is_preserved():
    frame = fit_to_panel(Image.new("RGB", (200, 1000), "red"), 400, 600)
    # 1:5 portrait scaled to 600 tall is 120 wide, centred with white either side.
    assert frame.getpixel((200, 300)) == (255, 0, 0)
    assert frame.getpixel((5, 300)) == (255, 255, 255)
    assert frame.getpixel((395, 300)) == (255, 255, 255)


def test_quantize_uses_only_the_panels_six_inks():
    from epaper_slideshow.images import PANEL_COLOURS, quantize_to_panel

    noisy = Image.new("RGB", (60, 60), (120, 140, 90))
    assert set(quantize_to_panel(noisy).get_flattened_data()) <= set(PANEL_COLOURS)


def test_prepare_returns_a_panel_sized_frame():
    from epaper_slideshow.images import prepare_for_panel

    frame = prepare_for_panel(Image.new("RGB", (1600, 1200), "olive"), 400, 600)
    assert frame.size == (400, 600)
    assert frame.mode == "RGB"


def test_enhancement_pushes_a_washed_out_photo_apart():
    from epaper_slideshow.images import enhance_for_epaper

    # A low-contrast gradient should end up using far more of the range, or the
    # panel's six inks would dither it into a flat grey smudge.
    washed = Image.linear_gradient("L").point(lambda v: 110 + v // 8).convert("RGB")
    before = washed.convert("L").getextrema()
    after = enhance_for_epaper(washed).convert("L").getextrema()
    assert (after[1] - after[0]) > (before[1] - before[0]) * 2
