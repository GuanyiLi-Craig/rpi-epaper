from __future__ import annotations

from PIL import Image

from epaper_slideshow.adjustments import Adjustments
from epaper_slideshow.images import PANEL_COLOURS, dither_to_panel, list_images, render


def inks(image: Image.Image) -> set:
    return set(image.convert("RGB").get_flattened_data())


def test_list_images_skips_non_images_and_sorts(photos):
    assert [p.name for p in list_images(photos)] == ["a_portrait.png", "b_landscape.jpg"]


def test_list_images_ignores_the_adjustments_file(photos):
    (photos / ".adjustments.json").write_text("{}")
    assert [p.name for p in list_images(photos)] == ["a_portrait.png", "b_landscape.jpg"]


def test_render_always_returns_a_panel_sized_rgb_frame(photos):
    for source in (photos / "a_portrait.png", Image.new("RGB", (1600, 1200), "olive")):
        frame = render(source, 400, 600)
        assert frame.size == (400, 600)
        assert frame.mode == "RGB"


def test_render_only_ever_uses_the_panels_six_inks():
    frame = render(Image.new("RGB", (500, 500), (120, 140, 90)), 400, 600)
    assert inks(frame) <= set(PANEL_COLOURS)


def test_landscape_is_rotated_to_fill_a_portrait_panel():
    # A 3:2 landscape source becomes 2:3 portrait, so it fills the full width
    # rather than sitting in a letterboxed strip.
    frame = render(Image.new("RGB", (900, 600), "blue"), 400, 600)
    assert frame.getpixel((0, 0)) == (0, 0, 255)
    assert frame.getpixel((200, 300)) == (0, 0, 255)


def test_rotation_can_be_forced_instead_of_guessed():
    wide = Image.new("RGB", (900, 600), "blue")
    upright = render(wide, 400, 600, Adjustments(rotate=0))
    # Left unrotated, a 3:2 landscape only covers a band across the middle.
    assert upright.getpixel((200, 300)) == (0, 0, 255)
    assert upright.getpixel((200, 5)) == (255, 255, 255)


def test_contain_pads_the_gaps_white():
    # A square source can only cover the middle of a 2:3 panel.
    frame = render(Image.new("RGB", (500, 500), "red"), 400, 600)
    assert frame.getpixel((200, 300)) == (255, 0, 0)
    assert frame.getpixel((200, 5)) == (255, 255, 255)
    assert frame.getpixel((200, 595)) == (255, 255, 255)


def test_cover_crops_instead_of_padding():
    frame = render(Image.new("RGB", (500, 500), "red"), 400, 600, Adjustments(fit="cover"))
    assert inks(frame) == {(255, 0, 0)}


def test_zoom_crops_further_in():
    # A red square on white: zoomed right in on the centre, the white is gone.
    source = Image.new("RGB", (600, 600), "white")
    source.paste(Image.new("RGB", (200, 200), "red"), (200, 200))
    assert (255, 255, 255) in inks(render(source, 400, 600, Adjustments(fit="cover")))
    zoomed = render(source, 400, 600, Adjustments(fit="cover", zoom=4.0))
    assert inks(zoomed) == {(255, 0, 0)}


def test_focus_chooses_which_edge_survives_the_crop():
    # Top half red, bottom half blue, cropped hard enough to keep only one.
    source = Image.new("RGB", (900, 900), "red")
    source.paste(Image.new("RGB", (900, 450), "blue"), (0, 450))
    top = render(source, 400, 600, Adjustments(rotate=0, fit="cover", zoom=3.0, focus_y=0.0))
    bottom = render(source, 400, 600, Adjustments(rotate=0, fit="cover", zoom=3.0, focus_y=1.0))
    assert inks(top) == {(255, 0, 0)}
    assert inks(bottom) == {(0, 0, 255)}


def test_toning_pushes_a_washed_out_photo_apart():
    # A low-contrast photo has to be stretched before dithering, or the panel's
    # six inks turn the whole midtone range into one flat grey smudge.
    from epaper_slideshow.images import _toned

    washed = Image.linear_gradient("L").point(lambda v: 110 + v // 8).convert("RGB")
    low, high = washed.convert("L").getextrema()
    toned = _toned(washed, Adjustments()).convert("L").getextrema()
    assert (toned[1] - toned[0]) > (high - low) * 2


def test_toning_can_be_turned_all_the_way_off():
    from epaper_slideshow.images import _toned

    neutral = Adjustments(
        autocontrast=False, brightness=1.0, saturation=1.0, contrast=1.0, sharpen=0
    )
    washed = Image.linear_gradient("L").point(lambda v: 110 + v // 8).convert("RGB")
    assert _toned(washed, neutral).get_flattened_data() == washed.get_flattened_data()


def test_saturation_survives_the_dither():
    # A muted colour should still land on a colour ink, not on grey, once the
    # saturation boost has done its work.
    muted = Image.new("RGB", (400, 600), (150, 120, 110))
    boosted = render(muted, 400, 600, Adjustments(saturation=2.2, dither="none"))
    assert inks(boosted) & {(255, 0, 0), (255, 255, 0)}


def test_every_dither_mode_stays_inside_the_palette():
    source = Image.radial_gradient("L").convert("RGB")
    for mode in ("diffusion", "ordered", "none"):
        assert inks(dither_to_panel(source, mode)) <= set(PANEL_COLOURS)


def test_diffusion_and_ordered_are_genuinely_different():
    source = Image.linear_gradient("L").convert("RGB")
    assert dither_to_panel(source, "diffusion") != dither_to_panel(source, "ordered")


def test_flat_mode_does_not_dither_at_all():
    # Nearest-colour on a gradient gives hard bands, not a mixture.
    banded = dither_to_panel(Image.linear_gradient("L").convert("RGB"), "none")
    assert len(inks(banded)) <= 3


def test_an_already_six_colour_frame_survives_the_drivers_own_quantize():
    # The driver quantizes again on the way to the panel; that must be a no-op,
    # or our choice of dithering would be silently overridden.
    from epaper_slideshow.images import panel_palette

    frame = render(Image.radial_gradient("L").convert("RGB"), 400, 600)
    again = frame.quantize(palette=panel_palette(), dither=Image.Dither.FLOYDSTEINBERG)
    assert list(again.convert("RGB").get_flattened_data()) == list(frame.get_flattened_data())


def test_waveshare_samples_pass_through_untouched():
    """The shipped samples are already 400x600 and already six inks.

    Nothing in the pipeline should second-guess an image that is already
    exactly what the panel wants - if the tone or dither stages start altering
    these, they are altering pictures that were correct to begin with.
    """
    from pathlib import Path

    from PIL import ImageChops

    samples = sorted(Path(__file__).resolve().parents[1].glob("photos/*.bmp"))
    assert samples, "the Waveshare samples should be checked in"
    for sample in samples:
        with Image.open(sample) as opened:
            source = opened.convert("RGB")
        assert source.size == (400, 600)
        assert inks(source) <= set(PANEL_COLOURS)
        assert ImageChops.difference(source, render(source, 400, 600)).getbbox() is None
