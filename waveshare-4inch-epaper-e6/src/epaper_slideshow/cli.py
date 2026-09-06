"""Command line entry points: `epd-slideshow` and `epd-web`."""

from __future__ import annotations

import argparse
import logging
import socket
import threading
from pathlib import Path

from epaper_slideshow.settings import Settings, clamp_interval
from epaper_slideshow.slideshow import Slideshow

_REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PHOTO_DIR = _REPO_ROOT / "photos"
DEFAULT_SETTINGS = _REPO_ROOT / "slideshow-settings.json"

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


def build_web_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="epd-web",
        description=(
            "Run the slideshow and a web UI for uploading photos and "
            "changing how long each one is shown."
        ),
    )
    parser.add_argument(
        "--dir",
        type=Path,
        default=DEFAULT_PHOTO_DIR,
        help="folder of images to cycle through (default: %(default)s)",
    )
    parser.add_argument(
        "--host",
        default="0.0.0.0",
        help="address to listen on; 127.0.0.1 for this Pi only (default: %(default)s)",
    )
    parser.add_argument("--port", type=int, default=8080, help="(default: %(default)s)")
    parser.add_argument(
        "--settings",
        type=Path,
        default=DEFAULT_SETTINGS,
        help="where the interval and shuffle flag are saved (default: %(default)s)",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=None,
        metavar="SECONDS",
        help="starting interval, used only when there are no saved settings",
    )
    parser.add_argument(
        "--preview",
        type=Path,
        default=None,
        metavar="PNG",
        help="write frames to this file instead of the panel, for development",
    )
    parser.add_argument(
        "--verbose", action="store_true", help="log the driver's debug output too"
    )
    return parser


def lan_address() -> str:
    """This machine's address on the local network, for the startup log.

    Nothing is sent: connecting a UDP socket only asks the routing table which
    interface would be used to reach the outside world.
    """
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))  # TEST-NET-1, never actually routed
            return probe.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def web_main(argv: list[str] | None = None) -> int:
    args = build_web_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )

    folder = args.dir.expanduser().resolve()
    if not folder.is_dir():
        logger.error("Not a folder: %s", folder)
        return 1

    settings_path = args.settings.expanduser()
    settings = Settings.load(settings_path)
    if args.interval is not None and not settings_path.exists():
        settings.interval = args.interval
    settings.interval = clamp_interval(settings.interval)

    if args.preview:
        from epaper_slideshow.panel import PreviewPanel

        panel = PreviewPanel(args.preview.expanduser())
    else:
        from epaper_slideshow.panel import EPaperPanel

        panel = EPaperPanel()

    slideshow = Slideshow(
        panel, folder, interval=settings.interval, shuffle=settings.shuffle
    )
    # A daemon thread: the panel holds its last image with no power, so there is
    # nothing to tidy up when the server is stopped.
    threading.Thread(target=slideshow.run_forever, daemon=True).start()

    from epaper_slideshow.web import create_app

    app = create_app(slideshow, settings_path)
    if args.host in ("0.0.0.0", "::"):
        # Listening everywhere, so print an address someone can actually type
        # into a phone on the same network rather than 0.0.0.0.
        logger.info(
            "Web UI on http://%s:%s (or http://%s.local:%s)",
            lan_address(),
            args.port,
            # Bare hostname: some systems already report it as "name.local".
            socket.gethostname().split(".")[0],
            args.port,
        )
    else:
        logger.info("Web UI on http://%s:%s", args.host, args.port)
    try:
        app.run(host=args.host, port=args.port, threaded=True)
    except KeyboardInterrupt:
        logger.info("Stopping")
    finally:
        panel.close()
    return 0
