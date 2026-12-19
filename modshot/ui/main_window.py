"""The main window: a header bar, the update banner, and the screens (Mods, YouTube,
Library and the two editors) in a stack."""
from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import QByteArray, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QInputDialog, QLabel, QMainWindow, QMenu, QMessageBox,
                               QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from .. import APP_NAME, VERSION
from ..core import library, projects, shotfile, updates, youtube
from ..core.fonts import pick_default, split_key
from ..core.model import YOUTUBE, YouTubeProject
from .context import AppContext
from .tour import (AREA_NAMES, TOUR, WELCOME, Tour, WelcomeDialog, areas_for, library_steps, mods_steps,
                   sample_mod, sample_youtube, seen_key, youtube_steps)
from .settings_dialog import SettingsDialog
from . import theme
from .widgets import ThemeSwitch, icon_button
from .workers import run_job


class UpdateBanner(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("NameBar")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 8, 16, 8)
        self.text = QLabel()
        lay.addWidget(self.text, 1)
        self.open = QPushButton("Download")
        lay.addWidget(self.open)
        close = QPushButton("Not now")
        close.clicked.connect(self.hide)
        lay.addWidget(close)
        self._url = ""
        self.open.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self._url)))
        self.hide()

    def show_update(self, version: str, url: str):
        self.text.setText(f"ModShot {version} is available.")
        self._url = url
        self.show()


class MainWindow(QMainWindow):
    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        self.setWindowTitle(APP_NAME)
        self.resize(1360, 860)
        if ctx.settings.window_geometry:
            try:
                self.restoreGeometry(QByteArray.fromBase64(ctx.settings.window_geometry.encode()))
            except Exception:
                pass
        central = QWidget()
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        header = QWidget()
        header.setObjectName("HeaderBar")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(16, 6, 10, 6)
        name = QLabel(APP_NAME)
        name.setObjectName("AppName")
        hl.addWidget(name)
        self.header_slot = QHBoxLayout()       # screens put their own controls here
        hl.addLayout(self.header_slot, 1)
        self.tabs = {}
        self.header_slot.addSpacing(16)
        for key, text, tip, go in (("mods", "Mods", "Make a mod's thumbnail and images", self.go_mods),
                                   ("youtube", "YouTube", "Make a YouTube thumbnail", self.go_youtube),
                                   ("library", "Library", "Your screenshots", self.go_library)):
            b = QPushButton(text)
            b.setObjectName("TabButton")
            b.setCheckable(True)
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, k=key, g=go: self._tab_clicked(k, g))
            self.header_slot.addWidget(b)
            self.tabs[key] = b
        self.header_slot.addStretch(1)
        self.theme_switch = ThemeSwitch(theme.effective(ctx.settings.theme) == "dark")
        self.theme_switch.setToolTip("Light or dark mode")
        self.theme_switch.toggled.connect(lambda dark: ctx.set_theme("dark" if dark else "light"))
        ctx.themeChanged.connect(self._sync_theme_switch)
        hl.addWidget(self.theme_switch)
        hl.addSpacing(4)
        self.help = icon_button("help", "Help: the tour, tips and the version")
        self.help.clicked.connect(self._help_menu)
        hl.addWidget(self.help)
        settings = icon_button("settings", "Settings: brand kit, folders, appearance and updates")
        settings.clicked.connect(self.open_settings)
        hl.addWidget(settings)
        outer.addWidget(header)

        self.banner = UpdateBanner()
        outer.addWidget(self.banner)
        self.stack = QStackedWidget()
        outer.addWidget(self.stack, 1)
        self.setCentralWidget(central)
        from .toast import Toast
        self.toast = Toast(central)

        self.central = central
        self.tour = None
        self._tour_queue: list[str] = []
        self.build_screens()
        QTimer.singleShot(1500, self._check_updates)

    # -- screens ----------------------------------------------------------------
    def build_screens(self):
        from .start_screen import StartScreen
        self.start = StartScreen(self.ctx)
        self.start.openProject.connect(self.open_project)
        self.stack.addWidget(self.start)

        from .editor import ModEditor
        self.editor = ModEditor(self.ctx)
        self.editor.closed.connect(self.show_start)
        self.editor.exportRequested.connect(self.open_export)
        self.editor.message.connect(self._say)
        self.stack.addWidget(self.editor)

        from .start_screen import YouTubeScreen
        self.youtube_start = YouTubeScreen(self.ctx)
        self.youtube_start.openProject.connect(self.open_project)
        self.stack.addWidget(self.youtube_start)

        from .youtube_editor import YouTubeEditor
        self.youtube_editor = YouTubeEditor(self.ctx)
        self.youtube_editor.closed.connect(self.show_youtube_start)
        self.youtube_editor.exportRequested.connect(self.open_youtube_export)
        self.youtube_editor.message.connect(self._say)
        self.stack.addWidget(self.youtube_editor)

        from .library_screen import LibraryScreen
        self.library = LibraryScreen(self.ctx)
        self.library.openShot.connect(self.open_shot)
        self.library.useInMod.connect(self.use_in_mod)
        self.library.newShot.connect(self.new_shot)
        self.library.message.connect(self._say)
        self.stack.addWidget(self.library)
        self.stack.currentChanged.connect(self._sync_tabs)
        self._sync_tabs()

        from .lineup import LineUp
        self.lineup = LineUp(self)

    def _sync_tabs(self, *_):
        now = self.stack.currentWidget()
        tab = ("library" if now is self.library else
               "youtube" if now in (self.youtube_start, self.youtube_editor) else "mods")
        for key, button in self.tabs.items():
            button.setChecked(key == tab)

    def _say(self, text: str):
        self.toast.show_message(text, seconds=5.0)

    def _close_editor(self):
        """Save and close whatever is open."""
        for ed in (self.editor, self.youtube_editor):
            if ed.mod is not None:
                ed.close_mod()

    def go_mods(self):
        self._close_editor()
        self.show_start()
        self._sync_tabs()

    def go_youtube(self):
        self._close_editor()
        self.show_youtube_start()
        self._sync_tabs()

    def go_library(self):
        self._close_editor()
        self.stack.setCurrentWidget(self.library)
        self.setWindowTitle(f"Library · {APP_NAME}")
        self._sync_tabs()

    def open_shot(self, path: str):
        """A shot from Library, in the mode it was taken for."""
        if library.shot_format(Path(path).name)[0] == YOUTUBE:
            self.open_youtube_shot(path)
        else:
            self.use_in_mod(path)

    def open_youtube_shot(self, path: str):
        """The YouTube thumbnail already made from this shot, or a new one with its layout."""
        found = projects.youtube_with_shot(path)
        try:
            if found is not None:
                yt = projects.load(found)
            else:
                shot = library.read_shot(path, self.ctx.settings.brand.logo_file)
                fonts = self.ctx.fonts.fonts
                yt = youtube.create(shot.name or "Untitled", self.ctx.settings.brand,
                                    *(shot.title_font or split_key(fonts, pick_default(fonts))))
                youtube.use_shot(yt, shot)
                projects.save(yt)
                if shot.problem:
                    self._say(shot.problem)
        except (OSError, projects.ProjectError) as exc:
            QMessageBox.warning(self, "ModShot", str(exc))
            return
        self.open_project(yt)

    def new_shot(self, path: str, fmt: str):
        """Make a new shot of a format from any screenshot (the original stays as it is)."""
        name, ok = QInputDialog.getText(self, "Send to YouTube" if fmt == YOUTUBE else "New shot", "Name",
                                        text=library.read_shot(path).name)
        if ok:
            run_job(shotfile.make_shot, path, self.ctx.screenshots_dir, fmt, name.strip(), self.ctx.settings.guides,
                    done=lambda png: self._shot_made(str(png), fmt),
                    failed=lambda msg: QMessageBox.warning(self, "ModShot", f"Couldn't make the shot:\n{msg}"))

    def _shot_made(self, png: str, fmt: str):
        self.lineup.ignore(Path(png).name)
        if fmt == YOUTUBE:
            self.open_youtube_shot(png)
        else:
            self.library.show_shot(png)
            self._say(f"Made {Path(png).name}.")

    def use_in_mod(self, path: str):
        """Ask which mod the shot goes in, then open that mod with it."""
        from .open_shot import OpenShotDialog
        dlg = OpenShotDialog(self.ctx, path, self)
        if dlg.exec():
            self.use_shot(dlg.mod, dlg.is_new, dlg.shot, dlg.role, dlg.use_layout)
        dlg.deleteLater()

    def use_shot(self, mod, is_new: bool, shot, role: str, use_layout: bool):
        if is_new:                              # part of making the mod, so not an undo step
            library.add_to_mod(mod, shot, role, use_layout)
            try:
                projects.save(mod)
            except (OSError, projects.ProjectError) as exc:
                QMessageBox.warning(self, "ModShot", f"Couldn't save the new mod:\n{exc}")
                return
            self.open_project(mod)
            if mod.previews:
                self.editor.select(("preview", mod.previews[0].id))
        else:
            self.open_project(mod)
            self.editor.use_shot(shot, role, use_layout)

    def open_project(self, mod, sample: bool = False):
        self._close_editor()
        ed = self.youtube_editor if isinstance(mod, YouTubeProject) else self.editor
        ed.open(mod, sample)
        self.stack.setCurrentWidget(ed)
        self.setWindowTitle(f"{mod.name} · {APP_NAME}")

    def show_youtube_start(self):
        self.youtube_start.refresh()
        self.stack.setCurrentWidget(self.youtube_start)
        self.setWindowTitle(f"YouTube · {APP_NAME}")

    def show_start(self):
        self.start.refresh()
        self.stack.setCurrentWidget(self.start)
        self.setWindowTitle(APP_NAME)

    def open_youtube_export(self):
        from .youtube_export import YouTubeExportDialog
        yt = self.youtube_editor.mod
        if yt is None:
            return
        if self.youtube_editor.sample:
            self._say("This is the tour's sample, so it can't be exported. Make a thumbnail of your own to export.")
            return
        self.youtube_editor.flush()
        dlg = YouTubeExportDialog(self.ctx, yt, self.youtube_editor.picture_edited, self,
                                  self.youtube_editor.check_source)
        if dlg.exec() and dlg.result_info:
            self._exported(dlg, self.ctx.settings.youtube_dir)

    def open_export(self):
        from .export_sheet import ExportDialog
        mod = self.editor.mod
        if mod is None:
            return
        if self.editor.sample:
            self._say("This is the tour's sample, so it can't be exported. Make a mod of your own to export.")
            return
        self.editor.flush()
        dlg = ExportDialog(self.ctx, mod, self.editor.picture_edited, self, self.editor.check_source,
                           self.editor.full_sizes)
        if dlg.exec() and dlg.result_info:
            self._exported(dlg, self.ctx.screenshots_dir)

    def _exported(self, dlg, folder: str):
        from .dialogs import show_files
        written, recycled = dlg.result_info
        self.library.mark_used(dlg.used_shots)
        text = f"Exported {len(written)} image{'s' if len(written) != 1 else ''}."
        if recycled:
            text += (f" {len(recycled)} old file{'s' if len(recycled) != 1 else ''} replaced: "
                     f"{'it' if len(recycled) == 1 else 'they'} can be restored from the Recycle Bin.")
        self.toast.show_message(text, "Show files", lambda: show_files(written))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.toast.isVisible():
            self.toast.place()

    def _sync_theme_switch(self):
        dark = theme.effective(self.ctx.settings.theme) == "dark"
        if self.theme_switch.isChecked() != dark:
            self.theme_switch.blockSignals(True)
            self.theme_switch.setChecked(dark)
            self.theme_switch.blockSignals(False)

    def open_settings(self):
        dlg = SettingsDialog(self.ctx, self)
        dlg.backup.finished.connect(lambda text: dlg.isVisible() or self._say(text))     # it carried on after closing
        dlg.exec()

    # -- help and the tour -------------------------------------------------------
    def _help_menu(self):
        menu = QMenu(self)
        tour = menu.addAction("Take the tour…")
        tips = menu.addAction("Show the one-time tips again")
        menu.addSeparator()
        about = menu.addAction(f"About {APP_NAME}")
        chosen = menu.exec(self.help.mapToGlobal(self.help.rect().bottomLeft()))
        if chosen is tour:
            self.welcome(first=False)
        elif chosen is tips:
            self.ctx.settings.tips_seen = [k for k in self.ctx.settings.tips_seen
                                           if k in (TOUR, WELCOME) or k.startswith("tour.")]
            self.ctx.save()
            self._say("The one-time tips will show again when they're useful.")
        elif chosen is about:
            QMessageBox.about(self, f"About {APP_NAME}",
                              f"<b>{APP_NAME} {VERSION}</b><br>Thumbnails and images for Cities: Skylines II mods "
                              f"and YouTube, made with Photo Mode Overlay's shots.")

    def first_tour(self):
        """On a first start (app.py): what it's for, then those tours. Help asks again."""
        if WELCOME not in self.ctx.settings.tips_seen:
            QTimer.singleShot(400, lambda: self.welcome(first=True))

    def welcome(self, first: bool = True):
        if self.tour is not None:
            return
        s = self.ctx.settings
        dlg = WelcomeDialog(s.uses, self, first)
        accepted = bool(dlg.exec())
        uses = dlg.uses
        dlg.deleteLater()
        if first:
            self._seen(WELCOME)
        if not accepted:
            if first:                       # skipped: no tab asks either; Help still has the tour
                for area in AREA_NAMES:
                    self._seen(seen_key(area))
            return
        s.uses = uses
        self.ctx.save()
        self.run_tours(areas_for(uses))

    def run_tours(self, areas: list[str]):
        self._tour_queue = list(areas)
        self._landing = areas[0] if areas else "mods"
        self._next_tour()

    def _next_tour(self):
        if not self._tour_queue:
            self._land()
            return
        self.start_tour(self._tour_queue.pop(0))

    def start_tour(self, area: str = "mods"):
        """One area's tour. Mods and YouTube open a sample that's never saved."""
        if self.tour is not None:
            return
        try:
            if area == "mods":
                uses = self.ctx.settings.uses
                is_map = "maps" in uses or not ({"mods", "assets"} & set(uses))
                self.open_project(sample_mod(self.ctx, is_map), sample=True)
                steps, ends_on = mods_steps(self.editor, is_map), self.editor.closed
            elif area == "youtube":
                self.open_project(sample_youtube(self.ctx), sample=True)
                steps, ends_on = youtube_steps(self.youtube_editor), self.youtube_editor.closed
            else:
                self.go_library()
                steps, ends_on = library_steps(self.library), self.stack.currentChanged
        except Exception as exc:                # no fonts or the picture is missing: no tour
            self._seen(seen_key(area))
            self._say(f"The tour couldn't start: {exc}")
            self._tour_queue.clear()
            return
        self.tour = Tour(self.central, AREA_NAMES[area], steps, ends_on)
        self.tour.finished.connect(lambda a=area: self._tour_finished(a))
        self.tour.start()

    def _tour_finished(self, area: str):
        skipped = self.tour.skipped if self.tour is not None else False
        self.tour = None
        self._seen(seen_key(area))
        for ed in (self.editor, self.youtube_editor):
            if ed.sample:
                ed.real_button.setChecked(False)
                ed.close_mod()
        if skipped:
            self._tour_queue.clear()
        self._next_tour()

    def _land(self):
        """After the tours: the first chosen area's screen."""
        area = getattr(self, "_landing", "mods")
        {"mods": self.go_mods, "youtube": self.go_youtube, "library": self.go_library}[area]()

    def _tab_clicked(self, area: str, go):
        """A tab. The first time one is opened whose tour wasn't picked, offer it (once)."""
        if self.tour is not None:
            self.tour._skip()
        go()
        tips = self.ctx.settings.tips_seen
        if WELCOME not in tips or seen_key(area) in tips:
            return
        self._seen(seen_key(area))
        if self._ask_tour(area):
            self.run_tours([area])

    def _ask_tour(self, area: str) -> bool:
        ask = QMessageBox(QMessageBox.Question, APP_NAME, f"Take a quick tour of {AREA_NAMES[area]}?",
                          parent=self)
        ask.setInformativeText("It takes a minute and changes nothing. Help (?) has it any time.")
        yes = ask.addButton("Show me", QMessageBox.AcceptRole)
        ask.addButton("Not now", QMessageBox.RejectRole)
        ask.exec()
        return ask.clickedButton() is yes

    def _seen(self, key: str):
        if key not in self.ctx.settings.tips_seen:
            self.ctx.settings.tips_seen.append(key)
            self.ctx.save()

    # -- updates --------------------------------------------------------------
    def _check_updates(self):
        s = self.ctx.settings
        run_job(updates.check, False, s.last_update_check, done=self._update_result)

    def _update_result(self, res: dict):
        if res.get("checked") and not res.get("error"):
            self.ctx.settings.last_update_check = time.time()
            self.ctx.save()
        if res.get("newer"):
            self.banner.show_update(res["version"], res["url"])

    def closeEvent(self, e):
        for ed in (self.editor, self.youtube_editor):
            if ed.mod is not None:
                ed.flush()
        self.ctx.settings.window_geometry = bytes(self.saveGeometry().toBase64()).decode()
        self.ctx.save()
        super().closeEvent(e)
