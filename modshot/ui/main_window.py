"""The main window: a header bar, the update banner, and the screens (start
screen and Mod editor) in a stack."""
from __future__ import annotations

import time

from PySide6.QtCore import QByteArray, QThreadPool, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QMainWindow, QPushButton, QStackedWidget,
                               QVBoxLayout, QWidget)

from .. import APP_NAME
from ..core import updates
from .context import AppContext
from .settings_dialog import SettingsDialog
from .widgets import icon_button, label
from .workers import Job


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
        settings = icon_button("settings", "Settings")
        settings.clicked.connect(self.open_settings)
        hl.addWidget(settings)
        outer.addWidget(header)

        self.banner = UpdateBanner()
        outer.addWidget(self.banner)
        self.stack = QStackedWidget()
        outer.addWidget(self.stack, 1)
        self.setCentralWidget(central)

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
        from PySide6.QtWidgets import QMessageBox
        self.editor.flush()
        QMessageBox.information(self, APP_NAME, "Export arrives in the next build step.")

    def open_settings(self):
        SettingsDialog(self.ctx, self).exec()

    # -- updates --------------------------------------------------------------
    def _check_updates(self):
        s = self.ctx.settings
        job = Job(updates.check, False, s.last_update_check)
        job.signals.done.connect(self._update_result)
        QThreadPool.globalInstance().start(job)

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
