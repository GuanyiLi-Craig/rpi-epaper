"""The slideshow loop."""

from __future__ import annotations

import logging
import random
import time
from pathlib import Path

from epaper_slideshow.images import fit_to_panel, list_images

logger = logging.getLogger(__name__)


class Slideshow:
    """Cycle the images in a folder on the panel, one per interval."""

    def __init__(
        self,
        panel,
        folder: Path,
        interval: float = 600.0,
        shuffle: bool = False,
        sleep=time.sleep,
    ) -> None:
        self.panel = panel
        self.folder = Path(folder)
        self.interval = interval
        self.shuffle = shuffle
        self._sleep = sleep

    def show(self, path: Path) -> None:
        logger.info("Displaying %s", path)
        self.panel.show(fit_to_panel(path, self.panel.width, self.panel.height))

    def run_once(self) -> int:
        """Show every image in the folder once. Returns the number displayed."""
        # The folder is re-read on every pass so images can be added or removed
        # while the slideshow is running.
        images = list_images(self.folder)
        if not images:
            logger.warning("No images in %s, waiting %.0fs", self.folder, self.interval)
            self._sleep(self.interval)
            return 0
        if self.shuffle:
            random.shuffle(images)

        shown = 0
        for position, path in enumerate(images):
            try:
                self.show(path)
            except (OSError, ValueError) as error:
                logger.error("Skipping %s: %s", path, error)
                continue
            shown += 1
            if position < len(images) - 1:
                self._sleep(self.interval)
        return shown

    def run_forever(self) -> None:
        while True:
            shown = self.run_once()
            if shown:
                self._sleep(self.interval)
