"""Phase 4: where it appears, real size, checks before export, the tour, and typing on a title."""
import pytest
from PySide6.QtTest import QTest

from modshot.core import checks, naming, projects, shotfile, youtube
from modshot.core.model import THUMB, TextLayer
from modshot.ui.export_sheet import ExportDialog
from modshot.ui.real_size import PDX
from modshot.ui.tour import STEPS, TOUR, Tour
from modshot.ui.youtube_export import YouTubeExportDialog
from test_phase3_ui import T, Y, shown, wait_for, win  # noqa: F401  (fixtures)


@pytest.fixture
def mod_ed(win):  # noqa: F811
    """A map with the thumbnail and two images, open in the editor."""
    mod = projects.create("Harbour", "map", win.ctx.settings.brand, "Arial")
    shot = str(win.shots / "05-December-10-00-00.png")
    mod.thumb.shot = shot
    mod.add_preview(shot)
    mod.add_preview(str(win.shots / "06-December-10-00-00.png"))
    projects.save(mod)
    win.open_project(mod)
    ed = win.editor
    shown(ed)
    return ed


def title(mod, x=0.5, y=0.5, size=0.1) -> TextLayer:
    t = TextLayer(text="Harbour", x=x, y=y, size=size, align="center")
    mod.thumb_layout.layers = [t]
    return t


def run_mod_checks(ed, thumb=True, previews=True):
    plan = naming.plan_export(ed.ctx.screenshots_dir, ed.mod.name, thumb_fmt="png" if thumb else None,
                              preview_count=len(ed.mod.previews), preview_fmt="jpg" if previews else None,
                              is_map=ed.mod.is_map)
    return checks.mod_checks(ed.mod, plan, ed.ctx.render_ctx(ed.mod.name), ed.ctx.settings.brand, ed.check_source,
                             ed.full_sizes, ed.ctx.settings.guides)


def texts(found, level=None):
    return [c.text for c in found if level is None or c.level == level]


# -- where it appears ------------------------------------------------------------

def test_the_pdx_badge_shows_on_a_maps_thumbnail(mod_ed):
    ed, bar = mod_ed, mod_ed.guides_bar
    assert bar.badge_row.isVisibleTo(bar) and not bar.loading_row.isVisibleTo(bar)
    assert ed.canvas._badge                                         # on by default
    bar.badge_row.switch.setChecked(False)
    assert ed.ctx.settings.guides["pdx_badge"] is False and not ed.canvas._badge
    bar.badge_row.switch.setChecked(True)
    r = ed.canvas.image_rect()
    pixel = ed.canvas.grab().toImage().pixelColor(int(r.right() - r.width() * 0.1), int(r.bottom() - r.height() * 0.1))
    assert pixel.red() < 60 and pixel.green() < 60                  # the dark badge, not the green picture
    ed._kind("asset")
    assert not bar.badge_row.isVisibleTo(bar) and not ed.canvas._badge     # Select Map is for maps


def test_the_loading_screen_is_only_for_the_preview_image(mod_ed):
    ed, bar = mod_ed, mod_ed.guides_bar
    ed.select(("preview", ed.mod.previews[0].id))
    assert bar.loading_row.isVisibleTo(bar) and not ed.canvas._loading_screen   # off by default
    bar.loading_row.switch.setChecked(True)
    assert ed.ctx.settings.guides["loading_screen"] is True and ed.canvas._loading_screen
    ed.canvas.grab()                                                # draws the blurred copy and the zones
    assert ed.canvas._blurred is not None
    ed.select(("preview", ed.mod.previews[1].id))
    assert not bar.loading_row.isVisibleTo(bar) and not ed.canvas._loading_screen


def test_layout_files_keep_the_where_it_appears_switches():
    assert shotfile.new_overlays(THUMB, {"pdx_badge": False})["pdx_badge"] is False
    assert shotfile.new_overlays(THUMB)["pdx_badge"] is True
    assert shotfile.new_overlays("preview", {"loading_screen": True})["loading_screen"] is True


# -- real size -------------------------------------------------------------------------

def test_real_size_shows_the_thumbnail_as_big_as_the_paradox_mods_list(mod_ed):
    ed = mod_ed
    ed.real_button.setChecked(True)
    card = ed.real
    assert card.isVisible() and card.key() == PDX
    assert card.picture.width() == 218 and card.caption.text() == "Harbour"
    card.px.setValue(160)
    card.px.committed.emit(160)
    assert ed.ctx.settings.real_size["pdx"] == 160 and card.picture.width() == 160
    ed.select(("preview", ed.mod.previews[0].id))
    wait_for(lambda: card.note.isVisibleTo(card))
    assert "large" in card.note.text()
    card.close_card()
    assert not ed.real_button.isChecked()


def test_real_size_on_youtube(win):  # noqa: F811
    win.open_shot(str(win.shots / f"{Y}.png"))
    ed = win.youtube_editor
    shown(ed)
    ed.real_button.setChecked(True)
    card = ed.real
    assert card.place_box.count() == 3 and card.key() == "search"
    assert (card.picture.width(), card.picture.height()) == (360, 202)
    card.place_box.setCurrentIndex(2)
    card.changed.emit()
    assert (card.picture.width(), card.picture.height()) == (168, 94)
    assert ed.ctx.settings.real_size["youtube"] == "suggested"


# -- checks before export ------------------------------------------------------------

def test_text_under_the_pdx_badge_is_flagged(mod_ed):
    ed = mod_ed
    title(ed.mod, 0.88, 0.9)
    found = run_mod_checks(ed)
    assert any("under the PDX Mods badge" in t for t in texts(found, checks.WARN))
    ed.ctx.settings.guides["pdx_badge"] = False                     # the switch off: not looked for
    assert not any("badge" in t for t in texts(run_mod_checks(ed)))
    ed.ctx.settings.guides["pdx_badge"] = True
    title(ed.mod, 0.5, 0.5)
    assert not any("badge" in t for t in texts(run_mod_checks(ed)))
    ed.mod.kind = "asset"
    title(ed.mod, 0.88, 0.9)
    assert not any("badge" in t for t in texts(run_mod_checks(ed)))


def test_cut_off_and_tiny_text_are_flagged(mod_ed):
    ed = mod_ed
    title(ed.mod, 0.02, 0.5)
    assert any("off the edge" in t for t in texts(run_mod_checks(ed)))
    title(ed.mod, 0.5, 0.5, size=0.03)
    small = [t for t in texts(run_mod_checks(ed), checks.WARN) if "hard to read" in t]
    assert small and "about 7 px" in small[0]
    title(ed.mod, 0.5, 0.5, size=0.1)
    assert not [t for t in texts(run_mod_checks(ed)) if "hard to read" in t or "edge" in t]


def test_the_rules_are_listed_and_enlarging_is_flagged(mod_ed):
    found = run_mod_checks(mod_ed)
    ok = texts(found, checks.OK)
    assert any("512 to 1024" in t for t in ok) and any("2 of 10 images" in t for t in ok)
    assert any("enlarged from 360 px" in t for t in texts(found, checks.WARN))  # 640 × 360 shot, 1024 thumbnail


def test_a_missing_screenshot_stops_the_export(mod_ed, win):  # noqa: F811
    ed = mod_ed
    ed.mod.previews[1].shot = str(win.shots / "gone.png")
    dlg = ExportDialog(win.ctx, ed.mod, lambda: None, win, ed.check_source, ed.full_sizes)
    dlg.run_checks()
    assert [c.text for c in dlg.checks.stops()] == ["Screenshot 01's screenshot can't be found: gone.png"]
    assert not dlg.go.isEnabled()
    dlg.previews.setChecked(False)                                  # not exported this time
    dlg.run_checks()
    assert not dlg.checks.stops() and dlg.go.isEnabled()


def test_youtube_checks(win):  # noqa: F811
    win.open_shot(str(win.shots / f"{Y}.png"))
    ed = win.youtube_editor
    shown(ed)
    t = ed.mod.layout.layers[0]
    t.x, t.y = 0.93, 0.94
    dlg = YouTubeExportDialog(win.ctx, ed.mod, lambda: None, win, ed.check_source)
    dlg.run_checks()
    warn = texts(dlg.checks.checks, checks.WARN)
    assert any("video's length" in w for w in warn) and dlg.go.isEnabled()
    assert any("640 px wide or more" in o for o in texts(dlg.checks.checks, checks.OK))
    found = checks.youtube_checks(ed.mod, win.ctx.render_ctx(), ed.check_source, (600, 338), (600, 338))
    assert any("too small" in s for s in texts(found, checks.STOP))
    found = checks.youtube_checks(ed.mod, win.ctx.render_ctx(), ed.check_source, (1920, 1080), (640, 360))
    assert any("Enlarged from 640 × 360" in w for w in texts(found, checks.WARN))


# -- the tour ------------------------------------------------------------------------------

def test_the_tour_uses_a_sample_that_is_never_saved(win):  # noqa: F811
    win.start_tour()
    ed, tour = win.editor, win.tour
    assert isinstance(tour, Tour) and ed.sample and ed.mod.name == "Pine Harbour"
    assert win.stack.currentWidget() is ed and len(ed.mod.previews) == 3
    shown(ed)
    card = tour.card
    assert card.isVisible() and card.count.text() == f"TOUR · 1 OF {len(STEPS)}" and not card.back.isVisible()
    assert tour.shade.target == tour.target_rect()
    for n in range(1, len(STEPS)):
        card.next.click()
        assert card.count.text() == f"TOUR · {n + 1} OF {len(STEPS)}"
        assert win.central.rect().contains(card.geometry())
    assert card.next.text() == "Done" and ed.real_button.isChecked()   # the last step opens Real size
    card.back.click()
    assert card.count.text() == f"TOUR · {len(STEPS) - 1} OF {len(STEPS)}"
    ed.mod.thumb_layout.layers[0].text = "Edited"
    ed.layout_edited()
    ed.flush()
    win.open_export()
    assert "can't be exported" in win.toast.text.text()
    card.next.click()
    card.next.click()                                               # Done
    assert win.tour is None and ed.mod is None and win.stack.currentWidget() is win.start
    assert not card.isVisible() and not tour.shade.isVisible()
    assert TOUR in win.ctx.settings.tips_seen
    assert projects.list_recent() == []                             # nothing was saved


def test_the_tour_can_be_skipped_or_left(win):  # noqa: F811
    win.start_tour()
    win.tour.card.skip.click()
    assert win.tour is None and win.editor.mod is None and TOUR in win.ctx.settings.tips_seen
    win.start_tour()                                                # again, from Help
    win.go_library()                                                # leaving ends it
    assert win.tour is None and win.stack.currentWidget() is win.library


def test_the_tour_shows_once(win, monkeypatch):  # noqa: F811
    started = []
    monkeypatch.setattr(win, "start_tour", lambda: started.append(1))
    win.first_tour()
    wait_for(lambda: started)
    win.ctx.settings.tips_seen = [TOUR]
    win.first_tour()
    QTest.qWait(600)
    assert started == [1]
