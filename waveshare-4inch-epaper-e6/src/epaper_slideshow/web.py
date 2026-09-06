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
from PIL import Image, ImageOps, UnidentifiedImageError
from werkzeug.utils import secure_filename

from dataclasses import replace

from epaper_slideshow.adjustments import (
    DITHER_MODES,
    FIT_MODES,
    MAX_ZOOM,
    MIN_ZOOM,
    Adjustments,
)
from epaper_slideshow.images import IMAGE_EXTENSIONS, WHITE, list_images, render
from epaper_slideshow.settings import MAX_INTERVAL, MIN_INTERVAL, Settings, clamp_interval

logger = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 32 * 1024 * 1024
THUMBNAIL_SIZE = (240, 360)

# Uploads are kept at this size on the long edge. Well above the panel's 600,
# so zooming in still has real pixels to work with, and well below a phone
# photo, so a full SD card is not the price of a slideshow.
STORED_LONG_EDGE = 1600

# An upload with few enough colours is a graphic - a poster, a chart, a screen
# grab - where JPEG would fringe the flat edges; anything busier is a
# photograph, where JPEG is far smaller and the dithering hides the artefacts.
GRAPHIC_COLOUR_LIMIT = 256
JPEG_QUALITY = 90


def unique_path(folder: Path, filename: str) -> Path:
    """A path in `folder` named after `filename` that does not exist yet."""
    candidate = folder / filename
    stem, suffix = candidate.stem, candidate.suffix
    counter = 2
    while candidate.exists():
        candidate = folder / f"{stem}-{counter}{suffix}"
        counter += 1
    return candidate


def save_upload(storage, folder: Path) -> Path:
    """Normalise one uploaded file into `folder`, returning where it landed.

    Not converted all the way to a panel frame: cropping and zooming happen
    when the frame is rendered, so the stored copy has to keep more detail than
    the panel shows. What it does do is settle the awkward parts once - EXIF
    rotation applied, transparency flattened onto white, and the long edge
    capped - so nothing downstream has to cope with a 12-megapixel HEIC-sized
    JPEG or an alpha channel.

    Raises ValueError if the upload is not an image we can display; the name is
    not trusted, so the bytes are decoded before anything is kept.
    """
    filename = secure_filename(storage.filename or "")
    if not filename:
        raise ValueError("missing filename")
    if Path(filename).suffix.lower() not in IMAGE_EXTENSIONS:
        raise ValueError(f"unsupported type (want {', '.join(IMAGE_EXTENSIONS)})")

    try:
        with Image.open(io.BytesIO(storage.read())) as opened:
            image = ImageOps.exif_transpose(opened)
            if image.mode in ("RGBA", "LA", "P"):
                image = image.convert("RGBA")
                flat = Image.new("RGB", image.size, WHITE)
                flat.paste(image, mask=image.split()[-1])
                image = flat
            else:
                image = image.convert("RGB")
            image.thumbnail((STORED_LONG_EDGE, STORED_LONG_EDGE), Image.LANCZOS)
    except (UnidentifiedImageError, OSError, ValueError) as error:
        raise ValueError(f"not a readable image: {error}") from error

    lossless = image.getcolors(GRAPHIC_COLOUR_LIMIT) is not None
    suffix, fmt = (".png", "PNG") if lossless else (".jpg", "JPEG")
    destination = unique_path(folder, Path(filename).stem + suffix)
    image.save(destination, fmt, quality=JPEG_QUALITY)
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
            adjusted=slideshow.adjustments.names(),
            next_in=slideshow.seconds_remaining,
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
                path = save_upload(storage, folder)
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
        slideshow.adjustments.discard(path.name)
        logger.info("Deleted %s", path)
        flash(f"Deleted {path.name}.", "ok")
        return redirect(url_for("index"))

    def as_png(image: Image.Image, max_age: int = 0):
        # PNG so formats browsers dislike (BMP, some WebP) still show, and so
        # the dither pattern survives the trip intact.
        buffer = io.BytesIO()
        image.save(buffer, "PNG")
        buffer.seek(0)
        return send_file(buffer, mimetype="image/png", max_age=max_age)

    @app.get("/thumb/<name>")
    def thumbnail(name: str):
        path = resolve_photo(folder, name)
        # The real frame, shrunk - so the grid previews the wall rather than
        # the original photo.
        image = slideshow.frame(path)
        image.thumbnail(THUMBNAIL_SIZE, Image.LANCZOS)
        return as_png(image)

    @app.get("/preview/<name>")
    def preview(name: str):
        """The frame as it would be shown, for the editor's live preview.

        Query parameters override the saved adjustments without saving them,
        so dragging a slider redraws without committing anything. `raw=1`
        frames the photo the same way but skips the toning and dithering,
        which is the "before" half of the editor's comparison.
        """
        path = resolve_photo(folder, name)
        arguments = request.args.to_dict()
        raw = arguments.pop("raw", None)
        adjust = Adjustments.from_mapping(
            arguments, base=slideshow.adjustments.get(path.name)
        )
        if raw:
            adjust = replace(
                adjust,
                autocontrast=False,
                brightness=1.0,
                saturation=1.0,
                contrast=1.0,
                sharpen=0.0,
                dither="source",  # not a real mode: leaves the pixels alone
            )
        return as_png(
            render(path, slideshow.panel.width, slideshow.panel.height, adjust)
        )

    @app.get("/edit/<name>")
    def edit(name: str):
        path = resolve_photo(folder, name)
        # Neighbours in the same order the grid showed, so you can work along a
        # folder without going back to the index between every photo.
        names = [image.name for image in list_images(folder)]
        position = names.index(path.name) if path.name in names else 0
        return render_template(
            "edit.html",
            name=path.name,
            adjust=slideshow.adjustments.get(path.name),
            defaults=Adjustments(),
            customised=path.name in slideshow.adjustments.names(),
            previous=names[position - 1] if len(names) > 1 else None,
            following=names[(position + 1) % len(names)] if len(names) > 1 else None,
            position=position + 1,
            total=len(names),
            current=slideshow.current.name if slideshow.current else None,
            fit_modes=FIT_MODES,
            dither_modes=DITHER_MODES,
            min_zoom=MIN_ZOOM,
            max_zoom=MAX_ZOOM,
            busy=slideshow.busy,
        )

    @app.post("/edit/<name>")
    def save_edit(name: str):
        path = resolve_photo(folder, name)
        form = request.form.to_dict()
        # An unticked checkbox posts nothing at all, so absence means off here
        # rather than "leave as it was".
        form.setdefault("autocontrast", "")
        adjust = Adjustments.from_mapping(form)
        slideshow.adjustments.set(path.name, adjust)
        logger.info("Adjusted %s: %s", path.name, adjust)

        if "show" in request.form:
            slideshow.request(path)
            flash(f"Saved, and showing {path.name}.", "ok")
        else:
            flash(f"Saved settings for {path.name}.", "ok")
        return redirect(url_for("edit", name=path.name))

    @app.post("/reset/<name>")
    def reset_edit(name: str):
        path = resolve_photo(folder, name)
        slideshow.adjustments.discard(path.name)
        flash(f"Reset {path.name} to the defaults.", "ok")
        return redirect(url_for("edit", name=path.name))

    @app.get("/api/status")
    def status():
        remaining = slideshow.seconds_remaining
        return jsonify(
            interval=slideshow.interval,
            shuffle=slideshow.shuffle,
            current=slideshow.current.name if slideshow.current else None,
            busy=slideshow.busy,
            revision=slideshow.revision,
            next_in=round(remaining) if remaining is not None else None,
            photos=[path.name for path in list_images(folder)],
            adjusted=sorted(slideshow.adjustments.names()),
        )

    @app.errorhandler(413)
    def too_large(_error):
        return (
            f"Upload too large; the limit is {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.",
            413,
        )

    return app
