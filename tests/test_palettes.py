"""Palettes: the built-in ones, Color Hunt links, Apply palette, and every colour picker's order."""
import pytest
from PySide6.QtWidgets import QColorDialog

from modshot.core import palettes, projects, styles, youtube
from modshot.core.model import BrandKit, ImageLayer, ModProject, Palette, YouTubeProject
from modshot.ui.colour_picker import ColourPopup, PalettePopup
from test_phase3_ui import win  # noqa: F401  (fixture)

LINK = "colorhunt.co/palette/f9ed69f08a5db83b5e6a2c70"
FOUR = ["#F9ED69", "#F08A5D", "#B83B5E", "#6A2C70"]


# -- the built-in palettes and links -----------------------------------------------------

def test_fifty_built_in_palettes_whose_links_hold_their_colours():
    found = palettes.builtin()
    assert len(found) == 50 and all(len(p.colors) == 4 for p in found)
    assert found[0].name == "Color Hunt #1"
    for p in found:
        assert palettes.from_link(p.source).colors == p.colors
        assert palettes.from_link(p.source).name == p.name


@pytest.mark.parametrize("text", [
    LINK, f"https://{LINK}", f"http://www.{LINK}/", f"  https://{LINK}\n", f"https://{LINK}?ref=x#top",
    "HTTPS://ColorHunt.co/palette/F9ED69F08A5DB83B5E6A2C70"])
def test_a_color_hunt_link_gives_its_four_colours(text):
    assert palettes.from_link(text).colors == FOUR


@pytest.mark.parametrize("text", [
    "", None, "colorhunt.co", "https://colorhunt.co/palettes/popular", "https://colorhunt.co/palette/12345",
    f"https://{LINK}ff", f"https://{LINK[:-1]}", "https://colorhunt.co/palette/g9ed69f08a5db83b5e6a2c70",
    f"https://example.com/{LINK}", f"https://not{LINK}", "f9ed69f08a5db83b5e6a2c70"])
def test_anything_else_is_refused(text):
    assert palettes.from_link(text) is None


# -- storing and applying -------------------------------------------------------------------

@pytest.mark.parametrize("kind", [ModProject, YouTubeProject])
def test_the_palette_is_kept_in_the_project(kind):
    p = kind.from_dict({"accent": "#C0392B", "palette": {"name": "Mine", "colors": ["#abcdef", "red", 3], "x": 1}})
    assert p.palette.colors == ["#ABCDEF"]
    out = p.to_dict()
    assert out["palette"]["x"] == 1 and out["accent"] == "#C0392B"    # nothing in an older file is lost
    assert kind().palette.colors == []


@pytest.mark.parametrize("box, ink", [("#F9ED69", "#000000"), ("#6A2C70", "#FFFFFF"), ("#FF0000", "#000000"),
                                      ("#757575", "#FFFFFF"), ("#767676", "#000000")])
def test_text_on_boxes_is_whichever_reads_better(box, ink):
    assert styles.black_or_white(box) == ink


def test_apply_palette_recolours_boxes_and_frame_only():
    mod = projects.create("Harbour", "map", BrandKit(), "Arial", preset="Banner")
    title = mod.thumb_layout.layers[0]
    title.line_colors = ["#FF0000"]
    before = title.banner.color
    mod.palette = Palette(colors=list(FOUR))
    assert title.banner.color == before                              # choosing it changes nothing
    assert styles.apply_palette(mod)
    for layout in mod.layouts():
        t = layout.layers[0]
        assert t.banner.color == FOUR[0] and t.color == "#000000" and not t.line_colors
        assert layout.border.color != FOUR[0]                        # no frame showing
    plain = youtube.create("Harbour", BrandKit(), "Arial", preset="Clean")
    plain.palette = Palette(colors=list(FOUR))
    assert not styles.apply_palette(plain) and plain.layout.layers[0].color == "#FFFFFF"
    plain.layout.border.enabled = True
    assert styles.apply_palette(plain) and plain.layout.border.color == FOUR[0]


# -- every colour picker's order ---------------------------------------------------------------

def test_the_order_in_every_colour_picker():
    mod = projects.create("Harbour", "map", BrandKit(), "Arial", preset="Clean")
    mod.palette = Palette(colors=list(FOUR))
    mod.thumb_layout.layers.append(ImageLayer(shape="circle", fill="#00FF00"))
    for c in ("#111111", "#222222", "#111111", FOUR[0], "#2E86DE"):      # picked in this order
        palettes.note_used(mod, c)
    got = palettes.picker_groups(mod, ["#2e86de", "#FFD23F"])
    assert got == [("Black and white", ["#000000", "#FFFFFF"]), ("Palette", FOUR),
                   ("Usual colours", ["#2E86DE", "#FFD23F"]),
                   ("Used here", ["#111111", "#222222", "#00FF00"])]    # newest first, nothing twice
    for n in range(12):
        palettes.note_used(mod, f"#0000{n:02d}")
    used = palettes.picker_groups(mod, [])[-1][1]
    assert len(used) == 8 and used[0] == "#000011"


def test_no_palette_and_no_project():
    assert [n for n, _ in palettes.picker_groups(None, ["#2E86DE"])] == ["Black and white", "Usual colours"]


# -- in the window ---------------------------------------------------------------------------------

def test_palette_in_the_editor(win, monkeypatch):  # noqa: F811
    mod = projects.create("Harbour", "map", win.ctx.settings.brand, "Arial", preset="Banner")
    projects.save(mod)
    win.open_project(mod)
    ed = win.editor
    assert ed.palette_button.toolTip() == ("Palette: a set of colours for this mod, offered in every colour "
                                           "picker.")
    assert ed.palette_button.text() == "No palette" and not ed.sec_style.palette_apply.isEnabled()
    box = ed.mod.thumb_layout.layers[0].banner.color

    pop = ed.palette_button.open()
    assert isinstance(pop, PalettePopup) and len(pop.tiles) == 50
    pop.link.setText("nonsense")
    pop.use.click()
    assert pop.isVisible() and pop.problem.isVisible() and not ed.mod.palette.colors
    pop.link.setText(LINK)
    pop.use.click()
    assert ed.mod.palette.colors == FOUR and ed.mod.thumb_layout.layers[0].banner.color == box
    ed._record()

    ed.sec_style.palette_apply.click()
    assert ed.mod.thumb_layout.layers[0].banner.color == FOUR[0]
    ed.undo()
    assert ed.mod.thumb_layout.layers[0].banner.color == box and ed.mod.palette.colors == FOUR
    ed.undo()
    assert ed.palette_button.text() == "No palette"
    ed.redo()

    button = ed.sec_style.frame_col
    pick = button._pick()
    assert isinstance(pick, ColourPopup) and pick.more.text() == "More colours…"
    assert [s.colour for s in pick.swatches[:6]] == ["#000000", "#FFFFFF", *FOUR]
    pick.swatches[3].click()
    assert ed.mod.thumb_layout.border.color == FOUR[1] and ed.mod.recent_colors == [FOUR[1]]

    from PySide6.QtGui import QColor
    monkeypatch.setattr(QColorDialog, "getColor", lambda *a: QColor("#123456"))
    button._pick().more.click()
    assert ed.mod.thumb_layout.border.color == "#123456"
    again = button._pick()
    assert again.swatches[6].colour == "#123456"                     # now first under "Used here"
    again.close()
    ed.save_now()
    assert projects.load(projects.list_recent()[0].path).palette.colors == FOUR


def test_youtube_has_a_palette_too(win):  # noqa: F811
    win.open_project(youtube.create("Harbour", win.ctx.settings.brand, "Arial"), sample=True)
    ed = win.youtube_editor
    ed.palette_button.open().tiles[0].click()
    first = list(palettes.builtin()[0].colors)
    assert ed.mod.palette.colors == first
    pick = ed.sec_split.colour._pick()
    assert [s.colour for s in pick.swatches[2:6]] == first
    pick.close()
