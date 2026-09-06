"""The slideshow loop."""

from __future__ import annotations

import logging
import random
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING

from epaper_slideshow.adjustments import AdjustmentStore
from epaper_slideshow.images import list_images, render

if TYPE_CHECKING:  # only for the annotation; PIL is not needed to import this
    from PIL import Image

logger = logging.getLogger(__name__)


class Slideshow:
    """Cycle the images in a folder on the panel, one per interval."""

    def __init__(
        self,
        panel,
        folder: Path,
        interval: float = 600.0,
        shuffle: bool = False,
        sleep=None,
    ) -> None:
        self.panel = panel
        self.folder = Path(folder)
        # Shared with the web UI, which edits the entries this reads.
        self.adjustments = AdjustmentStore(self.folder)
        self.interval = interval
        self.shuffle = shuffle
        self.current: Path | None = None
        # A refresh takes the best part of a minute, so the web UI disables its
        # controls while one is running; `revision` lets it tell a finished
        # refresh from one that has not started yet.
        self.busy = False
        self.revision = 0
        # When the current wait is due to end, so the web UI can count down to
        # the next photo. None whenever nothing is waiting.
        self.waiting_until: float | None = None
        self._pending: Path | None = None
        self._wake = threading.Event()
        self._sleep = sleep if sleep is not None else self._wait

    def _wait(self, seconds: float) -> None:
        """Sleep, but return early once `skip` is called.

        The web UI changes the interval and jumps to the next photo while a
        wait is already running; without this a change made a minute into a
        ten-minute wait would not be seen for another nine.
        """
        self.waiting_until = time.monotonic() + seconds
        try:
            if self._wake.wait(seconds):
                self._wake.clear()
        finally:
            self.waiting_until = None

    @property
    def seconds_remaining(self) -> float | None:
        """How long until the next photo, or None if nothing is waiting."""
        due = self.waiting_until
        return max(0.0, due - time.monotonic()) if due is not None else None

    def skip(self) -> None:
        """Cut the current wait short, so the next image is shown now."""
        self._wake.set()

    def request(self, path: Path) -> None:
        """Show `path` next, ahead of whatever the order would have chosen."""
        self._pending = Path(path)
        self.skip()

    def _take_pending(self) -> Path | None:
        """The requested photo, if there is one, clearing the request."""
        pending, self._pending = self._pending, None
        return pending

    def frame(self, path: Path) -> "Image.Image":
        """The finished panel image for `path`, with its own adjustments."""
        return render(
            path,
            self.panel.width,
            self.panel.height,
            self.adjustments.get(Path(path).name),
        )

    def show(self, path: Path) -> None:
        logger.info("Displaying %s", path)
        self.busy = True
        try:
            self.panel.show(self.frame(path))
            self.current = path
        finally:
            self.busy = False
            self.revision += 1

    def _display(self, path: Path) -> bool:
        """Show `path`, logging and swallowing anything unreadable."""
        try:
            self.show(path)
        except (OSError, ValueError) as error:
            logger.error("Skipping %s: %s", path, error)
            return False
        return True

    def _hold(self) -> None:
        """Wait out the interval, letting a photo picked in the web UI jump the
        queue. The normal order resumes from where it left off afterwards."""
        self._sleep(self.interval)
        while True:
            requested = self._take_pending()
            if requested is None:
                return
            if self._display(requested):
                self._sleep(self.interval)

    def run_once(self) -> int:
        """Show every image in the folder once. Returns the number displayed."""
        # The folder is re-read on every pass so images can be added or removed
        # while the slideshow is running.
        images = list_images(self.folder)
        if not images:
            logger.warning("No images in %s, waiting %.0fs", self.folder, self.interval)
            self.current = None
            self._sleep(self.interval)
            return 0
        if self.shuffle:
            random.shuffle(images)

        shown = 0
        for position, path in enumerate(images):
            if not self._display(self._take_pending() or path):
                continue
            shown += 1
            if position < len(images) - 1:
                self._hold()
        return shown

    def run_forever(self) -> None:
        while True:
            shown = self.run_once()
            if shown:
                self._hold()
