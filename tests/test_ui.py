"""Clicks through real windows, without a display."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

import pytest
from PIL import Image
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from modshot.core.fonts import FontResolver
from modshot.core.model import ModProject
from modshot.core.render import Hit
from modshot.core.settings import Settings
from modshot.ui import shot_browser, shot_picker
from modshot.ui.context import AppContext

LONG = "Shot_Preview_A_Really_Long_Map_Name_For_The_Harbour_District_2026-12-03_143205"


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    app = QApplication.instance() or QApplication([])
    shots = tmp_path / "shots"
    shots.mkdir()
    names = ["b.png", "a.png", "c.png", f"{LONG}.png", f"{LONG}_preview.jpg", f"{LONG}_crop.png",
             "Thumbnail_X.png"]
    for i, n in enumerate(names):
        Image.new("RGB", (64, 36), (40 * i, 90, 120)).save(shots / n)
    s = Settings()
    s.screenshots_dir = str(shots)
    yield AppContext(s, FontResolver({}))
    app.processEvents()


def open_picker(ctx, limit=2):
    dlg = shot_picker.ShotPicker(ctx, "Add images", multi=True, limit=limit)
    dlg.show()
    QTest.qWait(30)
    return dlg


def click(view, row):
    index = view.model().index(row, 0)
    view.scrollTo(index)
    QTest.mouseClick(view.viewport(), Qt.LeftButton, Qt.NoModifier, view.visualRect(index).center())


def names(dlg):
    return [dlg.browser.model.index(r, 0).data() for r in range(dlg.browser.model.rowCount())]


def test_picker_hides_copies_and_sorts(ctx):
    dlg = open_picker(ctx)
    assert dlg.browser.views.currentWidget() is dlg.browser.icons and ctx.settings.picker_view == "large"
    assert sorted(names(dlg)) == sorted(["a.png", "b.png", "c.png", f"{LONG}.png"])
    QTest.mouseClick(dlg.view_buttons.buttons["list"], Qt.LeftButton)
    assert dlg.browser.views.currentWidget() is dlg.browser.table and dlg.browser.model.columnCount() == 2
    head = dlg.browser.table.header()
    at = QPoint(head.sectionViewportPosition(0) + 20, head.height() // 2)
    QTest.mouseClick(head.viewport(), Qt.LeftButton, Qt.NoModifier, at)
    first = names(dlg)
    QTest.qWait(QApplication.doubleClickInterval() + 20)
    QTest.mouseClick(head.viewport(), Qt.LeftButton, Qt.NoModifier, at)
    assert first == sorted(first, key=str.lower) and names(dlg) == first[::-1]
    dlg.reject()
    assert open_picker(ctx).browser.views.currentWidget().objectName() == "Shots"
    assert ctx.settings.picker_view == "list"


def test_picker_count_limit_and_order_across_views(ctx):
    dlg = open_picker(ctx, limit=2)
    assert dlg.count.text() == "You can select up to 2 images" and not dlg.ok.isEnabled()
    click(dlg.browser.icons, 2)
    assert dlg.count.text() == "1 selected · you can select 1 more image"
    first = dlg.browser.model.index(2, 0).data(shot_browser.PATH_ROLE)
    for view in ("small", "list", "medium", "list"):
        dlg.set_view(view)
        assert dlg.browser.order == [first]
    click(dlg.browser.table, 0)
    second = dlg.browser.model.index(0, 0).data(shot_browser.PATH_ROLE)
    assert dlg.browser.order == [first, second] and "most you can add" in dlg.count.text()
    click(dlg.browser.table, 1)                         # over the limit: not picked
    assert dlg.browser.order == [first, second] and dlg.browser.number(second) == 2
    dlg.browser.model.sort(0)                           # sorting keeps the picks
    assert dlg.browser.order == [first, second]
    click(dlg.browser.table, [dlg.browser.model.index(r, 0).data(shot_browser.PATH_ROLE) for r in range(4)].index(first))
    assert dlg.browser.order == [second] and dlg.browser.number(second) == 1
    dlg.set_view("large")
    QTest.mouseClick(dlg.ok, Qt.LeftButton)
    assert dlg.chosen_list == [second]


def test_picker_shows_whole_names_in_every_view(ctx):
    dlg = open_picker(ctx)
    for view, width in shot_browser.PICTURE_W.items():
        dlg.set_view(view)
        lines = shot_browser.wrap_name(f"{LONG}.png", dlg.browser.icons.font(), width)
        assert "".join(lines) == f"{LONG}.png", view
        assert len(lines) <= dlg.browser.tiles.lines
        cell = dlg.browser.icons.gridSize()
        assert cell.width() >= width and cell.height() >= width * 9 / 16 + len(lines) * 10


def test_one_very_long_name_does_not_stretch_every_cell(ctx):
    from pathlib import Path
    for i in range(30):
        Image.new("RGB", (64, 36)).save(Path(ctx.screenshots_dir) / f"s{i}.png")
    dlg = open_picker(ctx)
    assert dlg.browser.tiles.lines == 1
    short = shot_browser.wrap_name(f"{LONG}.png", dlg.browser.icons.font(), dlg.browser.tiles.width, 1)[0]
    assert "…" in short and short.startswith("Shot_Preview") and short.endswith("143205.png")


def test_background_jobs_all_report_back(ctx):
    from modshot.ui.workers import run_job
    got, errors = [], []

    def job(n):
        if n % 10 == 0:
            raise ValueError(str(n))
        return n
    for i in range(300):
        run_job(job, i, done=lambda v: got.append(v), failed=lambda m: errors.append(m))
    for _ in range(200):
        if len(got) + len(errors) == 300:
            break
        QTest.qWait(10)
    assert sorted(got) == [i for i in range(300) if i % 10] and len(errors) == 30
    assert errors[0].startswith("ValueError")


def test_tone_reset_button_works_after_moving_a_slider(ctx):
    from modshot.ui.editor import ModEditor
    ed = ModEditor(ctx)
    ed.resize(1300, 900)
    ed.show()
    mod = ModProject()
    ed.open(mod)
    sec = ed.sec_picture
    sec.advanced._toggle(True)
    QTest.qWait(20)
    assert not sec.reset_tone.isEnabled()
    rows = (sec.boost, sec.brightness, sec.contrast, sec.saturation)
    for row in rows:
        row.slider.setValue(25)
    assert mod.thumb.boost and all(mod.thumb.tone())
    QTest.mouseClick(sec.reset_tone, Qt.LeftButton)
    assert mod.thumb.boost == 0 and mod.thumb.tone() == (0, 0, 0)
    assert [r.value() for r in rows] == [0, 0, 0, 0]
    assert not sec.reset_tone.isEnabled()
    ed.close_mod()


def test_move_tip_shows_until_got_it_then_never_again(ctx):
    from modshot.ui.editor import ModEditor

    def grab():
        ed = ModEditor(ctx)
        ed.resize(1300, 900)
        ed.show()
        hit = Hit("text", 0, 0.4, 0.4, 0.6, 0.6)
        ed.canvas.set_image(QImage(50, 50, QImage.Format_RGB32), [hit])
        assert not ed.move_tip.isVisible()
        QTest.mouseClick(ed.canvas, Qt.LeftButton, Qt.NoModifier, ed.canvas.rect().center())
        return ed
    ed = grab()
    assert ed.move_tip.isVisible()
    assert ed.canvas.rect().contains(ed.move_tip.geometry())
    QTest.mouseClick(ed.move_tip.ok, Qt.LeftButton)
    assert not ed.move_tip.isVisible()
    ed.close()
    ed = grab()
    assert not ed.move_tip.isVisible()
    ed.close()
    assert Settings.load().tips_seen == ["move-layer"]      # remembered after a restart


def test_thumbnail_tile_is_a_plus_until_a_shot_is_picked(ctx, monkeypatch):
    from pathlib import Path
    from modshot.ui import editor as editor_mod
    from modshot.ui import theme
    theme.apply("dark")
    ed = editor_mod.ModEditor(ctx)
    ed.resize(1300, 900)
    ed.show()
    mod = ModProject()
    mod.add_preview(str(Path(ctx.screenshots_dir) / "a.png"))
    ed.open(mod)
    ed.select(("preview", mod.previews[0].id))
    QTest.qWait(50)
    strip = ed.strip
    tile = strip.list.visualItemRect(strip.list.item(0))
    tile_y = strip.list.viewport().mapTo(strip, tile.center()).y()
    thumb_y = strip.thumb.mapTo(strip, strip.thumb.rect().center()).y()
    assert abs(tile_y - thumb_y) <= 1 and abs(tile.height() - strip.thumb.height()) <= 1
    answers = ["", str(Path(ctx.screenshots_dir) / "b.png")]
    asked = []

    def pick(*a):
        asked.append(a)
        return answers.pop(0)
    monkeypatch.setattr(editor_mod, "pick_shot", pick)
    QTest.mouseClick(strip.thumb, Qt.LeftButton)            # cancelled: still a "+"
    assert len(asked) == 1 and strip._thumb_empty and ed.current == ("thumb", "")
    QTest.mouseClick(strip.thumb, Qt.LeftButton)
    assert mod.thumb.shot.endswith("b.png") and not strip._thumb_empty
    QTest.mouseClick(strip.thumb, Qt.LeftButton)            # now it only selects
    assert len(asked) == 2
    ed.close_mod()


def test_choice_buttons_have_room_for_bold_text(ctx):
    from PySide6.QtGui import QFont, QFontMetrics
    from modshot.ui import theme
    from modshot.ui.widgets import Segmented
    theme.apply("dark")
    seg = Segmented([("a", "Preview"), ("b", "YouTube"), ("c", "Other")], "a")
    seg.show()
    QTest.qWait(20)
    for b in seg.buttons.values():
        before = b.width()
        b.click()
        QTest.qWait(5)
        bold = QFont(b.font())
        bold.setWeight(QFont.DemiBold)
        assert b.width() == before >= QFontMetrics(bold).horizontalAdvance(b.text()) + 26
