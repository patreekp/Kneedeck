"""Draws the Kneedeck icon and writes every size we need.

    python packaging/make_icon.py

Outputs: packaging/kneedeck.ico (Windows exe + tray), kneedeck/web/icon-192.png and favicon.ico (browser),
android/res/mipmap-*/ic_launcher.png (APK).
"""

import math
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
BIG = 1024
BG, RING, TICK, PLANE, ACC = (13, 17, 23, 255), (42, 51, 62, 255), (80, 95, 112, 255), (230, 237, 243, 255), (63, 182, 255, 255)
MIPMAPS = {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}


def plane(d, cx, cy, s, fill):
    """Top view airplane pointing up-right."""
    pts = [(0, -1.0), (.09, -.85), (.09, -.25), (.75, .12), (.75, .26), (.09, .06), (.08, .62),
           (.28, .78), (.28, .88), (0, .80), (-.28, .88), (-.28, .78), (-.08, .62), (-.09, .06),
           (-.75, .26), (-.75, .12), (-.09, -.25), (-.09, -.85)]
    a = math.radians(45)
    d.polygon([(cx + (x * math.cos(a) - y * math.sin(a)) * s, cy + (x * math.sin(a) + y * math.cos(a)) * s)
               for x, y in pts], fill=fill)


def draw() -> Image.Image:
    img = Image.new("RGBA", (BIG, BIG), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    m = BIG * 0.04
    d.rounded_rectangle([m, m, BIG - m, BIG - m], radius=BIG * 0.2, fill=BG, outline=ACC, width=int(BIG * 0.035))
    cx = cy = BIG / 2
    r = BIG * 0.34
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=RING, width=int(BIG * 0.025))
    for i in range(0, 360, 30):
        a = math.radians(i)
        r1 = r * (0.80 if i % 90 else 0.68)
        d.line([(cx + r1 * math.sin(a), cy - r1 * math.cos(a)), (cx + r * math.sin(a), cy - r * math.cos(a))],
               fill=ACC if i == 0 else TICK, width=int(BIG * 0.018))
    plane(d, cx, cy, BIG * 0.27, PLANE)
    return img


def main() -> None:
    img = draw()
    img.save(ROOT / "packaging" / "kneedeck.ico", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
    web = ROOT / "kneedeck" / "web"
    img.resize((192, 192), Image.LANCZOS).save(web / "icon-192.png", optimize=True)
    img.save(web / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)])
    for name, size in MIPMAPS.items():
        out = ROOT / "android" / "res" / f"mipmap-{name}" / "ic_launcher.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        img.resize((size, size), Image.LANCZOS).save(out, optimize=True)
    img.resize((256, 256), Image.LANCZOS).save(ROOT / "packaging" / "icon-preview.png")
    print("icons written")


if __name__ == "__main__":
    main()
