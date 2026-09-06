"""A small web UI for uploading photos and retiming the slideshow."""

from __future__ import annotations

import io
import logging
import os
from pathlib import Path

from flask import (
    Flask,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from PIL import Image, UnidentifiedImageError
from werkzeug.utils import secure_filename

from epaper_slideshow.images import (
    IMAGE_EXTENSIONS,
    list_images,
    prepare_for_panel,
    quantize_to_panel,
)
from epaper_slideshow.settings import MAX_INTERVAL, MIN_INTERVAL, Settings, clamp_interval

logger = logging.getLogger(__name__)

# Enough for a phone photo; the panel is 400x600, so anything larger is only
# going to be thrown away by the scaler anyway.
MAX_UPLOAD_BYTES = 32 * 1024 * 1024
THUMBNAIL_SIZE = (240, 360)


def unique_path(folder: Path, filename: str) -> Path:
    """A path in `folder` named after `filename` that does not exist yet."""
    candidate = folder / filename
    stem, suffix = candidate.stem, candidate.suffix
    counter = 2
    while candidate.exists():
        candidate = folder / f"{stem}-{counter}{suffix}"
        counter += 1
    return candidate


def save_upload(storage, folder: Path, width: int, height: int) -> Path:
    """Convert one uploaded file for the panel and save it, returning the path.

    Whatever comes off the wire - a 12-megapixel landscape JPEG, a stray BMP -
    is turned into the one thing the panel can use: an upright `width` x
    `height` PNG, tuned for six-colour dithering. Storing it that way means the
    Pi is not rescaling megabytes every ten minutes, the SD card is not filling
    up with originals, and what the browser lists is what the panel will show.

    Raises ValueError if the upload is not an image we can display - the name
    alone is not trusted, so the bytes are decoded before anything is kept.
    """
    filename = secure_filename(storage.filename or "")
    if not filename:
        raise ValueError("missing filename")
    if Path(filename).suffix.lower() not in IMAGE_EXTENSIONS:
        raise ValueError(f"unsupported type (want {', '.join(IMAGE_EXTENSIONS)})")

    try:
        frame = prepare_for_panel(Image.open(io.BytesIO(storage.read())), width, height)
    except (UnidentifiedImageError, OSError, ValueError) as error:
        raise ValueError(f"not a readable image: {error}") from error

    # PNG, so the conversion is lossless and the panel-ready pixels stay put.
    destination = unique_path(folder, Path(filename).stem + ".png")
    frame.save(destination, "PNG")
    return destination


def resolve_photo(folder: Path, name: str) -> Path:
    """The photo called `name` in `folder`, or a 404.

    `name` comes off the wire, so it is stripped back to a bare filename -
    a traversal like `../../etc/passwd` can only ever name a file in `folder`.
    """
    candidate = folder / Path(name).name
    if not candidate.is_file() or candidate.suffix.lower() not in IMAGE_EXTENSIONS:
        abort(404)
    return candidate


def create_app(slideshow, settings_path: Path) -> Flask:
    """A Flask app driving `slideshow`, saving changes to `settings_path`."""
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES
    # Only used to sign the flash-message cookie; regenerated every start.
    app.secret_key = os.urandom(32)

    folder = Path(slideshow.folder)
    settings_path = Path(settings_path)

    def save_settings() -> None:
        Settings(interval=slideshow.interval, shuffle=slideshow.shuffle).save(
            settings_path
        )

    @app.get("/")
    def index():
        return render_template(
            "index.html",
            photos=[path.name for path in list_images(folder)],
            interval=int(slideshow.interval),
            shuffle=slideshow.shuffle,
            current=slideshow.current.name if slideshow.current else None,
            busy=slideshow.busy,
            folder=folder,
            min_interval=int(MIN_INTERVAL),
            max_interval=int(MAX_INTERVAL),
        )

    @app.post("/upload")
    def upload():
        uploads = [f for f in request.files.getlist("photos") if f and f.filename]
        if not uploads:
            flash("Nothing to upload.", "error")
            return redirect(url_for("index"))

        saved = 0
        for storage in uploads:
            try:
                path = save_upload(
                    storage, folder, slideshow.panel.width, slideshow.panel.height
                )
            except ValueError as error:
                flash(f"{storage.filename}: {error}", "error")
                continue
            logger.info("Uploaded %s", path)
            saved += 1

        if saved:
            flash(f"Added {saved} photo{'s' if saved > 1 else ''}.", "ok")
            # An empty folder leaves the loop sleeping out a whole interval, so
            # the very first upload would otherwise sit there for ten minutes.
            if slideshow.current is None:
                slideshow.skip()
        return redirect(url_for("index"))

    @app.post("/settings")
    def update_settings():
        try:
            interval = clamp_interval(request.form["interval"])
        except (KeyError, ValueError):
            flash("Interval must be a number of seconds.", "error")
            return redirect(url_for("index"))

        slideshow.interval = interval
        slideshow.shuffle = "shuffle" in request.form
        save_settings()
        # The loop is most likely already waiting; let it pick the change up now.
        slideshow.skip()
        flash(f"Showing each photo for {int(interval)}s.", "ok")
        return redirect(url_for("index"))

    @app.post("/next")
    def next_photo():
        slideshow.skip()
        flash("Moving to the next photo.", "ok")
        return redirect(url_for("index"))

    @app.post("/display/<name>")
    def display(name: str):
        path = resolve_photo(folder, name)
        slideshow.request(path)
        flash(f"Showing {path.name}.", "ok")
        return redirect(url_for("index"))

    @app.post("/delete/<name>")
    def delete(name: str):
        path = resolve_photo(folder, name)
        path.unlink()
        logger.info("Deleted %s", path)
        flash(f"Deleted {path.name}.", "ok")
        return redirect(url_for("index"))

    @app.get("/thumb/<name>")
    def thumbnail(name: str):
        path = resolve_photo(folder, name)
        # Dithered down to the panel's six inks first, so the grid is a preview
        # of the wall rather than of the original photo.
        image = quantize_to_panel(
            prepare_for_panel(path, slideshow.panel.width, slideshow.panel.height)
        )
        image.thumbnail(THUMBNAIL_SIZE, Image.LANCZOS)
        # Rendered as PNG so formats browsers dislike (BMP, some WebP) still show.
        buffer = io.BytesIO()
        image.save(buffer, "PNG")
        buffer.seek(0)
        # Uploads are never overwritten - a clashing name gets a suffix - so a
        # thumbnail can be cached against its filename.
        return send_file(buffer, mimetype="image/png", max_age=3600)

    @app.get("/api/status")
    def status():
        return jsonify(
            interval=slideshow.interval,
            shuffle=slideshow.shuffle,
            current=slideshow.current.name if slideshow.current else None,
            busy=slideshow.busy,
            revision=slideshow.revision,
            photos=[path.name for path in list_images(folder)],
        )

    @app.errorhandler(413)
    def too_large(_error):
        return (
            f"Upload too large; the limit is {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.",
            413,
        )

    return app
