"""Library (Phase 2): scanning, filters, used marks, import, opening shots, side panel."""
import json
import os
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

import pytest
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from modshot.core import library, projects
from modshot.core.fonts import FontResolver
from modshot.core.model import MAX_PREVIEWS, PREVIEW, THUMB, BrandKit, ModProject
from modshot.core.settings import Settings
from modshot.ui import library_screen
from modshot.ui.context import AppContext
from modshot.ui.open_shot import OpenShotDialog

T = "Shot_Thumb_Pine_Harbour_2026-12-03_143205"
P = "Shot_Preview_2026-12-03_143300"
Y = "Shot_YouTube_Test_2026-12-03_143400_2"
OLD = "YTShot_Riverbend_3"


def pic(path, size=(64, 36), fmt=None):
    Image.new("RGB", size, (90, 120, 60)).save(path, fmt)


def doc(fmt="thumb", version=2, name="Pine Harbour", crop=None):
    return {"format_version": version, "format": fmt, "map_name": name, "future": {"keep": 1},
            "crop": crop or {"x": 0.3, "y": 0, "w": 0.5625, "h": 1},
            "layers": [{"type": "text", "text": name, "follow_name": True, "font_family": "Georgia",
                        "font_style": "Bold", "x": 0.1, "y": 0.2, "align": "left"}]}


@pytest.fixture
def shots(tmp_path):
    d = tmp_path / "shots"
    d.mkdir()
    for n in (f"{T}.png", f"{T}_preview.jpg", f"{T}_crop.png", f"{P}.png", f"{Y}.png", f"{OLD}.png",
              f"{OLD}_final.png", "05-December-10-00-00.png", "Thumbnail_Pine Harbour.png",
              "Shot_Thumb_Gone_2026-12-03_150000_preview.jpg"):
        pic(d / n)
    (d / f"{T}.json").write_text(json.dumps(doc()), encoding="utf-8")
    (d / "Shot_Preview_Lost_2026-12-03_151500.json").write_text("{}", encoding="utf-8")
    (d / f"{T}.png.cid").write_text("x")
    (d / "05-December-10-00-00.png.cid").write_text("x")
    (d / "deleted.png.cid").write_text("x")
    (d / "notes.txt").write_text("mine")
    (d / f"{P}.png.tmp").write_text("half")
    (d / "Some folder").mkdir()
    return d


def by_name(found):
    return {s.name: s for s in found}


def test_scan_groups_and_sorts_by_format(shots):
    found = by_name(library.scan(shots))
    assert found[f"{T}.png"].kind == THUMB and found[f"{T}.png"].map_name == "Pine_Harbour"
    assert {f.name for f in found[f"{T}.png"].files} == {f"{T}.png", f"{T}.json", f"{T}_preview.jpg",
                                                        f"{T}_crop.png", f"{T}.png.cid"}
    assert found[f"{P}.png"].kind == PREVIEW and found[f"{P}.png"].map_name == ""
    assert found[f"{Y}.png"].kind == library.YOUTUBE and found[f"{Y}.png"].map_name == "Test"
    assert found[f"{OLD}.png"].kind == library.YOUTUBE and len(found[f"{OLD}.png"].files) == 2
    assert found["05-December-10-00-00.png"].kind == library.OTHER
    assert len(found["05-December-10-00-00.png"].files) == 2
    assert found["Thumbnail_Pine Harbour.png"].kind == library.EXPORT
    left = {n for n, s in found.items() if s.leftover}
    assert left == {"Shot_Thumb_Gone_2026-12-03_150000_preview.jpg", "Shot_Preview_Lost_2026-12-03_151500.json",
                    "deleted.png.cid"}
    assert "notes.txt" not in found and not any(n.endswith(".tmp") for n in found)
    assert library.scan(shots / "nowhere") == []


def test_filters(shots):
    found = library.scan(shots)

    def names(used=(), imported=(), now=None, **kw):
        f = library.Filter(**kw)
        return {s.name for s in found if f.matches(s, s.name in used, s.name in imported, now)}
    assert len(names()) == 6                                        # leftovers stay out of All
    assert "Thumbnail_Pine Harbour.png" not in names(hide_exports=True)
    assert names(kind=library.EXPORT, hide_exports=True) == {"Thumbnail_Pine Harbour.png"}
    assert names(kind=THUMB) == {f"{T}.png"}
    assert len(names(kind=library.OTHER)) == 4                      # the ordinary screenshot and 3 leftovers
    assert names(used={f"{P}.png"}, kind=library.USED) == {f"{P}.png"} and not names(kind=library.USED)
    mine = {"05-December-10-00-00.png"}
    assert names(imported=mine, kind=library.IMPORTS) == mine
    assert not names(imported=mine, kind=library.OTHER) & mine and len(names(imported=mine)) == 6
    assert names(old=True) == set() and len(names(old=True, now=time.time() + 31 * 86400)) == 6


def test_used_marks_clean_up_and_keep_unknown_fields(tmp_path):
    p = tmp_path / "used-shots.json"
    p.write_text(json.dumps({"format_version": 1, "used": ["A.png", "b.png"], "later": 5}), encoding="utf-8")
    u = library.UsedShots(p)
    assert "a.PNG" in u and "c.png" not in u
    u.mark(["C.png"])
    u.prune(["a.png", "c.png"])
    again = json.loads(p.read_text(encoding="utf-8"))
    assert again["used"] == ["A.png", "C.png"] and again["later"] == 5
    newer = json.dumps({"format_version": 9, "used": ["x.png"]})
    p.write_text(newer, encoding="utf-8")
    u = library.UsedShots(p)
    u.mark(["y.png"])
    assert "x.png" in u and p.read_text(encoding="utf-8") == newer


def test_import_never_overwrites_and_renames_export_names(tmp_path, shots):
    src = tmp_path / "in"
    src.mkdir()
    pic(src / "map.jpg")
    first = library.import_image(src / "map.jpg", shots)
    second = library.import_image(src / "map.jpg", shots)
    assert (first.name, second.name) == ("map.jpg", "map_2.jpg")
    assert first.read_bytes() == (src / "map.jpg").read_bytes()
    pic(src / "Thumbnail_Pine Harbour.png")
    before = (shots / "Thumbnail_Pine Harbour.png").read_bytes()
    made = library.import_image(src / "Thumbnail_Pine Harbour.png", shots)
    assert made.name == "Imported Thumbnail_Pine Harbour.png"
    assert (shots / "Thumbnail_Pine Harbour.png").read_bytes() == before
    from modshot.core import naming
    assert not naming.is_this_mods_export(made, "Pine Harbour")     # so an export can't recycle it
    pic(src / "art.webp", fmt="WEBP")
    assert Image.open(library.import_image(src / "art.webp", shots)).format == "PNG"
    (src / "fake.png").write_text("not a picture")
    with pytest.raises(library.ImportProblem):
        library.import_image(src / "fake.png", shots)
    assert library.import_image(shots / f"{P}.png", shots) == shots / f"{P}.png"    # already there
    assert [p.name for p in shots.glob("*.tmp")] == [f"{P}.png.tmp"]


def test_reading_a_shot(shots):
    s = library.read_shot(shots / f"{T}.png")
    assert (s.format, s.name, s.crop.x) == (THUMB, "Pine Harbour", 0.3)
    assert s.layout is not None and s.title_font == ("Georgia", "Bold")
    s = library.read_shot(shots / f"{P}.png")               # no layout file: a complete, plain shot
    assert s.format == PREVIEW and s.layout is None and s.crop.is_default and not s.problem
    assert library.read_shot(shots / "05-December-10-00-00.png").format == ""
    path = shots / f"{T}.json"
    newer = json.dumps(doc(version=3))
    path.write_text(newer, encoding="utf-8")
    s = library.read_shot(shots / f"{T}.png")
    assert s.layout is None and "newer version" in s.problem
    assert path.read_text(encoding="utf-8") == newer
    path.write_text("broken", encoding="utf-8")
    assert library.read_shot(shots / f"{T}.png").problem


def test_presets_still_refuse_format_2(tmp_path):
    from modshot.core import layout
    p = tmp_path / "p.json"
    p.write_text(json.dumps(doc()), encoding="utf-8")
    with pytest.raises(layout.LayoutError):
        layout.load(p)
    assert layout.load(p, newest=layout.LAYOUT_VERSION)["format_version"] == 2


def test_adding_a_shot_to_a_mod(shots):
    shot = library.read_shot(shots / f"{T}.png")
    mod = projects.create("Garden Benches", "asset", BrandKit(), "Arial", "Regular")
    clean = mod.thumb_layout.to_dict()
    assert library.add_to_mod(mod, shot, THUMB, use_layout=False) == ""
    assert mod.thumb.crop.x == 0.3 and mod.thumb_layout.to_dict() == clean
    library.add_to_mod(mod, shot, THUMB, use_layout=True)
    title = mod.thumb_layout.layers[0]
    assert title.text == "Garden Benches" and title.font_family == "Georgia"
    assert mod.branded.layers[0].text == "Garden Benches" and mod.branded_linked
    new = library.add_to_mod(mod, shot, PREVIEW, use_layout=False)
    assert mod.previews[0].id == new and mod.previews[0].crop.is_default    # a square crop doesn't fit 16:9
    library.add_to_mod(mod, shot, PREVIEW, use_layout=True)
    assert not mod.branded_linked and mod.previews[1].kind == "branded"
    while mod.can_add_preview():
        mod.add_preview("x.png")
    before = mod.to_dict()
    assert library.add_to_mod(mod, shot, PREVIEW, use_layout=True) is None
    assert mod.to_dict() == before and len(mod.previews) == MAX_PREVIEWS


# ---------------------------------------------------------------------------
# The screen
# ---------------------------------------------------------------------------

@pytest.fixture
def ctx(tmp_path, shots, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    app = QApplication.instance() or QApplication([])
    s = Settings()
    s.screenshots_dir = str(shots)
    yield AppContext(s, FontResolver({}))
    app.processEvents()


def wait_for(check, ms=4000):
    end = time.time() + ms / 1000
    while not check() and time.time() < end:
        QApplication.processEvents()
        time.sleep(0.005)
    assert check()


def open_library(ctx):
    w = library_screen.LibraryScreen(ctx)
    w.resize(1300, 800)
    w.show()
    wait_for(lambda: w.shots)
    return w


def select(w, *names):
    w.browser.select_paths([p for n in names for p, s in w.shots.items() if s.name == n])


def test_library_screen_lists_filters_and_follows_the_folder(ctx, shots):
    w = open_library(ctx)
    assert w.browser.model.rowCount() == 6
    QTest.mouseClick(w.kind.buttons[THUMB], Qt.LeftButton)
    assert w.browser.model.rowCount() == 1
    QTest.mouseClick(w.kind.buttons[""], Qt.LeftButton)
    QTest.mouseClick(w.exports.switch, Qt.LeftButton)
    assert w.browser.model.rowCount() == 5 and ctx.settings.hide_exports
    select(w, f"{P}.png")
    pic(shots / "new one.png")                              # a capture while ModShot is open
    wait_for(lambda: w.browser.model.rowCount() == 6)
    assert [s.name for s in w.selected()] == [f"{P}.png"]   # the selection stays
    w.close()


def test_library_recycles_whole_shots_only_after_a_yes(ctx, shots, monkeypatch):
    mod = projects.create("Pine Harbour", "map", BrandKit(), "Arial")
    mod.thumb.shot = str(shots / f"{T}.png")
    projects.save(mod)
    sent, answer, asked = [], ["no"], []

    def fake(paths):
        sent.extend(Path(p).name for p in paths)
        for p in paths:
            Path(p).rename(shots.parent / Path(p).name)

    def fake_exec(box):
        asked.append(box.text())
        wanted = "Move to Recycle Bin" if answer[0] == "yes" else "Cancel"
        next(b for b in box.buttons() if b.text().replace("&", "") == wanted).click()
    monkeypatch.setattr(library_screen.recycle, "send_to_recycle_bin", fake)
    monkeypatch.setattr(QMessageBox, "exec", fake_exec)
    w = open_library(ctx)
    select(w, f"{T}.png")
    QTest.mouseClick(w.recycle_button, Qt.LeftButton)
    QTest.qWait(50)
    assert sent == [] and "1 image (5 files)" in asked[0] and "used in Pine Harbour" in asked[0]
    answer[0] = "yes"
    QTest.mouseClick(w.recycle_button, Qt.LeftButton)
    wait_for(lambda: not w._busy and not any(s.name == f"{T}.png" for s in w.shots.values()))
    assert sorted(sent) == sorted([f"{T}.png", f"{T}.json", f"{T}_preview.jpg", f"{T}_crop.png", f"{T}.png.cid"])
    w.close()


def test_library_backup_and_used_marks(ctx, shots, tmp_path):
    ctx.settings.backup_dir = str(tmp_path / "backup")
    w = open_library(ctx)
    select(w, f"{T}.png")
    assert w.backup_button.text() == "Back up 1 selected"
    QTest.mouseClick(w.backup_button, Qt.LeftButton)
    wait_for(lambda: not w._busy and w.shots[str(shots / f"{T}.png")].backed_up)
    assert len(list((tmp_path / "backup").iterdir())) == 5 and (shots / f"{T}.png").exists()
    QTest.mouseClick(w.used_button, Qt.LeftButton)
    assert w.used_button.text() == "Mark as not used" and w.browser.is_used(str(shots / f"{T}.png"))
    QTest.mouseClick(w.kind.buttons[library.USED], Qt.LeftButton)
    assert w.browser.model.rowCount() == 1
    assert f"{T}.png" in library.UsedShots()                # remembered
    w.close()


def test_library_import_shows_under_imports(ctx, shots, tmp_path):
    pic(tmp_path / "art.png")
    w = open_library(ctx)
    w.import_files([str(tmp_path / "art.png")])
    wait_for(lambda: [s.name for s in w.selected()] == ["art.png"])
    assert "Imported image" in w.details.text()
    QTest.mouseClick(w.kind.buttons[library.IMPORTS], Qt.LeftButton)
    assert w.browser.model.rowCount() == 1
    QTest.mouseClick(w.kind.buttons[library.OTHER], Qt.LeftButton)
    assert "art.png" not in {s.name for s in w._shown()}
    assert "art.png" in library.ImportedImages()
    w.close()


def test_open_dialog_never_replaces_a_design_unasked(ctx, shots):
    d = OpenShotDialog(ctx, str(shots / f"{T}.png"))
    assert d.target.currentText() == "A new mod" and d.name.text() == "Pine Harbour" and d.role == THUMB
    assert d.use_layout and d.ok.isEnabled()
    d.name.clear()
    assert not d.ok.isEnabled()
    mod = projects.create("Pine Harbour", "map", BrandKit(), "Arial")
    projects.save(mod)
    d = OpenShotDialog(ctx, str(shots / f"{T}.png"))
    assert d.target.currentText().startswith("Pine Harbour") and d.use_layout       # nothing to lose yet
    mod.thumb.shot = "x.png"
    projects.save(mod)
    d = OpenShotDialog(ctx, str(shots / f"{T}.png"))
    assert not d.use_layout and "replaces the thumbnail's picture" in d.note.text()
    d.layout_row.switch.setChecked(True)
    assert d.use_layout and "text and images" in d.note.text()
    while mod.can_add_preview():
        mod.add_preview("x.png")
    projects.save(mod)
    d = OpenShotDialog(ctx, str(shots / f"{P}.png"))
    d.target.setCurrentIndex(1)
    assert d.role == PREVIEW and not d.ok.isEnabled() and "already has 10" in d.note.text()


def test_opening_from_library_and_undo(ctx, shots, monkeypatch):
    from modshot.ui.main_window import MainWindow
    monkeypatch.setattr(MainWindow, "_check_updates", lambda self: None)     # no network in tests
    win = MainWindow(ctx)
    win.resize(1300, 850)
    win.show()
    QTest.mouseClick(win.tabs["library"], Qt.LeftButton)
    assert win.stack.currentWidget() is win.library and win.tabs["library"].isChecked()
    mod = projects.create("Garden Benches", "map", BrandKit(), "Arial")
    mod.thumb.shot = str(shots / "05-December-10-00-00.png")
    projects.save(mod)
    before = mod.thumb_layout.to_dict()
    win.use_shot(mod, False, library.read_shot(shots / f"{T}.png"), THUMB, True)
    ed = win.editor
    assert win.stack.currentWidget() is ed and ed.mod.thumb.shot.endswith(f"{T}.png")
    ed.undo()
    assert ed.mod.thumb.shot.endswith("05-December-10-00-00.png") and ed.mod.thumb_layout.to_dict() == before
    QTest.mouseClick(win.tabs["library"], Qt.LeftButton)     # leaving the editor saves
    assert ed.mod is None and win.stack.currentWidget() is win.library
    new = projects.create("New Place", "map", BrandKit(), "Georgia")
    win.use_shot(new, True, library.read_shot(shots / f"{P}.png"), PREVIEW, True)
    assert ed.current == ("preview", new.previews[0].id)
    assert any(r.name == "New Place" for r in projects.list_recent())
    win.close()


def test_export_marks_its_shots_as_used(ctx, shots, monkeypatch):
    from modshot.ui import export_sheet
    mod = ModProject(id="m", name="Pine Harbour")
    mod.thumb.shot = str(shots / f"{T}.png")
    mod.add_preview(str(shots / f"{P}.png"))
    monkeypatch.setattr(export_sheet, "run_job", lambda *a, **k: None)
    d = export_sheet.ExportDialog(ctx, mod, lambda: None)
    d.previews.setChecked(False)
    d._built(d.plan(), [])
    assert d.used_shots == [str(shots / f"{T}.png")]
    d.previews.setChecked(True)
    d._built(d.plan(), [])
    assert d.used_shots == [str(shots / f"{T}.png"), str(shots / f"{P}.png")]
