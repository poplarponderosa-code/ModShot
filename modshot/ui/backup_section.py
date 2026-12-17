"""Settings → Back up: presets, images and settings as one file, and restoring one."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (QCheckBox, QDialog, QFileDialog, QHBoxLayout, QProgressBar, QPushButton, QVBoxLayout,
                               QWidget)

from ..core import backup, files
from .context import AppContext, load_images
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


def _restore(plan, data_dir, progress) -> dict:
    """Off the UI thread: write the files, then load the shared images again."""
    backup.restore(plan, data_dir, progress=progress)
    return load_images(data_dir, progress)


class BackupSection(QWidget):
    """The work runs in the background, with a progress bar, and carries on if Settings is closed."""
    settingsRestored = Signal()
    finished = Signal(str)              # what happened, in a sentence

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
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(8)
        self.bar.setAccessibleName("Progress")
        self.bar.hide()
        lay.addWidget(self.bar)
        self.carries_on = label("You can close Settings: this carries on, and ModShot says when it's done.",
                                muted=True, wrap=True)
        self.carries_on.hide()
        lay.addWidget(self.carries_on)
        lay.addStretch(1)
        self._step = ("", 0, 0)                 # set by the worker thread, shown by the timer
        self._watch = QTimer(self, interval=80, timeout=self._show_step)

    def _busy(self, on: bool, text: str = ""):
        self.make.setEnabled(not on)
        self.restore.setEnabled(not on)
        self.note.setText(text)
        self.bar.setVisible(on)
        self.carries_on.setVisible(on)
        if on:
            self._step = (text, 0, 0)
            self._show_step()
            self._watch.start()
        else:
            self._watch.stop()

    def _progress(self, text: str, done: int, total: int):
        self._step = (text, done, total)

    def _show_step(self):
        text, done, total = self._step
        self.note.setText(f"{text} {done + 1} of {total}" if total else text)
        self.bar.setRange(0, total)             # 0 to 0 is a bar that just keeps moving
        self.bar.setValue(done)

    def _done(self, text: str):
        self._busy(False, text)
        self.finished.emit(text)

    def _failed(self, msg):
        self._done(msg.partition(": ")[2] or msg)

    def _make(self):
        d = QFileDialog.getExistingDirectory(self, "Where to save the backup", str(Path.home()))
        if d:
            self.make_in(d)

    def make_in(self, folder: str):
        self._busy(True, "Backing up…")
        run_job(backup.make, folder, self.ctx.data_dir, self.ctx.settings.clone(), self._progress,
                done=self._made, failed=self._failed)

    def _made(self, res):
        path, presets, images = res
        self._done(f"Saved {files.display_path(str(path))} with {presets} preset"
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
        if not self.window().isVisible():       # Settings was closed while it was reading: nothing to ask
            return
        dlg = RestoreDialog(name, plan, self)
        if dlg.exec():
            self.apply(plan, dlg.settings.isChecked())

    def apply(self, plan, with_settings: bool):
        self._busy(True, "Restoring…")
        run_job(_restore, plan, self.ctx.data_dir, self._progress,
                done=lambda found: self._restored(plan, with_settings, found), failed=self._failed)

    def _restored(self, plan, with_settings, found):
        self.ctx.use_images(found)
        if with_settings:
            theme = self.ctx.settings.theme
            backup.apply_settings(self.ctx.settings, plan.settings)
            self.ctx.save()
            if self.ctx.settings.theme != theme:
                self.ctx.set_theme(self.ctx.settings.theme)
            self.ctx.guidesChanged.emit()
            self.ctx.brandChanged.emit()
            self.settingsRestored.emit()
        text = f"Restored {len(plan.data)} file{'s' if len(plan.data) != 1 else ''}"
        self._done(text + (" and your settings." if with_settings else "."))
