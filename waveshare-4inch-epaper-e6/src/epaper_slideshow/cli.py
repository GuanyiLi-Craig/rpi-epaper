"""Command line entry point: `epd-slideshow`."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from epaper_slideshow.slideshow import Slideshow

DEFAULT_PHOTO_DIR = Path(__file__).resolve().parents[2] / "photos"

logger = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="epd-slideshow",
        description="Show the images in a folder on the 4inch e-Paper (E) panel.",
    )
    parser.add_argument(
        "--dir",
        type=Path,
        default=DEFAULT_PHOTO_DIR,
        help="folder of images to cycle through (default: %(default)s)",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=600.0,
        metavar="SECONDS",
        help="time between refreshes (default: %(default)s)",
    )
    parser.add_argument(
        "--shuffle", action="store_true", help="random order instead of filename order"
    )
    parser.add_argument(
        "--once", action="store_true", help="show each image once, then exit"
    )
    parser.add_argument(
        "--clear-on-exit", action="store_true", help="blank the panel when stopping"
    )
    parser.add_argument(
        "--verbose", action="store_true", help="log the driver's debug output too"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )

    folder = args.dir.expanduser().resolve()
    if not folder.is_dir():
        logger.error("Not a folder: %s", folder)
        return 1

    from epaper_slideshow.panel import EPaperPanel

    panel = EPaperPanel()
    slideshow = Slideshow(
        panel, folder, interval=args.interval, shuffle=args.shuffle
    )

    try:
        if args.once:
            slideshow.run_once()
        else:
            slideshow.run_forever()
    except KeyboardInterrupt:
        logger.info("Stopping")
    finally:
        if args.clear_on_exit:
            panel.clear()
        panel.close()
    return 0
