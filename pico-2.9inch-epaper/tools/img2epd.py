"""Convert an image to the 2.9" black/white/red panel format (128 x 296, two 1-bit planes).

uv run --no-project --with pillow python tools/img2epd.py photo.jpg out.bin [--preview out.png]
    [--landscape] [--pad] [--no-dither] [--rotate DEG] [--blur R]

--landscape  lay the image out 296 wide x 128 tall (view the panel turned sideways)
--pad        letterbox with white instead of cropping to fill
--no-dither  snap each pixel to the nearest colour: crisp edges for flat posters and text
--blur       soften before scaling; ~0.6 removes an old dither pattern from the source
"""
import argparse

from PIL import Image, ImageEnhance, ImageFilter, ImageOps

W, H = 128, 296
WHITE, BLACK, RED = (255, 255, 255), (0, 0, 0), (200, 20, 20)


def convert(src, rotate=0, landscape=False, pad=False, dither=True, blur=0.0,
            contrast=1.2, saturation=1.4):
    img = Image.open(src).convert("RGB")
    if rotate:
        img = img.rotate(rotate, expand=True)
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
    pal = Image.new("P", (1, 1))
    pal.putpalette(list(WHITE + BLACK + RED) + [0] * (256 - 3) * 3)
    if dither:
        q = img.quantize(palette=pal, dither=Image.FLOYDSTEINBERG)
    else:
        # nearest-colour would turn mid-grey into red, so pick red by hue, the rest by brightness
        q = Image.new("P", img.size)
        q.putpalette(pal.getpalette())
        px = img.tobytes()
        q.frombytes(bytes(2 if r - max(g, b) > 60 and r > 100 else (1 if (r * 3 + g * 6 + b) < 1280 else 0)
                          for r, g, b in zip(px[0::3], px[1::3], px[2::3])))
    if landscape:
        q = q.rotate(-90, expand=True)  # top of the picture ends up on the panel's right edge
    return q


def pack(q):
    black = bytearray(W * H // 8)
    red = bytearray(W * H // 8)
    px = q.load()
    for y in range(H):
        for x in range(W):
            i, bit = (y * W + x) >> 3, 0x80 >> (x & 7)
            c = px[x, y]
            if c != 1:
                black[i] |= bit  # black plane: 1 = not black
            if c == 2:
                red[i] |= bit  # red plane: 1 = red
    return bytes(black) + bytes(red)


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
    a = ap.parse_args()
    q = convert(a.src, a.rotate, a.landscape, a.pad, a.dither, a.blur)
    open(a.out, "wb").write(pack(q))
    if a.preview:
        p = q.convert("RGB")
        if a.landscape:
            p = p.rotate(90, expand=True)
        p.resize((p.width * 3, p.height * 3), Image.NEAREST).save(a.preview)


if __name__ == "__main__":
    main()
