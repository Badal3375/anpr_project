"""Generate a synthetic car photo with a number plate for smoke-testing.

Usage: python scripts/make_sample.py [PLATE] [output.jpg]
"""
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont


def font(size):
    for name in ("DejaVuSans-Bold.ttf", "arialbd.ttf", "Arial Bold.ttf", "LiberationSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def make(plate="MH12AB1234", out="sample_car.jpg"):
    img = np.full((600, 900, 3), (120, 125, 118), np.uint8)
    cv2.rectangle(img, (0, 420), (900, 600), (70, 70, 72), -1)            # road
    cv2.rectangle(img, (120, 150), (780, 470), (150, 40, 40), -1)         # car body
    cv2.rectangle(img, (220, 80), (680, 170), (110, 30, 30), -1)          # roof
    cv2.rectangle(img, (240, 95), (660, 165), (180, 200, 215), -1)        # window
    for x in (180, 640):
        cv2.circle(img, (x + 40, 470), 50, (25, 25, 25), -1)
    cv2.rectangle(img, (150, 290), (230, 330), (230, 230, 200), -1)       # lights
    cv2.rectangle(img, (670, 290), (750, 330), (230, 230, 200), -1)

    pil = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    d = ImageDraw.Draw(pil)
    x0, y0, x1, y1 = 300, 345, 600, 425
    d.rounded_rectangle((x0, y0, x1, y1), 6, fill=(250, 250, 245), outline=(15, 15, 15), width=4)
    text = " ".join([plate[:2], plate[2:4], plate[4:-4], plate[-4:]]) if len(plate) == 10 else plate
    size = 56
    f = font(size)
    while d.textlength(text, font=f) > (x1 - x0 - 30) and size > 12:  # shrink to fit the plate
        size -= 2
        f = font(size)
    tw = d.textlength(text, font=f)
    d.text(((x0 + x1 - tw) / 2, y0 + (y1 - y0 - size) / 2 - 4), text, font=f, fill=(10, 10, 10))
    out_img = cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)
    out_img = cv2.GaussianBlur(out_img, (3, 3), 0)
    cv2.imwrite(out, out_img)
    return out


if __name__ == "__main__":
    plate = sys.argv[1] if len(sys.argv) > 1 else "MH12AB1234"
    print(make(plate, sys.argv[2] if len(sys.argv) > 2 else "sample_car.jpg"))
