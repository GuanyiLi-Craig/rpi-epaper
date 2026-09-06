"""Photo slideshow for the Waveshare 4inch e-Paper (E) panel."""

from epaper_slideshow.images import (
    IMAGE_EXTENSIONS,
    PANEL_COLOURS,
    fit_to_panel,
    list_images,
    prepare_for_panel,
    quantize_to_panel,
)
from epaper_slideshow.slideshow import Slideshow

__all__ = [
    "IMAGE_EXTENSIONS",
    "PANEL_COLOURS",
    "Slideshow",
    "fit_to_panel",
    "list_images",
    "prepare_for_panel",
    "quantize_to_panel",
]
