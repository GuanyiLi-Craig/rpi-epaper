from __future__ import annotations

from epaper_slideshow.slideshow import Slideshow


def make(panel, folder, **kwargs):
    """A slideshow whose waits are recorded instead of actually slept."""
    waits: list[float] = []
    show = Slideshow(panel, folder, sleep=waits.append, **kwargs)
    return show, waits


def test_shows_every_image_once(panel, photos):
    show, waits = make(panel, photos, interval=600)
    assert show.run_once() == 2
    assert len(panel.shown) == 2
    # One wait between the two images, none trailing the last.
    assert waits == [600]


def test_empty_folder_waits_instead_of_spinning(panel, tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    show, waits = make(panel, empty, interval=600)
    assert show.run_once() == 0
    assert panel.shown == []
    assert waits == [600]


def test_unreadable_image_is_skipped(panel, photos):
    (photos / "broken.png").write_bytes(b"not really a png")
    show, _ = make(panel, photos)
    assert show.run_once() == 2
    assert len(panel.shown) == 2


def test_new_images_are_picked_up_on_the_next_pass(panel, photos):
    show, _ = make(panel, photos)
    assert show.run_once() == 2
    (photos / "c_new.png").write_bytes((photos / "a_portrait.png").read_bytes())
    assert show.run_once() == 3


def test_run_forever_stops_when_the_clock_is_interrupted(panel, photos):
    # Ctrl-C lands in the sleep; the loop must not swallow it.
    def interrupt(_seconds):
        raise KeyboardInterrupt

    show = Slideshow(panel, photos, interval=600, sleep=interrupt)
    try:
        show.run_forever()
    except KeyboardInterrupt:
        pass
    assert len(panel.shown) == 1


def test_skip_cuts_a_wait_short(panel, photos):
    # The real wait blocks for the interval unless the web UI wakes it.
    show = Slideshow(panel, photos, interval=30)
    show.skip()
    show._wait(30)  # returns immediately, and re-arms for the next wait
    assert not show._wake.is_set()


def test_a_requested_photo_jumps_the_queue(panel, photos):
    show, _ = make(panel, photos, interval=600)
    show.request(photos / "b_landscape.jpg")
    show.run_once()
    # The requested photo is the blue landscape, not the red portrait that
    # filename order would have picked first. (It is a JPEG, so approximately.)
    red, green, blue = panel.shown[0].getpixel((0, 0))
    assert blue > 200 and red < 50 and green < 50
    assert show._pending is None


def test_a_photo_requested_during_a_wait_is_shown_next(panel, photos):
    show = Slideshow(panel, photos, interval=600)
    shown: list[str] = []
    show.panel = panel

    def wait(_seconds):
        # Stand in for a browser clicking "Show now" while the wait is running.
        if len(shown) == 1:
            show.request(photos / "a_portrait.png")
        shown.append("wait")

    show._sleep = wait
    shown.append("start")
    show.run_once()
    # Two folder images plus the one that jumped in during the first wait.
    assert len(panel.shown) == 3


def test_busy_is_set_only_while_the_panel_is_refreshing(panel, photos):
    show, _ = make(panel, photos)
    seen = []
    original = panel.show
    panel.show = lambda image: (seen.append(show.busy), original(image))
    show.run_once()
    assert seen == [True, True]
    assert show.busy is False
    assert show.revision == 2
