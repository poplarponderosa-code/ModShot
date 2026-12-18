"""Draws modshot/resources/tour_picture.jpg: the tour's plain placeholder picture
(a soft gradient with an image icon), so the tour never shows a made-up scene.
Replace the file with any 16:9 picture to change what the tour shows."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 1920, 1080
OUT = Path(__file__).resolve().parents[1] / "modshot" / "resources" / "tour_picture.jpg"


def main():
    top, bottom = (58, 66, 78), (30, 34, 41)
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / (H - 1)
        d.line([(0, y), (W, y)], fill=tuple(round(a + (b - a) * t) for a, b in zip(top, bottom)))
    ink = (120, 130, 145)
    cx, cy, w, h = W // 2, H // 2 - 70, 300, 220           # an "image" icon: frame, sun, two hills
    d.rounded_rectangle([cx - w // 2, cy - h // 2, cx + w // 2, cy + h // 2], 26, outline=ink, width=12)
    d.ellipse([cx + 40, cy - 70, cx + 100, cy - 10], fill=ink)
    d.polygon([(cx - 118, cy + 92), (cx - 30, cy - 10), (cx + 40, cy + 60), (cx + 70, cy + 30), (cx + 118, cy + 92)],
              fill=ink)
    try:
        font = ImageFont.truetype("C:/Windows/Fonts/segoeuisl.ttf", 64)
    except OSError:
        font = ImageFont.load_default(64)
    d.text((cx, cy + h // 2 + 70), "Your screenshot", fill=ink, font=font, anchor="mm")
    img.save(OUT, "JPEG", quality=90)
    print(OUT, OUT.stat().st_size)


if __name__ == "__main__":
    main()
