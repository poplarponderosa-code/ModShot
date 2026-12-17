"""Settings → Back up: presets, images and settings as one file, and restoring one."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QDialog, QFileDialog, QHBoxLayout, QPushButton, QVBoxLayout, QWidget)

from ..core import backup, files
from .context import AppContext
from .widgets import hline, label
from .workers import run_job


def _names(paths, most: int = 12) -> str:
    shown = [f"  • {p.parent.name}\\{p.name}" for p in paths[:most]]
    if len(paths) > most:
        shown.append(f"  and {len(paths) - most} more")
    return "\n".join(shown)


class RestoreDialog(QDialog):
    """What a restore will do. Pressing Restore is the confirmation."""

    def __init__(self, name: str, plan: backup.Plan, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Restore")
        self.setMinimumWidth(480)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        lay.addWidget(label(name, field=True, wrap=True))
        lines = []
        if plan.new:
            lines.append(f"New: {len(plan.new)} file{'s' if len(plan.new) != 1 else ''}\n{_names(plan.new)}")
        if plan.replaced:
            lines.append("Replaced (your current version goes to the Recycle Bin, where you can restore it):\n"
                         + _names(plan.replaced))
        if plan.kept:
            lines.append("Left as they are, because a newer version made them: " + ", ".join(plan.kept))
        if not plan.data:
            lines.append("Your presets and images already match this backup.")
        lines.append("Presets and images that aren't in the backup stay.")
        for text in lines:
            lay.addWidget(label(text, wrap=True))
        self.settings = QCheckBox("Also restore ModShot's settings (brand kit, guides and theme)")
        self.settings.setToolTip("Your current brand kit is replaced. Your folders stay as they are.")
        self.settings.setVisible(plan.settings is not None)
        self.settings.toggled.connect(lambda _: self._sync(plan))
        lay.addWidget(self.settings)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        self.go = QPushButton("Restore")
        self.go.setObjectName("Primary")
        self.go.clicked.connect(self.accept)
        row.addWidget(cancel)
        row.addWidget(self.go)
        lay.addLayout(row)
        self._sync(plan)

    def _sync(self, plan):
        self.go.setEnabled(bool(plan.data) or self.settings.isChecked())


class BackupSection(QWidget):
    settingsRestored = Signal()

    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        lay = QVBoxLayout(self)
        lay.setSpacing(12)
        lay.addWidget(label("Back up", field=True))
        lay.addWidget(label("Saves your presets, images and ModShot's settings as one file. Your mods, YouTube "
                            "thumbnails and screenshots aren't in it.", muted=True, wrap=True))
        self.make = QPushButton("Back up…")
        self.make.setToolTip("Choose a folder for the backup file")
        self.make.clicked.connect(self._make)
        lay.addWidget(self.make, 0, Qt.AlignLeft)
        lay.addWidget(hline())
        lay.addWidget(label("Restore", field=True))
        lay.addWidget(label("From a ModShot backup, or the presets and images in a Photo Mode Overlay backup (.zip). "
                            "You see what will change first.", muted=True, wrap=True))
        self.restore = QPushButton("Restore…")
        self.restore.clicked.connect(self._pick)
        lay.addWidget(self.restore, 0, Qt.AlignLeft)
        self.note = label("", wrap=True)
        lay.addWidget(self.note)
        lay.addStretch(1)

    def _busy(self, on: bool, text: str = ""):
        self.make.setEnabled(not on)
        self.restore.setEnabled(not on)
        self.note.setText(text)

    def _failed(self, msg):
        self._busy(False, msg.partition(": ")[2] or msg)

    def _make(self):
        d = QFileDialog.getExistingDirectory(self, "Where to save the backup", str(Path.home()))
        if d:
            self.make_in(d)

    def make_in(self, folder: str):
        self._busy(True, "Backing up…")
        run_job(backup.make, folder, self.ctx.data_dir, self.ctx.settings.clone(), done=self._made,
                failed=self._failed)

    def _made(self, res):
        path, presets, images = res
        self._busy(False, f"Saved {files.display_path(str(path))} with {presets} preset"
                          f"{'s' if presets != 1 else ''}, {images} image{'s' if images != 1 else ''} and your "
                          f"settings.")

    def _pick(self):
        if not self.ctx.data_dir:
            self.note.setText("Choose your shared data folder under Folders first.")
            return
        path, _ = QFileDialog.getOpenFileName(self, "Restore a backup", str(Path.home()), "Backups (*.zip)")
        if path:
            self._busy(True, "Reading the backup…")
            run_job(backup.read, path, self.ctx.data_dir, done=lambda plan: self._ask(Path(path).name, plan),
                    failed=self._failed)

    def _ask(self, name, plan):
        self._busy(False)
        dlg = RestoreDialog(name, plan, self)
        if dlg.exec():
            self.apply(plan, dlg.settings.isChecked())

    def apply(self, plan, with_settings: bool):
        self._busy(True, "Restoring…")
        run_job(backup.restore, plan, self.ctx.data_dir,
                done=lambda _: self._restored(plan, with_settings), failed=self._failed)

    def _restored(self, plan, with_settings):
        self.ctx.reload_images()
        text = f"Restored {len(plan.data)} file{'s' if len(plan.data) != 1 else ''}"
        self._busy(False, text + (" and your settings." if with_settings else "."))
        if with_settings:
            backup.apply_settings(self.ctx.settings, plan.settings)
            self.ctx.save()
            self.ctx.set_theme(self.ctx.settings.theme)
            self.ctx.guidesChanged.emit()
            self.ctx.brandChanged.emit()
            self.settingsRestored.emit()
