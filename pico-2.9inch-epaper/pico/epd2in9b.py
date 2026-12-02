# epd2in9b.py - driver for a 2.9" 3-colour (black/white/red) e-paper, 128 x 296, MicroPython / Raspberry Pi Pico
#
# Command sequences follow Waveshare's MIT-licensed Pico drivers
# (github.com/waveshare/Pico_ePaper_Code, python/Pico_ePaper-2.9-B_V4.py and Pico_ePaper-2.9-B.py,
# Copyright (c) Waveshare).
#
# Two controller chips are sold in this panel size and they use different commands:
#   "ssd1680" - newer panels (e.g. GDEY029Z95, GDEH029Z92, Waveshare 2.9 B V4)   BUSY high = busy
#   "uc8151"  - older panels (e.g. GDEW029Z10, GDEH029Z13, Waveshare 2.9 B V3)   BUSY low  = busy
# controller="auto" guesses from the idle level of BUSY after reset. If the guess is wrong
# (nothing happens, or a timeout), pass the other name explicitly.

from machine import Pin, SPI
import framebuf
import time

WIDTH = 128
HEIGHT = 296
BUF_SIZE = WIDTH * HEIGHT // 8  # 4736 bytes per colour plane

WHITE = 0
BLACK = 1
RED = 2


class EPD:
    def __init__(self, spi_id=1, sck=10, mosi=11, cs=9, dc=8, rst=12, busy=13, bs=None,
                 controller="auto", baudrate=4_000_000, timeout_s=45):
        if bs is not None:
            self.bs = Pin(bs, Pin.OUT, value=0)  # BS floats on the GYS board; low = 4-wire SPI
        self.spi = SPI(spi_id, baudrate=baudrate, polarity=0, phase=0,
                       sck=Pin(sck), mosi=Pin(mosi))
        self.cs = Pin(cs, Pin.OUT, value=1)
        self.dc = Pin(dc, Pin.OUT, value=0)
        self.rst = Pin(rst, Pin.OUT, value=1)
        self.busy = Pin(busy, Pin.IN, None)  # explicit no-pull: pin config survives soft reset
        self.controller = controller
        self.timeout_ms = timeout_s * 1000

        # Plane conventions used by this class (independent of the chip):
        #   black plane: bit 1 = white, bit 0 = black
        #   red plane:   bit 1 = red,   bit 0 = no red
        self._buf_black = bytearray(BUF_SIZE)
        self._buf_red = bytearray(BUF_SIZE)
        self.fb_black = framebuf.FrameBuffer(self._buf_black, WIDTH, HEIGHT, framebuf.MONO_HLSB)
        self.fb_red = framebuf.FrameBuffer(self._buf_red, WIDTH, HEIGHT, framebuf.MONO_HLSB)
        self.fill(WHITE)

    # ---------- low level ----------
    def _cmd(self, c, data=None):
        self.dc(0)
        self.cs(0)
        self.spi.write(bytes([c]))
        self.cs(1)
        if data is not None:
            self._data(data)

    def _data(self, buf):
        self.dc(1)
        self.cs(0)
        self.spi.write(buf)
        self.cs(1)

    def _reset(self):
        self.rst(1)
        time.sleep_ms(50)
        self.rst(0)
        time.sleep_ms(2)
        self.rst(1)
        time.sleep_ms(50)

    def _wait(self):
        start = time.ticks_ms()
        if self.controller == "ssd1680":
            while self.busy.value() == 1:          # high = busy
                self._check_timeout(start)
                time.sleep_ms(10)
        else:
            self._cmd(0x71)
            while self.busy.value() == 0:          # low = busy
                self._check_timeout(start)
                self._cmd(0x71)
                time.sleep_ms(10)
        time.sleep_ms(20)

    def _check_timeout(self, start):
        if time.ticks_diff(time.ticks_ms(), start) > self.timeout_ms:
            raise OSError("EPD busy timeout - check BUSY wiring or the controller= setting")

    def _detect(self):
        # After a hardware reset an idle SSD1680 holds BUSY low, an idle UC8151 holds it high.
        time.sleep_ms(200)
        self.controller = "uc8151" if self.busy.value() else "ssd1680"
        print("EPD controller guessed as", self.controller)

    # ---------- public API ----------
    def init(self):
        self._reset()
        if self.controller == "auto":
            self._detect()

        if self.controller == "ssd1680":
            self._wait()
            self._cmd(0x12)                                  # software reset
            self._wait()
            self._cmd(0x01, b"\x27\x01\x00")                 # driver output: 296 gate lines
            self._cmd(0x11, b"\x03")                         # data entry: X+, Y+
            self._cmd(0x44, b"\x00\x0F")                     # RAM X range 0..15 (bytes)
            self._cmd(0x45, b"\x00\x00\x27\x01")             # RAM Y range 0..295
            self._cmd(0x3C, b"\x05")                         # border waveform
            self._cmd(0x21, b"\x00\x80")                     # display update control
            self._cmd(0x18, b"\x80")                         # internal temperature sensor
            self._cmd(0x4E, b"\x00")                         # RAM X counter
            self._cmd(0x4F, b"\x00\x00")                     # RAM Y counter
            self._wait()
        elif self.controller == "uc8151":
            self._cmd(0x04)                                  # power on
            self._wait()
            self._cmd(0x00, b"\x0F\x89")                     # panel setting
            self._cmd(0x61, b"\x80\x01\x28")                 # resolution 128 x 296
            self._cmd(0x50, b"\x77")                         # VCOM / data interval
        else:
            raise ValueError("controller must be 'auto', 'ssd1680' or 'uc8151'")

    def show(self):
        """Send both planes and do a full-screen refresh (roughly 15 s on 3-colour panels)."""
        if self.controller == "ssd1680":
            self._cmd(0x4E, b"\x00")
            self._cmd(0x4F, b"\x00\x00")
            self._cmd(0x24, self._buf_black)                 # B/W RAM: 1 = white
            self._cmd(0x26, self._buf_red)                   # red RAM: 1 = red
            self._cmd(0x22, b"\xF7")                         # full update sequence
            self._cmd(0x20)
            self._wait()
        else:
            self._cmd(0x10, self._buf_black)                 # 1 = white
            self._cmd(0x13, bytes(b ^ 0xFF for b in self._buf_red))  # this chip wants 0 = red
            self._cmd(0x12)                                  # refresh
            time.sleep_ms(200)
            self._wait()

    def sleep(self):
        """Deep sleep. Call init() again before the next show()."""
        if self.controller == "ssd1680":
            self._cmd(0x10, b"\x01")
        else:
            self._cmd(0x02)
            self._wait()
            self._cmd(0x07, b"\xA5")
        time.sleep_ms(100)

    def load(self, path):
        """Load a .bin made by tools/img2epd.py: black plane then red plane, 4736 bytes each."""
        with open(path, "rb") as f:
            f.readinto(self._buf_black)
            f.readinto(self._buf_red)

    # ---------- drawing (3-colour wrappers around framebuf) ----------
    def _bits(self, color):
        # returns (black-plane bit, red-plane bit)
        if color == BLACK:
            return 0, 0
        if color == RED:
            return 1, 1
        return 1, 0

    def fill(self, color):
        b, r = self._bits(color)
        self.fb_black.fill(b)
        self.fb_red.fill(r)

    def pixel(self, x, y, color):
        b, r = self._bits(color)
        self.fb_black.pixel(x, y, b)
        self.fb_red.pixel(x, y, r)

    def line(self, x1, y1, x2, y2, color):
        b, r = self._bits(color)
        self.fb_black.line(x1, y1, x2, y2, b)
        self.fb_red.line(x1, y1, x2, y2, r)

    def rect(self, x, y, w, h, color, fill=False):
        b, r = self._bits(color)
        if fill:
            self.fb_black.fill_rect(x, y, w, h, b)
            self.fb_red.fill_rect(x, y, w, h, r)
        else:
            self.fb_black.rect(x, y, w, h, b)
            self.fb_red.rect(x, y, w, h, r)

    def text(self, s, x, y, color=BLACK):
        """8x8 built-in font, drawn transparently over whatever is underneath."""
        if color == BLACK:
            self.fb_black.text(s, x, y, 0)
            self.fb_red.text(s, x, y, 0)
        elif color == RED:
            self.fb_black.text(s, x, y, 1)
            self.fb_red.text(s, x, y, 1)
        else:
            self.fb_black.text(s, x, y, 1)
            self.fb_red.text(s, x, y, 0)

