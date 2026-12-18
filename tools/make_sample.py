"""Draw ModShot's built-in sample picture for the tour: an invented harbour town at golden hour.

Run: python tools/make_sample.py modshot/resources/sample.jpg
"""
import random, sys, math
from PIL import Image, ImageDraw, ImageFilter

W, H = 1920, 1080
rnd = random.Random(7)
img = Image.new("RGB", (W, H))
d = ImageDraw.Draw(img)
# sky
for y in range(H):
    t = y / H
    top, mid, low = (58, 92, 150), (236, 170, 120), (250, 214, 160)
    if t < 0.45:
        k = t / 0.45; c = [int(top[i] + (mid[i] - top[i]) * k) for i in range(3)]
    else:
        k = min(1, (t - 0.45) / 0.2); c = [int(mid[i] + (low[i] - mid[i]) * k) for i in range(3)]
    d.line([(0, y), (W, y)], fill=tuple(c))
# sun glow
glow = Image.new("L", (W, H), 0); gd = ImageDraw.Draw(glow)
gd.ellipse((1260, 330, 1500, 570), fill=255)
glow = glow.filter(ImageFilter.GaussianBlur(90))
img.paste(Image.new("RGB", (W, H), (255, 236, 190)), mask=glow)
d.ellipse((1335, 405, 1425, 495), fill=(255, 244, 214))
# far hills
def ridge(base, amp, col, seed, step=24):
    r = random.Random(seed); pts = [(0, H)]; y = base
    for x in range(0, W + step, step):
        y = base + amp * math.sin(x / 260 + seed) + r.uniform(-amp * .25, amp * .25)
        pts.append((x, y))
    pts.append((W, H)); d.polygon(pts, fill=col)
ridge(560, 40, (150, 140, 160), 1)
ridge(600, 30, (112, 118, 128), 2)
# water
wy = 640
for y in range(wy, H):
    k = (y - wy) / (H - wy)
    c = (int(70 + 40 * (1 - k)), int(110 + 30 * (1 - k)), int(140 + 20 * (1 - k)))
    d.line([(0, y), (W, y)], fill=c)
for i in range(260):  # sun sparkle on water
    x = rnd.gauss(1380, 90); y = rnd.uniform(wy + 4, wy + 220); w = rnd.uniform(10, 60) * (1 - (y - wy) / 300)
    d.line([(x - w / 2, y), (x + w / 2, y)], fill=(255, 226, 170), width=2)
# land on the left: a town on a slope
land = [(0, 600), (260, 610), (520, 640), (760, 690), (900, 760), (980, 860), (1000, H), (0, H)]
d.polygon(land, fill=(96, 120, 84))
# quay
d.polygon([(780, 700), (1060, 760), (1060, 790), (780, 732)], fill=(160, 150, 138))
# buildings
def house(x, y, w, h, col, roof):
    d.rectangle((x, y - h, x + w, y), fill=col)
    d.polygon([(x - 6, y - h), (x + w / 2, y - h - w * 0.45), (x + w + 6, y - h)], fill=roof)
    for wx in range(int(x + 8), int(x + w - 10), 18):
        for wy2 in range(int(y - h + 10), int(y - 14), 22):
            lit = rnd.random() < 0.45
            d.rectangle((wx, wy2, wx + 8, wy2 + 11), fill=(255, 214, 140) if lit else (60, 66, 78))
cols = [(226, 214, 196), (204, 120, 96), (232, 196, 140), (180, 196, 206), (240, 236, 228), (150, 170, 140)]
roofs = [(120, 62, 52), (84, 76, 80), (150, 80, 60), (70, 82, 96)]
rows = [(612, 0, 520, 52), (660, 40, 700, 62), (720, 120, 860, 74), (800, 200, 960, 86)]
for base, x0, x1, hh in rows:
    x = x0
    while x < x1:
        w = rnd.randint(46, 84)
        house(x, base + (x - x0) * 0.08, w, hh + rnd.randint(-10, 24), rnd.choice(cols), rnd.choice(roofs))
        x += w + rnd.randint(4, 14)
# trees
for i in range(90):
    x = rnd.uniform(0, 940); y = rnd.uniform(830, H)
    r = rnd.uniform(14, 30)
    d.ellipse((x - r, y - r, x + r, y + r), fill=(rnd.randint(52, 76), rnd.randint(92, 120), rnd.randint(56, 72)))
# lighthouse on a rock, right
d.polygon([(1640, 700), (1760, 690), (1820, 720), (1600, 724)], fill=(80, 84, 90))
d.polygon([(1690, 700), (1714, 560), (1736, 560), (1760, 700)], fill=(240, 240, 236))
for yy in (600, 640, 680):
    d.polygon([(1705 - (yy - 560) * .06 + 4, yy), (1745 + (yy - 560) * .06 - 4, yy),
               (1745 + (yy - 548) * .06 - 4, yy + 14), (1705 - (yy - 548) * .06 + 4, yy + 14)], fill=(200, 64, 56))
d.rectangle((1708, 540, 1742, 560), fill=(255, 230, 160)); d.polygon([(1704, 540), (1725, 522), (1746, 540)], fill=(60, 60, 66))
# boats
for bx, by, s in ((1120, 760, 1.0), (1240, 820, 1.4), (1010, 850, 1.2), (1480, 760, .8)):
    d.polygon([(bx, by), (bx + 90 * s, by), (bx + 74 * s, by + 18 * s), (bx + 14 * s, by + 18 * s)], fill=(236, 236, 232))
    d.line([(bx + 45 * s, by), (bx + 45 * s, by - 80 * s)], fill=(90, 90, 96), width=3)
    d.polygon([(bx + 47 * s, by - 76 * s), (bx + 47 * s, by - 6 * s), (bx + 86 * s, by - 6 * s)], fill=(250, 248, 240))
img = img.filter(ImageFilter.SMOOTH)
img.save(sys.argv[1], quality=86, optimize=True)
