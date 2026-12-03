"""The compositor. One function draws both the live preview and the export,
so what you see is exactly what gets saved.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from .fonts import FontResolver
from .model import Border, Crop, LogoLayer, TextLine, ThumbnailProject, layer_order


@dataclass
class Hit:
    """Where a layer landed, in output-relative coordinates (0..1).

    (x0, y0, x1, y1) is the layer's box before rotation; `angle` (degrees,
    clockwise) turns it around the anchor (ax, ay). `aspect` is width / height
    of the output, needed to rotate in real pixels.
    """
    kind: str     # "text" or "logo"
    index: int
    x0: float
    y0: float
    x1: float
    y1: float
    ax: float = 0.5   # the layer's own anchor point (what cx/cy store)
    ay: float = 0.5
    angle: float = 0.0
    aspect: float = 1.0

    def _rotate(self, x: float, y: float, deg: float) -> tuple[float, float]:
        """Rotate a point around the anchor, clockwise on screen, in output units."""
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


# ---------------------------------------------------------------------------
# Crop
# ---------------------------------------------------------------------------

def crop_rect(src_w: int, src_h: int, aspect: float, crop: Crop) -> tuple[float, float, float, float]:
    """Source rectangle (left, top, right, bottom) for the given output aspect ratio.

    zoom 1.0 = the largest rectangle of that aspect that fits in the source, so
    the frame is always fully covered (no empty bars).
    """
    zoom = max(1.0, crop.zoom)
    if src_w / src_h > aspect:
        base_h = src_h
        base_w = src_h * aspect
    else:
        base_w = src_w
        base_h = src_w / aspect
    w = base_w / zoom
    h = base_h / zoom
    cx = min(max(crop.cx * src_w, w / 2), src_w - w / 2)
    cy = min(max(crop.cy * src_h, h / 2), src_h - h / 2)
    return cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2


def clamp_crop(crop: Crop, src_w: int, src_h: int, aspect: float) -> None:
    """Keep zoom and centre inside valid limits (in place)."""
    crop.zoom = min(max(1.0, crop.zoom), 8.0)
    l, t, r, b = crop_rect(src_w, src_h, aspect, crop)
    crop.cx = (l + r) / 2 / src_w
    crop.cy = (t + b) / 2 / src_h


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


def clear_logo_cache() -> None:
    """Call after reloading logos: cached outlines are keyed by the image object."""
    _LOGO_CACHE.clear()


def _logo_with_outline(logo: Image.Image, width: int, outline: int, color: str) -> Image.Image:
    """Resize a logo to `width` px and add an outline ring. Cached per size/colour."""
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
    scaled = logo.resize((width, height), Image.LANCZOS)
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


def logo_outer_size(logo: Image.Image, layer: LogoLayer, out_w: int) -> tuple[int, int, int]:
    width = int(round(layer.size_pct * out_w))
    outline = int(round(layer.outline_pct * out_w)) if layer.outline_on else 0
    height = int(round(logo.height * width / max(1, logo.width)))
    pad = outline + 2 if outline else 0
    return width + pad * 2, height + pad * 2, pad


def logo_center(layer: LogoLayer, outer_w: int, outer_h: int, pad: int, out_w: int,
                out_h: int) -> tuple[float, float]:
    """Centre of the logo in output px, honouring the 9-point anchor and margin.

    The margin is measured to the visible edge (logo + outline), not the padding.
    """
    if layer.anchor == "custom" or len(layer.anchor) != 2:
        return layer.cx * out_w, layer.cy * out_h
    m = layer.margin_pct * out_w
    edge = 2 if pad else 0              # transparent gap around the outline ring
    vis_w = outer_w - 2 * edge
    vis_h = outer_h - 2 * edge
    v, h = layer.anchor[0], layer.anchor[1]
    if h == "l":
        x = m + vis_w / 2
    elif h == "r":
        x = out_w - m - vis_w / 2
    else:
        x = out_w / 2
    if v == "t":
        y = m + vis_h / 2
    elif v == "b":
        y = out_h - m - vis_h / 2
    else:
        y = out_h / 2
    return x, y


# ---------------------------------------------------------------------------
# Layers
# ---------------------------------------------------------------------------

BANNER_JOIN_GAP = 0.03   # banners closer than this (fraction of height) are joined
_ANCHORS = {"left": "lm", "center": "mm", "right": "rm"}
_MISSING_CACHE: dict[str, Image.Image] = {}


def _text_geometry(base: Image.Image, line: TextLine, fonts: FontResolver) -> dict:
    """Font, spacing, anchor and the unrotated box of a text line (in px)."""
    W, H = base.size
    eff = line.effects
    size_px = line.size_pct * H
    font = fonts.get(line.font_key, size_px)
    stroke = int(round(eff.outline_pct * H)) if eff.outline_on else 0
    align = line.align if line.align in _ANCHORS else "center"
    anchor = _ANCHORS[align]
    draw = ImageDraw.Draw(base)
    # Line height = (ascent + descent) × line_spacing. Pillow adds `spacing` to the
    # height of "A" (plus stroke), so work backwards to the extra pixels it needs.
    try:
        ascent, descent = font.getmetrics()
    except AttributeError:
        ascent, descent = size_px * 0.8, size_px * 0.2
    base_advance = draw.textbbox((0, 0), "A", font=font, stroke_width=stroke)[3] + stroke
    spacing = (ascent + descent) * max(0.5, line.line_spacing) - base_advance
    ax, ay = line.cx * W, line.cy * H
    box = draw.multiline_textbbox((ax, ay), line.text, font=font, anchor=anchor, spacing=spacing,
                                  align=align, stroke_width=stroke)
    return {"font": font, "stroke": stroke, "anchor": anchor, "align": align, "spacing": spacing,
            "ax": ax, "ay": ay, "box": box}


def _banner_rect(line: TextLine, box, W: int, H: int) -> list[float]:
    eff = line.effects
    x0, y0, x1, y1 = box
    pad = eff.banner_pad_pct * H
    h = eff.banner_h_pct * H if eff.banner_h_pct > 0 else (y1 - y0) + 2 * pad
    if eff.banner_w_pct >= 0.999 and not line.rotation:
        return [0, (y0 + y1) / 2 - h / 2, W, (y0 + y1) / 2 + h / 2]
    if eff.banner_w_pct >= 0.999:
        w = W * 1.5          # rotated "full width" banner: long enough to cross the image
    elif eff.banner_w_pct > 0:
        w = eff.banner_w_pct * W
    else:
        w = (x1 - x0) + 3 * pad
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    return [mx - w / 2, my - h / 2, mx + w / 2, my + h / 2]


def _join_banners(items: list[tuple[list[float], str, float]], H: int):
    """Merge banners that overlap or nearly touch into one shape, so their
    opacity doesn't add up where they overlap and there's no gap between them."""
    items = sorted(items, key=lambda it: it[0][1])
    merged: list[tuple[list[float], str, float]] = []
    gap = BANNER_JOIN_GAP * H
    for rect, color, opacity in items:
        if merged:
            prev = merged[-1][0]
            overlaps_x = rect[0] < prev[2] and rect[2] > prev[0]
            if overlaps_x and rect[1] <= prev[3] + gap:
                prev[0], prev[1] = min(prev[0], rect[0]), min(prev[1], rect[1])
                prev[2], prev[3] = max(prev[2], rect[2]), max(prev[3], rect[3])
                continue
        merged.append(([*rect], color, opacity))
    return merged


def _rotated_corners(rect: list[float], ax: float, ay: float, deg: float) -> list[tuple[float, float]]:
    """Corners of `rect` turned clockwise by `deg` around (ax, ay), in pixels."""
    a = math.radians(deg)
    ca, sa = math.cos(a), math.sin(a)
    pts = [(rect[0], rect[1]), (rect[2], rect[1]), (rect[2], rect[3]), (rect[0], rect[3])]
    return [(ax + (x - ax) * ca - (y - ay) * sa, ay + (x - ax) * sa + (y - ay) * ca) for x, y in pts]


def _draw_banners(base: Image.Image, project: ThumbnailProject, geoms) -> None:
    """All text banners, under every layer.

    Straight banners that touch are merged into one rectangle (closing small
    gaps). With "Join touching banners" on, every banner of the same colour and
    opacity, rotated or not, is drawn as one shape, so overlaps never add up.
    """
    W, H = base.size
    straight, turned = [], []
    for line, g in geoms:
        eff = line.effects
        if not eff.banner_on:
            continue
        rect = _banner_rect(line, g["box"], W, H)
        if line.rotation:
            turned.append((_rotated_corners(rect, g["ax"], g["ay"], line.rotation),
                           eff.banner_color, eff.banner_opacity))
        else:
            straight.append((rect, eff.banner_color, eff.banner_opacity))
    if not straight and not turned:
        return
    if project.banner_join:
        straight = _join_banners(straight, H)
    shapes = [([(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])], c, o, False)
              for r, c, o in straight]
    shapes += [(pts, c, o, True) for pts, c, o in turned]

    if not project.banner_join:          # each banner on its own: overlaps add up
        groups = [[s] for s in shapes]
    else:                                # one shape per colour/opacity: no double opacity
        by_style: dict[tuple, list] = {}
        for s in shapes:
            by_style.setdefault((s[1], round(s[2], 3)), []).append(s)
        groups = list(by_style.values())
    for group in groups:
        smooth = any(s[3] for s in group)    # rotated edges: draw bigger, then shrink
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


def _paint_text(target: Image.Image, line: TextLine, g: dict, with_banner: bool) -> None:
    W, H = target.size
    eff = line.effects
    kw = dict(font=g["font"], anchor=g["anchor"], spacing=g["spacing"], align=g["align"],
              stroke_width=g["stroke"])
    if eff.shadow_on:
        dx, dy = eff.shadow_offset()
        mask = Image.new("L", target.size, 0)
        ImageDraw.Draw(mask).multiline_text((g["ax"] + dx * H, g["ay"] + dy * H), line.text, fill=255, **kw)
        blur = eff.shadow_blur_pct * H
        if blur > 0.3:
            mask = mask.filter(ImageFilter.GaussianBlur(blur))
        mask = mask.point(lambda v: int(v * eff.shadow_opacity))
        shadow = Image.new("RGBA", target.size, _rgba(eff.shadow_color))
        shadow.putalpha(mask)
        target.alpha_composite(shadow)
    ImageDraw.Draw(target).multiline_text(
        (g["ax"], g["ay"]), line.text, fill=_rgba(line.color),
        stroke_fill=_rgba(eff.outline_color) if g["stroke"] else None, **kw)


def _draw_text_line(base: Image.Image, line: TextLine, g: dict, index: int, hits: list[Hit]) -> None:
    W, H = base.size
    if line.rotation:
        # Draw on its own layer, then turn it around the anchor point.
        layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
        _paint_text(layer, line, g, with_banner=False)
        layer = layer.rotate(-line.rotation, resample=Image.BICUBIC, center=(g["ax"], g["ay"]))
        base.alpha_composite(layer)
    else:
        _paint_text(base, line, g, with_banner=False)
    x0, y0, x1, y1 = g["box"]
    grow = 0.01 * H
    hits.append(Hit("text", index, (x0 - grow) / W, (y0 - grow) / H, (x1 + grow) / W, (y1 + grow) / H,
                    line.cx, line.cy, line.rotation, W / H))


def missing_logo(name: str, fonts: FontResolver) -> Image.Image:
    """A grey placeholder with the file name, for logos that can't be found."""
    hit = _MISSING_CACHE.get(name)
    if hit is not None:
        return hit
    img = Image.new("RGBA", (600, 300), (90, 90, 90, 200))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 599, 299], outline=(255, 255, 255, 230), width=8)
    label = name.split(":", 1)[-1] or "image"
    d.multiline_text((300, 150), f"Missing image\n{label[:28]}", font=fonts.get("", 44), anchor="mm",
                     align="center", fill=(255, 255, 255, 255), spacing=10)
    _MISSING_CACHE[name] = img
    return img


def _draw_logo(base: Image.Image, layer: LogoLayer, logo: Image.Image, index: int,
               hits: list[Hit]) -> None:
    W, H = base.size
    width = int(round(layer.size_pct * W))
    outline = int(round(layer.outline_pct * W)) if layer.outline_on else 0
    img = _logo_with_outline(logo, width, outline, layer.outline_color)
    pad = outline + 2 if outline else 0
    cx, cy = logo_center(layer, img.width, img.height, pad, W, H)
    edge = 2 if pad else 0
    box_w, box_h = img.width - 2 * edge, img.height - 2 * edge
    if layer.rotation:
        img = img.rotate(-layer.rotation, resample=Image.BICUBIC, expand=True)
    x = int(round(cx - img.width / 2))
    y = int(round(cy - img.height / 2))
    base.paste(img, (x, y), img)       # paste clips safely when dragged past an edge
    hits.append(Hit("logo", index, (cx - box_w / 2) / W, (cy - box_h / 2) / H, (cx + box_w / 2) / W,
                    (cy + box_h / 2) / H, cx / W, cy / H, layer.rotation, W / H))


def _draw_border(base: Image.Image, border: Border) -> None:
    """A frame. With rounded corners, the image opening gets the radius; when the
    frame is inset, its outer edge is rounded too."""
    if not border.on:
        return
    W, H = base.size
    t = max(1, int(round(border.thickness_pct * W)))
    inset = int(round(border.inset_pct * W))
    r = border.radius_pct * W
    if r < 0.5:
        ImageDraw.Draw(base).rectangle([inset, inset, W - 1 - inset, H - 1 - inset],
                                       outline=_rgba(border.color), width=t)
        return
    ss = 3  # draw the mask larger and scale down for smooth curves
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

def render(project: ThumbnailProject, source: Image.Image, out_w: int, out_h: int,
           fonts: FontResolver, logos: dict[str, Image.Image], fast: bool = False
           ) -> tuple[Image.Image, list[Hit]]:
    """Draw the thumbnail at out_w × out_h.

    `source` may be the full screenshot or a smaller proxy; crop maths are relative.
    Order: image, all text banners, then every text line and logo in
    layer order (back to front), then the border.
    """
    hits: list[Hit] = []
    sw, sh = source.size
    rect = crop_rect(sw, sh, out_w / out_h, project.crop)
    resample = Image.BILINEAR if fast else Image.LANCZOS
    base = source.convert("RGB").resize((out_w, out_h), resample, box=rect).convert("RGBA")

    geoms = {i: _text_geometry(base, line, fonts) for i, line in enumerate(project.lines)
             if line.visible and line.text.strip()}
    _draw_banners(base, project, [(project.lines[i], g) for i, g in geoms.items()])  # under everything

    for kind, i, layer in layer_order(project):
        if kind == "text" and i in geoms:
            _draw_text_line(base, layer, geoms[i], i, hits)
        elif kind == "logo" and layer.visible:
            logo = logos.get(layer.logo_id)
            if logo is None and layer.logo_id:
                logo = missing_logo(layer.logo_id, fonts)
            if logo is not None:
                _draw_logo(base, layer, logo, i, hits)
    _draw_border(base, project.border)
    return base.convert("RGB"), hits


def make_proxy(source: Image.Image, max_side: int = 2048) -> Image.Image:
    """Smaller copy of a big screenshot for fast, interactive previews."""
    src = source.convert("RGB")
    if max(src.size) <= max_side:
        return src
    ratio = max_side / max(src.size)
    return src.resize((int(src.width * ratio), int(src.height * ratio)), Image.LANCZOS)
