"""Turning arbitrary image files into frames the panel can display."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageChops, ImageEnhance, ImageFilter, ImageOps

from epaper_slideshow.adjustments import SOURCE_MODE, Adjustments

IMAGE_EXTENSIONS = (".bmp", ".jpg", ".jpeg", ".png", ".gif", ".webp")

WHITE = (255, 255, 255)

# The only colours the panel can draw, in the driver's palette order. Every
# other colour has to be dithered out of these six. They are the fully
# saturated primaries the driver quantizes against; the real inks are muted,
# which is part of why photos need pushing before they get here.
PANEL_COLOURS = (
    (0, 0, 0),        # black
    (255, 255, 255),  # white
    (255, 255, 0),    # yellow
    (255, 0, 0),      # red
    (0, 0, 255),      # blue
    (0, 255, 0),      # green
)

# Autocontrast throws away this percentage at each end before stretching, so a
# few stray specular highlights cannot stop the rest of the photo opening up.
AUTOCONTRAST_CUTOFF = 1

# Unsharp mask applied before dithering: error diffusion smears fine detail
# into noise, and edges that were crisp beforehand survive it much better.
SHARPEN_RADIUS = 1.2
SHARPEN_THRESHOLD = 2

# How far the ordered dither's threshold matrix pushes a pixel either way. Too
# little and flat areas band; too much and the weave swamps the picture.
ORDERED_STRENGTH = 80
BAYER_SIZE = 8


def list_images(folder: Path) -> list[Path]:
    """Every displayable image in `folder`, in filename order."""
    return sorted(
        path
        for path in Path(folder).iterdir()
        if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
    )


def panel_palette() -> Image.Image:
    """A palette image matching the one the driver quantizes against."""
    palette = Image.new("P", (1, 1))
    flat = [channel for colour in PANEL_COLOURS for channel in colour]
    palette.putpalette(flat + [0, 0, 0] * (256 - len(PANEL_COLOURS)))
    return palette


def _oriented(source: Path | Image.Image, rotate: int | None, portrait: bool):
    """The photo the right way up for the panel, as RGB."""
    if isinstance(source, Image.Image):
        image = ImageOps.exif_transpose(source).convert("RGB")
    else:
        # Closed here rather than left to the garbage collector: the web UI
        # renders a thumbnail per photo per page load, and Pillow keeps the
        # file open until the pixels are actually read.
        with Image.open(source) as opened:
            image = ImageOps.exif_transpose(opened).convert("RGB")

    if rotate is None:
        # Auto: a landscape photo turned a quarter turn fills a portrait panel
        # instead of sitting in a letterboxed strip.
        rotate = 90 if (image.width > image.height) == portrait else 0
    return image.rotate(-rotate, expand=True) if rotate else image


def _frame(image: Image.Image, width: int, height: int, adjust) -> Image.Image:
    """Scale and crop `image` to exactly `width` x `height`.

    `contain` and `cover` differ only in the scale they start from - fit inside
    or fill - and `zoom` multiplies whichever it is. Anything that then falls
    outside the panel is cropped around the focus point, and anything short of
    it is padded with white, so one path covers every combination.
    """
    fit = min if adjust.fit == "contain" else max
    scale = fit(width / image.width, height / image.height) * adjust.zoom
    size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
    image = image.resize(size, Image.LANCZOS)

    canvas = Image.new("RGB", (width, height), WHITE)
    # A negative offset crops that edge away; a positive one pads it.
    canvas.paste(
        image,
        (
            round((width - image.width) * adjust.focus_x),
            round((height - image.height) * adjust.focus_y),
        ),
    )
    return canvas


def _toned(image: Image.Image, adjust) -> Image.Image:
    """Pre-compensate for the panel before anything is thrown away.

    Dithering six saturated inks flattens midtones and drains colour, and a
    reflective panel reads darker than the screen the photo was graded on. The
    order matters: stretch the range first, then push colour, then contrast,
    and sharpen last so the mask works on the tones that will actually print.
    """
    if adjust.autocontrast:
        image = ImageOps.autocontrast(image, cutoff=AUTOCONTRAST_CUTOFF)
    if adjust.brightness != 1.0:
        image = ImageEnhance.Brightness(image).enhance(adjust.brightness)
    if adjust.saturation != 1.0:
        image = ImageEnhance.Color(image).enhance(adjust.saturation)
    if adjust.contrast != 1.0:
        image = ImageEnhance.Contrast(image).enhance(adjust.contrast)
    if adjust.sharpen:
        image = image.filter(
            ImageFilter.UnsharpMask(
                radius=SHARPEN_RADIUS,
                percent=round(adjust.sharpen * 100),
                threshold=SHARPEN_THRESHOLD,
            )
        )
    return image


def _bayer_tile(size: int = BAYER_SIZE) -> Image.Image:
    """A Bayer threshold matrix as an `size` x `size` greyscale tile."""
    matrix = [[0]]
    while len(matrix) < size:
        matrix = [[4 * v for v in row] + [4 * v + 2 for v in row] for row in matrix] + [
            [4 * v + 3 for v in row] + [4 * v + 1 for v in row] for row in matrix
        ]
    levels = len(matrix) ** 2
    tile = Image.new("L", (len(matrix), len(matrix)))
    tile.putdata([round(255 * (v + 0.5) / levels) for row in matrix for v in row])
    return tile


def _ordered_noise(size: tuple[int, int], strength: int) -> Image.Image:
    """The Bayer matrix tiled over `size`, centred on mid-grey."""
    tile = _bayer_tile()
    field = Image.new("L", size)
    for y in range(0, size[1], tile.height):
        for x in range(0, size[0], tile.width):
            field.paste(tile, (x, y))
    return field.point(lambda v: round((v - 128) * strength / 255) + 128)


def dither_to_panel(image: Image.Image, mode: str = "diffusion") -> Image.Image:
    """Reduce `image` to the panel's six inks, as RGB.

    Done here rather than left to the driver so the mode is ours to choose -
    the driver's own quantize step is a no-op on an image already made of
    palette colours, so it passes this through untouched.
    """
    image = image.convert("RGB")
    if mode == SOURCE_MODE:
        return image
    if mode == "diffusion":
        reduced = image.quantize(palette=panel_palette(), dither=Image.Dither.FLOYDSTEINBERG)
    elif mode == "ordered":
        # Nudge each pixel by its position in the Bayer matrix, then take the
        # nearest ink: a regular weave instead of diffusion's wandering grain.
        noise = _ordered_noise(image.size, ORDERED_STRENGTH)
        nudged = ImageChops.add(
            image, Image.merge("RGB", (noise,) * 3), scale=1, offset=-128
        )
        reduced = nudged.quantize(palette=panel_palette(), dither=Image.Dither.NONE)
    else:
        reduced = image.quantize(palette=panel_palette(), dither=Image.Dither.NONE)
    return reduced.convert("RGB")


def render(
    source: Path | Image.Image,
    width: int,
    height: int,
    adjust: Adjustments | None = None,
) -> Image.Image:
    """A finished frame for the panel: `width` x `height`, six colours, RGB.

    The whole pipeline in one place - orient, frame, tone, dither - so the
    panel, the web UI's previews and its thumbnails cannot drift apart.
    """
    adjust = (adjust or Adjustments()).sanitised()
    image = _oriented(source, adjust.rotate, portrait=height >= width)
    image = _toned(_frame(image, width, height, adjust), adjust)
    return dither_to_panel(image, adjust.dither)
