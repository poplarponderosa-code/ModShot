"""Phase 3 core: shapes, spotlight, split layouts, line colours, shot files, YouTube export."""
import json
import os
import re
import time
from pathlib import Path

import pytest
from PIL import Image

from modshot.core import exporting, layout as shared, library, projects, shapes, shotfile, split, styles, youtube
from modshot.core.fonts import FontResolver
from modshot.core.model import (PREVIEW, THUMB, YOUTUBE, BrandKit, Crop, ImageLayer, Layout, ModProject, Picture,
                                Split, TextLayer, YouTubeProject)
from modshot.core.render import EMPTY_SLOT, RenderContext, render, render_split

T = "Shot_Thumb_Pine_2026-12-03_143205"
Y = "Shot_YouTube_Harbour_2026-12-03_143400"
OLD = "YTShot_Riverbend_3"
CTX = RenderContext(FontResolver({}))


def pic(path, size=(160, 90), colour=(90, 120, 60)):
    Image.new("RGB", size, colour).save(path)
    return str(path)


def doc(fmt, text="Made in the game", version=2, **kw):
    d = {"format_version": version, "created_by": "Photo Mode Overlay 2.0.2", "map_name": "Harbour",
         "format": fmt, "preset": "Mine", "image": {"file": "x.png", "width": 1, "height": 1, "later": 1},
         "overlays": {"guides": "golden", "margins": True, "margin_pct": 7, "timestamp_zone": False, "new_row": 3},
         "crop": {"x": 0, "y": 0, "w": 1, "h": 1}, "future": {"keep": 1},
         "layers": [{"type": "text", "id": "a", "text": text, "x": .5, "y": .5, "size": .1, "glow": 4},
                    {"type": "sticker", "n": 1}]}
    d.update(kw)
    return d


@pytest.fixture
def shots(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    d = tmp_path / "shots"
    d.mkdir()
    for n in (T, Y, OLD, "05-December-10-00-00"):
        pic(d / f"{n}.png")
    (d / f"{Y}.json").write_text(json.dumps(doc("youtube")), encoding="utf-8")
    return d


def read(shots, name):
    return json.loads((shots / f"{name}.json").read_text(encoding="utf-8"))


# -- drawing ---------------------------------------------------------------------------

def test_every_shape_draws_in_its_colour_and_flips(tmp_path):
    src = Image.new("RGB", (160, 90), "black")
    for name in shapes.NAMES:
        lay = Layout(layers=[ImageLayer(shape=name, fill="#FF0000", width=0.5)])
        img, hits = render(src, Crop(), lay, 160, 90, CTX)
        assert max(p[0] for p in img.get_flattened_data()) > 250 and max(p[1] for p in img.get_flattened_data()) < 10, name
        assert hits[0].kind == "image"
    a, b = shapes.picture("arrow", "#FF0000"), shapes.picture("arrow", "#FF0000", flip_x=True)
    assert a.tobytes() != b.tobytes() and a.size == b.size
    name = shapes.share("pin", tmp_path)
    target = tmp_path / "Images" / name
    assert Image.open(target).mode == "RGBA"
    target.write_bytes(b"mine")
    assert shapes.share("pin", tmp_path) == name and target.read_bytes() == b"mine"     # never replaced


def test_spotlight_darkens_away_from_its_point_and_follows_the_crop():
    src = Image.new("RGB", (160, 90), "white")

    def at(crop, spot, x, y):
        return render(src, crop, Layout(), 320, 180, CTX, spot=spot)[0].getpixel((x, y))[0]
    assert at(Crop(), (0.0, 0.1, 0.1), 319, 179) == 255
    assert at(Crop(), (1.0, 0.1, 0.5), 32, 90) == 255 and at(Crop(), (1.0, 0.1, 0.5), 310, 90) < 60
    right = Crop(x=0.5, y=0.25, w=0.5, h=0.5)
    assert at(right, (1.0, 0.75, 0.5), 160, 90) == 255                  # the same spot of the screenshot
    img = render(src, Crop(), Layout(), 320, 180, CTX, spot=(1.0, 0.0, 0.5))[0]
    row = [img.getpixel((x, 90))[0] for x in range(320)]
    assert max(abs(a - b) for a, b in zip(row, row[1:])) < 8            # no hard edge


def test_each_line_can_have_its_colour():
    t = TextLayer.from_dict({"type": "text", "text": "AB\nCD", "line_colors": ["", "#00FF00", 5], "color": "#FF0000"})
    assert [t.line_color(i) for i in range(4)] == ["#FF0000", "#00FF00", "#FF0000", "#FF0000"]
    t.size = 0.3
    img, _ = render(Image.new("RGB", (160, 90)), Crop(), Layout(layers=[t]), 160, 90, CTX)
    top, bottom = img.crop((0, 0, 160, 45)), img.crop((0, 45, 160, 90))
    assert max(p[0] for p in top.get_flattened_data()) > 200 and max(p[1] for p in bottom.get_flattened_data()) > 200


@pytest.mark.parametrize("s,n", [(Split(), 1), (Split("two"), 2), (Split("two", slanted=True), 2),
                                 (Split("strips", count=4), 4), (Split("strips", count=99), 5), (Split("grid"), 4)])
def test_slots_cover_the_image_once(s, n):
    areas = split.areas(s)
    assert len(areas) == n == YouTubeProject(split=s).slot_count
    for i, a in enumerate(areas):
        assert split.slot_at(s, *split.centre(a)) == i
    colours = [(40 * i + 30, 200 - 30 * i, 90) for i in range(n)]
    s.line_width = 0
    img, _ = render_split(s, [Picture() for _ in areas], [Image.new("RGB", (160, 90), c) for c in colours],
                          Layout(), 320, 180, CTX)
    for a, c in zip(areas, colours):
        x, y = split.centre(a)
        assert img.getpixel((int(x * 320), int(y * 180))) == c
    assert EMPTY_SLOT not in set(img.get_flattened_data())
    s.line_width, s.line_color = 0.05, "#FF00FF"
    img, _ = render_split(s, [Picture() for _ in areas], [None] * n, Layout(), 320, 180, CTX)
    for (ax, ay), (bx, by) in split.lines(s):
        assert img.getpixel((int((ax + bx) / 2 * 320), int((ay + by) / 2 * 180))) == (255, 0, 255)


# -- shot files --------------------------------------------------------------------------

def test_saving_edits_keeps_everything_else(shots):
    path = shots / f"{Y}.png"
    shot = library.read_shot(path)
    shot.layout.layers[0].text = "Edited"
    shot.layout.layers.append(TextLayer(text="  "))
    shot.layout.layers.append(ImageLayer(file="logo.png", brand_logo=True))
    p = Picture(spotlight=0.4, boost=0.2)
    assert shotfile.may_write(path, YOUTUBE, True, shots)
    assert shotfile.save_edits(path, p, shot.layout, YOUTUBE, "New name")
    d = read(shots, Y)
    assert d["format_version"] == 2 and d["created_by"].startswith("ModShot") and d["map_name"] == "New name"
    assert d["future"] == {"keep": 1} and d["overlays"]["new_row"] == 3 and d["overlays"]["guides"] == "golden"
    assert d["image"] == {"file": f"{Y}.png", "width": 160, "height": 90, "later": 1}
    assert [x["type"] for x in d["layers"]] == ["text", "sticker", "image"]          # no empty text
    assert d["layers"][0]["text"] == "Edited" and d["layers"][0]["glow"] == 4
    assert not {"role", "brand_logo", "shape", "fill", "line_colors"} & {k for x in d["layers"] for k in x}
    assert not shotfile.save_edits(path, p, shot.layout, YOUTUBE, "New name")       # nothing changed
    assert not list(shots.glob("*.tmp"))
    again = library.read_shot(path)
    assert (again.look.spotlight, again.look.boost, again.name) == (0.4, 0.2, "New name")


def test_a_design_from_the_game_is_never_lost(shots):
    path = shots / f"{Y}.png"
    assert not shotfile.may_write(path, YOUTUBE, False, shots)              # it has a design that isn't this one
    assert not shotfile.may_write(path, THUMB, True, shots)                 # another format
    assert not shotfile.may_write(path, YOUTUBE, True, shots.parent)        # not in the Screenshots folder
    assert not shotfile.may_write(shots / "05-December-10-00-00.png", YOUTUBE, True, shots)
    newer = json.dumps(doc("youtube", version=3))
    (shots / f"{Y}.json").write_text(newer, encoding="utf-8")
    assert not shotfile.may_write(path, YOUTUBE, True, shots)
    with pytest.raises(shared.LayoutError):
        shotfile.save_edits(path, Picture(), Layout(), YOUTUBE, "x")
    assert (shots / f"{Y}.json").read_text(encoding="utf-8") == newer


def test_a_shot_without_a_layout_file_gets_one(shots):
    path = shots / f"{T}.png"
    assert shotfile.may_write(path, THUMB, False, shots)
    assert shotfile.save_edits(path, Picture(), Layout(layers=[TextLayer(text="Hi")]), THUMB, "Pine",
                               {"guides": "none", "margins": True, "margin_pct": 9, "guides_type": "golden"})
    d = read(shots, T)
    assert d["format"] == "thumb" and d["crop"] == {"x": 0.21875, "y": 0.0, "w": 0.5625, "h": 1.0}
    assert d["overlays"] == {"guides": "none", "margins": True, "margin_pct": 9, "logo_text": True, "crop_tint": True,
                             "crop_tint_opacity": 0.6, "pdx_badge": True}
    assert "guides" not in d


def test_old_ytshots_stay_format_1(shots):
    path = shots / f"{OLD}.png"
    lay = Layout(layers=[TextLayer(text="Hi")])
    assert shotfile.save_edits(path, Picture(), lay, YOUTUBE, "Riverbend")
    d = read(shots, OLD)
    assert d["format_version"] == 1 and "crop" not in d and "overlays" not in d and d["guides"]["thirds"] is True
    before = (shots / f"{OLD}.json").read_bytes()
    assert not shotfile.save_edits(path, Picture(crop=Crop(0, 0, .5, .5)), lay, YOUTUBE, "Riverbend")   # can't hold a crop
    assert (shots / f"{OLD}.json").read_bytes() == before


def test_new_shot_from_a_screenshot(shots, tmp_path):
    src = Path(pic(tmp_path / "wide.jpg", (400, 100)))
    before = src.read_bytes()
    a = shotfile.make_shot(src, shots, YOUTUBE, "Lake: Town_2")
    b = shotfile.make_shot(src, shots, YOUTUBE, "Lake: Town_2")
    c = shotfile.make_shot(src, shots, THUMB)
    assert re.fullmatch(r"Shot_YouTube_Lake Town_2_\d{4}-\d\d-\d\d_\d{6}\.png", a.name)
    assert b.stem == a.stem + "_2" and re.fullmatch(r"Shot_Thumb_\d{4}-\d\d-\d\d_\d{6}\.png", c.name)
    assert library.shot_format(b.name) == (YOUTUBE, "Lake Town_2")
    assert Image.open(a).size == (178, 100) and src.read_bytes() == before
    d = json.loads(a.with_suffix(".json").read_text(encoding="utf-8"))
    assert d["format_version"] == 2 and d["layers"] == [] and d["map_name"] == "Lake: Town_2"
    assert shotfile.may_write(a, YOUTUBE, False, shots)


def test_only_the_shot_whose_design_is_used_is_written_back(shots):
    mod = projects.create("Pine", "map", BrandKit(), "Arial")
    for n in "ab":
        name = f"Shot_Preview_{n}_2026-12-03_150000"
        pic(shots / f"{name}.png")
        (shots / f"{name}.json").write_text(json.dumps(doc("preview", text=n)), encoding="utf-8")
        library.add_to_mod(mod, library.read_shot(shots / f"{name}.png"), PREVIEW, use_layout=True)
    assert [p.own_layout for p in mod.previews] == [False, True]        # b's design replaced a's in the mod
    library.add_to_mod(mod, library.read_shot(shots / f"{Y}.png"), PREVIEW, use_layout=False)
    assert mod.previews[2].own_layout is False


# -- YouTube thumbnails --------------------------------------------------------------------

def test_youtube_project_round_trip_and_shot(shots):
    yt = youtube.create("Harbour", BrandKit(), "Georgia")
    assert yt.layout.layers[0].text == "Harbour"
    youtube.use_shot(yt, library.read_shot(shots / f"{Y}.png"))
    assert yt.layout.layers[0].text == "Made in the game" and yt.slots[0].own_layout
    yt.extra["later"] = 1
    path = projects.save(yt)
    again = projects.load(path)
    assert isinstance(again, YouTubeProject) and again.to_dict() == yt.to_dict()
    assert projects.youtube_with_shot(shots / f"{Y}.png") == path
    assert projects.list_recent() == [] and projects.list_recent(kind=projects.YOUTUBE_DIR)[0].thumb_shot
    assert projects.shots_in_mods()[os.path.normcase(str(shots / f"{Y}.png"))] == ["Harbour (YouTube)"]
    yt.split = Split("two")
    other = library.read_shot(shots / f"{T}.png")
    youtube.use_shot(yt, other, 1)
    assert yt.layout.layers[0].text == "Made in the game" and yt.slots[1].shot == other.path


def test_youtube_sizes():
    yt = YouTubeProject()
    assert youtube.export_size(yt, [(2560, 1440)]) == (2560, 1440)
    yt.slot(0).crop = Crop(0.25, 0.25, 0.5, 0.5)
    assert youtube.export_size(yt, [(2560, 1440)]) == (1280, 720)
    yt.split = Split("strips", count=3)
    assert youtube.export_size(yt, [(2560, 1440)] * 3) == (2560, 1440)
    yt.export.width, yt.export.height = 3840, 2160
    assert youtube.export_size(yt, [(2560, 1440)] * 3) == (3840, 2160)
    opts = youtube.size_options(2560, 1440)
    assert opts[0] == ("Original (2560 × 1440)", 0, 0) and "upscaled" in opts[3][0] and "upscaled" not in opts[1][0]


def test_youtube_export_replaces_only_its_own_file(shots, tmp_path):
    out = tmp_path / "yt"
    out.mkdir()
    for n in ("YouTube_Harbour.jpg", "YouTube_Harbour.png", "YouTube_Harbour_2.png", "YouTube_Harbour Town.png"):
        (out / n).write_bytes(b"old")
    yt = youtube.create("Harbour", BrandKit(), "Arial")
    yt.slot(0).shot = str(shots / f"{Y}.png")
    plan = youtube.plan_export(out, yt.name, "png")
    assert [p.name for p in plan.recycle] == ["YouTube_Harbour.jpg", "YouTube_Harbour.png"]
    items = youtube.build_export(yt, CTX, plan, lambda p: Image.open(p).convert("RGB").resize((1920, 1080)))
    binned = []

    def fake(paths):
        for p in paths:
            binned.append(p.name)
            p.unlink()
    written, _ = exporting.write_exports(items, plan, yt.name, fake, youtube.is_this_export)
    assert written == [out / "YouTube_Harbour.png"] and Image.open(written[0]).size == (1920, 1080)
    assert len(binned) == 2 and (out / "YouTube_Harbour_2.png").read_bytes() == b"old"
    assert not items[0].over_limit and items[0].limit == 50 * 1024 * 1024
    plan.recycle = [out / "YouTube_Harbour Town.png"]
    with pytest.raises(exporting.ExportError):
        exporting.write_exports(items, plan, yt.name, fake, youtube.is_this_export)


def test_accent_works_on_a_youtube_thumbnail():
    yt = youtube.create("Harbour", BrandKit(), "Arial", preset="Banner")
    styles.change_accent(BrandKit(), yt, "#FF0000")
    assert yt.layout.layers[0].banner.color == "#FF0000"
    assert isinstance(ModProject().layouts(), list) and time.time() - yt.modified < 60
