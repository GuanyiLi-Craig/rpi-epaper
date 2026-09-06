"""Turning arbitrary image files into frames the panel can display."""

from __future__ import annotations

import os
from pathlib import Path

from PIL import Image, ImageOps

IMAGE_EXTENSIONS = (".bmp", ".jpg", ".jpeg", ".png", ".gif", ".webp")

WHITE = (255, 255, 255)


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
    image = source if isinstance(source, Image.Image) else Image.open(source)
    image = ImageOps.exif_transpose(image).convert("RGB")

    if image.width > image.height:
        image = image.rotate(90, expand=True)

    scale = min(width / image.width, height / image.height)
    size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
    image = image.resize(size, Image.LANCZOS)

    canvas = Image.new("RGB", (width, height), WHITE)
    canvas.paste(image, ((width - image.width) // 2, (height - image.height) // 2))
    return canvas
