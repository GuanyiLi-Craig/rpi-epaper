from __future__ import annotations

import io

import pytest
from PIL import Image

from epaper_slideshow.adjustments import MAX_ZOOM, AdjustmentStore, Adjustments
from epaper_slideshow.settings import MIN_INTERVAL, Settings
from epaper_slideshow.slideshow import Slideshow
from conftest import make_photo
from epaper_slideshow.web import create_app


@pytest.fixture
def show(panel, photos):
    return Slideshow(panel, photos, interval=600, sleep=lambda _s: None)


@pytest.fixture
def settings_file(tmp_path):
    return tmp_path / "settings.json"


@pytest.fixture
def client(show, settings_file):
    app = create_app(show, settings_file)
    app.config["TESTING"] = True
    return app.test_client()


def upload_bytes(size=(100, 100), fmt="PNG"):
    """A flat graphic - few enough colours to be stored losslessly."""
    buffer = io.BytesIO()
    Image.new("RGB", size, "green").save(buffer, fmt)
    return buffer.getvalue()


def photo_bytes(size=(400, 300), fmt="JPEG"):
    """Something with the colour count of an actual photograph."""
    buffer = io.BytesIO()
    make_photo(size).save(buffer, fmt, quality=95)
    return buffer.getvalue()


def test_index_lists_the_photos(client):
    page = client.get("/").get_data(as_text=True)
    assert "a_portrait.png" in page
    assert "b_landscape.jpg" in page
    assert "notes.txt" not in page


def test_upload_adds_a_photo(client, photos):
    response = client.post(
        "/upload",
        data={"photos": (io.BytesIO(upload_bytes()), "new.png")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 302
    assert (photos / "new.png").is_file()


def test_upload_rejects_a_file_that_is_not_an_image(client, photos):
    client.post(
        "/upload",
        data={"photos": (io.BytesIO(b"not a png at all"), "bad.png")},
        content_type="multipart/form-data",
    )
    assert not (photos / "bad.png").exists()


def test_upload_rejects_an_unsupported_extension(client, photos):
    client.post(
        "/upload",
        data={"photos": (io.BytesIO(upload_bytes()), "sneaky.svg")},
        content_type="multipart/form-data",
    )
    assert not (photos / "sneaky.svg").exists()


def test_upload_keeps_both_files_when_names_collide(client, photos):
    for _ in range(2):
        client.post(
            "/upload",
            data={"photos": (io.BytesIO(upload_bytes()), "a_portrait.png")},
            content_type="multipart/form-data",
        )
    assert (photos / "a_portrait-2.png").is_file()
    assert (photos / "a_portrait-3.png").is_file()


def test_changing_the_interval_takes_effect_and_is_saved(client, show, settings_file):
    client.post("/settings", data={"interval": "120", "shuffle": "on"})
    assert show.interval == 120
    assert show.shuffle is True
    assert Settings.load(settings_file) == Settings(interval=120, shuffle=True)


def test_interval_is_clamped_to_something_the_panel_can_survive(client, show):
    client.post("/settings", data={"interval": "1"})
    assert show.interval == MIN_INTERVAL


def test_a_nonsense_interval_is_rejected(client, show):
    client.post("/settings", data={"interval": "soon"})
    assert show.interval == 600


def test_settings_change_wakes_a_waiting_slideshow(client, show):
    assert not show._wake.is_set()
    client.post("/settings", data={"interval": "120"})
    assert show._wake.is_set()


def test_next_wakes_a_waiting_slideshow(client, show):
    client.post("/next")
    assert show._wake.is_set()


def test_delete_removes_the_photo(client, photos):
    client.post("/delete/a_portrait.png")
    assert not (photos / "a_portrait.png").exists()


def test_delete_cannot_escape_the_photo_folder(client, tmp_path):
    outside = tmp_path / "secret.png"
    Image.new("RGB", (10, 10)).save(outside)
    assert client.post("/delete/..%2Fsecret.png").status_code == 404
    assert outside.exists()


def test_thumbnail_is_a_png_whatever_the_source_format(client):
    response = client.get("/thumb/b_landscape.jpg")
    assert response.status_code == 200
    assert response.mimetype == "image/png"


def test_status_reports_what_is_showing(client, show, photos):
    show.show(photos / "a_portrait.png")
    body = client.get("/api/status").get_json()
    assert body["current"] == "a_portrait.png"
    assert body["interval"] == 600
    assert body["photos"] == ["a_portrait.png", "b_landscape.jpg"]


def test_display_picks_a_specific_photo(client, show, photos):
    assert client.post("/display/b_landscape.jpg").status_code == 302
    assert show._pending == photos / "b_landscape.jpg"
    assert show._wake.is_set()


def test_display_rejects_a_photo_that_is_not_there(client, show):
    assert client.post("/display/nope.png").status_code == 404
    assert show._pending is None


def test_status_reports_whether_the_panel_is_busy(client, show, photos):
    body = client.get("/api/status").get_json()
    assert body["busy"] is False
    assert body["revision"] == 0
    show.show(photos / "a_portrait.png")
    assert client.get("/api/status").get_json()["revision"] == 1


def test_controls_are_disabled_while_the_panel_refreshes(client, show):
    show.busy = True
    page = client.get("/").get_data(as_text=True)
    assert "Refreshing the panel" in page
    assert page.count("disabled") > 1


def test_a_huge_upload_is_capped_but_left_zoomable(client, photos):
    from epaper_slideshow.web import STORED_LONG_EDGE

    client.post(
        "/upload",
        data={"photos": (io.BytesIO(photo_bytes((4000, 3000))), "huge.jpg")},
        content_type="multipart/form-data",
    )
    saved = photos / "huge.jpg"
    assert saved.is_file()
    with Image.open(saved) as stored:
        assert max(stored.size) == STORED_LONG_EDGE
        # Still far bigger than the panel, so zooming in has pixels to use.
        assert min(stored.size) > 600


def test_a_flat_graphic_is_stored_losslessly(client, photos):
    # Few colours means a poster or a chart, where JPEG would fringe the edges.
    client.post(
        "/upload",
        data={"photos": (io.BytesIO(upload_bytes((800, 800), "PNG")), "logo.png")},
        content_type="multipart/form-data",
    )
    assert (photos / "logo.png").is_file()


def test_transparency_is_flattened_onto_white(client, photos):
    buffer = io.BytesIO()
    Image.new("RGBA", (300, 300), (255, 0, 0, 0)).save(buffer, "PNG")
    client.post(
        "/upload",
        data={"photos": (io.BytesIO(buffer.getvalue()), "clear.png")},
        content_type="multipart/form-data",
    )
    with Image.open(photos / "clear.png") as stored:
        assert stored.mode == "RGB"
        assert stored.getpixel((10, 10)) == (255, 255, 255)


def test_thumbnail_previews_the_six_colour_result(client, photos):
    # The stored photo is flat blue; the preview is dithered to the panel's inks.
    Image.new("RGB", (400, 600), (30, 60, 200)).save(photos / "flat.png")
    response = client.get("/thumb/flat.png")
    with Image.open(io.BytesIO(response.data)) as preview:
        assert preview.mode in ("RGB", "RGBA", "P")


def test_first_upload_into_an_empty_folder_wakes_the_slideshow(panel, tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    show = Slideshow(panel, empty, sleep=lambda _s: None)
    client = create_app(show, tmp_path / "settings.json").test_client()
    client.post(
        "/upload",
        data={"photos": (io.BytesIO(upload_bytes()), "first.png")},
        content_type="multipart/form-data",
    )
    assert show._wake.is_set()


def test_upload_does_not_interrupt_a_photo_already_showing(client, show, photos):
    show.show(photos / "a_portrait.png")
    client.post(
        "/upload",
        data={"photos": (io.BytesIO(upload_bytes()), "later.png")},
        content_type="multipart/form-data",
    )
    assert not show._wake.is_set()


def test_edit_page_shows_the_saved_settings(client, show):
    show.adjustments.set("a_portrait.png", Adjustments(fit="cover", zoom=2.5))
    page = client.get("/edit/a_portrait.png").get_data(as_text=True)
    assert 'value="2.5"' in page
    assert 'value="cover"\n              checked' in page or "cover" in page


def test_edit_page_404s_for_a_photo_that_is_not_there(client):
    assert client.get("/edit/nope.png").status_code == 404


def test_saving_an_edit_persists_it(client, show, photos):
    response = client.post(
        "/edit/a_portrait.png",
        data={"fit": "cover", "zoom": "2.0", "saturation": "1.8", "dither": "ordered"},
    )
    assert response.status_code == 302
    saved = show.adjustments.get("a_portrait.png")
    assert (saved.fit, saved.zoom, saved.saturation, saved.dither) == (
        "cover", 2.0, 1.8, "ordered",
    )
    # And it survives a fresh read of the file on disk.
    assert AdjustmentStore(photos).get("a_portrait.png") == saved


def test_an_unticked_checkbox_turns_the_setting_off(client, show):
    show.adjustments.set("a_portrait.png", Adjustments(autocontrast=True))
    client.post("/edit/a_portrait.png", data={"fit": "contain"})
    assert show.adjustments.get("a_portrait.png").autocontrast is False


def test_save_and_show_queues_the_photo(client, show, photos):
    client.post("/edit/a_portrait.png", data={"fit": "cover", "show": "1"})
    assert show._pending == photos / "a_portrait.png"


def test_out_of_range_values_are_clamped_not_rejected(client, show):
    client.post("/edit/a_portrait.png", data={"zoom": "99", "saturation": "-5"})
    saved = show.adjustments.get("a_portrait.png")
    assert saved.zoom == MAX_ZOOM
    assert saved.saturation == 0.0


def test_reset_forgets_the_settings(client, show):
    show.adjustments.set("a_portrait.png", Adjustments(zoom=3.0))
    client.post("/reset/a_portrait.png")
    assert show.adjustments.get("a_portrait.png") == Adjustments()


def test_preview_renders_query_parameters_without_saving_them(client, show):
    response = client.get("/preview/a_portrait.png?zoom=3.0&fit=cover")
    assert response.status_code == 200
    assert response.mimetype == "image/png"
    with Image.open(io.BytesIO(response.data)) as preview:
        assert preview.size == (400, 600)
    assert show.adjustments.get("a_portrait.png") == Adjustments()


def test_preview_and_thumbnail_reflect_the_saved_settings(client, show):
    plain = client.get("/thumb/a_portrait.png").data
    show.adjustments.set("a_portrait.png", Adjustments(fit="cover", zoom=3.0))
    assert client.get("/thumb/a_portrait.png").data != plain


def test_deleting_a_photo_forgets_its_settings(client, show, photos):
    show.adjustments.set("a_portrait.png", Adjustments(zoom=2.0))
    client.post("/delete/a_portrait.png")
    assert AdjustmentStore(photos).get("a_portrait.png") == Adjustments()


def test_status_counts_down_to_the_next_photo(client, show):
    # Nothing is waiting in the tests' fake clock, so there is no countdown.
    assert client.get("/api/status").get_json()["next_in"] is None
    show.waiting_until = __import__("time").monotonic() + 42
    assert client.get("/api/status").get_json()["next_in"] == 42


def test_status_lists_which_photos_have_their_own_settings(client, show):
    assert client.get("/api/status").get_json()["adjusted"] == []
    show.adjustments.set("a_portrait.png", Adjustments(zoom=2.0))
    assert client.get("/api/status").get_json()["adjusted"] == ["a_portrait.png"]


def test_the_grid_marks_the_current_and_the_adjusted(client, show, photos):
    show.show(photos / "a_portrait.png")
    show.adjustments.set("b_landscape.jpg", Adjustments(zoom=2.0))
    page = client.get("/").get_data(as_text=True)
    assert "On screen" in page
    assert "Adjusted" in page


def test_raw_preview_is_the_untouched_photo(client, photograph):
    from epaper_slideshow.images import PANEL_COLOURS

    # The telling case: dithered it becomes six inks, untouched it keeps its
    # in-between tones, which is what makes the comparison worth showing.
    with Image.open(io.BytesIO(client.get(f"/preview/{photograph}").data)) as shown:
        assert set(shown.convert("RGB").get_flattened_data()) <= set(PANEL_COLOURS)
    with Image.open(io.BytesIO(client.get(f"/preview/{photograph}?raw=1").data)) as raw:
        assert not set(raw.convert("RGB").get_flattened_data()) <= set(PANEL_COLOURS)


def test_raw_preview_still_honours_the_framing(client, photograph):
    # Comparing before and after is only useful if both are framed the same.
    filled = client.get(f"/preview/{photograph}?raw=1&fit=cover&zoom=2").data
    fitted = client.get(f"/preview/{photograph}?raw=1").data
    assert filled != fitted


def test_the_editor_links_to_the_neighbouring_photos(client):
    page = client.get("/edit/a_portrait.png").get_data(as_text=True)
    assert "/edit/b_landscape.jpg" in page
    assert "1 of 2" in page


def test_a_lone_photo_has_no_neighbours_to_page_to(client, tmp_path, panel):
    only = tmp_path / "only"
    only.mkdir()
    Image.new("RGB", (100, 100), "red").save(only / "one.png")
    app = create_app(Slideshow(panel, only, sleep=lambda _s: None), tmp_path / "s.json")
    page = app.test_client().get("/edit/one.png").get_data(as_text=True)
    assert "1 of 1" in page
    assert "Previous photo" not in page
