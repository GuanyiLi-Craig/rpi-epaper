# e-Paper photo slideshow

Shows the images in a folder on a Waveshare **4inch e-Paper HAT+ (E)** panel
attached to a Raspberry Pi — either as a plain background service, or with a
small web UI you can upload photos to and retime from a phone.

Hardware: <https://www.waveshare.com/4inch-e-paper-hat-plus-e.htm?sku=27367>
([wiki](https://www.waveshare.com/wiki/4inch_e-Paper_HAT+_(E)))

## The panel

| | |
| --- | --- |
| Resolution | 400 x 600, portrait |
| Colours | six — black, white, red, yellow, blue, green |
| Interface | SPI, 3.3 V |
| Full refresh | tens of seconds, visibly flickering through the colours |
| Idle power | none — the image stays on screen with the panel unpowered |

Two consequences run through the whole design. Because a refresh takes most of
a minute and wears the panel, the slideshow holds each photo for minutes rather
than seconds, refuses intervals under a minute, and the web UI disables its
controls while a refresh is running. And because the image survives without
power, the driver is put into deep sleep between refreshes instead of being
left awake.

### Making photos look good on six inks

Six colours is not many, and everything else is Floyd-Steinberg dithered out of
them. Pictures with large flat areas and strong colour fare much better than
busy, low-contrast ones, and a washed-out photo dithers into a grey smudge.

So every photo is put through `prepare_for_panel` before the driver sees it
(`images.py`):

1. **Orient and fit** — EXIF rotation applied, landscape shots turned a quarter
   turn so they fill the portrait screen, scaled to fit 400x600, centred, and
   padded with white.
2. **Pre-compensate** — autocontrast to use the full range, then a saturation
   boost (1.4x) and a small contrast boost (1.1x). Dithering flattens midtones
   and drains colour; this pushes the photo apart first so it comes back
   looking normal. The three constants at the top of `images.py` are the knobs
   if your photos want a different hand.
3. **Dither** — the driver quantizes against the six-colour palette on the way
   to the panel.

Photos uploaded through the web UI are converted **at upload time** and stored
as 400x600 PNGs: whatever you send — a 12-megapixel JPEG straight off a phone,
a stray BMP — lands as the one thing the panel can use. That keeps the Pi from
rescaling megabytes on every refresh and the SD card from filling with
originals. Thumbnails in the browser are rendered through the same dithering
the panel uses, so the grid is a preview of the wall rather than of your
camera roll.

Photos copied in over `scp` are converted the same way, just at display time
rather than on arrival.

### Wiring

The HAT+ seats straight onto the 40-pin header; the pins below are what the
vendored driver drives if you cable it up loose instead. Numbers are BCM.

| Panel | Pi |
| --- | --- |
| VCC | 3.3 V |
| GND | GND |
| DIN | MOSI (GPIO 10) |
| CLK | SCLK (GPIO 11) |
| CS | GPIO 8 (CE0) |
| DC | GPIO 25 |
| RST | GPIO 17 |
| BUSY | GPIO 24 |
| PWR | GPIO 18 |

The Waveshare driver (`src/waveshare_epd/`) is vendored unchanged from
`RaspberryPi_JetsonNano/python/lib/` in Waveshare's demo repo, so it can be
diffed against upstream.

## Install

Needs [uv](https://docs.astral.sh/uv/) and SPI enabled on the Pi
(`sudo raspi-config` → Interface Options → SPI, then reboot).

```bash
uv sync
```

## Run

Two entry points. Pick one — they both drive the panel, and two processes
cannot share the SPI bus.

### `epd-slideshow` — just the slideshow

```bash
uv run epd-slideshow
```

That cycles `photos/` — drop your images there. Any of
`.bmp .jpg .jpeg .png .gif .webp` work: each is scaled to the panel's 400x600,
centred, and padded with white, and landscape shots are rotated a quarter turn
so they fill the portrait screen.

| Flag | Default | Meaning |
| --- | --- | --- |
| `--dir PATH` | `photos/` | folder to cycle through |
| `--interval SECONDS` | `600` | time between refreshes |
| `--shuffle` | off | random order instead of filename order |
| `--once` | off | show each image once, then exit |
| `--clear-on-exit` | off | blank the panel when stopping |
| `--verbose` | off | include the driver's debug logging |

```bash
uv run epd-slideshow --dir ~/photos --interval 900 --shuffle
```

A good first check on real hardware:

```bash
uv run epd-slideshow --dir ../RaspberryPi_JetsonNano/python/pic --interval 10 --once
```

### `epd-web` — slideshow plus a web UI

```bash
uv run epd-web
```

Then open `http://<pi-address>:8080/` from anything on the same network. The
page lets you

- upload photos (several at once); each is converted to a panel-ready 400x600
  PNG on the way in,
- see six-colour previews of what is queued, with the photo currently on the
  panel outlined, and delete any of them,
- **show any photo right now**, jumping the queue — the normal order picks up
  again afterwards,
- change the seconds each photo is held for, and turn shuffle on or off,
- jump to the next photo without waiting out the interval.

Because a refresh takes most of a minute, the controls grey out while one is
running and come back when the panel has settled — so you cannot stack three
photos onto a panel that is still drawing the first. The page polls
`/api/status` for that; with JavaScript off every control is still a plain form
post, you just have to reload to see the state change.

The slideshow runs in a background thread of the same process, so a change
made in the browser takes effect immediately: an interval change or a "show
next photo" cuts the wait that is already running short, rather than being
picked up when it eventually expires.

| Flag | Default | Meaning |
| --- | --- | --- |
| `--dir PATH` | `photos/` | folder to cycle through |
| `--host ADDR` | `0.0.0.0` | listen address; `127.0.0.1` for this Pi only |
| `--port PORT` | `8080` | |
| `--settings FILE` | `slideshow-settings.json` | where interval and shuffle are saved |
| `--interval SECONDS` | `600` | starting interval, used only before anything is saved |
| `--preview PNG` | off | write frames to a file instead of the panel |
| `--verbose` | off | include the driver's debug logging |

The interval and shuffle flag are written to `slideshow-settings.json`
whenever you save them, so they survive a restart; `--interval` only seeds
that file the first time.

There is **no authentication** — anyone who can reach the port can upload to
your wall. Keep it on a home network, or bind `--host 127.0.0.1` and reach it
over an SSH tunnel. Uploads are capped at 32 MB and must actually decode as an
image; the filename is sanitised and never allowed to escape the photo folder.
It runs on Flask's built-in server, which is fine for a handful of requests
from your own household and is not meant to face the internet.

`--preview` needs no hardware at all, so the UI can be worked on from a
laptop:

```bash
uv run epd-web --preview /tmp/frame.png --port 8080
```

## Behaviour

The folder is re-read on every pass, so photos can be added or removed —
through the web UI or over `scp` — without restarting. The panel is put into
deep sleep between refreshes: e-Paper holds its image with no power, and
staying awake for ten minutes at a time only wastes power and wears the panel.

An unreadable file is logged and skipped rather than stopping the show, and an
empty folder waits an interval instead of spinning — though the first upload
into an empty folder wakes it straight away rather than making you wait the
interval out.

`GET /api/status` returns the current photo, the interval, the shuffle flag,
whether the panel is mid-refresh, and a revision counter that ticks once per
refresh, if you would rather drive it from something else.

## Start at boot

Install whichever unit matches the entry point you want:

```bash
sudo cp epd-web.service /etc/systemd/system/        # or epd-slideshow.service
sudo systemctl daemon-reload
sudo systemctl enable --now epd-web
journalctl -u epd-web -f
```

Edit `User=` and the paths in the unit if the repo is not in `/home/pi`.

## Development

```bash
uv run pytest
```

The tests run on any machine: they drive the slideshow against a fake panel,
check the image-fitting maths, and exercise the web routes with Flask's test
client, so nothing but the SPI transfer itself is untested off-hardware.

## Layout

```
waveshare-4inch-epaper-e6/
├── pyproject.toml
├── epd-slideshow.service       slideshow only
├── epd-web.service             slideshow + web UI
├── photos/                     your images
├── src/
│   ├── epaper_slideshow/
│   │   ├── cli.py              argument parsing, both entry points
│   │   ├── images.py           discovery, fitting and tuning photos for six inks
│   │   ├── panel.py            wrapper around the driver, plus a file preview
│   │   ├── settings.py         interval/shuffle, persisted as JSON
│   │   ├── slideshow.py        the loop
│   │   ├── web.py              the Flask app
│   │   └── templates/          the one page it serves
│   └── waveshare_epd/          vendored Waveshare driver
└── tests/
```
