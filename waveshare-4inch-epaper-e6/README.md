# e-Paper photo slideshow

Shows the images in a folder on a Waveshare **4inch e-Paper (E)** panel
(400x600, six colours) attached to a Raspberry Pi, refreshing on a fixed
interval — 10 minutes by default.

The Waveshare driver (`src/waveshare_epd/`) is vendored unchanged from
`RaspberryPi_JetsonNano/python/lib/` so it can be diffed against upstream.

## Install

Needs [uv](https://docs.astral.sh/uv/) and SPI enabled on the Pi
(`sudo raspi-config` → Interface Options → SPI).

```bash
cd raspberry_pi
uv sync
```

## Run

```bash
uv run epd-slideshow
```

That cycles `raspberry_pi/photos/` — drop your images there. Any of
`.bmp .jpg .jpeg .png .gif .webp` work: each is scaled to the panel's 400x600,
centred, and padded with white, and landscape shots are rotated a quarter turn
so they fill the portrait screen.

| Flag | Default | Meaning |
| --- | --- | --- |
| `--dir PATH` | `raspberry_pi/photos` | folder to cycle through |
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

The folder is re-read on every pass, so photos can be added or removed without
restarting. The panel is put into deep sleep between refreshes: e-Paper holds
its image with no power, and staying awake for ten minutes at a time only
wastes power and wears the panel.

## Start at boot

```bash
sudo cp epd-slideshow.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now epd-slideshow
journalctl -u epd-slideshow -f
```

Edit `User=` and the paths in the unit if the repo is not in `/home/pi`.

## Development

```bash
uv run pytest
```

The tests run on any machine: they drive the slideshow against a fake panel and
check the image-fitting maths, so nothing but the SPI transfer itself is
untested off-hardware.

## Layout

```
raspberry_pi/
├── pyproject.toml
├── epd-slideshow.service
├── photos/                     your images
├── src/
│   ├── epaper_slideshow/
│   │   ├── cli.py              argument parsing, entry point
│   │   ├── images.py           file discovery, fitting images to the panel
│   │   ├── panel.py            wrapper around the driver (init/display/sleep)
│   │   └── slideshow.py        the loop
│   └── waveshare_epd/          vendored Waveshare driver
└── tests/
```
