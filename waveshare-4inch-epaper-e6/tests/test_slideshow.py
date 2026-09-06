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
