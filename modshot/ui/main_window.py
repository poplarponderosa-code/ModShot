"""The main window: a header bar, the update banner, and the screens (Mods,
Library and the Mod editor) in a stack."""
from __future__ import annotations

import time

from PySide6.QtCore import QByteArray, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPushButton,
                               QStackedWidget, QVBoxLayout, QWidget)

from .. import APP_NAME
from ..core import library, projects, updates
from .context import AppContext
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
                                   ("library", "Library", "Your screenshots", self.go_library)):
            b = QPushButton(text)
            b.setObjectName("TabButton")
            b.setCheckable(True)
            b.setToolTip(tip)
            b.clicked.connect(go)
            self.header_slot.addWidget(b)
            self.tabs[key] = b
        self.header_slot.addStretch(1)
        self.theme_switch = ThemeSwitch(theme.effective(ctx.settings.theme) == "dark")
        self.theme_switch.setToolTip("Light or dark mode")
        self.theme_switch.toggled.connect(lambda dark: ctx.set_theme("dark" if dark else "light"))
        ctx.themeChanged.connect(self._sync_theme_switch)
        hl.addWidget(self.theme_switch)
        hl.addSpacing(4)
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
        self.stack.addWidget(self.editor)

        from .library_screen import LibraryScreen
        self.library = LibraryScreen(self.ctx)
        self.library.openShot.connect(self.open_shot)
        self.library.message.connect(lambda text: self.toast.show_message(text, seconds=5.0))
        self.stack.addWidget(self.library)
        self.stack.currentChanged.connect(self._sync_tabs)
        self._sync_tabs()

    def _sync_tabs(self, *_):
        in_library = self.stack.currentWidget() is self.library
        self.tabs["library"].setChecked(in_library)
        self.tabs["mods"].setChecked(not in_library)

    def go_mods(self):
        if self.stack.currentWidget() is self.editor:
            self.editor.close_mod()             # saves, then shows the start screen
        else:
            self.show_start()
        self._sync_tabs()

    def go_library(self):
        if self.stack.currentWidget() is self.editor:
            self.editor.close_mod()
        self.stack.setCurrentWidget(self.library)
        self.setWindowTitle(f"Library · {APP_NAME}")
        self._sync_tabs()

    def open_shot(self, path: str):
        """A shot from Library: ask which mod it goes in, then open that mod with it."""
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

    def open_project(self, mod):
        self.editor.open(mod)
        self.stack.setCurrentWidget(self.editor)
        self.setWindowTitle(f"{mod.name} · {APP_NAME}")

    def show_start(self):
        self.start.refresh()
        self.stack.setCurrentWidget(self.start)
        self.setWindowTitle(APP_NAME)

    def open_export(self):
        from .dialogs import open_folder
        from .export_sheet import ExportDialog
        mod = self.editor.mod
        if mod is None:
            return
        self.editor.flush()
        dlg = ExportDialog(self.ctx, mod, self.editor.picture_edited, self)
        if not dlg.exec() or not dlg.result_info:
            return
        written, recycled = dlg.result_info
        self.library.mark_used(dlg.used_shots)
        text = f"Exported {len(written)} image{'s' if len(written) != 1 else ''}."
        if recycled:
            text += (f" {len(recycled)} old file{'s' if len(recycled) != 1 else ''} replaced: "
                     f"{'it' if len(recycled) == 1 else 'they'} can be restored from the Recycle Bin.")
        folder = self.ctx.screenshots_dir
        self.toast.show_message(text, "Open folder", lambda: open_folder(folder))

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
        SettingsDialog(self.ctx, self).exec()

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
        if self.stack.currentWidget() is self.editor:
            self.editor.flush()
        self.ctx.settings.window_geometry = bytes(self.saveGeometry().toBase64()).decode()
        self.ctx.save()
        super().closeEvent(e)
