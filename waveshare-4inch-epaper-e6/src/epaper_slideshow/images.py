"""Turning arbitrary image files into frames the panel can display."""

from __future__ import annotations

import os
from pathlib import Path

from PIL import Image, ImageEnhance, ImageOps

IMAGE_EXTENSIONS = (".bmp", ".jpg", ".jpeg", ".png", ".gif", ".webp")

WHITE = (255, 255, 255)

# The only colours the panel can draw, in the driver's palette order. Everything
# else is Floyd-Steinberg dithered out of these six.
PANEL_COLOURS = (
    (0, 0, 0),        # black
    (255, 255, 255),  # white
    (255, 255, 0),    # yellow
    (255, 0, 0),      # red
    (0, 0, 255),      # blue
    (0, 255, 0),      # green
)

# Dithering six saturated inks flattens midtones and washes colour out, so
# photos are pushed a little before the panel gets them. Tuned by eye: enough
# to keep skies blue and skin from going grey, not enough to posterise.
AUTOCONTRAST_CUTOFF = 1
SATURATION_BOOST = 1.4
CONTRAST_BOOST = 1.1


def list_images(folder: Path) -> list[Path]:
    """Every displayable image in `folder`, in filename order."""
    return sorted(
        path
        for path in Path(folder).iterdir()
        if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
    )


def fit_to_panel(source: Path | Image.Image, width: int, height: int) -> Image.Image:
    """Return an RGB image of exactly `width` x `height`, padded with white.

    The panel driver's ``getbuffer`` only accepts its own resolution (or that
    resolution rotated), so every frame has to be sized here first. Landscape
    sources are rotated a quarter turn so they fill the portrait panel instead
    of sitting in a letterboxed strip.
    """
    if isinstance(source, Image.Image):
        image = ImageOps.exif_transpose(source).convert("RGB")
    else:
        # Closed here rather than left to the garbage collector: the web UI
        # renders a thumbnail per photo per page load, and Pillow keeps the
        # file open until the pixels are actually read.
        with Image.open(source) as opened:
            image = ImageOps.exif_transpose(opened).convert("RGB")

    if image.width > image.height:
        image = image.rotate(90, expand=True)

    scale = min(width / image.width, height / image.height)
    size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
    image = image.resize(size, Image.LANCZOS)

    canvas = Image.new("RGB", (width, height), WHITE)
    canvas.paste(image, ((width - image.width) // 2, (height - image.height) // 2))
    return canvas


def enhance_for_epaper(image: Image.Image) -> Image.Image:
    """Pre-compensate a photo for the panel's six-colour dithering."""
    image = ImageOps.autocontrast(image.convert("RGB"), cutoff=AUTOCONTRAST_CUTOFF)
    image = ImageEnhance.Color(image).enhance(SATURATION_BOOST)
    return ImageEnhance.Contrast(image).enhance(CONTRAST_BOOST)


def panel_palette() -> Image.Image:
    """A palette image matching the one the driver quantizes against."""
    palette = Image.new("P", (1, 1))
    flat = [channel for colour in PANEL_COLOURS for channel in colour]
    palette.putpalette(flat + [0, 0, 0] * (256 - len(PANEL_COLOURS)))
    return palette


def quantize_to_panel(image: Image.Image) -> Image.Image:
    """What `image` will actually look like on the panel, as RGB.

    The same Floyd-Steinberg quantization the driver does, so a thumbnail in
    the web UI is an honest preview rather than the original photo.
    """
    return image.convert("RGB").quantize(palette=panel_palette()).convert("RGB")


def prepare_for_panel(
    source: Path | Image.Image, width: int, height: int
) -> Image.Image:
    """A panel-sized, panel-tuned frame - what the driver should be handed."""
    return enhance_for_epaper(fit_to_panel(source, width, height))
