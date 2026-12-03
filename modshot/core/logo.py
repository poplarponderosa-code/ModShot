"""Logo helpers: cropping an image to a transparent circle."""
from __future__ import annotations

import math

from PIL import Image, ImageChops, ImageDraw


def crop_circle(img: Image.Image, cx: float, cy: float, radius: float, max_size: int = 1024) -> Image.Image:
    """Cut a circle out of `img` (centre and radius in source pixels).

    Returns a square RGBA image with everything outside the circle transparent,
    at most `max_size` px wide. The edge is anti-aliased. Parts of the circle
    that fall outside the source image are transparent.
    """
    src = img.convert("RGBA")
    # Only the area under the circle, padded with transparency where it leaves the image.
    left, top = int(math.floor(cx - radius)), int(math.floor(cy - radius))
    span = int(math.ceil(radius * 2)) + 2
    region = Image.new("RGBA", (span, span), (0, 0, 0, 0))
    region.paste(src.crop((left, top, left + span, top + span)), (0, 0))
    box = (cx - radius - left, cy - radius - top, cx + radius - left, cy + radius - top)
    size = max(8, min(max_size, int(round(radius * 2))))
    square = region.resize((size, size), Image.LANCZOS, box=box)
    ss = 4
    mask = Image.new("L", (size * ss, size * ss), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, size * ss - 1, size * ss - 1], fill=255)
    mask = mask.resize((size, size), Image.LANCZOS)
    square.putalpha(ImageChops.multiply(square.getchannel("A"), mask))
    return square
