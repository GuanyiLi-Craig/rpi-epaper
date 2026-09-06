"""Per-photo framing and colour settings, and where they are stored.

Six inks cannot flatter every photo with the same treatment: a bright graphic
wants posterising, a hazy landscape wants contrast, a portrait wants cropping
in. So every photo carries its own settings, edited in the web UI and applied
when the frame is rendered.
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path

logger = logging.getLogger(__name__)

FIT_MODES = ("contain", "cover")
DITHER_MODES = ("diffusion", "ordered", "none")
# Not offered in the UI: the editor uses it to render the untouched photo
# as the "before" half of its comparison.
SOURCE_MODE = "source"
ROTATIONS = (0, 90, 180, 270)

MIN_ZOOM, MAX_ZOOM = 1.0, 4.0
MIN_ENHANCE, MAX_ENHANCE = 0.0, 2.5
MAX_SHARPEN = 2.0

# The file the web UI writes, kept beside the photos so it travels with them.
# Dotted, and not an image extension, so it never turns up in the slideshow.
STORE_NAME = ".adjustments.json"


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, float(value)))


@dataclass(frozen=True)
class Adjustments:
    """How one photo should be framed and toned for the panel.

    The defaults are what a photograph generally wants: fitted whole onto the
    panel, colour pushed hard enough to survive dithering, lightly sharpened
    because dithering eats fine detail.
    """

    # Framing.
    rotate: int | None = None  # None: a quarter turn if the photo is landscape
    fit: str = "contain"       # contain: whole photo, padded. cover: fill, crop
    zoom: float = 1.0          # 1.0 is "as fit"; above that crops in further
    focus_x: float = 0.5       # what to keep centred when cropping, 0-1
    focus_y: float = 0.5

    # Tone. See README for why these are not all 1.0.
    autocontrast: bool = True
    brightness: float = 1.0
    saturation: float = 1.4
    contrast: float = 1.1
    sharpen: float = 0.8       # unsharp mask strength; 0 turns it off

    dither: str = "diffusion"

    def sanitised(self) -> "Adjustments":
        """The same settings with every value forced into range.

        Everything here arrives from a form or a hand-edited JSON file, so
        nothing is trusted; an out-of-range value is clamped rather than
        rejected, so one bad field cannot stop a photo being shown.
        """
        rotate = self.rotate
        if rotate is not None:
            rotate = int(rotate) % 360
            if rotate not in ROTATIONS:
                rotate = None
        return replace(
            self,
            rotate=rotate,
            fit=self.fit if self.fit in FIT_MODES else "contain",
            zoom=_clamp(self.zoom, MIN_ZOOM, MAX_ZOOM),
            focus_x=_clamp(self.focus_x, 0.0, 1.0),
            focus_y=_clamp(self.focus_y, 0.0, 1.0),
            autocontrast=bool(self.autocontrast),
            brightness=_clamp(self.brightness, MIN_ENHANCE, MAX_ENHANCE),
            saturation=_clamp(self.saturation, MIN_ENHANCE, MAX_ENHANCE),
            contrast=_clamp(self.contrast, MIN_ENHANCE, MAX_ENHANCE),
            sharpen=_clamp(self.sharpen, 0.0, MAX_SHARPEN),
            dither=self.dither
            if self.dither in DITHER_MODES or self.dither == SOURCE_MODE
            else "diffusion",
        )

    @classmethod
    def from_mapping(cls, values, base: "Adjustments | None" = None) -> "Adjustments":
        """Build from a form or JSON mapping, ignoring anything unrecognised.

        Fields that are absent keep their value from `base`, so a form that
        posts only the sliders it shows does not silently reset the rest.
        """
        known = {f.name: getattr(base or cls(), f.name) for f in fields(cls)}
        for name, raw in values.items():
            if name not in known:
                continue
            try:
                known[name] = _coerce(name, raw)
            except (TypeError, ValueError):
                logger.debug("Ignoring adjustment %s=%r", name, raw)
        return cls(**known).sanitised()

    def as_dict(self) -> dict:
        return asdict(self)


def _coerce(name: str, raw):
    if name == "rotate":
        if raw in (None, "", "auto"):
            return None
        return int(raw)
    if name == "autocontrast":
        if isinstance(raw, str):
            return raw.lower() in ("1", "true", "on", "yes")
        return bool(raw)
    if name in ("fit", "dither"):
        return str(raw)
    return float(raw)


class AdjustmentStore:
    """The adjustments for every photo in one folder, as a single JSON file."""

    def __init__(self, folder: Path) -> None:
        self.path = Path(folder) / STORE_NAME
        self._entries: dict[str, dict] = self._read()

    def _read(self) -> dict[str, dict]:
        try:
            stored = json.loads(self.path.read_text())
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as error:
            logger.warning("Ignoring unreadable %s: %s", self.path, error)
            return {}
        return stored if isinstance(stored, dict) else {}

    def _write(self) -> None:
        # Written whole and renamed over the old file, so a crash mid-save
        # cannot leave every photo's settings truncated.
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self._entries, indent=2, sort_keys=True) + "\n")
        temporary.replace(self.path)

    def get(self, name: str) -> Adjustments:
        """The settings for `name`, or the defaults if it has none."""
        entry = self._entries.get(name)
        return Adjustments.from_mapping(entry) if entry else Adjustments()

    def set(self, name: str, adjustments: Adjustments) -> None:
        self._entries[name] = adjustments.sanitised().as_dict()
        self._write()

    def names(self) -> set:
        """Which photos have settings of their own rather than the defaults."""
        return set(self._entries)

    def discard(self, name: str) -> None:
        """Forget `name`, so a deleted photo does not leave settings behind."""
        if self._entries.pop(name, None) is not None:
            self._write()
