"""Generate the PWA icons (original chart-in-ring mark; no club/league branding).
Usage: python tools/make_icons.py   (needs Pillow)"""
import os
from PIL import Image, ImageDraw

BG, ACC, PANEL = (10, 17, 32), (53, 224, 122), (23, 35, 61)
OUT = os.path.join(os.path.dirname(__file__), "..", "frontend", "icons")


def draw(size, maskable):
    S = 4                                   # supersample for smooth edges
    n = size * S
    im = Image.new("RGB", (n, n), BG)
    d = ImageDraw.Draw(im)
    k = 0.62 if maskable else 0.80          # maskable: keep art inside the 80% safe circle
    c, r = n / 2, n * k / 2
    d.ellipse([c - r, c - r, c + r, c + r], fill=PANEL, outline=ACC, width=int(n * 0.035))
    bw, gap = r * 0.28, r * 0.14
    heights = [0.42, 0.78, 0.58, 1.0]
    total = len(heights) * bw + (len(heights) - 1) * gap
    x0, base, top = c - total / 2, c + r * 0.55, r * 1.1
    for i, h in enumerate(heights):
        x = x0 + i * (bw + gap)
        d.rounded_rectangle([x, base - top * h * 0.8, x + bw, base], radius=bw * 0.25, fill=ACC)
    return im.resize((size, size), Image.LANCZOS)


os.makedirs(OUT, exist_ok=True)
for name, size, mask in [("icon-192.png", 192, False), ("icon-512.png", 512, False),
                         ("maskable-512.png", 512, True), ("apple-touch-icon.png", 180, False)]:
    draw(size, mask).save(os.path.join(OUT, name), optimize=True)
    print("wrote", name)
