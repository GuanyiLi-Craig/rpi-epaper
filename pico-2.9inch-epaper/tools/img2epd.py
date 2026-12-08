"""Convert an image for the 2.9" panels (128 x 296).

uv run --no-project --with pillow python tools/img2epd.py photo.jpg out.bin [--preview out.png] [--colors 3|4]
    [--landscape] [--pad] [--no-dither] [--rotate DEG] [--blur R] [--crop X,Y,W,H]

--colors 3   black/white/red panel (epd2in9b, default): black plane then red plane, 1 bit per pixel, 9472 bytes
--colors 4   black/white/yellow/red panel (epd2in9g): 2 bits per pixel in framebuf GS2_HMSB order, 9472 bytes
--landscape  lay the image out 296 wide x 128 tall (view the panel turned sideways)
--pad        letterbox with white instead of cropping to fill
--no-dither  snap each pixel to the nearest colour: crisp edges for flat posters and text
--blur       soften before scaling; ~0.6 removes an old dither pattern from the source
--crop       use only this region of the source (pixels from its top-left), e.g. to frame the subject
--fade F     fade the out-of-focus background toward white by F (0..1); for photos of a sharp subject on a soft
             background, which otherwise dithers into busy speckle
--atkinson   Atkinson dithering (spreads only 3/4 of the error): flatter, cleaner areas, less noise than the
             default Floyd-Steinberg
"""
import argparse

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

W, H = 128, 296
WHITE, BLACK, RED = (255, 255, 255), (0, 0, 0), (200, 20, 20)
YELLOW = (255, 200, 0)  # the 4-colour panel's yellow is a deep golden yellow

# Palette order = the colour number each packer expects. 3 colours: index 0 white, 1 black, 2 red (see pack3).
# 4 colours: the 2-bit codes epd2in9g uses: 0 black, 1 white, 2 yellow, 3 red.
PALETTES = {3: (WHITE, BLACK, RED), 4: (BLACK, WHITE, YELLOW, RED)}


def _palette_image(colors):
    # Repeat the palette over all 256 entries, so whatever index quantize picks, index % n is the colour.
    pal = PALETTES[colors]
    img = Image.new("P", (1, 1))
    img.putpalette([v for i in range(256) for v in pal[i % len(pal)]])
    return img


def _nearest(r, g, b, colors):
    # nearest-colour would turn mid-grey into red, so pick red/yellow by hue, the rest by brightness
    if colors == 4 and r - b > 80 and g - b > 60 and g > r * 0.55:
        return 2
    if r - max(g, b) > 60 and r > 100:
        return 2 if colors == 3 else 3
    dark = (r * 3 + g * 6 + b) < 1280
    if colors == 3:
        return 1 if dark else 0
    return 0 if dark else 1


def focus_mask(img):
    """White where the picture has sharp detail (the subject), black over soft background; same size as img."""
    small = (max(1, img.width // 4), max(1, img.height // 4))
    e = img.convert("L").filter(ImageFilter.FIND_EDGES)
    ImageDraw.Draw(e).rectangle((0, 0, e.width - 1, e.height - 1), outline=0, width=3)  # the frame is not detail
    e = e.filter(ImageFilter.GaussianBlur(2)).resize(small, Image.BOX)
    e = ImageOps.autocontrast(e, cutoff=2).point(lambda v: min(255, max(0, (v - 15) * 4)))
    e = e.filter(ImageFilter.MaxFilter(21)).filter(ImageFilter.MinFilter(13))  # fill smooth patches inside the subject
    return e.filter(ImageFilter.GaussianBlur(3)).resize(img.size, Image.BILINEAR)


def atkinson(img, colors):
    """Atkinson error diffusion to the panel palette; returns a "P" image like quantize() does."""
    pal = PALETTES[colors]
    w, h = img.size
    b = img.tobytes()
    px = [[b[i], b[i + 1], b[i + 2]] for i in range(0, len(b), 3)]
    out = bytearray(w * h)
    for y in range(h):
        for x in range(w):
            p = px[y * w + x]
            k = min(range(len(pal)), key=lambda i: 2 * (p[0] - pal[i][0]) ** 2 + 4 * (p[1] - pal[i][1]) ** 2
                    + 3 * (p[2] - pal[i][2]) ** 2)
            out[y * w + x] = k
            er, eg, eb = ((p[c] - pal[k][c]) / 8 for c in range(3))
            for dx, dy in ((1, 0), (2, 0), (-1, 1), (0, 1), (1, 1), (0, 2)):
                xx, yy = x + dx, y + dy
                if 0 <= xx < w and yy < h:
                    q = px[yy * w + xx]
                    q[0] += er
                    q[1] += eg
                    q[2] += eb
    q = Image.new("P", (w, h))
    q.putpalette(_palette_image(colors).getpalette())
    q.frombytes(bytes(out))
    return q


def convert(src, rotate=0, landscape=False, pad=False, dither=True, blur=0.0,
            contrast=1.2, saturation=1.4, colors=3, crop=None, fade=0.0, use_atkinson=False):
    img = Image.open(src).convert("RGB")
    if crop:
        x, y, w, h = crop
        img = img.crop((x, y, x + w, y + h))
    if rotate:
        img = img.rotate(rotate, expand=True)
    if fade:
        bg = Image.blend(img, Image.new("RGB", img.size, WHITE), fade)
        img = Image.composite(img, bg, focus_mask(img))
    tw, th = (H, W) if landscape else (W, H)
    if blur:
        img = img.filter(ImageFilter.GaussianBlur(blur * img.width / tw / 2))
    img = ImageOps.autocontrast(img, cutoff=1)  # paper tint -> white, ink -> black
    if pad:
        img = ImageOps.pad(img, (tw, th), Image.LANCZOS, color=WHITE)
    else:
        img = ImageOps.fit(img, (tw, th), Image.LANCZOS)
    img = ImageEnhance.Contrast(img).enhance(contrast)
    img = ImageEnhance.Color(img).enhance(saturation)
    pal = _palette_image(colors)
    if dither and use_atkinson:
        q = atkinson(img, colors)
    elif dither:
        q = img.quantize(palette=pal, dither=Image.FLOYDSTEINBERG)
    else:
        q = Image.new("P", img.size)
        q.putpalette(pal.getpalette())
        px = img.tobytes()
        q.frombytes(bytes(_nearest(r, g, b, colors) for r, g, b in zip(px[0::3], px[1::3], px[2::3])))
    if landscape:
        q = q.rotate(-90, expand=True)  # top of the picture ends up on the panel's right edge
    return q


def pack3(q):
    black = bytearray(W * H // 8)
    red = bytearray(W * H // 8)
    px = q.load()
    for y in range(H):
        for x in range(W):
            i, bit = (y * W + x) >> 3, 0x80 >> (x & 7)
            c = px[x, y] % 3
            if c != 1:
                black[i] |= bit  # black plane: 1 = not black
            if c == 2:
                red[i] |= bit  # red plane: 1 = red
    return bytes(black) + bytes(red)


def pack4(q):
    out = bytearray(W * H // 4)
    px = q.load()
    for y in range(H):
        for x in range(W):
            out[(y * W + x) >> 2] |= (px[x, y] % 4) << ((x & 3) * 2)  # GS2_HMSB: first pixel in the low bits
    return bytes(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("out")
    ap.add_argument("--preview")
    ap.add_argument("--rotate", type=int, default=0)
    ap.add_argument("--landscape", action="store_true")
    ap.add_argument("--pad", action="store_true")
    ap.add_argument("--no-dither", dest="dither", action="store_false")
    ap.add_argument("--blur", type=float, default=0.0)
    ap.add_argument("--colors", type=int, choices=(3, 4), default=3)
    ap.add_argument("--crop", type=lambda s: tuple(int(v) for v in s.split(",")))
    ap.add_argument("--fade", type=float, default=0.0)
    ap.add_argument("--atkinson", action="store_true")
    a = ap.parse_args()
    q = convert(a.src, a.rotate, a.landscape, a.pad, a.dither, a.blur, colors=a.colors, crop=a.crop,
                fade=a.fade, use_atkinson=a.atkinson)
    open(a.out, "wb").write(pack4(q) if a.colors == 4 else pack3(q))
    if a.preview:
        p = q.convert("RGB")
        if a.landscape:
            p = p.rotate(90, expand=True)
        p.resize((p.width * 3, p.height * 3), Image.NEAREST).save(a.preview)


if __name__ == "__main__":
    main()
