# SPI link check, runs on the Pico: python3 tools/pyb.py run tools/diagnose.py 600
# Resets the panel, sends a command, and reports any BUSY change, for every combination of
# clock/data path (GP10/11 or GP6/7), D/C + CS pins (GP8, GP9, GP15), BS level (GP14) and 4-/3-wire SPI.
# Works for both controller families (SSD16xx: BUSY high = busy; UC81xx/JD79xxx: BUSY low = busy).
# "hits: 0" means no command ever reached the chip.
from machine import Pin
import time
rst = Pin(12, Pin.OUT, value=1); busy = Pin(13, Pin.IN, None); bs = Pin(14, Pin.OUT, value=0)
PATHS = (("SCK/SDI", 10, 11), ("SDI/SCK swapped", 11, 10), ("SCL/SDA", 6, 7), ("SDA/SCL swapped", 7, 6))
CTRL = ((8, 9), (8, 15), (9, 15), (15, 9))
def settle():
    rst(0); time.sleep_ms(10); rst(1); time.sleep_ms(150)
    return busy.value()
def changed(idle, ms):
    t = time.ticks_us()
    while time.ticks_diff(time.ticks_us(), t) < ms * 1000:
        if busy.value() != idle: return time.ticks_diff(time.ticks_us(), t)
    return None
def back(idle):
    t = time.ticks_ms()
    while busy.value() != idle and time.ticks_diff(time.ticks_ms(), t) < 40000: pass
    return time.ticks_diff(time.ticks_ms(), t)
for g in (6, 7, 8, 9, 10, 11, 15): Pin(g, Pin.IN, None)
hits = 0
for bsv in (0, 1):
    bs(bsv)
    for pname, sckp, sdip in PATHS:
        for dcp, csp in CTRL:
            for mode in (4, 3):
                for g in (6, 7, 8, 9, 10, 11, 15): Pin(g, Pin.IN, None)
                sck = Pin(sckp, Pin.OUT, value=0); sdi = Pin(sdip, Pin.OUT, value=0)
                cs = Pin(csp, Pin.OUT, value=1); dc = Pin(dcp, Pin.OUT, value=0)
                def send(isdata, b):
                    if mode == 4: dc(isdata); v = b; n = 8
                    else: v = (isdata << 8) | b; n = 9
                    cs(0)
                    for i in range(n - 1, -1, -1):
                        sdi((v >> i) & 1); sck(1); sck(0)
                    cs(1)
                for c in (0x12, 0x04):
                    idle = settle()
                    send(0, c); us = changed(idle, 300)
                    if us is not None:
                        dur = back(idle); hits += 1
                        print("HIT BS=%d %s DC=GP%d CS=GP%d %d-wire cmd=0x%02X idle=%d: BUSY changed after %dus, back after %dms" % (bsv, pname, dcp, csp, mode, c, idle, us, dur))
print("hits:", hits)
