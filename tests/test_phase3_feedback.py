"""What came out of testing Phase 3: handles, typing on the canvas, even margins, back up progress."""
import math
import threading

import pytest
from PIL import Image
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtTest import QTest

from modshot.core import backup, guides
from modshot.core.model import ImageLayer, Outline
from modshot.core.render import Hit
from modshot.ui.backup_section import BackupSection
from modshot.ui.canvas import Canvas
from modshot.ui.settings_dialog import SettingsDialog
from test_phase3_ui import Y, data, shown, wait_for, win  # noqa: F401  (fixtures)


@pytest.fixture
def ed(win):  # noqa: F811
    win.open_shot(str(win.shots / f"{Y}.png"))
    e = win.youtube_editor
    shown(e)
    e.select_layer(0)
    return e


def pt(p: QPointF) -> QPoint:
    return p.toPoint()


def drag(c, start: QPointF, end: QPointF, mod=Qt.NoModifier):
    QTest.mousePress(c, Qt.LeftButton, mod, pt(start))
    for t in (0.3, 0.7, 1.0):
        pos = start + (end - start) * t
        if mod == Qt.NoModifier:
            QTest.mouseMove(c, pt(pos))
        else:                                   # mouseMove can't hold a key down
            c._drag_handle(pos, True)
    QTest.mouseRelease(c, Qt.LeftButton, mod, pt(end))


def off(a: QPointF, b: QPointF) -> float:
    return math.hypot(a.x() - b.x(), a.y() - b.y())


@pytest.mark.parametrize("angle", [0, 30])
@pytest.mark.parametrize("align", ["left", "center", "right"])
def test_a_corner_resizes_text_and_the_opposite_corner_stays(ed, align, angle):
    t, c = ed.mod.layout.layers[0], ed.canvas
    t.y, t.align, t.rotation, t.outline = 0.5, align, angle, Outline(enabled=True, width=0.02)
    ed.render_now()
    h, size = c.handles(), t.size
    c._grab_handle("2", h["2"])
    _, _, corner, fixed, _ = c._drag                    # the text itself: its outline keeps its thickness
    c._drag = None
    end = h["2"] + (corner - fixed) * 0.5
    drag(c, h["2"], end)
    after = c.handles()
    assert t.size == pytest.approx(size * 1.5, rel=0.02)
    assert off(after["0"], h["0"]) < 4 and off(after["2"], end) < 6
    ed._record()
    ed.undo()
    assert ed.mod.layout.layers[0].size == pytest.approx(size)          # one drag, one undo


def test_resize_from_the_middle_and_limits(ed):
    c = ed.canvas
    ed.mod.layout.layers[0].y = 0.5
    ed.render_now()
    h = c.handles()
    mid = (h["0"] + h["2"]) / 2
    drag(c, h["2"], h["2"] + (h["2"] - mid) * 0.4, Qt.ShiftModifier)
    after = c.handles()
    assert off((after["0"] + after["2"]) / 2, mid) < 3
    drag(c, after["2"], after["0"] - QPointF(60, 60))                   # past the other corner
    assert ed.mod.layout.layers[0].size == pytest.approx(0.02)


def test_an_image_resizes_and_turns_around_its_middle(ed):
    ed.add_shape("circle")
    im, c = ed.mod.layout.layers[1], ed.canvas
    assert isinstance(im, ImageLayer)
    ed.render_now()
    h, width = c.handles(), im.width
    drag(c, h["0"], h["0"] + (h["2"] - h["0"]) * 0.5)
    assert im.width == pytest.approx(width * 0.5, rel=0.08) and off(c.handles()["2"], h["2"]) < 4
    h = c.handles()
    mid = (h["0"] + h["2"]) / 2
    arm = h["turn"] - mid
    r = math.hypot(arm.x(), arm.y())
    drag(c, h["turn"], mid + QPointF(r * math.sin(math.radians(43)), -r * math.cos(math.radians(43))))
    assert im.rotation == 45                                            # 5° steps
    after = c.handles()
    assert off((after["0"] + after["2"]) / 2, mid) < 2
    ed.sec_image.load()
    assert ed.sec_image.rotation.row.value() == 45


def test_left_aligned_text_turns_around_its_middle_and_shift_is_free(ed):
    t, c = ed.mod.layout.layers[0], ed.canvas
    t.y, t.align = 0.5, "left"
    ed.render_now()
    h = c.handles()
    mid = (h["0"] + h["2"]) / 2
    r = off(h["turn"], mid)
    drag(c, h["turn"], mid + QPointF(r * math.sin(math.radians(-22)), -r * math.cos(math.radians(-22))),
         Qt.ShiftModifier)
    assert t.rotation == pytest.approx(-22, abs=1.5) and t.rotation % 5
    after = c.handles()
    assert off((after["0"] + after["2"]) / 2, mid) < 2


def test_the_turn_handle_is_always_reachable(ed):
    c = ed.canvas
    for y in (0.02, 0.5, 0.98):
        ed.mod.layout.layers[0].y = y
        ed.render_now()
        assert c.rect().contains(pt(c.handles()["turn"]))
    c.select(None)
    assert c.handles() == {}


def test_double_click_edits_the_text(ed):
    t, c, box = ed.mod.layout.layers[0], ed.canvas, ed.text_box
    middle = pt(c._at(0.5, 0.8))
    QTest.mouseDClick(c, Qt.LeftButton, Qt.NoModifier, middle)
    assert box.isVisible() and box.edit.toPlainText() == "Harbour"
    assert c.rect().contains(box.geometry())
    QTest.keyClicks(box.edit, "New")                                    # it was all selected
    QTest.keyClick(box.edit, Qt.Key_Return)
    QTest.keyClicks(box.edit, "words")
    assert t.text == "New\nwords" and ed.sec_text.text.toPlainText() == "New\nwords"
    box.edit.clear()
    QTest.keyClicks(box.edit, "Back")                                   # emptying it isn't the end of it
    assert t.text == "Back" and c.selected() == ("text", 0)
    QTest.keyClick(box.edit, Qt.Key_Escape)
    assert not box.isVisible() and t.text == "Back"
    ed._record()
    ed.undo()
    assert ed.mod.layout.layers[0].text == "Harbour"


def test_typing_on_a_title_keeps_the_name(ed):
    """Typing into text that shows the name turns that off; the mod isn't renamed."""
    ed.sec_text.follow.switch.setChecked(True)
    ed.render_now()
    QTest.mouseDClick(ed.canvas, Qt.LeftButton, Qt.NoModifier, pt(ed.canvas._at(0.5, 0.8)))
    box, t = ed.text_box, ed.mod.layout.layers[0]
    assert "name stays" in box.hint.text() and box.edit.toPlainText() == "Harbour"
    assert t.follow_name                                                # nothing typed yet
    box.edit.selectAll()
    QTest.keyClicks(box.edit, "Old Town")
    QTest.keyClick(box.edit, Qt.Key_Return)                             # a new line, as in other text
    QTest.keyClicks(box.edit, "Docks")
    assert not t.follow_name and t.text == "Old Town\nDocks"
    QTest.keyClick(box.edit, Qt.Key_Escape)
    assert not box.isVisible()
    assert ed.mod.name == "Harbour" and ed.name.text() == "Harbour"
    assert not ed.sec_text.follow.switch.isChecked()


def test_opening_a_title_without_typing_keeps_it_following(ed):
    ed.sec_text.follow.switch.setChecked(True)
    ed.render_now()
    QTest.mouseDClick(ed.canvas, Qt.LeftButton, Qt.NoModifier, pt(ed.canvas._at(0.5, 0.8)))
    QTest.keyClick(ed.text_box.edit, Qt.Key_Escape)
    assert ed.mod.layout.layers[0].follow_name and ed.mod.name == "Harbour"


def test_line_colours_say_which_line(ed):
    t, sec = ed.mod.layout.layers[0], ed.sec_text
    t.text = "Pine\nHarbour"
    ed.load_panels()
    sec.lines_switch.switch.setChecked(True)
    assert [n.text() for n in sec.line_names[:2]] == ["Line 1: Pine", "Line 2: Harbour"]
    assert [b.isVisibleTo(sec) for b in sec.line_boxes[:3]] == [True, True, False]
    assert not sec.colour.isVisibleTo(sec)                              # each line has its own button
    sec._line_colour(0, "#FF0000")
    t.text = "Pine"
    sec.load()
    assert sec.colour.isVisibleTo(sec) and sec.colour.color() == "#FF0000"
    sec._set("color", "#00FF00")
    assert t.line_color(0) == "#00FF00"


def test_spacing_resets(ed):
    t, sec = ed.mod.layout.layers[0], ed.sec_text
    assert not sec.spacing.reset.isEnabled() and not sec.lines.reset.isEnabled()
    sec.spacing.slider.setValue(20)
    sec.lines.slider.setValue(140)
    assert t.letter_spacing == pytest.approx(0.2) and t.line_spacing == pytest.approx(1.4)
    sec.spacing.reset.click()
    sec.lines.reset.click()
    assert (t.letter_spacing, t.line_spacing) == (0, 1) and not sec.lines.reset.isEnabled()


def test_margins_also_snap_to_the_same_pixels_on_every_side(win):  # noqa: F811
    assert guides.even_margin(5, 1920, 1080) == pytest.approx((54 / 1920, 54 / 1080))
    assert guides.even_margin(5, 1024, 1024) == pytest.approx((0.05, 0.05))
    c = Canvas()
    c.resize(1048, 600)
    c.set_aspect(16 / 9)
    c.set_output_size(1920, 1080)
    c.set_guides({"guides": "none", "margins": True, "margin_pct": 5})
    box = (-0.05, -0.05, 0.05, 0.05)
    for left, top in ((True, True), (False, True), (True, False), (False, False)):
        near_x, near_y = 54 / 1920 + 0.003, 0.05 + 0.004
        x, y = c.snap_position(0.05 + near_x if left else 0.95 - near_x, 0.05 + near_y if top else 0.95 - near_y, box)
        gap_x = (x - 0.05 if left else 0.95 - x) * 1920
        gap_y = (y - 0.05 if top else 0.95 - y) * 1080
        assert gap_x == pytest.approx(54) and gap_y == pytest.approx(54) and c._equal
    x, _ = c.snap_position(0.05 + 0.05 + 0.003, 0.5, box)               # the green line still works
    assert (x - 0.05) * 1920 == pytest.approx(96)


def test_restore_runs_in_the_background_and_shows_progress(win, data, tmp_path, monkeypatch):  # noqa: F811
    for n in range(3):
        Image.new("RGB", (40, 40), (n * 50, 0, 0)).save(data / "Images" / f"{n}.png")
    win.ctx.settings.data_dir = str(data)
    sec = BackupSection(win.ctx)
    said, steps = [], []
    sec.finished.connect(said.append)
    real = sec._progress
    sec._progress = lambda *a: (steps.append((threading.current_thread() is threading.main_thread(), *a)), real(*a))
    sec.make_in(str(tmp_path))
    assert sec.bar.isVisibleTo(sec) and not sec.make.isEnabled()
    wait_for(lambda: said)
    assert not sec.bar.isVisibleTo(sec) and sec.make.isEnabled() and "4 images" in said[0]
    zipped = next(tmp_path.glob("ModShot_Backup_*.zip"))
    (data / "Images" / "1.png").unlink()
    win.ctx.reload_images()
    plan = backup.read(zipped, data)
    steps.clear()
    sec.apply(plan, False)
    wait_for(lambda: len(said) == 2)
    assert said[1] == "Restored 1 file." and "1.png" in win.ctx.images
    assert {s[1] for s in steps} == {"Restoring…", "Loading your images…"} and not any(s[0] for s in steps)


def test_closing_settings_during_a_back_up_still_says_when_its_done(win, data, tmp_path, monkeypatch):  # noqa: F811
    from modshot.ui import main_window
    made, said = [], []

    class Dialog(SettingsDialog):
        def exec(self):
            made.append(self)
            self.show()
            self.backup.make_in(str(tmp_path))
            self.reject()
    monkeypatch.setattr(main_window, "SettingsDialog", Dialog)
    monkeypatch.setattr(win, "_say", said.append)
    win.open_settings()
    wait_for(lambda: said)
    assert said[0].startswith("Saved ")


def test_hits_know_what_does_not_grow_with_them(ed):
    ed.mod.layout.layers[0].outline = Outline(enabled=True, width=0.02)
    ed.render_now()
    hit = ed.canvas.hit_for(("text", 0))
    assert isinstance(hit, Hit) and hit.pad == pytest.approx(0.03, abs=0.003)


@pytest.mark.parametrize("spacing", [0, 0.1])
def test_distances_are_to_the_visible_letters(spacing):
    from modshot.core.fonts import FontResolver
    from modshot.core.model import Crop, Layout, TextLayer
    from modshot.core.render import RenderContext, render
    for text in ("Pine\nHarbour", "Tea Jot"):
        t = TextLayer(text=text, size=0.14, letter_spacing=spacing)
        img, hits = render(Image.new("RGB", (960, 540)), Crop(), Layout(layers=[t]), 960, 540,
                           RenderContext(FontResolver({})))
        seen = img.convert("L").point(lambda v: 255 * (v > 20)).getbbox()
        x0, y0, x1, y1 = hits[0].ink
        assert (x0 * 960, y0 * 540, x1 * 960, y1 * 540) == pytest.approx(seen, abs=1.6)
