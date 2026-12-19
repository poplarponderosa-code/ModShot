"""Phase 4: where it appears, real size, checks before export, the tour, and typing on a title."""
import pytest
from PySide6.QtTest import QTest

from modshot.core import checks, naming, projects, shotfile, youtube
from modshot.core.model import THUMB, TextLayer
from modshot.ui.export_sheet import ExportDialog
from modshot.ui.real_size import PDX
from modshot.ui.tour import SAMPLE_NAME, TOUR_LOGO, WELCOME, Tour, TourCard, WelcomeDialog, areas_for, seen_key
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

def fits(card):
    """The card shows all of its text, and nothing runs over its edge."""
    for lb in (card.title, card.text):
        assert lb.height() >= lb.heightForWidth(lb.width()) > 0
        assert lb.geometry().bottom() < card.next.geometry().top()
    assert card.next.geometry().bottom() < card.height() - 8


def test_a_card_shrinks_again_after_a_long_step(win):  # noqa: F811
    card = TourCard(win.central)
    card.title.setText("A step")
    card.show()
    heights = []
    for words in (10, 80, 10):
        card.text.setText("word " * words)
        card.fit()
        fits(card)
        heights.append(card.height())
    assert heights[0] == heights[2] < heights[1]


def steps_through(win, tour, area):
    card, n = tour.card, len(tour.steps)
    name = {"mods": "MODS", "youtube": "YOUTUBE", "library": "LIBRARY"}[area]
    assert card.isVisible() and card.count.text() == f"{name} TOUR · 1 OF {n}" and not card.back.isVisible()
    assert tour.shade.target == tour.target_rect()
    fits(card)
    for i in range(1, n):
        card.next.click()
        assert card.count.text() == f"{name} TOUR · {i + 1} OF {n}"
        assert win.central.rect().contains(card.geometry())
        fits(card)
    assert card.next.text() == "Done"


def test_the_mods_tour_uses_a_sample_that_is_never_saved(win):  # noqa: F811
    win.ctx.settings.uses = ["maps"]
    win.run_tours(["mods"])
    ed, tour = win.editor, win.tour
    assert isinstance(tour, Tour) and ed.sample and ed.mod.name == SAMPLE_NAME and ed.mod.is_map
    assert win.stack.currentWidget() is ed and len(ed.mod.previews) == 2 and len(tour.steps) == 6
    assert any(getattr(l, "brand_logo", False) for l in ed.mod.thumb_layout.layers)   # a placeholder logo
    assert ed.render_ctx().brand_logo == TOUR_LOGO and TOUR_LOGO in ed.render_ctx().images
    shown(ed)
    steps_through(win, tour, "mods")
    assert ed.real_button.isChecked()                               # the last step opens Real size
    wait_for(lambda: ed.real.isVisible())
    real = ed.real.geometry().translated(ed.canvas.mapTo(win.central, ed.real.pos()) - ed.real.pos())
    assert tour.target_rect().contains(real)                        # not dimmed
    card = tour.card
    card.back.click()
    assert card.count.text() == "MODS TOUR · 5 OF 6"
    ed.mod.thumb_layout.layers[0].text = "Edited"
    ed.layout_edited()
    ed.flush()
    win.open_export()
    assert "can't be exported" in win.toast.text.text()
    card.next.click()
    card.next.click()                                               # Done
    assert win.tour is None and ed.mod is None and win.stack.currentWidget() is win.start
    assert not card.isVisible() and not tour.shade.isVisible()
    assert seen_key("mods") in win.ctx.settings.tips_seen
    assert projects.list_recent() == []                             # nothing was saved


def test_assets_get_no_map_steps(win):  # noqa: F811
    win.ctx.settings.uses = ["assets", "youtube"]
    win.run_tours(["mods"])
    assert not win.editor.mod.is_map and len(win.tour.steps) == 5
    assert not any("map" in s.title.lower() for s in win.tour.steps)
    win.tour.card.skip.click()
    assert win.tour is None and win.editor.mod is None


def test_the_youtube_tour(win):  # noqa: F811
    win.run_tours(["youtube"])
    ed, tour = win.youtube_editor, win.tour
    assert ed.sample and win.stack.currentWidget() is ed
    shown(ed)
    assert any(s.targets() == [ed.palette_button] for s in tour.steps) and ed.mod.palette.colors
    steps_through(win, tour, "youtube")
    win.open_youtube_export()
    assert "can't be exported" in win.toast.text.text()
    tour.card.next.click()
    assert win.tour is None and ed.mod is None and win.stack.currentWidget() is win.youtube_start
    assert projects.list_recent() == []


def test_tours_run_in_turn_and_skip_ends_them_all(win):  # noqa: F811
    win.run_tours(["youtube", "library"])
    win.tour.card.skip.click()
    assert win.tour is None and win.stack.currentWidget() is win.youtube_start
    assert seen_key("library") not in win.ctx.settings.tips_seen   # still offered on its tab
    win.run_tours(["youtube", "library"])
    for _ in win.tour.steps:
        win.tour.card.next.click()
    assert isinstance(win.tour, Tour) and win.stack.currentWidget() is win.library
    steps_through(win, win.tour, "library")
    win.tour.card.next.click()
    assert win.tour is None and win.stack.currentWidget() is win.youtube_start   # back to the first


def test_the_welcome_question_picks_the_tours(win, monkeypatch):  # noqa: F811
    def answer(dlg):
        for key in ("youtube", "library"):
            dlg.cards[key].setChecked(True)
        assert dlg.go.isEnabled()
        return 1
    monkeypatch.setattr(WelcomeDialog, "exec", answer)
    win.welcome()
    assert win.ctx.settings.uses == ["youtube", "library"] and WELCOME in win.ctx.settings.tips_seen
    assert win.stack.currentWidget() is win.youtube_editor and win.tour.name == "YouTube"
    win.tour.card.skip.click()
    assert areas_for(["maps", "assets", "library"]) == ["mods", "library"]


def test_skipping_the_welcome_asks_nothing_later(win, monkeypatch):  # noqa: F811
    monkeypatch.setattr(WelcomeDialog, "exec", lambda dlg: 0)
    win.welcome()
    tips = win.ctx.settings.tips_seen
    assert WELCOME in tips and all(seen_key(a) in tips for a in ("mods", "youtube", "library"))
    asked = []
    monkeypatch.setattr(win, "_ask_tour", lambda area: asked.append(area) or False)
    win.tabs["youtube"].click()
    assert asked == [] and win.tour is None


def test_a_tab_offers_its_tour_once(win, monkeypatch):  # noqa: F811
    win.ctx.settings.tips_seen = [WELCOME, seen_key("mods")]
    asked = []
    monkeypatch.setattr(win, "_ask_tour", lambda area: asked.append(area) or True)
    win.tabs["mods"].click()
    assert asked == []
    win.tabs["library"].click()
    assert asked == ["library"] and win.tour is not None and win.tour.name == "Library"
    win.tabs["youtube"].click()                                     # leaving ends it; YouTube asks
    assert asked == ["library", "youtube"] and win.tour.name == "YouTube"
    win.tour.card.skip.click()
    win.tabs["library"].click()
    assert asked == ["library", "youtube"]


def test_the_welcome_shows_once(win, monkeypatch):  # noqa: F811
    started = []
    monkeypatch.setattr(win, "welcome", lambda first=True: started.append(first))
    win.first_tour()
    wait_for(lambda: started)
    win.ctx.settings.tips_seen = [WELCOME]
    win.first_tour()
    QTest.qWait(600)
    assert started == [True]


# -- Phase 4 test feedback ------------------------------------------------------------------

def test_the_logo_starts_top_left_except_on_label():
    from modshot.core import styles
    from modshot.core.model import BrandKit
    b = BrandKit(logo_file="logo.png")
    m = projects.create("Harbour", "map", b, "Arial")
    logo = next(l for l in m.thumb_layout.layers if getattr(l, "brand_logo", False))
    assert logo.x < 0.5 and logo.y < 0.5
    label_logo = styles.build("Label", b, m).layers[1]
    assert label_logo.x > 0.5                                       # Label's title is top left


def test_a_replaced_export_gets_new_dates(tmp_path):
    import os
    import time
    from modshot.core.export import write_file
    p = tmp_path / "Thumbnail.png"
    write_file(p, b"old")
    os.utime(p, (1_000_000_000, 1_000_000_000))
    p.unlink()                                                      # as the Recycle Bin would
    start = time.time() - 2
    write_file(p, b"new")
    st = p.stat()
    assert st.st_mtime >= start
    assert getattr(st, "st_birthtime", st.st_ctime) >= start        # Windows: the date created too


def test_the_empty_canvas_shows_a_button(win):  # noqa: F811
    mod = projects.create("Empty", "map", win.ctx.settings.brand, "Arial")
    projects.save(mod)
    win.open_project(mod)
    c = win.editor.canvas
    wait_for(lambda: c._button)
    assert c._button == "Pick a screenshot…" and c.rect().contains(c.button_rect().toRect())
