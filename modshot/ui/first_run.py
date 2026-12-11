"""First-run setup: folders, logo, then body font, captions and colours."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QStackedWidget,
                               QVBoxLayout, QWidget)

from ..core import locations
from ..core.settings import default_screenshot_dir
from .brand_editor import ColoursSection, LogoSection, TextSection
from .context import AppContext
from .dialogs import FolderRow
from .widgets import label


def save_folders(parent, ctx: AppContext, shots: str, data: str) -> bool:
    """Check and store both folders; share them through locations.json. False if not usable."""
    if not shots or not Path(shots).is_dir():
        QMessageBox.warning(parent, "ModShot", "Please choose a screenshots folder that exists.")
        return False
    if not data:
        QMessageBox.warning(parent, "ModShot", "Please choose a shared data folder.")
        return False
    try:
        locations.ensure_data_dirs(data)
    except OSError as exc:
        QMessageBox.warning(parent, "ModShot", f"Couldn't create the shared data folder:\n{exc}")
        return False
    status = locations.locations_status()[0]
    # A new locations file gets both folders; an existing one only the folder that changed.
    new_file = status in ("missing", "broken")
    changed_shots = new_file or shots != ctx.settings.screenshots_dir
    changed_data = new_file or data != ctx.settings.data_dir
    ctx.settings.screenshots_dir, ctx.settings.data_dir = shots, data
    if locations.game_installed() and status != "too_new" and (changed_shots or changed_data):
        try:
            locations.write_locations(shots if changed_shots else None, data if changed_data else None)
        except locations.LocationsTooNew as exc:
            QMessageBox.information(parent, "ModShot", str(exc))
        except OSError:
            pass   # ModShot still works with its own settings
    ctx.reload_images()
    ctx.save()
    ctx.foldersChanged.emit()
    return True


class FirstRunWizard(QDialog):
    TITLES = ("Folders", "Your logo", "Text and colours")

    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle("Welcome to ModShot")
        self.setMinimumSize(620, 560)
        lay = QVBoxLayout(self)
        lay.setSpacing(12)
        self.heading = QLabel()
        self.heading.setObjectName("StepTitle")
        self.heading.setStyleSheet("font-size: 15pt;")
        lay.addWidget(self.heading)
        self.stack = QStackedWidget()
        lay.addWidget(self.stack, 1)

        # 1. Folders
        page = QWidget()
        pl = QVBoxLayout(page)
        pl.setSpacing(14)
        pl.addWidget(label("ModShot makes Paradox Mods thumbnails and preview images from your "
                           "Cities: Skylines II screenshots. First, where are they?", wrap=True))
        s = ctx.settings
        found = default_screenshot_dir()
        self.shots = FolderRow("Screenshots folder", s.screenshots_dir or (str(found) if found.is_dir() else ""),
                               "Exports are saved here too, ready to pick when you publish.")
        self.data = FolderRow("Shared data folder (presets and images)",
                              s.data_dir or str(locations.default_data_dir()),
                              "Shared with the Photo Mode Overlay mod.")
        pl.addWidget(self.shots)
        pl.addWidget(self.data)
        pl.addStretch(1)
        self.stack.addWidget(page)

        # 2. Logo (shown after the folders are saved, so it can be copied to Images)
        self.logo_page = QWidget()
        self.logo_layout = QVBoxLayout(self.logo_page)
        self.logo_layout.addWidget(label("Your logo goes on every thumbnail. It gets a white outline by "
                                         "default so it stands out on any picture.", wrap=True))
        self.stack.addWidget(self.logo_page)
        self.logo_section = None

        # 3. Body font, captions, colours
        page = QWidget()
        pl = QVBoxLayout(page)
        pl.setSpacing(16)
        self.text_section = TextSection(ctx, s.brand)
        pl.addWidget(self.text_section)
        pl.addWidget(ColoursSection(s.brand))
        pl.addStretch(1)
        self.stack.addWidget(page)

        nav = QHBoxLayout()
        self.step_label = label("", muted=True)
        nav.addWidget(self.step_label)
        nav.addStretch(1)
        self.back = QPushButton("Back")
        self.back.clicked.connect(lambda: self._go(self.stack.currentIndex() - 1))
        self.skip = QPushButton("Skip")
        self.skip.clicked.connect(lambda: self._go(self.stack.currentIndex() + 1))
        self.next = QPushButton("Next")
        self.next.setObjectName("Primary")
        self.next.clicked.connect(self._next)
        for b in (self.back, self.skip, self.next):
            nav.addWidget(b)
        lay.addLayout(nav)
        self._go(0)

    def _go(self, i: int):
        i = max(0, min(i, self.stack.count() - 1))
        self.stack.setCurrentIndex(i)
        self.heading.setText(self.TITLES[i])
        self.step_label.setText(f"Step {i + 1} of {self.stack.count()} · you can change all of this later "
                                f"in Settings")
        self.back.setEnabled(i > 0)
        self.skip.setVisible(i == 1)
        self.next.setText("Start" if i == self.stack.count() - 1 else "Next")

    def _next(self):
        i = self.stack.currentIndex()
        if i == 0:
            if not save_folders(self, self.ctx, self.shots.path(), self.data.path()):
                return
            if self.logo_section is None:
                self.logo_section = LogoSection(self.ctx, self.ctx.settings.brand)
                self.logo_layout.addWidget(self.logo_section)
                self.logo_layout.addStretch(1)
        if i == self.stack.count() - 1:
            self.ctx.settings.first_run_done = True
            self.ctx.brand_edited()
            self.accept()
            return
        self._go(i + 1)


class FoldersDialog(QDialog):
    """Asks for both folders when the shared locations file is missing or a folder has gone."""

    def __init__(self, ctx: AppContext, reason: str, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle("Check your folders")
        self.setMinimumWidth(580)
        lay = QVBoxLayout(self)
        lay.setSpacing(14)
        lay.addWidget(label(reason, wrap=True))
        s = ctx.settings
        found = default_screenshot_dir()
        self.shots = FolderRow("Screenshots folder", s.screenshots_dir or (str(found) if found.is_dir() else ""))
        self.data = FolderRow("Shared data folder (presets and images)",
                              s.data_dir or str(locations.default_data_dir()))
        lay.addWidget(self.shots)
        lay.addWidget(self.data)
        row = QHBoxLayout()
        row.addStretch(1)
        ok = QPushButton("Save")
        ok.setObjectName("Primary")
        ok.clicked.connect(self._save)
        row.addWidget(ok)
        lay.addLayout(row)

    def _save(self):
        if save_folders(self, self.ctx, self.shots.path(), self.data.path()):
            self.accept()
