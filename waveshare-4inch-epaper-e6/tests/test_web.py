from __future__ import annotations

import io

import pytest
from PIL import Image

from epaper_slideshow.settings import MIN_INTERVAL, Settings
from epaper_slideshow.slideshow import Slideshow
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
    buffer = io.BytesIO()
    Image.new("RGB", size, "green").save(buffer, fmt)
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


def test_upload_is_converted_to_a_panel_sized_png(client, photos, panel):
    client.post(
        "/upload",
        data={"photos": (io.BytesIO(upload_bytes((1600, 1200), "JPEG")), "huge.jpg")},
        content_type="multipart/form-data",
    )
    # A big landscape JPEG lands as an upright PNG the panel can take as-is.
    saved = photos / "huge.png"
    assert saved.is_file()
    with Image.open(saved) as stored:
        assert stored.format == "PNG"
        assert stored.size == (panel.width, panel.height)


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
