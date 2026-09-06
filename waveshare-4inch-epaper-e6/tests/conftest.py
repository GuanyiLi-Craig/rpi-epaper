from __future__ import annotations

import pytest
from PIL import Image


class FakePanel:
    """Stand-in for the e-Paper hardware, recording what it was asked to show."""

    width = 400
    height = 600

    def __init__(self) -> None:
        self.shown: list[Image.Image] = []
        self.cleared = 0
        self.closed = 0

    def show(self, image: Image.Image) -> None:
        assert image.size == (self.width, self.height), "driver rejects other sizes"
        assert image.mode == "RGB"
        self.shown.append(image)

    def clear(self) -> None:
        self.cleared += 1

    def close(self) -> None:
        self.closed += 1


@pytest.fixture
def panel() -> FakePanel:
    return FakePanel()


def make_photo(size):
    """Something with the colour range and detail of an actual photograph.

    Flat colours are already panel colours, so they hide framing and tone
    effects entirely - useless for testing either.
    """
    width, height = size
    return Image.merge(
        "RGB",
        [
            Image.linear_gradient("L").resize(size),
            Image.radial_gradient("L").resize(size),
            Image.linear_gradient("L").rotate(90, expand=True).resize(size),
        ],
    )


@pytest.fixture
def photos(tmp_path):
    """A folder with a portrait, a landscape and a non-image file."""
    folder = tmp_path / "photos"
    folder.mkdir()
    Image.new("RGB", (300, 900), "red").save(folder / "a_portrait.png")
    Image.new("RGB", (1200, 800), "blue").save(folder / "b_landscape.jpg")
    (folder / "notes.txt").write_text("not an image")
    return folder


@pytest.fixture
def photograph(photos):
    """A real-looking photo added to the `photos` folder, and its name."""
    make_photo((1200, 800)).save(photos / "c_photo.jpg", quality=95)
    return "c_photo.jpg"
