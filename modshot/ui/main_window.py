"""The main window: a header bar, the update banner, and the screens (start
screen and Mod editor) in a stack."""
from __future__ import annotations

import time

from PySide6.QtCore import QByteArray, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QMainWindow, QPushButton, QStackedWidget,
                               QVBoxLayout, QWidget)

from .. import APP_NAME
from ..core import updates
from .context import AppContext
from .settings_dialog import SettingsDialog
from . import theme
from .widgets import ThemeSwitch, icon_button, label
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
