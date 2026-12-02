# epd2in9g.py - driver for a 2.9" 4-colour (black/white/yellow/red) e-paper, 128 x 296, MicroPython / Raspberry Pi Pico
#
# Panel: Good Display GDEY029F51 (cable marked FPC-7519G), controller JD79661.
# Command sequence follows GxEPD2 (github.com/ZinggJM/GxEPD2, GxEPD2_213c_GDEY0213F51 / GxEPD2_290c_GDEY029F51H,
# GPL-3.0), which takes it from Good Display's demo code.
#
# Pixels are 2 bits: black 0, white 1, yellow 2, red 3. The controller wants the first pixel of each byte in the
# top two bits; framebuf's GS2_HMSB keeps it in the bottom two, so show() reverses the pixel order per byte.

from machine import Pin, SPI
import framebuf
import time

WIDTH = 128
HEIGHT = 296
BUF_SIZE = WIDTH * HEIGHT // 4  # 9472 bytes

BLACK = 0
WHITE = 1
YELLOW = 2
RED = 3

_SWAP = bytes(((b & 3) << 6) | ((b & 12) << 2) | ((b & 48) >> 2) | ((b & 192) >> 6) for b in range(256))


class EPD:
    def __init__(self, spi_id=1, sck=10, mosi=11, cs=9, dc=8, rst=12, busy=13, bs=None,
                 baudrate=4_000_000, timeout_s=60):
        if bs is not None:
            self.bs = Pin(bs, Pin.OUT, value=0)  # boards with a BS pin (GYS): low = 4-wire SPI
        self.spi = SPI(spi_id, baudrate=baudrate, polarity=0, phase=0, sck=Pin(sck), mosi=Pin(mosi))
        self.cs = Pin(cs, Pin.OUT, value=1)
        self.dc = Pin(dc, Pin.OUT, value=0)
        self.rst = Pin(rst, Pin.OUT, value=1)
        self.busy = Pin(busy, Pin.IN, None)
        self.timeout_ms = timeout_s * 1000
        self.buf = bytearray(BUF_SIZE)
        self.fb = framebuf.FrameBuffer(self.buf, WIDTH, HEIGHT, framebuf.GS2_HMSB)
        self.fill(WHITE)

    # ---------- low level ----------
    def _cmd(self, c, data=None):
        self.dc(0)
        self.cs(0)
        self.spi.write(bytes([c]))
        self.cs(1)
        if data is not None:
            self.dc(1)
            self.cs(0)
            self.spi.write(data)
            self.cs(1)

    def _wait(self):
        start = time.ticks_ms()
        while self.busy.value() == 0:  # low = busy
            if time.ticks_diff(time.ticks_ms(), start) > self.timeout_ms:
                raise OSError("EPD busy timeout - check BUSY and RST wiring")
            time.sleep_ms(10)

    # ---------- public API ----------
    def init(self):
        """Reset, configure and power on the panel; also wakes it from deep sleep."""
        self.rst(1)
        time.sleep_ms(20)
        self.rst(0)
        time.sleep_ms(2)
        self.rst(1)
        time.sleep_ms(2)
        self._wait()
        self._cmd(0x4D, b"\x78")
        self._cmd(0x00, b"\x0F\x29")                          # panel setting
        self._cmd(0x01, b"\x07\x00")                          # power setting
        self._cmd(0x03, b"\x10\x54\x44")                      # power-off sequence
        self._cmd(0x06, b"\x05\x00\x3F\x0A\x25\x12\x1A")      # booster soft start
        self._cmd(0x50, b"\x37")                              # white border
        self._cmd(0x60, b"\x02\x02")                          # TCON
        self._cmd(0x61, bytes([WIDTH >> 8, WIDTH & 255, HEIGHT >> 8, HEIGHT & 255]))
        self._cmd(0xE7, b"\x1C")
        self._cmd(0xE3, b"\x22")
        self._cmd(0xB4, b"\xD0")
        self._cmd(0xB5, b"\x03")
        self._cmd(0xE9, b"\x01")
        self._cmd(0x30, b"\x08")                              # PLL, dynamic frame rate
        self._cmd(0x04)                                       # power on
        self._wait()

    def show(self):
        """Send the image and do a full refresh (about 25 s)."""
        out = bytearray(BUF_SIZE)
        buf, swap = self.buf, _SWAP
        for i in range(BUF_SIZE):
            out[i] = swap[buf[i]]
        self._cmd(0x10, out)
        self._cmd(0x12, b"\x00")
        time.sleep_ms(1)
        self._wait()

    def sleep(self):
        """Power off and deep sleep; the image stays. Call init() before the next show()."""
        self._cmd(0x02, b"\x00")
        self._wait()
        self._cmd(0x07, b"\xA5")
        time.sleep_ms(100)

    def load(self, path):
        """Load a .bin made by tools/img2epd.py --colors 4 (9472 bytes, framebuf GS2_HMSB order)."""
        with open(path, "rb") as f:
            f.readinto(self.buf)

    # ---------- drawing ----------
    def fill(self, color):
        self.fb.fill(color)

    def pixel(self, x, y, color):
        self.fb.pixel(x, y, color)

    def line(self, x1, y1, x2, y2, color):
        self.fb.line(x1, y1, x2, y2, color)

    def rect(self, x, y, w, h, color, fill=False):
        if fill:
            self.fb.fill_rect(x, y, w, h, color)
        else:
            self.fb.rect(x, y, w, h, color)

    def text(self, s, x, y, color=BLACK):
        """8x8 built-in font, 16 characters per line."""
        self.fb.text(s, x, y, color)
