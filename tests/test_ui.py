"""Clicks through real windows, without a display."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

import pytest
from PIL import Image
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from modshot.core.fonts import FontResolver
from modshot.core.model import ModProject
from modshot.core.render import Hit
from modshot.core.settings import Settings
from modshot.ui import canvas as canvas_mod
from modshot.ui import shot_picker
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
    return [dlg.model.index(r, 0).data() for r in range(dlg.model.rowCount())]


def test_picker_hides_copies_and_sorts(ctx):
    dlg = open_picker(ctx)
    assert dlg.views.currentWidget() is dlg.icons and ctx.settings.picker_view == "large"
    assert sorted(names(dlg)) == sorted(["a.png", "b.png", "c.png", f"{LONG}.png"])
    QTest.mouseClick(dlg.view_buttons.buttons["list"], Qt.LeftButton)
    assert dlg.views.currentWidget() is dlg.table and dlg.model.columnCount() == 2
    head = dlg.table.header()
    at = QPoint(head.sectionViewportPosition(0) + 20, head.height() // 2)
    QTest.mouseClick(head.viewport(), Qt.LeftButton, Qt.NoModifier, at)
    first = names(dlg)
    QTest.qWait(QApplication.doubleClickInterval() + 20)
    QTest.mouseClick(head.viewport(), Qt.LeftButton, Qt.NoModifier, at)
    assert first == sorted(first, key=str.lower) and names(dlg) == first[::-1]
    dlg.reject()
    assert open_picker(ctx).views.currentWidget().objectName() == "Shots"
    assert ctx.settings.picker_view == "list"


def test_picker_count_limit_and_order_across_views(ctx):
    dlg = open_picker(ctx, limit=2)
    assert dlg.count.text() == "You can select up to 2 images" and not dlg.ok.isEnabled()
    click(dlg.icons, 2)
    assert dlg.count.text() == "1 selected · you can select 1 more image"
    first = dlg.model.index(2, 0).data(shot_picker.PATH_ROLE)
    for view in ("small", "list", "medium", "list"):
        dlg.set_view(view)
        assert dlg.order == [first]
    click(dlg.table, 0)
    second = dlg.model.index(0, 0).data(shot_picker.PATH_ROLE)
    assert dlg.order == [first, second] and "most you can add" in dlg.count.text()
    click(dlg.table, 1)                         # over the limit: not picked
    assert dlg.order == [first, second] and dlg.number(second) == 2
    dlg.model.sort(0)                           # sorting keeps the picks
    assert dlg.order == [first, second]
    click(dlg.table, [dlg.model.index(r, 0).data(shot_picker.PATH_ROLE) for r in range(4)].index(first))
    assert dlg.order == [second] and dlg.number(second) == 1
    dlg.set_view("large")
    QTest.mouseClick(dlg.ok, Qt.LeftButton)
    assert dlg.chosen_list == [second]


def test_picker_shows_whole_names_in_every_view(ctx):
    dlg = open_picker(ctx)
    for view, width in shot_picker.PICTURE_W.items():
        dlg.set_view(view)
        lines = shot_picker.wrap_name(f"{LONG}.png", dlg.icons.font(), width)
        assert "".join(lines) == f"{LONG}.png", view
        assert len(lines) <= dlg.tiles.lines
        cell = dlg.icons.gridSize()
        assert cell.width() >= width and cell.height() >= width * 9 / 16 + len(lines) * 10


def test_one_very_long_name_does_not_stretch_every_cell(ctx):
    from pathlib import Path
    for i in range(30):
        Image.new("RGB", (64, 36)).save(Path(ctx.screenshots_dir) / f"s{i}.png")
    dlg = open_picker(ctx)
    assert dlg.tiles.lines == 1
    short = shot_picker.wrap_name(f"{LONG}.png", dlg.icons.font(), dlg.tiles.width, 1)[0]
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


def test_alt_hint_only_over_layers_then_fades(ctx, monkeypatch):
    c = canvas_mod.Canvas()
    c.resize(600, 600)
    c.show()
    hit = Hit.__new__(Hit)
    hit.kind, hit.index, hit.ax, hit.ay = "text", 0, 0.5, 0.5
    monkeypatch.setattr(Hit, "contains", lambda self, x, y: 0.4 < x < 0.6 and 0.4 < y < 0.6)
    monkeypatch.setattr(Hit, "corners", lambda self: [(.4, .4), (.6, .4), (.6, .6), (.4, .6)])
    from PySide6.QtGui import QImage
    c.set_image(QImage(50, 50, QImage.Format_RGB32), [hit])
    c._hint_timer.setInterval(60)
    c._hint_fade.setDuration(60)

    def move(x, y):
        pos = QPointF(x, y)
        c.mouseMoveEvent(QMouseEvent(QEvent.MouseMove, pos, c.mapToGlobal(pos), Qt.NoButton, Qt.NoButton,
                                     Qt.NoModifier))
    assert not c.toolTip()
    move(60, 60)
    assert not c.hint_visible()                 # over the picture: nothing
    move(300, 300)
    assert c.hint_visible()
    QTest.qWait(250)
    assert not c.hint_visible()                 # faded by itself
    move(305, 300)
    assert not c.hint_visible()                 # still on the same layer: not again
    move(60, 60)
    move(300, 300)
    assert c.hint_visible()
    move(60, 60)
    assert not c.hint_visible()                 # off the layer: gone
