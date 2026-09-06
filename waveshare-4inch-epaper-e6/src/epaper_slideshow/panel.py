"""Thin wrapper around the Waveshare 4inch e-Paper (E) driver."""

from __future__ import annotations

import logging

from PIL import Image

logger = logging.getLogger(__name__)


class EPaperPanel:
    """The physical panel.

    The driver is imported lazily so the rest of the package stays usable on a
    development machine, where spidev and gpiozero are not installed.
    """

    def __init__(self) -> None:
        from waveshare_epd import epd4in0e

        self._module = epd4in0e
        self._epd = epd4in0e.EPD()

    @property
    def width(self) -> int:
        return self._epd.width

    @property
    def height(self) -> int:
        return self._epd.height

    def show(self, image: Image.Image) -> None:
        """Draw a correctly sized frame, then put the panel back to sleep.

        e-Paper holds its image with no power, so the panel is woken only for
        the refresh itself - leaving it awake between refreshes wastes power
        and shortens the panel's life.
        """
        self._epd.init()
        self._epd.display(self._epd.getbuffer(image))
        self._epd.sleep()

    def clear(self) -> None:
        self._epd.init()
        self._epd.Clear()
        self._epd.sleep()

    def close(self) -> None:
        """Release the GPIO pins. Safe to call after `show` or `clear`."""
        try:
            self._module.epdconfig.module_exit(cleanup=True)
        except Exception as error:  # already asleep: SPI is closed, pins may be too
            logger.debug("panel cleanup: %s", error)
