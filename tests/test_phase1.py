"""Tests for ModShot 2.0 Phase 1: model, rendering, brand kit, presets, projects,
export names, image rules, guides and settings."""
import json
import os
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from modshot.core import guides, images, layout, naming, projects, styles
from modshot.core.fonts import FontResolver, scan_fonts
from modshot.core.model import (Banner, BrandKit, Crop, ImageLayer, Layout, ModProject, Outline, PreviewItem,
                                TextLayer,
                                default_crop, fit_crop, pan_crop, zoom_crop)
from modshot.core.render import RenderContext, render, text_geometry
from modshot.core.settings import Settings

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def fonts():
    return FontResolver(scan_fonts())


def ctx(fonts, **kw):
    return RenderContext(fonts=fonts, **kw)


def circle(size=200, colour=(30, 140, 220, 255)):
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(img).ellipse([0, 0, size - 1, size - 1], fill=colour)
    return img


def grey(w=1000, h=1000, value=0):
    return Image.new("RGB", (w, h), (value, value, value))


FULL = Crop(x=0, y=0, w=1, h=1)


# ---------------------------------------------------------------------------
# Crop
# ---------------------------------------------------------------------------

def test_default_crop_is_centred_and_full_height():
    c = default_crop(1920, 1080, 1.0)
    assert c.h == 1.0 and c.w == pytest.approx(0.5625)
    assert c.x == pytest.approx(0.21875)                   # same as the shared doc's centred Thumb
    assert default_crop(1920, 1080, 16 / 9).w == pytest.approx(1.0)


def test_crop_stays_inside_and_zoom_is_limited():
    c = pan_crop(Crop(), 5.0, -5.0, 1920, 1080, 1.0)       # drag far right and up
    assert c.x == pytest.approx(0.0) and c.y == pytest.approx(0.0)
    c = zoom_crop(c, 100, 1920, 1080, 1.0)                 # at most 8x
    assert c.h == pytest.approx(1 / 8)
    assert c.w * 1920 == pytest.approx(c.h * 1080)          # still square in pixels
    c = zoom_crop(c, 0.001, 1920, 1080, 1.0)               # never smaller than the picture allows
    assert c.h == pytest.approx(1.0)
    odd = fit_crop(Crop(x=0.9, y=0.9, w=0.5, h=0.5), 1000, 1000, 16 / 9)
    assert odd.x + odd.w <= 1.0 + 1e-9 and odd.y + odd.h <= 1.0 + 1e-9


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def test_render_size_hits_and_image_outline(fonts):
    lay = Layout(layers=[TextLayer(text="Zwolle", size=0.1),
                         ImageLayer(file="logo.png", x=0.5, y=0.5, width=0.3,
                                    outline=Outline(enabled=True, color="#FFFFFF", width=0.02))])
    out, hits = render(grey(1920, 1080), Crop(), lay, 1024, 1024, ctx(fonts, images={"logo.png": circle()}))
    assert out.size == (1024, 1024)
    assert sorted(h.kind for h in hits) == ["image", "text"]
    x = int(1024 / 2 - 0.15 * 1024 - 0.01 * 1024)            # just outside the logo: the white ring
    assert min(out.getpixel((x, 512))) > 200


def test_brand_logo_layer_shows_current_logo_and_missing_gets_placeholder(fonts):
    lay = Layout(layers=[ImageLayer(file="old.png", brand_logo=True, width=0.5)])
    out, _ = render(grey(400, 400), FULL, lay, 400, 400,
                    ctx(fonts, images={"new.png": circle(colour=(255, 0, 0, 255))}, brand_logo="new.png"))
    assert out.getpixel((200, 200)) == (255, 0, 0)
    lay = Layout(layers=[ImageLayer(file="gone.png")])
    out, hits = render(grey(400, 400), FULL, lay, 400, 400, ctx(fonts))
    assert len(hits) == 1 and out.getpixel((200, 200)) != (0, 0, 0)


def _two_banners(fonts, join):
    a = TextLayer(text="Lyons Bay", y=0.5, size=0.12, banner=Banner(enabled=True, height=0.2))
    b = TextLayer(text="Subtitle", y=0.62, size=0.05, banner=Banner(enabled=True, height=0.12))
    out, _ = render(grey(1000, 1000, 200), FULL, Layout(layers=[a, b], banner_join=join), 1000, 1000, ctx(fonts))
    return out


def test_joined_banners_do_not_darken_where_they_overlap(fonts):
    out = _two_banners(fonts, True)
    assert out.getpixel((20, 420)) == out.getpixel((20, 590))
    out = _two_banners(fonts, False)
    assert out.getpixel((20, 590))[0] < out.getpixel((20, 420))[0]


def test_rounded_border_and_layer_order(fonts):
    lay = Layout()
    lay.border.enabled, lay.border.width, lay.border.radius = True, 0.01, 0.1
    out, _ = render(grey(), FULL, lay, 1000, 1000, ctx(fonts))
    assert out.getpixel((25, 25)) == (255, 255, 255) and out.getpixel((500, 500)) == (0, 0, 0)
    text = TextLayer(text="Hi", size=0.3, color="#FF0000",
                     banner=Banner(enabled=True, color="#FF0000", opacity=1.0, height=0.4, width=1.0))
    blue = Image.new("RGBA", (100, 100), (0, 0, 255, 255))
    lay = Layout(layers=[text, ImageLayer(file="b", width=0.6)])
    out, _ = render(grey(500, 500), FULL, lay, 500, 500, ctx(fonts, images={"b": blue}))
    assert out.getpixel((250, 250)) == (0, 0, 255)          # later layers are in front
    lay.bring_to_front(0)
    out, _ = render(grey(500, 500), FULL, lay, 500, 500, ctx(fonts, images={"b": blue}))
    assert out.getpixel((250, 250))[2] == 0


def test_left_aligned_text_starts_at_anchor(fonts):
    lay = Layout(layers=[TextLayer(text="Wide\nlines here", align="left", x=0.2, size=0.08)])
    _, hits = render(grey(1000, 500), FULL, lay, 1000, 500, ctx(fonts))
    assert hits[0].x0 == pytest.approx(0.2, abs=0.02)
    assert hits[0].y1 - hits[0].y0 > 0.15


def test_no_letter_spacing_matches_pillow_multiline(fonts):
    """Spacing 0 draws exactly what 1.9 drew (Pillow's multiline text)."""
    layer = TextLayer(text="Pine Harbour\nGarden", font_family="Arial", font_style="Regular", size=0.1,
                      align="center", x=0.5, y=0.5, line_spacing=1.2)
    mine, _ = render(grey(800, 600), FULL, Layout(layers=[layer]), 800, 600, ctx(fonts))
    ref = grey(800, 600).convert("RGBA")
    d = ImageDraw.Draw(ref)
    font = fonts.get_family("Arial", "Regular", 60)
    asc, desc = font.getmetrics()
    base_adv = d.textbbox((0, 0), "A", font=font)[3]
    d.multiline_text((400, 300), layer.text, font=font, anchor="mm", align="center",
                     spacing=(asc + desc) * 1.2 - base_adv, fill=(255, 255, 255, 255))
    assert mine.tobytes() == ref.convert("RGB").tobytes()


def test_letter_spacing_and_all_caps(fonts):
    d = ImageDraw.Draw(grey())
    plain = TextLayer(text="label", size=0.1, align="left", x=0.1)
    spaced = TextLayer(text="label", size=0.1, align="left", x=0.1, letter_spacing=0.3)
    g0 = text_geometry(d, 1000, 1000, plain, plain.shown_text(), fonts)
    g1 = text_geometry(d, 1000, 1000, spaced, spaced.shown_text(), fonts)
    w0, w1 = g0["box"][2] - g0["box"][0], g1["box"][2] - g1["box"][0]
    assert w1 - w0 == pytest.approx(4 * 0.3 * 100, abs=3)    # 4 gaps of 30 px
    assert g1["box"][0] == pytest.approx(g0["box"][0], abs=2)  # still starts at the anchor
    caps = TextLayer(text="Pine Harbour", follow_name=True, all_caps=True)
    assert caps.shown_text("Pine Harbour") == "PINE HARBOUR" and caps.text == "Pine Harbour"


def test_letter_spaced_outline_never_covers_neighbours(fonts):
    layer = TextLayer(text="AV", size=0.4, color="#FF0000", letter_spacing=0.01,
                      outline=Outline(enabled=True, color="#0000FF", width=0.03))
    out, _ = render(grey(), FULL, Layout(layers=[layer]), 1000, 1000, ctx(fonts))
    px = out.tobytes()
    reds = sum(1 for i in range(0, len(px), 3) if px[i] > 200 and px[i + 2] < 50)
    assert reds > 1000                                        # fills drawn after all outlines


def test_banner_per_line_boxes_fit_each_line_and_stack(fonts):
    layer = TextLayer(text="WWWWWWWW\nI", size=0.1, align="left", x=0.1, y=0.5, color="#FFFFFF",
                      banner=Banner(enabled=True, color="#FF0000", opacity=1.0, width=0.0, per_line=True,
                                    pad_x=0.3, pad_y=0.2))
    out, _ = render(grey(), FULL, Layout(layers=[layer]), 1000, 1000, ctx(fonts))
    g = text_geometry(ImageDraw.Draw(grey()), 1000, 1000, layer, layer.text, fonts)
    r1, r2 = g["rows"][0]["bbox"], g["rows"][1]["bbox"]
    line2_y = int(g["rows"][1]["y"])
    assert out.getpixel((int(r1[2] - 5), line2_y)) == (0, 0, 0)       # no box beside the short line
    seam = int((r1[3] + r2[1]) / 2)
    x = int(r1[0] - 0.3 * 100 / 2)                                     # inside the left padding
    assert out.getpixel((x, seam)) == (255, 0, 0)                      # no gap between the boxes
    assert out.getpixel((x, seam - 2)) == (255, 0, 0) and out.getpixel((x, seam + 2)) == (255, 0, 0)


def test_banner_padding_per_side(fonts):
    def box_width(pad_x, pad_y):
        layer = TextLayer(text="Pad", size=0.1, banner=Banner(enabled=True, color="#FF0000", opacity=1.0,
                                                              width=0.0, pad_x=pad_x, pad_y=pad_y))
        out, _ = render(grey(), FULL, Layout(layers=[layer]), 1000, 1000, ctx(fonts))
        row = [out.getpixel((x, 500)) for x in range(1000)]
        col = [out.getpixel((300, y)) for y in range(1000)]
        return (sum(1 for p in row if p == (255, 0, 0)) > 0,
                next(x for x, p in enumerate(row) if p == (255, 0, 0)),
                next(y for y, p in enumerate(col) if p == (255, 0, 0)) if (255, 0, 0) in col else None)
    _, left_small, _ = box_width(0.1, 0.2)
    _, left_big, _ = box_width(0.6, 0.2)
    assert left_small - left_big == pytest.approx(50, abs=2)            # 0.5 × 100 px more each side


def test_picture_boost(fonts):
    src = Image.new("RGB", (100, 100), (150, 120, 100))
    flat, _ = render(src, FULL, Layout(), 100, 100, ctx(fonts))
    assert flat.getpixel((50, 50)) == (150, 120, 100)
    boosted, _ = render(src, FULL, Layout(), 100, 100, ctx(fonts), boost=1.0)
    r, g, b = boosted.getpixel((50, 50))
    assert r - b > 50                                                    # more colourful


# ---------------------------------------------------------------------------
# Model, presets and the branded layout
# ---------------------------------------------------------------------------

def brand(**kw):
    b = BrandKit(logo_file="channel-logo.png")
    for k, v in kw.items():
        setattr(b, k, v)
    return b


def mod(**kw):
    return projects.create(kw.pop("name", "Pine Harbour"), kw.pop("kind", "map"), kw.pop("brand", brand()),
                           "Bebas Neue", **kw)


def test_unknown_fields_survive_a_round_trip():
    m = mod()
    data = m.to_dict()
    data["future"] = {"a": 1}
    data["thumb_layout"]["layers"][0]["sparkle"] = True
    data["thumb_layout"]["layers"][0]["banner"]["glow"] = 3
    data["thumb_layout"]["layers"].insert(1, {"type": "shape", "name": "arrow"})
    again = ModProject.from_dict(data).to_dict()
    assert again["future"] == {"a": 1}
    assert again["thumb_layout"]["layers"][0]["sparkle"] is True
    assert again["thumb_layout"]["layers"][0]["banner"]["glow"] == 3
    assert again["thumb_layout"]["layers"][1] == {"type": "shape", "name": "arrow"}
    bad = ModProject.from_dict({"name": 5, "previews": "x", "thumb": {"boost": "high"}})
    assert bad.name == "" and bad.previews == [] and bad.thumb.boost == 0.0   # forgiving


def test_builtin_presets(fonts):
    b = brand(colors=["#1B1D21", "#FFFFFF"])
    m = mod(brand=b)
    clean = styles.build("Clean", b, m)
    title = clean.layers[0]
    assert title.follow_name and title.outline.enabled and title.shadow.enabled and title.role == "title"
    assert clean.layers[1].brand_logo and clean.layers[1].outline.enabled
    assert clean.layers[1].outline.color == "#FFFFFF"                    # white outline by default
    banner = styles.build("Banner", b, m).layers[0]
    assert banner.banner.enabled and banner.banner.color == "#1B1D21" and banner.color == "#FFFFFF"
    framed = styles.build("Framed", b, m)
    assert framed.border.enabled and framed.layers[0].outline.enabled
    label = styles.build("Label", b, m).layers[0]
    assert label.all_caps and label.letter_spacing > 0 and label.align == "left"
    assert label.banner.per_line and label.banner.opacity == 1.0 and label.x < 0.2 and label.y < 0.2
    assert label.banner.color == "#FFFFFF" and label.color == "#1B1D21"   # solid box, dark text
    m.accent = "#C0392B"
    assert styles.build("Banner", b, m).layers[0].banner.color == "#C0392B"
    assert styles.build("Framed", b, m).border.color == "#C0392B"
    scratch = styles.scratch(b, m)
    t = scratch.layers[0]
    assert not (t.outline.enabled or t.shadow.enabled or t.banner.enabled or scratch.border.enabled)
    assert not scratch.layers[1].outline.enabled
    for name in styles.BUILTIN:                                          # all of them draw
        render(grey(1920, 1080), Crop(), styles.build(name, b, m), 256, 256, ctx(fonts, name=m.name))


def test_branded_layout_follows_thumbnail_until_edited():
    m = mod()
    logo = m.branded.layers[1]
    assert logo.x == pytest.approx(0.14 * 9 / 16)                           # stays in its corner
    assert logo.width == pytest.approx(0.2 * 9 / 16)                        # same size in height terms
    assert m.branded.layers[0].size == m.thumb_layout.layers[0].size
    m.thumb_layout.layers[0].size = 0.2
    styles.refresh_branded(m)
    assert m.branded.layers[0].size == 0.2
    m.branded_linked = False                                                 # edited in a preview
    m.thumb_layout.layers[0].size = 0.3
    styles.refresh_branded(m)
    assert m.branded.layers[0].size == 0.2
    styles.reset_branded(m)
    assert m.branded_linked and m.branded.layers[0].size == 0.3


def test_name_title_font_and_previews():
    m = mod()
    m.thumb_layout = styles.build("Label", brand(), m)
    m.thumb_layout.layers.append(TextLayer(text="Region pack", role="body", font_family="Segoe UI"))
    m.set_name("Garden Benches")
    assert m.thumb_layout.layers[0].text == "Garden Benches"
    m.thumb_layout.layers.insert(0, TextLayer(role="title", follow_name=True))
    m.set_title_font("Impact", "Regular")
    fams = [l.font_family for l in m.thumb_layout.layers if isinstance(l, TextLayer)]
    assert fams == ["Impact", "Segoe UI", "Segoe UI"]                        # label and body keep theirs
    kinds = [m.add_preview(f"{i}.png").kind for i in range(10)]
    assert kinds[0] == "branded" and set(kinds[1:]) == {"plain"}
    assert m.add_preview("11.png") is None and not m.can_add_preview()
    m.move_preview(0, 9)
    assert m.previews[9].shot == "0.png"
    m.brand_all()
    assert {p.kind for p in m.previews} == {"branded"}


def test_caption_styles(fonts):
    b = brand()
    strip = styles.caption_layer(b, "strip", "Harbour district")
    assert strip.banner.enabled and strip.banner.width == 1.0
    assert strip.y + strip.banner.height / 2 == pytest.approx(1.0)          # hugs the bottom edge
    assert strip.font_family == b.body_family
    over = styles.caption_layer(b, "over", "Harbour district")
    assert not over.banner.enabled and over.shadow.enabled
    m = mod()
    item = m.add_preview("a.png")
    item.kind, item.caption = "caption", "Harbour district"
    caps = styles.captions_for(b, m, item)
    out, hits = render(grey(1920, 1080, 200), Crop(), styles.layout_for(m, item), 1920, 1080, ctx(fonts),
                       captions=caps)
    assert [h.kind for h in hits] == ["caption"]
    assert out.getpixel((5, 1075))[0] < 120                                   # dark strip at the bottom
    assert out.getpixel((5, 900)) == (200, 200, 200)


# ---------------------------------------------------------------------------
# Shared presets
# ---------------------------------------------------------------------------

def test_layout_fixture_reads_into_the_model():
    doc = layout.load(FIXTURES / "YTShot_Riverbend_3.json")
    lay = layout.layout_from_doc(doc, brand_logo="channel-logo.png")
    kinds = [l.type for l in lay.layers]
    assert kinds == ["text", "text", "image"]
    title, sub, logo = lay.layers
    assert title.follow_name and title.role == "title" and title.rotation == -5 and title.align == "left"
    assert sub.text == "Episode 4\nThe new harbour" and sub.role == "body"
    assert logo.brand_logo and logo.outline.width == pytest.approx(0.006)


def test_preset_round_trip_keeps_unknowns_and_strips_internal_fields(tmp_path):
    doc = layout.load(FIXTURES / "Presets" / "Bold title left.json") if (FIXTURES / "Presets").exists() \
        else layout.load(FIXTURES / "Bold title left.json")
    doc["future_setting"] = 42
    doc["layers"][0]["sparkle"] = True
    doc["layers"].insert(1, {"type": "sticker", "name": "arrow"})
    lay = layout.layout_from_doc(doc, brand_logo="channel-logo.png")
    lay.layers[0].letter_spacing, lay.layers[0].all_caps = 0.1, True
    lay.layers[0].banner.per_line = True
    out = layout.preset_doc(lay, "Bold title left", "thumb", base=doc)
    assert out["future_setting"] == 42 and out["format"] == "thumb" and out["format_version"] == 1
    assert out["image"] is None and out["map_name"] == ""
    first = out["layers"][0]
    assert first["sparkle"] is True and first["text"] == "" and first["letter_spacing"] == 0.1
    assert first["all_caps"] is True and first["banner"]["per_line"] is True
    assert "pad_x" in first["banner"] and "pad_y" in first["banner"]
    assert out["layers"][1] == {"type": "sticker", "name": "arrow"}
    assert all("role" not in l and "brand_logo" not in l for l in out["layers"])
    assert out["layers"][-1]["file"] == "channel-logo.png"
    assert out["border"]["enabled"] is False and out["banner_join"] is True


def test_list_presets_puts_matching_format_first(tmp_path):
    lay = styles.build("Clean", brand(), mod())
    layout.save_preset(tmp_path, lay, "Zed thumb", "thumb")
    layout.save_preset(tmp_path, lay, "Any", "")
    layout.save_preset(tmp_path, lay, "Wide", "preview")
    names = [(n, f) for n, _p, f in layout.list_presets(tmp_path, "thumb")]
    assert names == [("Zed thumb", "thumb"), ("Any", "")]
    assert [n for n, *_ in layout.list_presets(tmp_path, "preview")] == ["Wide", "Any"]
    assert not list(tmp_path.rglob("*.tmp"))


# ---------------------------------------------------------------------------
# Projects
# ---------------------------------------------------------------------------

def test_projects_save_load_and_recent(tmp_path):
    a, b = mod(name="Pine Harbour"), mod(name="Garden Benches", kind="asset")
    a.modified, b.modified = 100.0, 200.0
    pa, pb = projects.save(a, tmp_path), projects.save(b, tmp_path)
    assert pa.parent.name == "Projects" and pa.name == f"{a.id}.json"
    assert [r.name for r in projects.list_recent(tmp_path)] == ["Garden Benches", "Pine Harbour"]
    loaded = projects.load(pa)
    assert loaded.to_dict() == a.to_dict()
    data = json.loads(pa.read_text(encoding="utf-8"))
    data["format_version"] = 9
    pa.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(projects.ProjectError):
        projects.load(pa)
    with pytest.raises(projects.ProjectError):
        projects.save(a, tmp_path)                                         # newer file left alone
    assert json.loads(pa.read_text(encoding="utf-8"))["format_version"] == 9
    assert {r.status for r in projects.list_recent(tmp_path)} == {"ok", "too_new"}
    assert not list(tmp_path.rglob("*.tmp"))


# ---------------------------------------------------------------------------
# Export names
# ---------------------------------------------------------------------------

def test_export_names():
    assert naming.thumb_name("Pine: Harbour?", "png") == "Thumbnail_Pine Harbour.png"
    assert naming.preview_image_name("Pine Harbour", "jpg") == "Preview_Pine Harbour.jpg"
    assert naming.screenshot_name("Pine Harbour", 1, "jpg") == "Screenshot_Pine Harbour_01.jpg"
    assert naming.screenshot_name("Pine Harbour", 10, "png") == "Screenshot_Pine Harbour_10.png"
    # a map: Preview Image first, then Screenshots numbered from 01 among themselves
    assert naming.image_names("Pine Harbour", 3, "jpg", is_map=True) == [
        "Preview_Pine Harbour.jpg", "Screenshot_Pine Harbour_01.jpg", "Screenshot_Pine Harbour_02.jpg"]
    # an asset: every image is a Screenshot
    assert naming.image_names("Garden Benches", 2, "jpg", is_map=False) == [
        "Screenshot_Garden Benches_01.jpg", "Screenshot_Garden Benches_02.jpg"]
    assert len(naming.image_names("X", 10, "jpg", is_map=False)) == 10
    assert naming.image_names("X", 10, "jpg", is_map=True)[-1] == "Screenshot_X_09.jpg"
    assert naming.image_names("X", 0, "jpg", is_map=True) == []


def test_image_labels():
    m = mod()
    assert [m.image_label(i) for i in range(3)] == ["Preview Image", "Screenshot 01", "Screenshot 02"]
    m.kind = "asset"
    assert [m.image_label(i) for i in range(3)] == ["Screenshot 01", "Screenshot 02", "Screenshot 03"]


def test_export_plan_recycles_only_this_mods_exports(tmp_path):
    for n in ["Thumbnail_Pine Harbour.png", "thumbnail_pine harbour.JPG",
              "Preview_Pine Harbour.png", "Screenshot_Pine Harbour_01.jpg", "screenshot_pine harbour_02.PNG",
              "Screenshot_Pine Harbour_07.jpg",
              # not this mod's export names: never touched
              "Preview_Pine Harbour_01.jpg", "Preview_Pine Harbour Extra.jpg", "Preview_Pine Harbour_2.jpg",
              "Screenshot_Pine Harbour_1.png", "Screenshot_Pine Harbour Extra_01.jpg",
              "Screenshot_Pine Harbour_2_01.jpg", "Screenshot_Pine Harbour.jpg",
              "Thumbnail_Pine Harbour_2.png", "Thumbnail_Pine.png", "Shot_Thumb_Pine Harbour_2026-12-03_143205.png",
              "Screenshot_Pine Harbour_01.jpg.json", "Preview_Pine Harbour.jpg.json"]:
        (tmp_path / n).write_bytes(b"x")
    plan = naming.plan_export(tmp_path, "Pine Harbour", thumb_fmt="png", preview_count=3, preview_fmt="jpg")
    assert plan.thumb.name == "Thumbnail_Pine Harbour.png"
    assert [p.name for p in plan.previews] == ["Preview_Pine Harbour.jpg", "Screenshot_Pine Harbour_01.jpg",
                                               "Screenshot_Pine Harbour_02.jpg"]
    assert sorted(p.name.lower() for p in plan.recycle) == sorted(n.lower() for n in [
        "Thumbnail_Pine Harbour.png", "thumbnail_pine harbour.JPG", "Preview_Pine Harbour.png",
        "Screenshot_Pine Harbour_01.jpg", "screenshot_pine harbour_02.PNG", "Screenshot_Pine Harbour_07.jpg"])
    assert all(naming.is_this_mods_export(p, "Pine Harbour") for p in plan.recycle)
    for other in ("Screenshot_Pine Harbour_1.png", "Preview_Pine Harbour_01.jpg", "Preview_Pine Harbour_2.jpg"):
        assert not naming.is_this_mods_export(tmp_path / other, "Pine Harbour")
    only_thumb = naming.plan_export(tmp_path, "Pine Harbour", thumb_fmt="jpg")
    assert len(only_thumb.recycle) == 2 and only_thumb.previews == []


def test_switching_to_asset_recycles_the_old_preview_image(tmp_path):
    for n in ["Preview_Pine Harbour.jpg", "Screenshot_Pine Harbour_01.jpg"]:
        (tmp_path / n).write_bytes(b"x")
    plan = naming.plan_export(tmp_path, "Pine Harbour", preview_count=2, preview_fmt="jpg", is_map=False)
    assert [p.name for p in plan.previews] == ["Screenshot_Pine Harbour_01.jpg", "Screenshot_Pine Harbour_02.jpg"]
    assert sorted(p.name for p in plan.recycle) == ["Preview_Pine Harbour.jpg", "Screenshot_Pine Harbour_01.jpg"]


# ---------------------------------------------------------------------------
# Image rules
# ---------------------------------------------------------------------------

def test_image_rules(tmp_path):
    good = tmp_path / "logo.png"
    circle().save(good)
    images.check_image(good)
    fake = tmp_path / "fake.png"
    fake.write_text("not an image")
    gif = tmp_path / "anim.png"
    Image.new("RGB", (10, 10)).save(gif, "GIF")
    big = tmp_path / "big.webp"
    with open(big, "wb") as fh:
        fh.truncate(images.MAX_BYTES + 1)
    other = tmp_path / "logo.bmp"
    Image.new("RGB", (10, 10)).save(other)
    for bad, words in [(fake, "isn't a working"), (gif, "isn't really"), (big, "20 MB"), (other, "only PNG")]:
        with pytest.raises(images.ImageRuleError, match=words):
            images.check_image(bad)


def test_add_to_images_reuses_same_file_and_renames_clashes(tmp_path):
    data = tmp_path / "data"
    src = tmp_path / "logo.png"
    circle().save(src)
    assert images.add_to_images(src, data) == "logo.png"
    assert images.add_to_images(src, data) == "logo.png"                    # same file: reused
    other = tmp_path / "other" / "logo.png"
    other.parent.mkdir()
    circle(colour=(255, 0, 0, 255)).save(other)
    assert images.add_to_images(other, data) == "logo_2.png"
    assert not list(data.rglob("*.tmp"))
    with pytest.raises(images.ImageRuleError):
        bad = tmp_path / "bad.jpg"
        bad.write_text("x")
        images.add_to_images(bad, data)


# ---------------------------------------------------------------------------
# Guides and settings
# ---------------------------------------------------------------------------

def test_guides_match_the_shared_doc():
    assert guides.lines("thirds") == [(1 / 3, 0, 1 / 3, 1), (2 / 3, 0, 2 / 3, 1),
                                      (0, 1 / 3, 1, 1 / 3), (0, 2 / 3, 1, 2 / 3)]
    assert guides.lines("centre") == [(0.5, 0, 0.5, 1), (0, 0.5, 1, 0.5)]
    assert [l[0] for l in guides.lines("golden")[:2]] == [0.382, 0.618]
    assert guides.lines("diagonals") == [(0, 0, 1, 1), (1, 0, 0, 1)]
    assert guides.lines("none") == []
    assert guides.lines("spiral") == guides.lines("thirds")                 # unknown: thirds, like PMO
    assert guides.lines(False) == guides.lines("thirds")
    assert guides.margin_rect(5) == (0.05, 0.05, 0.95, 0.95)
    assert guides.margin_rect(80)[0] == 0.25
    assert guides.LINE_RGBA == (255, 255, 255, 191) and guides.MARGIN_RGBA == (123, 216, 143, 230)
    xs, ys = guides.snap_targets("thirds", True, 5)
    assert xs == [0.05, 1 / 3, 0.5, 2 / 3, 0.95]


def test_settings_start_fresh_and_keep_unknown_fields(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    old = tmp_path / "ModShot" / "settings.json"
    old.parent.mkdir(parents=True)
    old.write_text(json.dumps({"first_run_done": True, "source_dir": "C:/old"}))
    s = Settings.load()
    assert not s.first_run_done and s.guides["guides"] == "thirds"           # 1.x settings never read
    s.brand.logo_file = "logo.png"
    s.save()
    raw = json.loads(Settings.path().read_text(encoding="utf-8"))
    raw["future"] = [1, 2]
    raw["brand"]["sparkle"] = True
    Settings.path().write_text(json.dumps(raw), encoding="utf-8")
    s = Settings.load()
    s.theme = "dark"
    s.save()
    raw = json.loads(Settings.path().read_text(encoding="utf-8"))
    assert raw["future"] == [1, 2] and raw["brand"]["sparkle"] is True and raw["theme"] == "dark"
    assert Settings.path().name == "settings-2.json"
    assert json.loads(old.read_text())["source_dir"] == "C:/old"              # 1.x file untouched
    assert not list(tmp_path.rglob("*.tmp"))


def test_edited_ago():
    from modshot.core.files import ago
    now = 1_800_000_000.0
    assert ago(now - 5, now) == "just now"
    assert ago(now - 300, now) == "5 min ago"
    assert ago(now - 2 * 3600, now) == "2 h ago"
    assert ago(now - 30 * 3600, now) == "yesterday"
    assert "," not in ago(now - 5 * 24 * 3600, now)
    assert ago(now - 400 * 24 * 3600, now).endswith(", 2025")


def test_changing_the_accent_recolours_boxes_and_frame():
    b = brand(colors=["#1B1D21", "#FFFFFF"])
    m = mod(brand=b)
    m.thumb_layout = styles.build("Banner", b, m)
    m.thumb_layout.border.enabled, m.thumb_layout.border.color = True, "#1B1D21"
    styles.refresh_branded(m)
    styles.change_accent(b, m, "#F5D76E")                     # a light accent
    t = m.thumb_layout.layers[0]
    assert t.banner.color == "#F5D76E" and t.color == "#1B1D21"   # dark text on a light box
    assert m.thumb_layout.border.color == "#F5D76E" and m.branded.layers[0].banner.color == "#F5D76E"
    styles.change_accent(b, m, "")                            # cleared: back to the first usual colour
    assert m.thumb_layout.layers[0].banner.color == "#1B1D21" and m.accent == ""


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------

def _export_mod(tmp_path, n_previews=2):
    shot = tmp_path / "shot.png"
    Image.new("RGB", (2560, 1440), (40, 120, 60)).save(shot)
    m = mod()
    m.thumb.shot = str(shot)
    for _ in range(n_previews):
        m.add_preview(str(shot))
    return m


def test_build_exports_uses_the_format_sizes_and_types(tmp_path, fonts):
    from modshot.core import exporting
    m = _export_mod(tmp_path)
    m.previews[1].kind, m.previews[1].caption = "caption", "Harbour"
    plan = exporting.plan_for(m, tmp_path, thumb=True, previews=True)
    items = exporting.build_exports(m, brand(), ctx(fonts, name=m.name), plan, lambda p: Image.open(p))
    assert [i.path.name for i in items] == ["Thumbnail_Pine Harbour.png", "Preview_Pine Harbour.jpg",
                                            "Screenshot_Pine Harbour_01.jpg"]
    import io
    thumb = Image.open(io.BytesIO(items[0].data.data))
    assert thumb.size == (1024, 1024) and thumb.format == "PNG"
    prev = Image.open(io.BytesIO(items[1].data.data))
    assert prev.size == (1920, 1080) and prev.format == "JPEG"
    assert all(i.data.size <= 2 * 1024 * 1024 for i in items[1:])
    m.export.preview_w = m.export.preview_h = 0                       # original size
    assert exporting.preview_size(m.export, 2560, 1440, m.previews[0].crop) == (2560, 1440)


def test_write_exports_recycles_only_this_mods_files_first(tmp_path, fonts):
    from modshot.core import exporting
    m = _export_mod(tmp_path, 1)
    for n in ["Thumbnail_Pine Harbour.jpg", "Preview_Pine Harbour.jpg", "Screenshot_Pine Harbour_01.jpg",
              "Screenshot_Pine Harbour Extra_01.jpg"]:
        (tmp_path / n).write_bytes(b"old")
    plan = exporting.plan_for(m, tmp_path, thumb=True, previews=True)
    items = exporting.build_exports(m, brand(), ctx(fonts, name=m.name), plan, lambda p: Image.open(p))
    binned = []

    def fake_bin(paths):
        for p in paths:
            binned.append(p.name)
            p.rename(tmp_path / (p.name + ".binned"))
    written, recycled = exporting.write_exports(items, plan, m.name, fake_bin)
    assert sorted(binned) == ["Preview_Pine Harbour.jpg", "Screenshot_Pine Harbour_01.jpg",
                              "Thumbnail_Pine Harbour.jpg"]
    assert (tmp_path / "Screenshot_Pine Harbour Extra_01.jpg").read_bytes() == b"old"
    assert (tmp_path / "Thumbnail_Pine Harbour.png").stat().st_size > 1000
    assert (tmp_path / "Preview_Pine Harbour.jpg").read_bytes() != b"old"
    assert not (tmp_path / "Screenshot_Pine Harbour_01.jpg").exists()     # one image: only the Preview Image
    assert not list(tmp_path.glob("*.tmp"))
    # a recycle list with someone else's file is refused before anything happens
    plan.recycle.append(tmp_path / "Screenshot_Pine Harbour Extra_01.jpg")
    with pytest.raises(exporting.ExportError):
        exporting.write_exports(items, plan, m.name, fake_bin)


def test_asset_exports_are_all_screenshots(tmp_path, fonts):
    from modshot.core import exporting
    m = _export_mod(tmp_path, 2)
    m.kind = "asset"
    plan = exporting.plan_for(m, tmp_path, thumb=False, previews=True)
    assert [p.name for p in plan.previews] == ["Screenshot_Pine Harbour_01.jpg", "Screenshot_Pine Harbour_02.jpg"]


def test_failed_recycle_writes_nothing(tmp_path, fonts):
    from modshot.core import exporting, recycle
    m = _export_mod(tmp_path, 0)
    (tmp_path / "Thumbnail_Pine Harbour.png").write_bytes(b"old")
    plan = exporting.plan_for(m, tmp_path, thumb=True, previews=False)
    items = exporting.build_exports(m, brand(), ctx(fonts, name=m.name), plan, lambda p: Image.open(p))

    def broken_bin(paths):
        raise recycle.RecycleError("No Recycle Bin.")
    with pytest.raises(exporting.ExportError):
        exporting.write_exports(items, plan, m.name, broken_bin)
    assert (tmp_path / "Thumbnail_Pine Harbour.png").read_bytes() == b"old"


# ---------------------------------------------------------------------------
# Picture tone, guides switch, text outline memory
# ---------------------------------------------------------------------------

def test_advanced_tone(fonts):
    from modshot.core.render import boost_picture
    src = Image.new("RGB", (10, 10), (100, 100, 100))
    assert boost_picture(src, 0.0, (0.0, 0.0, 0.0)).getpixel((5, 5)) == (100, 100, 100)
    assert boost_picture(src, 0.0, (0.5, 0.0, 0.0)).getpixel((5, 5))[0] > 110
    assert boost_picture(src, 0.0, (-0.5, 0.0, 0.0)).getpixel((5, 5))[0] < 90
    p = ModProject().thumb
    p.brightness, p.contrast, p.saturation, p.boost = 0.2, -0.1, 0.3, 0.5
    assert p.tone() == (0.2, -0.1, 0.3)
    q = PreviewItem()
    q.copy_tone(p)
    assert (q.boost, q.tone()) == (0.5, (0.2, -0.1, 0.3))
    again = ModProject.from_dict(ModProject(thumb=p).to_dict())
    assert again.thumb.tone() == (0.2, -0.1, 0.3)


def test_guides_switch_keeps_none_and_remembers_the_type():
    from modshot.core import guides
    g = dict(guides.DEFAULTS)
    guides.set_type(g, "golden")
    assert g["guides"] == "golden"
    guides.set_on(g, False)
    assert g["guides"] == "none" and not guides.is_on(g) and guides.current_type(g) == "golden"
    guides.set_type(g, "diagonals")            # changing the type while off keeps it off
    assert g["guides"] == "none"
    guides.set_on(g, True)
    assert g["guides"] == "diagonals"
    assert "none" not in guides.TYPES


def test_text_outline_setting_defaults_off(tmp_path):
    s = Settings.load(tmp_path / "missing.json")
    assert s.text_outline["enabled"] is False
    s.text_outline["enabled"] = True
    s.save(tmp_path / "s.json")
    assert Settings.load(tmp_path / "s.json").text_outline["enabled"] is True


def test_filmstrip_drag_order():
    from modshot.ui.filmstrip import TileList
    ids = ["a", "b", "c", "d"]
    assert TileList.moved(ids, "c", 0) == ["c", "a", "b", "d"]          # to the front: the new Preview Image
    assert TileList.moved(ids, "a", 4) == ["b", "c", "d", "a"]          # to the end
    assert TileList.moved(ids, "a", 2) == ["b", "a", "c", "d"]
    assert TileList.moved(ids, "b", 1) == ids and TileList.moved(ids, "b", 2) == ids   # dropped in place
    assert TileList.moved(ids, "x", 0) == ids


def test_capture_extras_group_with_their_shot():
    from modshot.core import files
    shot = "Shot_Thumb_Pine_Harbour_2026-12-03_143205"
    assert files.capture_group(f"{shot}.png") == (shot.lower(), "")
    assert files.capture_group(f"{shot}_preview.jpg") == (shot.lower(), "_preview")
    assert files.capture_group(f"{shot}_crop.png") == (shot.lower(), "_crop")
    assert files.capture_group("Shot_Preview_2026-12-03_143205_2_crop.PNG")[1] == "_crop"   # no name, _2
    assert files.is_capture_extra(f"{shot}_preview.jpg") and files.is_capture_extra(f"{shot}_crop.png")
    assert not files.is_capture_extra(f"{shot}.png")
    # not captures: ordinary images keep showing, whatever they end with
    for n in ("holiday_crop.png", "Shot_Thumb_pretty_crop.png", "Shot_Other_2026-12-03_143205_crop.png",
              "01-October-20-18-07-01.png"):
        assert not files.is_capture_extra(n), n
    assert files.is_capture_extra("YTShot_Fernie_3_preview.jpg")
