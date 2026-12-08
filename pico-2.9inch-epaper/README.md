# 2.9" e-paper on a Raspberry Pi Pico W (MicroPython)

Drives 128 × 296 e-paper panels from a Pico W: a 3-colour black/white/red driver and a 4-colour
black/white/yellow/red driver, both working on the blue driver board.

## Layout

| Path | Runs on | What |
|---|---|---|
| `pico/epd2in9b.py` | Pico | 3-colour driver (SSD1680, also UC8151) |
| `pico/epd2in9g.py` | Pico | 4-colour driver (DKE DEPG0290RYF61, JD79661 family) |
| `pico/main.py` | Pico | runs at power-up: draws a demo screen with the 3-colour driver |
| `images/*.bin` | Pico | pre-converted images for `epd.load()`: 3-colour, and `*_4c.bin` for the 4-colour panel |
| `tools/pyb.py` | Mac | raw-REPL client: `exec`, `run`, `put`, `get` (no mpremote needed) |
| `tools/img2epd.py` | Mac | converts any image to a 3- or 4-colour `.bin` |
| `tools/test_4color.py` | Pico (via `pyb.py run`) | 4-colour test card |
| `tools/diagnose.py` | Pico (via `pyb.py run`) | checks whether SPI commands reach the panel at all |
| `tools/cam.sh`, `tools/snap.swift` | Mac | photographs the panel with a webcam: averaged, cropped, straightened, enlarged |

`pico_backup/` (git-ignored, holds Wi-Fi credentials) is a copy of the files that were on the Pico before this project.

## Wiring: blue "墨水屏驱动板" driver board (working)

| Board pin | Pico GPIO | Pico physical pin |
|---|---|---|
| GND | GND | 38 |
| 3V3 | 3V3(OUT) | 36 |
| SCK | GP10 (SPI1 SCK) | 14 |
| SDA | GP11 (SPI1 TX) | 15 |
| RST | GP12 | 16 |
| DC | GP8 | 11 |
| CS1 | GP9 | 12 |
| BUSY | GP13 | 17 |
| CS2 | — | not connected (single-chip panels) |

The board's 3Ω / 0.47Ω booster switch: both settings worked with the SSD1680 panels.

## Wiring: black GYS 24-pin driver board (under test)

| Board pin | Pico GPIO | Pico physical pin |
|---|---|---|
| VCI | 3V3(OUT) | 36 |
| GND | GND | 38 (or 13) |
| SCK | GP10 (SPI1 SCK) | 14 |
| SDI | GP11 (SPI1 TX) | 15 |
| CS | GP9 | 12 |
| D/C | GP8 | 11 |
| RES | GP12 | 16 |
| BUSY | GP13 | 17 |
| BS | GP14 (driven low = 4-wire SPI) | 19 |

Leave SCL, SDA, SDO, F_CS, P17, P20 and P21 unconnected.

- The H1 header is 2 × 8. In each column the two labels share one position: the outer pin (row nearer the labels)
  is the top label (SCL, SDI, CS, RES, BS, P21, P17, VCI) and the inner pin is the bottom label
  (SDA, SCK, SDO, D/C, BUSY, F_CS, P20, GND). Worked out from tests, not from documentation.
- BS floats on this board (no pull resistor), so it must be driven.
- Known issue: with SSD1680 and JD79661 panels, RES and BUSY worked but no SPI command ever reached the chip,
  in any pin ordering, 4- or 3-wire, BS high or low. The blue board works with the same panels and Pico.

Never power either board from VBUS/VSYS (pins 39/40), and don't connect 3V3_EN (pin 37).

## Panels tried (on the blue board)

| Cable marking | Panel | Controller | Result |
|---|---|---|---|
| FPC-A005 20.06.15 TRX | Good Display GDEY029Z95, B/W/R | SSD1680 | works, ~24 s refresh |
| (two more SSD1680 panels) | B/W/R | SSD1680 | work with the same code |
| FPC-7519G | DKE DEPG0290RYF61, B/W/Y/R | JD79661 family | works, ~35 s refresh (with the vendor's power-on order) |
| (two other 3-colour panels) | ? | ? | not detected: BUSY floats |

## Usage (from this folder, Pico on USB)

Install or update the code on the Pico:

```bash
for f in pico/*.py; do python3 tools/pyb.py put $f $(basename $f); done
```

`pyb.py exec` and `run` soft-reset the Pico first (without running `main.py`), so a module you just `put` is the
one that gets imported, not a copy cached by an earlier run.

Run the 3-colour demo without rebooting:

```bash
python3 tools/pyb.py run pico/main.py 90
```

Convert and show an image (needs Pillow; `uv` fetches it on the fly):

```bash
uv run --no-project --with pillow python tools/img2epd.py photo.jpg images/photo.bin --preview /tmp/p.png
python3 tools/pyb.py put images/photo.bin photo.bin
python3 tools/pyb.py exec "from epd2in9b import EPD; e=EPD(controller='ssd1680'); e.init(); e.load('photo.bin'); e.show(); e.sleep()" 90
```

`img2epd.py` options: `--landscape` (lay out 296 × 128, view the panel sideways), `--pad` (letterbox instead of crop),
`--no-dither` (crisp output for flat posters), `--blur` (remove an existing dither pattern), `--crop X,Y,W,H` (frame
the subject), `--atkinson` (cleaner, less noisy dithering), `--fade F` (fade an out-of-focus background toward white).

For the 4-colour panel add `--colors 4` and show it with `epd2in9g`. The monarch in `images/monarch_4c.bin` was made
like this (photo: Bernard Spragg, CC0, Wikimedia Commons file `Monarch Butterfly.(Danaus plexippus) (14256022010).jpg`,
960 px version):

```bash
uv run --no-project --with pillow python tools/img2epd.py monarch.jpg images/monarch_4c.bin --colors 4 --landscape \
    --crop 0,72,960,415 --fade 0.8 --atkinson --preview /tmp/m.png
python3 tools/pyb.py put images/monarch_4c.bin monarch_4c.bin
python3 tools/pyb.py exec "from epd2in9g import EPD; e=EPD(); e.init(); e.load('monarch_4c.bin'); e.show(); e.sleep()" 90
```

4-colour test card and SPI diagnosis:

```bash
python3 tools/pyb.py run tools/test_4color.py 150
python3 tools/pyb.py run tools/diagnose.py 600
```

## Watching the panel with a webcam

`tools/cam.sh` takes a still with a Mac camera (default: a Logitech C270 USB webcam) so a refresh can be checked
without looking at the desk. It builds `tools/snap.swift` into `tools/build/PanelCam.app` (git-ignored) and runs that,
because macOS only asks for camera permission for an app bundle; click Allow on the first run and after each rebuild.

```bash
tools/cam.sh list                                          # cameras
tools/cam.sh /tmp/full.png                                 # full frame, to find the panel
tools/cam.sh /tmp/panel.png --crop 420,378,250,480 --rotate -154 --scale 1.5
```

To line the camera up by hand, `tools/stream.py` shows a live view with a focus meter: click the panel to put the
focus box on it, then turn the lens or move the camera until "sharpness" peaks (`z` enlarges the box, `c` switches
camera, `s` saves a frame, `q` quits). Run it from a terminal that macOS lets use the camera:

```bash
uv run --no-project --with opencv-python python tools/stream.py
```

`--crop X,Y,W,H` is in pixels of the full frame, `--rotate` turns the crop counter-clockwise about its centre (to
straighten the panel), `--scale` enlarges it; crops also get a contrast stretch (`--no-levels` turns it off).
It averages 8 frames (`--frames`) of the C270's uncompressed 1280 × 960 mode, which is much sharper than its 30 fps
MJPEG modes. The C270 is fixed-focus with automatic exposure only; about 25–30 cm above the panel gives roughly
1.3 camera pixels per panel pixel, enough to read the 8 × 8 font.

## Credits

- 3-colour command sequences: Waveshare Pico e-Paper drivers (MIT), github.com/waveshare/Pico_ePaper_Code.
- 4-colour command sequence: DKE's ESP32 demo for the DEPG0290RYF61 (DEPG0290RYF61CFxX_ESP32).
- Images: Hokusai, Hiroshige and El Lissitzky works from Wikimedia Commons (public domain);
  `01`–`03` are converted from `../waveshare-4inch-epaper-e6/photos`; `monarch_4c` from a photo by Bernard Spragg
  (CC0, Wikimedia Commons).
