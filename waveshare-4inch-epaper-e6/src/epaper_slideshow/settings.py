"""The slideshow settings the web UI can change, persisted across restarts."""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, fields
from pathlib import Path

logger = logging.getLogger(__name__)

# Below a minute the panel would spend its life refreshing: a six-colour update
# takes the best part of half a minute and every one wears the display.
MIN_INTERVAL = 60.0
MAX_INTERVAL = 24 * 60 * 60.0


@dataclass
class Settings:
    """What the slideshow shows and how fast."""

    interval: float = 600.0
    shuffle: bool = False

    @classmethod
    def load(cls, path: Path) -> "Settings":
        """Read `path`, falling back to the defaults if it is missing or bad."""
        try:
            stored = json.loads(Path(path).read_text())
        except FileNotFoundError:
            return cls()
        except (OSError, ValueError) as error:
            logger.warning("Ignoring unreadable settings %s: %s", path, error)
            return cls()
        known = {f.name: stored[f.name] for f in fields(cls) if f.name in stored}
        try:
            return cls(**known)
        except TypeError as error:
            logger.warning("Ignoring malformed settings %s: %s", path, error)
            return cls()

    def save(self, path: Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2) + "\n")


def clamp_interval(seconds: float) -> float:
    return max(MIN_INTERVAL, min(MAX_INTERVAL, float(seconds)))
