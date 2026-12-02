# main.py - runs at power-up: draws a demo screen on the 2.9" black/white/red e-paper

import time
from epd2in9b import EPD, WIDTH, HEIGHT, WHITE, BLACK, RED

# Pins are GPIO numbers. controller can be "auto", "ssd1680" or "uc8151".
epd = EPD(spi_id=1, sck=10, mosi=11, cs=9, dc=8, rst=12, busy=13, bs=None, controller="ssd1680")


def update(title, lines):
    epd.init()                                   # also wakes the panel from deep sleep
    epd.fill(WHITE)

    epd.rect(0, 0, WIDTH, 24, RED, fill=True)    # red header bar
    epd.text(title, 4, 8, WHITE)

    y = 36
    for s in lines:                              # 16 characters fit across 128 px
        epd.text(s, 4, y, BLACK)
        y += 12

    epd.rect(4, HEIGHT - 40, WIDTH - 8, 30, BLACK)
    epd.text("RED TEXT", 32, HEIGHT - 29, RED)

    t = time.ticks_ms()
    epd.show()                                   # full-screen refresh, about 15 s
    print("refresh took", time.ticks_diff(time.ticks_ms(), t), "ms")
    epd.sleep()                                  # image stays without power


update("Pico e-Paper", ["Hello!", "128 x 296", "black/white/red"])
