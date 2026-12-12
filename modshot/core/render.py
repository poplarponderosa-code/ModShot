"""The compositor. One function draws both the live preview and the export,
so what you see is exactly what gets saved.

Coordinates follow the model: layer positions are fractions of the crop,
lengths fractions of the crop height, an image layer's width a fraction of the
crop width.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter

from .fonts import FontResolver
from .model import Border, Crop, ImageLayer, Layout, TextLayer, crop_box, fit_crop


@dataclass
class Hit:
    """Where a layer landed, in output-relative coordinates (0..1).

    (x0, y0, x1, y1) is the layer's box before rotation; `angle` (degrees,
    clockwise) turns it around the anchor (ax, ay). `aspect` is width / height
    of the output, needed to rotate in real pixels. `kind` is "text", "image" or
    "caption"; `index` is the layer's index in the layout.
    """
    kind: str
    index: int
    x0: float
    y0: float
    x1: float
    y1: float
    ax: float = 0.5
    ay: float = 0.5
    angle: float = 0.0
    aspect: float = 1.0

    def _rotate(self, x: float, y: float, deg: float) -> tuple[float, float]:
        a = math.radians(deg)
        dx, dy = (x - self.ax) * self.aspect, y - self.ay
        rx = dx * math.cos(a) - dy * math.sin(a)
        ry = dx * math.sin(a) + dy * math.cos(a)
        return self.ax + rx / self.aspect, self.ay + ry

    def contains(self, x: float, y: float) -> bool:
        if self.angle:
            x, y = self._rotate(x, y, -self.angle)
        return self.x0 <= x <= self.x1 and self.y0 <= y <= self.y1

    def corners(self) -> list[tuple[float, float]]:
        pts = [(self.x0, self.y0), (self.x1, self.y0), (self.x1, self.y1), (self.x0, self.y1)]
        return [self._rotate(x, y, self.angle) for x, y in pts] if self.angle else pts


@dataclass
class RenderContext:
    """What a render needs besides the picture and layout."""
    fonts: FontResolver
    images: dict = field(default_factory=dict)   # file name -> PIL image (shared Images folder)
    name: str = ""                               # the mod's name, for layers that follow it
    brand_logo: str = ""                         # file name of the brand kit's logo


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _rgb(hex_color: str) -> tuple[int, int, int]:
    h = (hex_color or "#FFFFFF").lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except ValueError:
        return 255, 255, 255


def _rgba(hex_color: str, opacity: float = 1.0) -> tuple[int, int, int, int]:
    r, g, b = _rgb(hex_color)
    return r, g, b, int(round(255 * max(0.0, min(1.0, opacity))))


def _shift(img: Image.Image, dx: int, dy: int) -> Image.Image:
    return ImageChops.offset(img, dx, dy)


def dilate(alpha: Image.Image, radius: int) -> Image.Image:
    """Grow an alpha mask by `radius` px with a near-round shape.

    Alternating square (3×3 max) and cross steps approximates a disc closely,
    so a circular logo gets an even ring. The image must already have at least
    `radius` px of transparent padding.
    """
    out = alpha
    for i in range(radius):
        if i % 2 == 0:
            out = out.filter(ImageFilter.MaxFilter(3))
        else:
            out = ImageChops.lighter(
                ImageChops.lighter(out, _shift(out, 1, 0)),
                ImageChops.lighter(_shift(out, -1, 0),
                                   ImageChops.lighter(_shift(out, 0, 1), _shift(out, 0, -1))))
    return out


_LOGO_CACHE: dict[tuple, Image.Image] = {}
_MISSING_CACHE: dict[str, Image.Image] = {}


def clear_logo_cache() -> None:
    """Call after reloading images: cached outlines are keyed by the image object."""
    _LOGO_CACHE.clear()


def _logo_with_outline(logo: Image.Image, width: int, outline: int, color: str) -> Image.Image:
    """Resize an image to `width` px and add an outline ring. Cached per size/colour."""
    key = (id(logo), width, outline, color)
    hit = _LOGO_CACHE.get(key)
    if hit is not None:
        return hit
    if len(_LOGO_CACHE) > 48:
        _LOGO_CACHE.clear()
    out = _build_logo(logo, max(4, width), outline, color)
    _LOGO_CACHE[key] = out
    return out


def _build_logo(logo: Image.Image, width: int, outline: int, color: str) -> Image.Image:
    ratio = width / logo.width
    height = max(4, int(round(logo.height * ratio)))
    scaled = logo.convert("RGBA").resize((width, height), Image.LANCZOS)
    if outline <= 0:
        return scaled
    pad = outline + 2
    canvas = Image.new("RGBA", (width + pad * 2, height + pad * 2), (0, 0, 0, 0))
    canvas.paste(scaled, (pad, pad), scaled)
    alpha = canvas.getchannel("A")
    ring = dilate(alpha, outline).filter(ImageFilter.GaussianBlur(0.6))
    out = Image.new("RGBA", canvas.size, _rgba(color))
    out.putalpha(ring)
    out.alpha_composite(canvas)
    return out


def missing_image(name: str, fonts: FontResolver) -> Image.Image:
    """A grey placeholder with the file name, for images that can't be found."""
    hit = _MISSING_CACHE.get(name)
    if hit is not None:
        return hit
    img = Image.new("RGBA", (600, 300), (90, 90, 90, 200))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 599, 299], outline=(255, 255, 255, 230), width=8)
    d.multiline_text((300, 150), f"Missing image\n{(name or 'image')[:28]}", font=fonts.get("", 44),
                     anchor="mm", align="center", fill=(255, 255, 255, 255), spacing=10)
    _MISSING_CACHE[name] = img
    return img


def boost_picture(img: Image.Image, amount: float,
                  tone: tuple[float, float, float] = (0.0, 0.0, 0.0)) -> Image.Image:
    """Picture boost: a little more saturation and contrast (amount 0..1), then the
    Advanced sliders: brightness, contrast and saturation (each -1..1, 0 = unchanged;
    ±1 is ±50%)."""
    amount = max(0.0, min(1.0, amount))
    bri, con, sat = (max(-1.0, min(1.0, float(v))) for v in tone)
    sat_f = (1.0 + 0.4 * amount) * (1.0 + 0.5 * sat)
    con_f = (1.0 + 0.2 * amount) * (1.0 + 0.5 * con)
    if bri:
        img = ImageEnhance.Brightness(img).enhance(1.0 + 0.5 * bri)
    if abs(sat_f - 1.0) > 1e-6:
        img = ImageEnhance.Color(img).enhance(sat_f)
    if abs(con_f - 1.0) > 1e-6:
        img = ImageEnhance.Contrast(img).enhance(con_f)
    return img


# ---------------------------------------------------------------------------
# Text layout
# ---------------------------------------------------------------------------

_ANCHORS = {"left": "lm", "center": "mm", "right": "rm"}
BANNER_JOIN_GAP = 0.03   # banners closer than this (fraction of height) are joined


def _union(boxes):
    boxes = list(boxes)
    if not boxes:
        return None
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


def text_geometry(draw: ImageDraw.ImageDraw, W: int, H: int, layer: TextLayer, text: str,
                  fonts: FontResolver) -> dict:
    """Where every line (and, with letter spacing, every character) goes.

    Line pitch is (ascent + descent) × line spacing. Each line is centred
    vertically on its own row; the block's middle sits on the anchor. With no
    letter spacing each line is drawn whole, exactly as Pillow's multiline text.
    """
    size_px = max(1.0, layer.size * H)
    font = fonts.get_family(layer.font_family, layer.font_style, size_px)
    stroke = int(round(layer.outline.width * H)) if layer.outline.enabled else 0
    align = layer.align if layer.align in _ANCHORS else "center"
    anchor = _ANCHORS[align]
    try:
        ascent, descent = font.getmetrics()
    except AttributeError:
        ascent, descent = size_px * 0.8, size_px * 0.2
    pitch = (ascent + descent) * max(0.5, layer.line_spacing)
    lines = text.split("\n")
    n = len(lines)
    ax, ay = layer.x * W, layer.y * H
    sp = layer.letter_spacing * size_px
    rows = []
    for i, s in enumerate(lines):
        ly = ay - (n - 1) * pitch / 2 + i * pitch
        if abs(sp) < 1e-6:
            bbox = draw.textbbox((ax, ly), s, font=font, anchor=anchor, stroke_width=stroke)
            rows.append({"text": s, "y": ly, "chars": None, "bbox": bbox})
            continue
        width = font.getlength(s) + sp * max(0, len(s) - 1)
        x0 = ax if align == "left" else ax - width / 2 if align == "center" else ax - width
        chars = [(x0 + font.getlength(s[:k]) + k * sp, ch) for k, ch in enumerate(s)]
        boxes = [draw.textbbox((cx, ly), ch, font=font, anchor="lm", stroke_width=stroke)
                 for cx, ch in chars if not ch.isspace()]
        bbox = _union(boxes) or (x0, ly, x0 + width, ly)
        rows.append({"text": s, "y": ly, "chars": chars, "bbox": bbox})
    box = _union(r["bbox"] for r in rows) or (ax, ay, ax, ay)
    return {"font": font, "stroke": stroke, "anchor": anchor, "ax": ax, "ay": ay, "rows": rows,
            "box": box, "size_px": size_px}


def _draw_rows(draw: ImageDraw.ImageDraw, g: dict, dx: float, dy: float, fill, stroke_fill) -> None:
    font, stroke, anchor = g["font"], g["stroke"], g["anchor"]
    for row in g["rows"]:
        y = row["y"] + dy
        if row["chars"] is None:
            draw.text((g["ax"] + dx, y), row["text"], fill=fill, font=font, anchor=anchor,
                      stroke_width=stroke, stroke_fill=stroke_fill if stroke else None)
            continue
        # Letter-spaced: all outlines first, then all fills, so one letter's outline
        # never covers its neighbour.
        if stroke:
            for cx, ch in row["chars"]:
                draw.text((cx + dx, y), ch, fill=stroke_fill, font=font, anchor="lm",
                          stroke_width=stroke, stroke_fill=stroke_fill)
        for cx, ch in row["chars"]:
            draw.text((cx + dx, y), ch, fill=fill, font=font, anchor="lm")


def _paint_text(target: Image.Image, layer: TextLayer, g: dict) -> None:
    H = target.size[1]
    sh = layer.shadow
    if sh.enabled:
        mask = Image.new("L", target.size, 0)
        _draw_rows(ImageDraw.Draw(mask), g, sh.offset_x * H, sh.offset_y * H, 255, 255)
        blur = sh.blur * H
        if blur > 0.3:
            mask = mask.filter(ImageFilter.GaussianBlur(blur))
        mask = mask.point(lambda v: int(v * max(0.0, min(1.0, sh.opacity))))
        shadow = Image.new("RGBA", target.size, _rgba(sh.color))
        shadow.putalpha(mask)
        target.alpha_composite(shadow)
    _draw_rows(ImageDraw.Draw(target), g, 0, 0, _rgba(layer.color),
               _rgba(layer.outline.color) if g["stroke"] else None)


# ---------------------------------------------------------------------------
# Banners
# ---------------------------------------------------------------------------

def banner_rects(layer: TextLayer, g: dict, W: int, H: int) -> list[list[float]]:
    """The banner box(es) of a text layer, unrotated, in px.

    Whole block: one box around the text (or full width / a set width and height).
    Each line: a box sized to every line; neighbouring boxes meet halfway between
    the lines, so they stack with no gap.
    """
    b = layer.banner
    size = g["size_px"]
    px, py = b.pad_x * size, b.pad_y * size
    if b.per_line:
        rows = [r for r in g["rows"]]
        rects = []
        for i, r in enumerate(rows):
            x0, y0, x1, y1 = r["bbox"]
            top = y0 - py if i == 0 else (rows[i - 1]["bbox"][3] + y0) / 2
            bottom = y1 + py if i == len(rows) - 1 else (y1 + rows[i + 1]["bbox"][1]) / 2
            if r["text"].strip():
                rects.append([x0 - px, top, x1 + px, bottom])
        return rects
    x0, y0, x1, y1 = g["box"]
    h = b.height * H if b.height > 0 else (y1 - y0) + 2 * py
    my = (y0 + y1) / 2
    if b.width >= 0.999 and not layer.rotation:
        return [[0, my - h / 2, W, my + h / 2]]
    if b.width >= 0.999:
        w = W * 1.5          # rotated "full width" banner: long enough to cross the image
    elif b.width > 0:
        w = b.width * W
    else:
        w = (x1 - x0) + 2 * px
    mx = (x0 + x1) / 2
    return [[mx - w / 2, my - h / 2, mx + w / 2, my + h / 2]]


def _join_banners(items: list[tuple[list[float], str, float, int]], H: int):
    """Merge whole-block banners that overlap or nearly touch into one rectangle."""
    items = sorted(items, key=lambda it: it[0][1])
    merged: list[tuple[list[float], str, float, int]] = []
    gap = BANNER_JOIN_GAP * H
    for rect, color, opacity, owner in items:
        if merged:
            prev = merged[-1][0]
            overlaps_x = rect[0] < prev[2] and rect[2] > prev[0]
            if overlaps_x and rect[1] <= prev[3] + gap:
                prev[0], prev[1] = min(prev[0], rect[0]), min(prev[1], rect[1])
                prev[2], prev[3] = max(prev[2], rect[2]), max(prev[3], rect[3])
                continue
        merged.append(([*rect], color, opacity, owner))
    return merged


def _rotated_corners(rect: list[float], ax: float, ay: float, deg: float) -> list[tuple[float, float]]:
    a = math.radians(deg)
    ca, sa = math.cos(a), math.sin(a)
    pts = [(rect[0], rect[1]), (rect[2], rect[1]), (rect[2], rect[3]), (rect[0], rect[3])]
    return [(ax + (x - ax) * ca - (y - ay) * sa, ay + (x - ax) * sa + (y - ay) * ca) for x, y in pts]


def _poly(rect):
    return [(rect[0], rect[1]), (rect[2], rect[1]), (rect[2], rect[3]), (rect[0], rect[3])]


def _draw_banners(base: Image.Image, join: bool, items: list[tuple[TextLayer, dict, int]]) -> None:
    """All text banners, under every layer.

    Shapes that are drawn into one mask never add up where they overlap. With
    "join" on, every banner of the same colour and opacity shares a mask, and
    straight whole-block banners that nearly touch become one rectangle. A layer's
    per-line boxes always share a mask.
    """
    W, H = base.size
    straight, shapes = [], []           # shapes: (points, colour, opacity, smooth, owner)
    for layer, g, owner in items:
        b = layer.banner
        if not b.enabled:
            continue
        for rect in banner_rects(layer, g, W, H):
            if layer.rotation:
                shapes.append((_rotated_corners(rect, g["ax"], g["ay"], layer.rotation),
                               b.color, b.opacity, True, owner))
            elif b.per_line:
                shapes.append((_poly(rect), b.color, b.opacity, False, owner))
            else:
                straight.append((rect, b.color, b.opacity, owner))
    if join:
        straight = _join_banners(straight, H)
    shapes += [(_poly(r), c, o, False, owner) for r, c, o, owner in straight]
    if not shapes:
        return
    groups: dict[tuple, list] = {}
    for s in shapes:
        key = (s[1], round(s[2], 3)) if join else (s[4],)
        groups.setdefault(key, []).append(s)
    for group in groups.values():
        smooth = any(s[3] for s in group)     # rotated edges: draw bigger, then shrink
        k = 2 if smooth else 1
        mask = Image.new("L", (W * k, H * k), 0)
        d = ImageDraw.Draw(mask)
        for pts, *_ in group:
            d.polygon([(x * k, y * k) for x, y in pts], fill=255)
        if k > 1:
            mask = mask.resize((W, H), Image.LANCZOS)
        color, opacity = group[0][1], group[0][2]
        mask = mask.point(lambda v: int(v * max(0.0, min(1.0, opacity))))
        layer = Image.new("RGBA", base.size, _rgba(color))
        layer.putalpha(mask)
        base.alpha_composite(layer)


# ---------------------------------------------------------------------------
# Layers
# ---------------------------------------------------------------------------

def _draw_text(base: Image.Image, layer: TextLayer, g: dict, kind: str, index: int,
               hits: list[Hit]) -> None:
    W, H = base.size
    if layer.rotation:
        tmp = Image.new("RGBA", base.size, (0, 0, 0, 0))
        _paint_text(tmp, layer, g)
        tmp = tmp.rotate(-layer.rotation, resample=Image.BICUBIC, center=(g["ax"], g["ay"]))
        base.alpha_composite(tmp)
    else:
        _paint_text(base, layer, g)
    x0, y0, x1, y1 = g["box"]
    grow = 0.01 * H
    hits.append(Hit(kind, index, (x0 - grow) / W, (y0 - grow) / H, (x1 + grow) / W, (y1 + grow) / H,
                    layer.x, layer.y, layer.rotation, W / H))


def image_file(layer: ImageLayer, ctx: RenderContext) -> str:
    return ctx.brand_logo if layer.brand_logo and ctx.brand_logo else layer.file


def _draw_image(base: Image.Image, layer: ImageLayer, img: Image.Image, index: int,
                hits: list[Hit]) -> None:
    W, H = base.size
    width = int(round(layer.width * W))
    outline = int(round(layer.outline.width * H)) if layer.outline.enabled else 0
    pic = _logo_with_outline(img, width, outline, layer.outline.color)
    edge = 2 if outline else 0
    box_w, box_h = pic.width - 2 * edge, pic.height - 2 * edge
    cx, cy = layer.x * W, layer.y * H
    if layer.rotation:
        pic = pic.rotate(-layer.rotation, resample=Image.BICUBIC, expand=True)
    base.paste(pic, (int(round(cx - pic.width / 2)), int(round(cy - pic.height / 2))), pic)
    hits.append(Hit("image", index, (cx - box_w / 2) / W, (cy - box_h / 2) / H, (cx + box_w / 2) / W,
                    (cy + box_h / 2) / H, layer.x, layer.y, layer.rotation, W / H))


def _draw_border(base: Image.Image, border: Border) -> None:
    """A frame. With rounded corners, the image opening gets the radius; when the
    frame is inset, its outer edge is rounded too. Lengths: fractions of height."""
    if not border.enabled:
        return
    W, H = base.size
    t = max(1, int(round(border.width * H)))
    inset = int(round(border.inset * H))
    r = border.radius * H
    if r < 0.5:
        ImageDraw.Draw(base).rectangle([inset, inset, W - 1 - inset, H - 1 - inset],
                                       outline=_rgba(border.color), width=t)
        return
    ss = 3
    mask = Image.new("L", (W * ss, H * ss), 0)
    d = ImageDraw.Draw(mask)
    outer = [inset * ss, inset * ss, (W - inset) * ss - 1, (H - inset) * ss - 1]
    if inset > 0:
        d.rounded_rectangle(outer, radius=(r + t) * ss, fill=255)
    else:
        d.rectangle(outer, fill=255)
    inner = [(inset + t) * ss, (inset + t) * ss, (W - inset - t) * ss - 1, (H - inset - t) * ss - 1]
    if inner[2] > inner[0] and inner[3] > inner[1]:
        d.rounded_rectangle(inner, radius=r * ss, fill=0)
    mask = mask.resize((W, H), Image.LANCZOS)
    frame = Image.new("RGBA", (W, H), _rgba(border.color))
    frame.putalpha(mask)
    base.alpha_composite(frame)


# ---------------------------------------------------------------------------
# Public
# ---------------------------------------------------------------------------

def render(source: Image.Image, crop: Crop, layout: Layout, out_w: int, out_h: int, ctx: RenderContext,
           boost: float = 0.0, captions: list[TextLayer] | None = None, fast: bool = False,
           tone: tuple[float, float, float] = (0.0, 0.0, 0.0)) -> tuple[Image.Image, list[Hit]]:
    """Draw one picture at out_w × out_h.

    `source` may be the full screenshot or a smaller proxy: the crop is relative.
    Order: picture (with boost), all banners, layers back to front, captions,
    then the border.
    """
    hits: list[Hit] = []
    sw, sh = source.size
    c = fit_crop(crop, sw, sh, out_w / out_h)
    resample = Image.BILINEAR if fast else Image.LANCZOS
    base = source.convert("RGB").resize((out_w, out_h), resample, box=crop_box(c, sw, sh))
    base = boost_picture(base, boost, tone).convert("RGBA")
    draw = ImageDraw.Draw(base)

    texts: dict[tuple[str, int], tuple[TextLayer, dict]] = {}
    for i, layer in layout.drawable():
        if isinstance(layer, TextLayer) and layer.visible:
            text = layer.shown_text(ctx.name)
            if text.strip():
                texts[("text", i)] = (layer, text_geometry(draw, out_w, out_h, layer, text, ctx.fonts))
    for i, layer in enumerate(captions or []):
        text = layer.shown_text(ctx.name)
        if layer.visible and text.strip():
            texts[("caption", i)] = (layer, text_geometry(draw, out_w, out_h, layer, text, ctx.fonts))
    owners = {key: n for n, key in enumerate(texts)}
    _draw_banners(base, layout.banner_join, [(l, g, owners[k]) for k, (l, g) in texts.items()])

    for i, layer in layout.drawable():
        if ("text", i) in texts:
            _draw_text(base, layer, texts[("text", i)][1], "text", i, hits)
        elif isinstance(layer, ImageLayer) and layer.visible:
            name = image_file(layer, ctx)
            img = ctx.images.get(name)
            if img is None and name:
                img = missing_image(name, ctx.fonts)
            if img is not None:
                _draw_image(base, layer, img, i, hits)
    for i, layer in enumerate(captions or []):
        if ("caption", i) in texts:
            _draw_text(base, layer, texts[("caption", i)][1], "caption", i, hits)
    _draw_border(base, layout.border)
    return base.convert("RGB"), hits


def make_proxy(source: Image.Image, max_side: int = 2048) -> Image.Image:
    """Smaller copy of a big screenshot for fast, interactive previews."""
    src = source.convert("RGB")
    if max(src.size) <= max_side:
        return src
    ratio = max_side / max(src.size)
    return src.resize((int(src.width * ratio), int(src.height * ratio)), Image.LANCZOS)
