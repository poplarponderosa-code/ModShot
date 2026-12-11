"""Settings: brand kit, folders, appearance and updates."""
from __future__ import annotations

from PySide6.QtCore import QThreadPool, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QPushButton, QScrollArea, QTabWidget, QVBoxLayout,
                               QWidget)

from .. import VERSION
from ..core import updates
from .brand_editor import ColoursSection, LogoSection, TextSection
from .context import AppContext
from .dialogs import FolderRow, open_folder
from .first_run import save_folders
from .widgets import Segmented, hline, label
from .workers import Job


def _scroll(inner: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QScrollArea.NoFrame)
    area.setWidget(inner)
    return area


class SettingsDialog(QDialog):
    """Brand kit changes apply straight away; folders when you press Save folders."""

    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        s = ctx.settings
        self.setWindowTitle("Settings")
        self.resize(640, 700)
        lay = QVBoxLayout(self)
        tabs = QTabWidget()
        lay.addWidget(tabs, 1)

        # Brand kit
        inner = QWidget()
        bl = QVBoxLayout(inner)
        bl.setSpacing(16)
        bl.addWidget(label("BRAND KIT · LOGO", section=True))
        self.logo = LogoSection(ctx, s.brand)
        bl.addWidget(self.logo)
        bl.addWidget(hline())
        bl.addWidget(label("BRAND KIT · TEXT", section=True))
        text = TextSection(ctx, s.brand)
        bl.addWidget(text)
        bl.addWidget(hline())
        colours = ColoursSection(s.brand)
        bl.addWidget(colours)
        bl.addStretch(1)
        for section in (self.logo, text, colours):
            section.changed.connect(ctx.brand_edited)
        tabs.addTab(_scroll(inner), "Brand kit")

        # Folders
        inner = QWidget()
        fl = QVBoxLayout(inner)
        fl.setSpacing(14)
        self.shots = FolderRow("Screenshots folder", ctx.screenshots_dir,
                               "Exports (Thumbnail_… and Preview_…) are saved here.")
        self.data = FolderRow("Shared data folder (presets and images)", ctx.data_dir,
                              "Shared with Photo Mode Overlay through its locations file.")
        fl.addWidget(self.shots)
        fl.addWidget(self.data)
        save = QPushButton("Save folders")
        save.clicked.connect(self._save_folders)
        fl.addWidget(save, 0, Qt.AlignLeft)
        self.folder_note = label("", muted=True, wrap=True)
        fl.addWidget(self.folder_note)
        fl.addWidget(hline())
        settings_folder = QPushButton("Open ModShot's settings folder")
        settings_folder.clicked.connect(lambda: open_folder(s.path().parent))
        fl.addWidget(settings_folder, 0, Qt.AlignLeft)
        fl.addStretch(1)
        tabs.addTab(_scroll(inner), "Folders")

        # Appearance
        inner = QWidget()
        al = QVBoxLayout(inner)
        al.addWidget(label("Theme", field=True))
        theme = Segmented([("system", "Match Windows"), ("light", "Light"), ("dark", "Dark")], s.theme)
        theme.changed.connect(self._theme)
        al.addWidget(theme)
        al.addStretch(1)
        tabs.addTab(inner, "Appearance")

        # Updates
        inner = QWidget()
        ul = QVBoxLayout(inner)
        ul.addWidget(label(f"ModShot {VERSION}", field=True))
        ul.addWidget(label("ModShot checks GitHub for a newer version at most once a day and shows a "
                           "banner if there is one. Nothing is downloaded automatically.", muted=True,
                           wrap=True))
        self.check = QPushButton("Check for updates now")
        self.check.clicked.connect(self._check)
        ul.addWidget(self.check, 0, Qt.AlignLeft)
        self.update_note = label("", wrap=True)
        ul.addWidget(self.update_note)
        self.update_link = QPushButton("Open the download page")
        self.update_link.setVisible(False)
        ul.addWidget(self.update_link, 0, Qt.AlignLeft)
        ul.addStretch(1)
        tabs.addTab(inner, "Updates")

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def _save_folders(self):
        if save_folders(self, self.ctx, self.shots.path(), self.data.path()):
            self.folder_note.setText("Saved.")
            self.logo.refresh()

    def _theme(self, mode):
        from PySide6.QtWidgets import QApplication
        from . import theme
        self.ctx.settings.theme = mode
        self.ctx.save()
        QApplication.instance().setStyleSheet(theme.stylesheet(theme.palette_for(mode)))

    def _check(self):
        self.check.setEnabled(False)
        self.update_note.setText("Checking…")
        job = Job(updates.check, True)
        job.signals.done.connect(self._checked)
        job.signals.failed.connect(lambda msg: self._checked({"error": msg}))
        QThreadPool.globalInstance().start(job)

    def _checked(self, res: dict):
        self.check.setEnabled(True)
        if res.get("error"):
            self.update_note.setText("Couldn't reach GitHub. Check your connection and try again.")
        elif res.get("newer"):
            self.update_note.setText(f"ModShot {res['version']} is available.")
            url = res.get("url", "")
            self.update_link.setVisible(True)
            try:
                self.update_link.clicked.disconnect()
            except (RuntimeError, TypeError):
                pass
            self.update_link.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(url)))
        else:
            self.update_note.setText("You have the latest version.")
        import time
        self.ctx.settings.last_update_check = time.time()
        self.ctx.save()
