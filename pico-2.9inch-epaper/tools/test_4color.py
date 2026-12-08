# 4-colour test card, runs on the Pico (needs pico/epd2in9g.py uploaded):
#   python3 tools/pyb.py run tools/test_4color.py 150
# Draws swatches of black / yellow / red / white, a stripe pattern and text, then sleeps the panel.
# bs=14 drives the GYS board's BS pin low (4-wire SPI); GP14 is unused on the blue board, so it's harmless there.
import time
from epd2in9g import EPD, WIDTH, HEIGHT, BLACK, WHITE, YELLOW, RED
epd = EPD(bs=14)
t = time.ticks_ms(); epd.init(); print("init", time.ticks_diff(time.ticks_ms(), t), "ms")
epd.fill(WHITE)
epd.rect(0, 0, WIDTH, 24, RED, fill=True)
epd.text("4-colour e-ink", 8, 8, WHITE)
y = 32
for name, c in (("BLACK", BLACK), ("YELLOW", YELLOW), ("RED", RED)):
    epd.rect(4, y, 56, 40, c, fill=True)
    epd.text(name, 66, y + 16, c if c != YELLOW else BLACK)
    y += 48
epd.rect(4, y, 56, 40, BLACK)
epd.text("WHITE", 66, y + 16, BLACK)
for i in range(0, WIDTH, 8):
    epd.rect(i, HEIGHT - 60, 8, 20, (BLACK, YELLOW, RED, WHITE)[(i // 8) % 4], fill=True)
epd.text("Hello, Pico!", 16, HEIGHT - 28, RED)
t = time.ticks_ms(); epd.show(); print("power on + refresh + power off", time.ticks_diff(time.ticks_ms(), t), "ms")
epd.sleep()
