# e-Paper photo slideshow

Shows the images in a folder on a Waveshare **4inch e-Paper HAT+ (E)** panel
attached to a Raspberry Pi — either as a plain background service, or with a
small web UI you can upload photos to and retime from a phone.

Hardware: <https://www.waveshare.com/4inch-e-paper-hat-plus-e.htm?sku=27367>
([wiki](https://www.waveshare.com/wiki/4inch_e-Paper_HAT+_(E)))

## The panel

An **E Ink Spectra 6 (E6)** module: microcapsules holding four pigment
particles, using red, yellow and blue as its primaries rather than the RGB of
an emissive screen.

| | |
| --- | --- |
| Resolution | 600 x 400 (the driver addresses it as 400 x 600, portrait) |
| Density | 200 ppi |
| Colours | six — black, white, red, yellow, blue, green |
| Interface | SPI, 3.3 V |
| Full refresh | about 19 s, under 70 mW, visibly flickering through the colours |
| Viewing angle | over 170° |
| Idle power | none — the image stays on screen with the panel unpowered |

Two consequences run through the whole design. Because a refresh takes about
20 seconds and wears the panel, the slideshow holds each photo for minutes
rather than seconds, refuses intervals under a minute, and the web UI disables
its controls while a refresh is running. And because the image survives without
power, the driver is put into deep sleep between refreshes instead of being
left awake.

Note the panel is natively landscape and the framebuffer is portrait: Waveshare
ship their own samples as 400 x 600 files holding sideways artwork. Whichever
way you mount it, the per-photo `rotate` setting sorts it out.

### Making photos look good on six inks

Six colours is not many, and everything else has to be dithered out of them.
Bold, high-contrast pictures fare much better than busy low-contrast ones — a
washed-out photo dithers into a grey smudge. The panel's palette entries are
also fully saturated primaries while its actual inks are muted, and a
reflective display reads darker than the screen a photo was graded on, so
sending an untouched photo wastes most of what the panel can do.

Every frame therefore goes through one pipeline, `render()` in
[images.py](src/epaper_slideshow/images.py):

1. **Orient** — EXIF rotation applied, then the photo turned a quarter turn if
   that is what fills the panel (or by whatever fixed angle you have chosen).
2. **Frame** — scaled to fit inside the panel or to fill it, multiplied by the
   zoom, then cropped or white-padded around the focus point.
3. **Tone** — autocontrast to open the range up, then brightness, saturation
   and contrast, and finally an unsharp mask, because error diffusion smears
   fine detail and edges that were crisp beforehand survive it far better.
4. **Dither** — reduced to the six inks by diffusion, an ordered matrix, or not
   at all.

Dithering is done here rather than left to the driver, which lets us pick the
method: the driver quantizes against the same palette on the way to the panel,
which is a no-op on an image already made of palette colours, so it passes our
frame through untouched. (There is a test pinning that down.)

The defaults — saturation 1.4x, contrast 1.1x, a light sharpen — are what a
photograph generally wants, but no single setting suits everything, which is
what the editor below is for.

#### Where the pixels live

Photos uploaded through the web UI are **not** flattened to a panel frame on
arrival, because cropping and zooming later need more detail than the panel
shows. What upload does settle is the awkward part: EXIF rotation applied,
transparency flattened onto white, and the long edge capped at 1600 px — well
above the panel's 600 so zoom still has real pixels, well below a phone photo
so the SD card survives. An upload with few enough colours to be a graphic is
kept as PNG; anything busier is a photograph and becomes a JPEG.

Photos copied in over `scp` are treated exactly the same, just at display time.
Thumbnails in the browser are the real frame, shrunk — so the grid previews the
wall rather than your camera roll.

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

On the Pi:

```bash
uv run epd-web
```

It stays in the foreground — Ctrl-C stops it — and logs the address to open,
something like:

```
INFO Web UI on http://192.168.1.42:8080 (or http://raspberrypi.local:8080)
```

(To have it come up on its own at boot instead, install the systemd unit — see
[Start at boot](#start-at-boot).)

#### Opening it from your phone or laptop

`epd-web` listens on `0.0.0.0:8080` by default, meaning every network
interface, so anything on the same Wi-Fi or LAN can reach it. Use either
address from the startup log above; if the Pi is running under systemd and you
have not got that log to hand, ask it directly:

```bash
hostname -I | awk '{print $1}'     # e.g. 192.168.1.42
hostname                           # e.g. raspberrypi
```

Then, from another device on the same network, open **one** of:

```
http://192.168.1.42:8080/          # the address hostname -I printed
http://raspberrypi.local:8080/     # if your network does mDNS/Bonjour
```

The `.local` name works out of the box from macOS and iOS, and from most Linux
and recent Windows machines; Raspberry Pi OS runs the Avahi daemon that
publishes it. If it does not resolve, use the numeric address.

A few things to check if the page does not load:

- **Same network.** Phones on a guest Wi-Fi, or on 5 GHz while the Pi is on a
  separate 2.4 GHz SSID, are often isolated from each other. Some routers also
  have an "AP isolation" or "client isolation" setting that blocks this
  outright.
- **The server is actually up.** `curl -s localhost:8080/api/status` on the Pi
  should return JSON. Under systemd, `journalctl -u epd-web -f` — which also
  replays the startup line with both addresses.
- **The port is not blocked.** Raspberry Pi OS ships with no firewall enabled,
  but if you added `ufw`: `sudo ufw allow 8080/tcp`.
- **A fixed address helps.** DHCP may hand the Pi a different IP after a
  reboot. Reserve one for its MAC in your router, or use the `.local` name.

Give the Pi's address to `--host` only if you want to restrict it; the useful
narrower choice is `--host 127.0.0.1`, which makes the UI reachable only from
the Pi itself, so you would tunnel in over SSH:

```bash
ssh -L 8080:localhost:8080 pi@raspberrypi.local   # then browse localhost:8080
```

Don't forward port 8080 through your router to the internet — see the security
note below.

#### What the page does

The page lets you

- see at a glance what is on the panel and **how long until the next photo**,
- upload photos by dropping them on the page, several at once,
- browse six-colour previews of the queue, with the photo currently on the
  panel outlined and badged, and the ones you have tuned marked *Adjusted*,
- **show any photo right now**, jumping the queue — the normal order picks up
  again afterwards,
- **adjust any photo** — crop, zoom, rotate, retone, choose its dithering —
  against a live preview of what the panel will actually do,
- set the interval from presets (1 / 5 / 10 / 30 min, 1 hour) or type a number
  of seconds, and turn shuffle on or off.

Because a refresh takes about 20 seconds, every control that would queue
another one greys out while one is running and comes back when the panel has
settled — you cannot stack three photos onto a panel still drawing the first.
The page polls `/api/status` for that. Deleting asks first, since it cannot be
undone. With JavaScript off every control is still a plain form post; you just
have to reload to see the state change, and you lose the countdown, the
drag-and-drop and the live preview.

The slideshow runs in a background thread of the same process, so a change
made in the browser takes effect immediately: an interval change or a "show
next photo" cuts the wait that is already running short, rather than being
picked up when it eventually expires.

#### Adjusting a photo

Clicking a thumbnail (or **Adjust**) opens an editor. The preview beside the
controls is the real thing — the same `render()` the panel gets, dithered to
the same six inks — so you are choosing against what will actually hang on the
wall rather than against a screen approximation. **Hold to compare** reveals
the untouched photo in the same spot, which is the quickest way to see whether
a setting is helping.

Nothing is saved until you press Save; the bar carrying Save, *Save and show
it now* and *Reset* stays pinned to the bottom of the window, warns when you
have unsaved changes, and takes Ctrl/Cmd-S. The `‹ ›` pager walks the folder
so you can work through a batch without going back to the grid.

| Control | What it does |
| --- | --- |
| Rotate | `Auto` turns landscape photos a quarter turn; or pin it to 0/90/180/270 |
| Whole photo / Fill the panel | pad the gaps with white, or crop to the edges |
| Zoom | crops further in, up to 4x |
| Pan across / down | which part survives the crop |
| Stretch to full range | autocontrast — usually worth leaving on |
| Brightness, Saturation, Contrast | the tone controls; saturation earns its keep most |
| Sharpen | unsharp mask before dithering; recovers detail diffusion would smear |
| Dithering | **Diffusion** keeps the most detail and suits photographs. **Ordered** lays down a regular weave, steadier on large flat areas. **Flat colour** does not dither at all — a poster look, good for graphics and text |

Four presets move the sliders in one go: **Photo** (the defaults), **Vivid**,
**Poster** and **Ink** (monochrome). **Reset to defaults** forgets a photo's
settings entirely.

The pan sliders grey themselves out when the whole photo already fits, since
there is then nothing to pan.

Settings are per photo, kept in `.adjustments.json` beside the images, so they
travel with the folder and are forgotten when a photo is deleted. Anything out
of range in that file is clamped rather than rejected — one bad value can never
stop a photo being shown.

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
whether the panel is mid-refresh, seconds until the next photo, which photos
have their own settings, and a revision counter that ticks once per refresh —
if you would rather drive it from something else.
`GET /preview/<name>` renders a frame with any adjustment passed as a query
parameter, without saving it; add `raw=1` to get the same framing without the
toning or dithering. Handy for trying settings from the command line.

The `photos/` folder here ships with Waveshare's three sample images. They are
already 400x600 and already reduced to exactly the six inks, which makes them a
useful check: the pipeline leaves them pixel-for-pixel unchanged.

## Start at boot

Install whichever unit matches the entry point you want:

```bash
sudo cp epd-web.service /etc/systemd/system/        # or epd-slideshow.service
sudo systemctl daemon-reload
sudo systemctl enable --now epd-web
journalctl -u epd-web -f
```

Edit `User=` and the paths in the unit if the repo is not in `/home/pi`.

With `epd-web.service` running, the UI is up from boot on port 8080 —
`journalctl -u epd-web` prints the address, and
[Opening it from your phone or laptop](#opening-it-from-your-phone-or-laptop)
covers reaching it. Change the port by editing `ExecStart` in the unit.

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
│   │   ├── adjustments.py      per-photo framing/colour settings and their store
│   │   ├── images.py           the render pipeline: orient, frame, tone, dither
│   │   ├── panel.py            wrapper around the driver, plus a file preview
│   │   ├── settings.py         interval/shuffle, persisted as JSON
│   │   ├── slideshow.py        the loop
│   │   ├── web.py              the Flask app
│   │   └── templates/
│   │       ├── base.html       shared styling, light and dark
│   │       ├── index.html      status, upload, timing, the photo grid
│   │       └── edit.html       the per-photo editor
│   └── waveshare_epd/          vendored Waveshare driver
└── tests/
```
