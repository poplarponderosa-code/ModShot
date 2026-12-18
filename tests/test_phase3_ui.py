"""Phase 3 windows: YouTube mode, writing edits back to shots, the Library's ways in, back up and restore."""
import json
import os
import time
import zipfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

import pytest
from PIL import Image
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from modshot.core import backup, library, projects, youtube
from modshot.core.fonts import FontResolver
from modshot.core.model import PREVIEW, THUMB, YOUTUBE, Split
from modshot.core.settings import Settings
from modshot.ui import editor as editor_module
from modshot.ui.backup_section import RestoreDialog
from modshot.ui.context import AppContext
from modshot.ui.main_window import MainWindow
from modshot.ui.youtube_export import YouTubeExportDialog

T = "Shot_Thumb_Pine_2026-12-03_143205"
Y = "Shot_YouTube_Harbour_2026-12-03_143400"


def layout_doc(fmt, text):
    return {"format_version": 2, "format": fmt, "map_name": text, "future": 1, "crop": {"x": 0, "y": 0, "w": 1, "h": 1},
            "layers": [{"type": "text", "text": text, "x": 0.5, "y": 0.8, "size": 0.1, "align": "center"}]}


def wait_for(check, ms=5000):
    end = time.time() + ms / 1000
    while not check() and time.time() < end:
        QApplication.processEvents()
        time.sleep(0.005)
    assert check()


@pytest.fixture
def win(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    app = QApplication.instance() or QApplication([])
    shots = tmp_path / "shots"
    shots.mkdir()
    for i, n in enumerate((T, Y, "05-December-10-00-00", "06-December-10-00-00")):
        Image.new("RGB", (640, 360), (60 + 40 * i, 120, 90)).save(shots / f"{n}.png")
    (shots / f"{T}.json").write_text(json.dumps(layout_doc("thumb", "Pine")), encoding="utf-8")
    (shots / f"{Y}.json").write_text(json.dumps(layout_doc("youtube", "Harbour")), encoding="utf-8")
    s = Settings()
    s.screenshots_dir, s.data_dir, s.youtube_dir = str(shots), str(tmp_path / "data"), str(tmp_path / "yt")
    (tmp_path / "yt").mkdir()
    w = MainWindow(AppContext(s, FontResolver({})))
    w.resize(1300, 820)
    w.show()
    w.shots = shots
    yield w
    w._close_editor()
    w.close()
    app.processEvents()


def shown(ed):
    wait_for(lambda: ed.canvas._img is not None)


def at(ed, x, y) -> QPoint:
    p = ed.canvas._at(x, y)
    return QPoint(int(p.x()), int(p.y()))


def read(win, name):
    return json.loads((win.shots / f"{name}.json").read_text(encoding="utf-8"))


def test_a_youtube_shot_opens_in_youtube_mode_and_keeps_its_edits(win):
    before = (win.shots / f"{Y}.json").read_bytes()
    win.open_shot(str(win.shots / f"{Y}.png"))
    ed = win.youtube_editor
    assert win.stack.currentWidget() is ed and win.tabs["youtube"].isChecked()
    assert ed.mod.name == "Harbour" and ed.current_layout().layers[0].text == "Harbour"
    shown(ed)
    assert ed.output_size() == (640, 360)
    QTest.mouseClick(ed.canvas, Qt.LeftButton, Qt.NoModifier, at(ed, 0.1, 0.1))      # only a click
    win.go_library()
    assert (win.shots / f"{Y}.json").read_bytes() == before                         # looking changes nothing
    win.open_shot(str(win.shots / f"{Y}.png"))
    assert len(projects.list_recent(kind=projects.YOUTUBE_DIR)) == 1                 # the same thumbnail again
    ed.current_layout().layers[0].text = "Edited"
    ed.layout_edited()
    win.go_youtube()
    d = read(win, Y)
    assert d["layers"][0]["text"] == "Edited" and d["future"] == 1
    path = projects.list_recent(kind=projects.YOUTUBE_DIR)[0].path
    assert projects.load(path).layout.layers[0].text == "Edited"


def test_split_slots_pick_move_and_zoom(win, monkeypatch):
    picks = [str(win.shots / f"{n}.png") for n in (T, "05-December-10-00-00", "06-December-10-00-00")]
    monkeypatch.setattr(editor_module, "pick_shot", lambda *a, **k: picks.pop(0))
    yt = youtube.create("Episode 4", win.ctx.settings.brand, "Arial")
    win.open_project(yt)
    ed = win.youtube_editor
    ed.sec_split._set("kind", "strips")
    shown(ed)
    for x in (0.1, 0.5, 0.9):
        QTest.mouseClick(ed.canvas, Qt.LeftButton, Qt.NoModifier, at(ed, x, 0.1))
    assert not picks and all(p.shot for p in ed.mod.pictures()) and ed.slot_index() == 2
    wait_for(lambda: len(ed.sources) == 3)
    ed.render_now()
    assert ed.canvas._notes == []
    before = [p.crop.to_dict() for p in ed.mod.slots]
    c = ed.canvas
    QTest.mousePress(c, Qt.LeftButton, Qt.NoModifier, at(ed, 0.5, 0.1))
    QTest.mouseMove(c, at(ed, 0.45, 0.1))
    QTest.mouseMove(c, at(ed, 0.4, 0.1))
    QTest.mouseRelease(c, Qt.LeftButton, Qt.NoModifier, at(ed, 0.4, 0.1))
    after = [p.crop.to_dict() for p in ed.mod.slots]
    assert ed.slot_index() == 1 and after[1] != before[1] and (after[0], after[2]) == (before[0], before[2])
    pos = QPointF(at(ed, 0.1, 0.3))
    app = QApplication.instance()
    app.sendEvent(c, QWheelEvent(pos, c.mapToGlobal(pos), QPoint(), QPoint(0, 240), Qt.NoButton, Qt.NoModifier,
                                 Qt.NoScrollPhase, False))
    assert ed.slot_index() == 0 and ed.mod.slots[0].crop.h < 0.9
    ed.sec_split._set("kind", "single")
    assert ed.slot_index() == 0 and len(ed.mod.slots) == 3                          # the others are kept
    win.go_youtube()
    assert read(win, T)["layers"][0]["text"] == "Pine"                              # never touched by a split
    assert not (win.shots / "05-December-10-00-00.json").exists()


def test_spotlight_handle_lands_where_it_is_dragged(win):
    win.open_shot(str(win.shots / f"{Y}.png"))
    ed = win.youtube_editor
    shown(ed)
    ed.sec_picture.spotlight.valueChanged.emit(60)
    ed.render_now()
    assert ed.canvas._spot == pytest.approx((0.5, 0.5))
    QTest.mousePress(ed.canvas, Qt.LeftButton, Qt.NoModifier, at(ed, 0.5, 0.5))
    QTest.mouseMove(ed.canvas, at(ed, 0.2, 0.3))
    QTest.mouseRelease(ed.canvas, Qt.LeftButton, Qt.NoModifier, at(ed, 0.2, 0.3))
    assert ed.canvas._spot == pytest.approx((0.2, 0.3), abs=0.01)
    ed.mod.split = Split("two")
    ed.split_edited()
    ed._spot_moved(0.25, 0.4)
    assert ed.canvas._spot == pytest.approx((0.25, 0.4), abs=0.01)                  # also inside a slot
    ed.reset_tone()
    ed.render_now()
    assert ed.canvas._spot is None


def test_shapes_line_colours_and_hidden_layers(win):
    win.open_shot(str(win.shots / f"{Y}.png"))
    ed = win.youtube_editor
    shown(ed)
    ed.guides_bar.layers_row.switch.setChecked(False)
    assert ed.canvas._hits == [] and ed.canvas._zone
    ed.add_shape("arrow")                                                           # brings the layers back
    assert ed.layers_shown and ed.guides_bar.layers_row.switch.isChecked()
    ed.render_now()
    assert len(ed.canvas._hits) == 2 and ed.sec_image.shape_box.isVisible() and not ed.sec_image.file_box.isVisible()
    assert (Path(win.ctx.data_dir) / "Images" / "Shape Straight arrow.png").is_file()
    win.ctx.reload_images()
    assert win.ctx.image_names() == []                                              # shapes aren't logos
    ed.sec_image._flip("flip_x")
    assert ed.mod.layout.layers[1].flip_x
    ed.select_layer(0)
    assert not ed.sec_text.lines_switch.isVisible()
    ed.sec_text.text.setPlainText("One\nTwo")
    wait_for(lambda: ed.mod.layout.layers[0].text == "One\nTwo")
    assert ed.sec_text.lines_switch.isVisible() and not ed.sec_text.line_row.isVisible()
    ed.sec_text.lines_switch.switch.setChecked(True)
    ed.sec_text._line_colour(1, "#FF0000")
    assert ed.mod.layout.layers[0].line_colors[1] == "#FF0000"
    ed.guides_bar.zone_row.switch.setChecked(False)
    assert ed.canvas._zone is None and win.ctx.settings.guides["timestamp_zone"] is False
    ed.undo()
    ed.redo()


def test_title_style_from_a_mod(win):
    mod = projects.create("Pine Harbour", "map", win.ctx.settings.brand, "Georgia", "Bold")
    projects.save(mod)
    win.go_youtube()
    card = win.youtube_start.new_card
    assert card.title_style.count() == 2 and projects.list_recent()[0].name == "Pine Harbour"
    win.open_project(youtube.create("Episode", win.ctx.settings.brand, "Arial"))
    ed = win.youtube_editor
    ed.title_style.setCurrentIndex(1)
    ed.title_style.activated.emit(1)
    layer = ed.mod.layout.layers[0]
    assert (ed.mod.name, ed.mod.title_family, ed.mod.title_style) == ("Pine Harbour", "Georgia", "Bold")
    assert (layer.text, layer.font_family, layer.font_style) == ("Pine Harbour", "Georgia", "Bold")


def test_mod_mode_only_writes_the_shot_that_was_edited(win):
    other = "Shot_Preview_Pine_2026-12-03_150000"
    Image.new("RGB", (640, 360)).save(win.shots / f"{other}.png")
    (win.shots / f"{other}.json").write_text(json.dumps(layout_doc("preview", "Wide")), encoding="utf-8")
    mod = projects.create("Pine", "map", win.ctx.settings.brand, "Arial")
    library.add_to_mod(mod, library.read_shot(win.shots / f"{T}.png"), THUMB, True)
    library.add_to_mod(mod, library.read_shot(win.shots / f"{other}.png"), PREVIEW, True)
    thumb, wide = read(win, T), read(win, other)
    win.open_project(mod)
    ed = win.editor
    shown(ed)
    assert not ed.guides_bar.zone_row.isVisible() and not ed.guides_bar.layers_row.isVisible()
    ed.select(("preview", mod.previews[0].id))
    ed.current_layout().layers[0].text = "Wider"
    ed.layout_edited()
    win.go_mods()
    assert read(win, T) == thumb
    now = read(win, other)
    assert now["layers"][0]["text"] == "Wider" and now["future"] == wide["future"]


def test_library_sends_to_youtube_and_makes_new_shots(win, monkeypatch):
    monkeypatch.setattr("modshot.ui.main_window.QInputDialog.getText", lambda *a, **k: ("Lake Town", True))
    src = win.shots / "05-December-10-00-00.png"
    before = src.read_bytes()
    win.go_library()
    lib = win.library
    wait_for(lambda: len(lib.shots) == 4)
    lib.browser.select_paths([str(src)])
    assert lib.youtube_button.isVisible() and lib.open_button.text() == "Use this shot…"
    lib.browser.select_paths([str(win.shots / f"{Y}.png")])
    assert not lib.youtube_button.isVisible() and lib.open_button.text() == "Open in YouTube"
    win.new_shot(str(src), YOUTUBE)
    wait_for(lambda: win.stack.currentWidget() is win.youtube_editor)
    made = Path(win.youtube_editor.mod.slots[0].shot)
    assert made.name.startswith("Shot_YouTube_Lake Town_") and win.youtube_editor.mod.name == "Lake Town"
    win.go_library()
    win.new_shot(str(src), THUMB)
    wait_for(lambda: list(win.shots.glob("Shot_Thumb_Lake Town_*.json")))
    wait_for(lambda: len(lib.shots) == 6)
    assert src.read_bytes() == before


def test_youtube_export_dialog(win, monkeypatch):
    out = Path(win.ctx.settings.youtube_dir)
    (out / "YouTube_Harbour.png").write_bytes(b"old")
    binned = []

    def fake(paths):
        for p in paths:
            binned.append(Path(p).name)
            Path(p).unlink()
    monkeypatch.setattr("modshot.core.recycle.send_to_recycle_bin", fake)
    win.open_shot(str(win.shots / f"{Y}.png"))
    yt = win.youtube_editor.mod
    dlg = YouTubeExportDialog(win.ctx, yt, win.youtube_editor.picture_edited, win)
    assert "YouTube_Harbour.png" in dlg.recycle_note.text() and dlg.go.text() == "Export and replace"
    assert dlg.size.currentText() == "Original (640 × 360)"
    dlg._export()
    wait_for(lambda: dlg.result_info)
    assert binned == ["YouTube_Harbour.png"] and Image.open(out / "YouTube_Harbour.png").size == (640, 360)
    win._exported(dlg, str(out))
    assert f"{Y}.png" in win.library.used
    yt.split = Split("two")
    dlg = YouTubeExportDialog(win.ctx, yt, lambda: None, win)
    dlg.run_checks()
    assert not dlg.go.isEnabled() and any("Picture 2 has no screenshot" in c.text for c in dlg.checks.stops())
    yt.split = Split()
    win.ctx.settings.youtube_dir = ""
    dlg = YouTubeExportDialog(win.ctx, yt, lambda: None, win)
    assert not dlg.go.isEnabled() and "Choose where" in dlg.folder_note.text()


# -- back up and restore ---------------------------------------------------------------------

@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    d = tmp_path / "data"
    (d / "Presets").mkdir(parents=True)
    (d / "Images").mkdir()
    (d / "Presets" / "Mine.json").write_text('{"format_version": 1, "preset": "Mine"}', encoding="utf-8")
    Image.new("RGBA", (9, 9), "red").save(d / "Images" / "logo.png")
    return d


def test_backup_round_trip(data, tmp_path):
    s = Settings()
    s.brand.logo_file, s.theme, s.screenshots_dir, s.youtube_dir = "logo.png", "dark", r"C:\Users\someone\x", r"D:\yt"
    path, presets, images = backup.make(tmp_path, data, s)
    assert (presets, images) == (1, 1) and path.name.startswith("ModShot_Backup_")
    assert backup.make(tmp_path, data, s)[0] != path                                # never replaces one
    with zipfile.ZipFile(path) as z:
        assert sorted(z.namelist()) == ["Images/logo.png", "ModShot/settings-2.json", "Presets/Mine.json"]
        assert b"someone" not in z.read("ModShot/settings-2.json")
    assert not list(tmp_path.glob("*.tmp"))
    plan = backup.read(path, data)
    assert plan.same == 2 and not plan.data
    logo = (data / "Images" / "logo.png").read_bytes()
    (data / "Images" / "logo.png").unlink()
    (data / "Presets" / "Mine.json").write_text('{"format_version": 1, "preset": "Changed"}', encoding="utf-8")
    (data / "Presets" / "Other.json").write_text("{}", encoding="utf-8")
    plan = backup.read(path, data)
    assert [p.name for p in plan.new] == ["logo.png"] and [p.name for p in plan.replaced] == ["Mine.json"]
    binned = []

    def fake(paths):
        for p in paths:
            binned.append(p.read_text(encoding="utf-8"))
            p.unlink()
    backup.restore(plan, data, fake)
    assert "Changed" in binned[0] and "Mine" in (data / "Presets" / "Mine.json").read_text(encoding="utf-8")
    assert (data / "Images" / "logo.png").read_bytes() == logo and (data / "Presets" / "Other.json").exists()
    here = Settings()
    here.screenshots_dir = "E:/shots"
    here.extra["later"] = 1
    backup.apply_settings(here, plan.settings)
    assert (here.brand.logo_file, here.theme, here.screenshots_dir) == ("logo.png", "dark", "E:/shots")
    assert here.guides["guides"] == "thirds" and here.extra["later"] == 1


def test_restore_refuses_what_it_should(data, tmp_path):
    p = tmp_path / "PMO_Backup_2026-12-16.zip"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("Presets\\Mod.json", '{"format_version": 1}')
        z.writestr("Images/../../evil.png", b"x")
        z.writestr("Images/run.exe", b"x")
        z.writestr("../Presets/up.json", "{}")
        z.writestr("Presets/broken.json", "{")
        z.writestr("Settings/pmo.json", "{}")
    plan = backup.read(p, data)
    assert [f.name for f in plan.data] == ["Mod.json"] and plan.settings is None
    newer = '{"format_version": 7}'
    (data / "Presets" / "Mod.json").write_text(newer, encoding="utf-8")
    plan = backup.read(p, data)
    assert plan.kept == ["Mod.json"] and not plan.data
    for bad in (b"not a zip", b""):
        p.write_bytes(bad)
        with pytest.raises(backup.BackupError):
            backup.read(p, data)


def test_restore_dialog_says_what_changes(win, data, tmp_path):
    path, *_ = backup.make(tmp_path, data, win.ctx.settings)
    plan = backup.read(path, data)
    dlg = RestoreDialog(path.name, plan, win)
    assert not dlg.go.isEnabled() and dlg.settings.isVisibleTo(dlg)
    dlg.settings.setChecked(True)
    assert dlg.go.isEnabled()
