"""Phase 5: the reference image for lining up a split thumbnail's next shot in the game, and the shot coming back."""
import io
import random
import time
from pathlib import Path

import pytest
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from modshot.core import projects, reference, youtube
from modshot.core.fonts import FontResolver
from modshot.core.layout import TextLayer
from modshot.core.model import BrandKit, Layout, Split
from modshot.core.render import RenderContext, render_split
from modshot.core.split import areas
from modshot.ui import lineup as lineup_module
from modshot.ui.lineup import LINE_UP, NewShotDialog
from test_phase3_ui import T, Y, at, shown, wait_for, win  # noqa: F401

W, H = 640, 360
RED = Image.new("RGB", (W, H), (200, 40, 40))


def split_project(kind="two", count=3, slanted=False, line=0.0, filled=(0,), shot="x.png"):
    yt = youtube.create("Harbour", BrandKit(), "Arial")
    yt.layout = Layout()
    yt.split = Split(kind=kind, count=count, slanted=slanted, line_width=line, line_color="#00FF00")
    for i in filled:
        yt.slot(i).shot = str(shot)
    return yt


def made(yt, index, w=W, h=H):
    sources = [RED if p.shot else None for p in yt.pictures()]
    return reference.build(yt, index, sources, w, h, RenderContext(fonts=FontResolver({})))


# -- the picture ------------------------------------------------------------------------
def test_only_the_waiting_slot_is_see_through():
    img = made(split_project("strips", 4, filled=(0, 1)), 2)
    assert img.mode == "RGBA" and img.size == (W, H)
    assert img.getpixel((80, 180))[3] == 255 and img.getpixel((80, 180))[0] > 150      # a filled one
    assert img.getpixel((400, 180))[3] == 0                                            # the one being shot
    grey = img.getpixel((560, 180))                                                    # another empty one
    assert grey[3] == 255 and max(grey[:3]) < 80
    assert img.getpixel((320, 0))[3] == 0 and img.getpixel((319, 0))[3] == 255
    assert img.getpixel((479, 359))[3] == 0 and img.getpixel((480, 359))[3] == 255


def test_grid_and_slanted_holes():
    img = made(split_project("grid", filled=(0, 1, 2)), 3)
    assert img.getpixel((500, 300))[3] == 0 and all(img.getpixel(p)[3] == 255 for p in ((100, 100), (500, 100), (100, 300)))
    img = made(split_project("two", slanted=True), 1)
    assert img.getpixel((350, 10))[3] == 255 and img.getpixel((290, 350))[3] == 0      # the line leans
    assert img.getpixel((400, 10))[3] == 0 and img.getpixel((250, 350))[3] == 255


@pytest.mark.parametrize("slanted", [False, True])
def test_the_dividing_line_stays_whole(slanted):
    img = made(split_project("two", slanted=slanted, line=0.04), 1)
    r, g, _, a = img.getpixel((W // 2 + 3, H // 2))                # the half that lies in the gap
    assert a == 255 and g > 200 and r < 60


def test_text_over_the_gap_is_cut_out():
    yt = split_project()
    yt.layout = Layout(layers=[TextLayer(text="HARBOUR TOWN", x=0.5, y=0.5, size=0.3)])
    img = made(yt, 1)
    assert img.crop((W // 2 + 2, 0, W, H)).getchannel("A").getextrema() == (0, 0)
    assert img.crop((0, 0, W // 2 - 2, H)).getchannel("A").getextrema() == (255, 255)


def test_lining_up_needs_an_empty_slot_and_a_picture(tmp_path):
    shot = tmp_path / "a.png"
    RED.save(shot)
    assert not reference.can_line_up(split_project(filled=()), 0)
    yt = split_project(shot=shot)
    assert reference.can_line_up(yt, 1) and not reference.can_line_up(yt, 0)
    assert not reference.can_line_up(split_project("single", filled=()), 0)
    assert reference.empty_slots(split_project(shot=tmp_path / "gone.png")) == [0, 1]   # a missing file is empty


def picture(folder, name, size=(W, H), age=0.0):
    Image.new("RGB", size, (50, 90, 130)).save(folder / name)
    return folder / name


def test_the_size_follows_the_newest_shot(tmp_path):
    assert reference.frame_size(tmp_path) == (2560, 1440)
    picture(tmp_path, "Shot_YouTube_A_2026-12-19_100000.png", (1920, 1080))
    time.sleep(0.05)
    picture(tmp_path, "05-December-10-00-00.png", (3440, 1440))                 # not a shot
    picture(tmp_path, "Shot_YouTube_A_2026-12-19_100000_crop.png", (700, 700))
    assert reference.frame_size(tmp_path) == (1920, 1080)
    time.sleep(0.05)
    picture(tmp_path, "Shot_Thumb_A_2026-12-19_110000.png", (3440, 1440))       # always cropped to 16:9
    assert reference.frame_size(tmp_path) == (2560, 1440)


def test_writing_replaces_the_one_file_and_keeps_under_the_limit(tmp_path, monkeypatch):
    shots = tmp_path / "shots"
    shots.mkdir()
    shot = picture(shots, "Shot_YouTube_A_2026-12-19_100000.png", (1280, 720))
    yt = split_project("strips", 3, shot=shot)
    rc = RenderContext(fonts=FontResolver({}))
    load = lambda p: Image.open(p).convert("RGB")  # noqa: E731
    path = reference.write(yt, 1, tmp_path / "data", shots, rc, load)
    assert path == tmp_path / "data" / "Reference" / "reference.png"
    first = path.read_bytes()
    reference.write(yt, 2, tmp_path / "data", shots, rc, load)
    assert path.read_bytes() != first and [p.name for p in path.parent.iterdir()] == ["reference.png"]
    with Image.open(path) as im:
        assert im.format == "PNG" and im.size == (1280, 720) and im.mode == "RGBA"
    random.seed(1)
    noise = Image.frombytes("RGBA", (1280, 720), random.randbytes(1280 * 720 * 4))
    monkeypatch.setattr(reference, "LIMIT", 2_500_000)
    data = reference.encode(noise)
    small = Image.open(io.BytesIO(data))
    assert len(data) <= 2_500_000 and small.width < 1280 and abs(small.width / small.height - 16 / 9) < 0.01


# -- the shot coming back ---------------------------------------------------------------
def test_new_shots_need_only_the_png(tmp_path):
    old = picture(tmp_path, "Shot_YouTube_A_2026-12-19_100000.png")
    time.sleep(0.05)
    since = time.time()
    time.sleep(0.05)
    for n in ("Shot_YouTube_2026-12-19_110000.png", "Shot_YouTube_2026-12-19_110000_preview.jpg",
              "Shot_Thumb_A_2026-12-19_110000.png", "05-December-10-00-00.png", "YouTube_A.png"):
        picture(tmp_path, n)
    found = [e.name for e in reference.new_shots(tmp_path, since)]
    assert found == ["Shot_YouTube_2026-12-19_110000.png"] and old.name not in found
    assert reference.new_shots(tmp_path, since, skip=found) == []


@pytest.mark.parametrize("kind,count,slanted", [("two", 3, False), ("two", 3, True), ("strips", 3, False),
                                                ("strips", 5, False), ("grid", 3, False)])
def test_a_shot_lands_where_it_was_lined_up(tmp_path, kind, count, slanted):
    """Through the gap you see the same pixels that end up in the thumbnail."""
    game = Image.new("RGB", (W, H))
    game.putdata([(x * 255 // W, y * 255 // H, 60) for y in range(H) for x in range(W)])
    yt = split_project(kind, count, slanted)
    for i in range(yt.slot_count):
        reference.fill(yt, i, tmp_path / "shot.png")
    img, _ = render_split(yt.split, yt.pictures(), [game] * yt.slot_count, Layout(), W, H,
                          RenderContext(fonts=FontResolver({})))
    for area in areas(yt.split):
        x, y = (round(sum(p[i] for p in area) / len(area) * s) for i, s in ((0, W), (1, H)))
        assert all(abs(a - b) <= 3 for a, b in zip(img.getpixel((x, y)), game.getpixel((x, y))))


# -- in the window ------------------------------------------------------------------------
@pytest.fixture
def ready(win, monkeypatch):  # noqa: F811
    """A split with one picture open, ModShot "in use", and the steps box answered by itself."""
    monkeypatch.setattr(lineup_module.LineUp, "_free", lambda self: not self.busy and self.win.tour is None)
    win.told = []
    monkeypatch.setattr(QMessageBox, "exec", lambda box: win.told.append(box.informativeText()) or 0)
    yt = youtube.create("Episode 4", win.ctx.settings.brand, "Arial")
    yt.split = Split(kind="strips", count=3)
    yt.slot(0).shot = str(win.shots / "05-December-10-00-00.png")
    projects.save(yt)
    win.open_project(yt)
    shown(win.youtube_editor)
    wait_for(lambda: win.youtube_editor.canvas._note_button != "")
    return win


def line_up(win, index):  # noqa: F811
    win.lineup.start(index)
    wait_for(lambda: not win.lineup.busy)
    assert win.lineup.waiting["slot"] == index
    time.sleep(0.05)


def answer(monkeypatch, used, stop=False, pick=0):
    asked = []

    def run(dlg):
        asked.append(dlg)
        dlg.titles = dlg.head.text()
        dlg.stop = stop
        if pick:
            dlg.group.button(pick).setChecked(True)
        return int(used)
    monkeypatch.setattr(NewShotDialog, "exec", run)
    return asked


def test_the_canvas_button_writes_the_reference_image(ready):
    ed = ready.youtube_editor
    note = ed.canvas._notes[0]
    spot = ed.canvas.note_button_rect(note).center()
    QTest.mouseClick(ed.canvas, Qt.LeftButton, Qt.NoModifier, spot.toPoint())
    wait_for(lambda: ready.lineup.waiting and not ready.lineup.busy)
    assert ready.lineup.waiting["slot"] == 1 and ready.lineup.waiting["project"] == ed.mod.id
    assert reference.reference_path(ready.ctx.data_dir).is_file()
    assert "Reference image" in ready.told[0] and LINE_UP in ready.ctx.settings.tips_seen
    assert "picture 2" in ed.sec_split.waiting.text() and not ed.sec_split.waiting.isHidden()
    ed.mod.layout = Layout(layers=[TextLayer(text="HARBOUR", x=0.5, y=0.55, size=0.3)])     # over the buttons
    ed.render_now()
    ready.lineup._set({})
    QTest.mouseClick(ed.canvas, Qt.LeftButton, Qt.NoModifier, spot.toPoint())
    wait_for(lambda: ready.lineup.waiting and not ready.lineup.busy)
    line_up(ready, 2)
    assert len(ready.told) == 1 and ready.lineup.timer.isActive()           # the steps show once


def test_a_new_shot_is_offered_and_undo_takes_it_out(ready, monkeypatch):
    ed = ready.youtube_editor
    line_up(ready, 1)
    asked = answer(monkeypatch, used=True)
    ready.lineup.check()
    assert asked == []                                                      # nothing new yet
    shot = picture(ready.shots, "Shot_YouTube_2026-12-19_110000.png")
    ready.lineup.check()
    assert asked[0].titles == "Use this shot for picture 2?"
    pic = ed.mod.slot(1)
    assert pic.shot == str(shot) and (round(pic.crop.x, 4), round(pic.crop.w, 4)) == (0.3333, 0.3333)
    assert ready.lineup.waiting == {} and not ready.lineup.timer.isActive() and ed.slot_index() == 1
    assert ready.toast.action.text() == "Line up picture 3…"
    ready.toast.action.click()
    wait_for(lambda: ready.lineup.waiting and not ready.lineup.busy)
    assert ready.lineup.waiting["slot"] == 2
    ed.undo()
    assert ed.mod.slot(1).shot == "" and ed.mod.slot(0).shot


def test_choosing_between_shots_waiting_on_and_stopping(ready, monkeypatch):
    ed = ready.youtube_editor
    line_up(ready, 1)
    first = picture(ready.shots, "Shot_YouTube_2026-12-19_110000.png")
    time.sleep(0.05)
    picture(ready.shots, "Shot_YouTube_2026-12-19_110100.png")
    asked = answer(monkeypatch, used=False)
    ready.lineup.check()
    ready.lineup.check()                                                    # not the same ones again
    assert len(asked) == 1 and asked[0].titles == "Which shot goes in picture 2?" and ready.lineup.waiting
    time.sleep(0.05)
    picture(ready.shots, "Shot_YouTube_2026-12-19_110200.png")
    answer(monkeypatch, used=False, stop=True)
    ready.lineup.check()
    assert ready.lineup.waiting == {} and ed.mod.slot(1).shot == ""
    ready.lineup._set({"project": ed.mod.id, "slot": 1, "since": first.stat().st_ctime - 0.01, "skip": []})
    answer(monkeypatch, used=True, pick=2)                                  # the oldest of three
    ready.lineup.check()
    assert ed.mod.slot(1).shot == str(first)


def test_it_never_asks_over_the_game_or_another_mod(ready, monkeypatch):
    ed = ready.youtube_editor
    pid = ed.mod.id
    line_up(ready, 1)
    shot = picture(ready.shots, "Shot_YouTube_2026-12-19_110000.png")
    asked = answer(monkeypatch, used=True)
    monkeypatch.setattr(lineup_module.LineUp, "_free", lambda self: False)
    ready.lineup.check()
    assert asked == []
    monkeypatch.setattr(lineup_module.LineUp, "_free", lambda self: not self.busy)
    ready.open_project(youtube.create("Other", ready.ctx.settings.brand, "Arial"))
    ready.lineup.check()
    assert asked == [] and ed.sec_split.waiting.isHidden()
    ready.go_library()
    ready.lineup.check()                                                    # nothing open: it opens the thumbnail
    assert len(asked) == 1 and ed.mod.id == pid and ed.mod.slot(1).shot == str(shot)


def test_a_slot_filled_by_hand_stops_the_waiting(ready, monkeypatch):
    ed = ready.youtube_editor
    line_up(ready, 1)
    ed.fill_slot(1, str(ready.shots / "06-December-10-00-00.png"))
    asked = answer(monkeypatch, used=True)
    ready.lineup.check()
    assert asked == [] and ready.lineup.waiting == {} and ed.sec_split.waiting.isHidden()


def test_shots_modshot_makes_are_not_offered(ready, monkeypatch):
    line_up(ready, 1)
    made_here = picture(ready.shots, "Shot_YouTube_2026-12-19_110000.png")
    ready.lineup.ignore(made_here.name)
    asked = answer(monkeypatch, used=True)
    ready.lineup.check()
    assert asked == [] and ready.lineup.waiting


def test_the_dialog_itself(ready):
    ed = ready.youtube_editor
    picture(ready.shots, "Shot_YouTube_2026-12-19_110000.png")
    shots = reference.new_shots(ready.ctx.screenshots_dir, 0)
    dlg = NewShotDialog(ed.mod, 1, shots, ready)
    dlg.show()
    wait_for(lambda: not dlg.group.button(0).icon().isNull())
    assert Path(dlg.path) == shots[0].path
    dlg.stop_button.click()
    assert dlg.stop and not dlg.isVisible()
