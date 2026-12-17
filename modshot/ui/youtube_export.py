"""Exporting a YouTube thumbnail: YouTube_<Name>.png in the YouTube folder.

Like the mod export sheet, it lists the old file that goes to the Recycle Bin next
to the Export button; pressing Export is the confirmation.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton,
                               QVBoxLayout)

from ..core import exporting, files, youtube
from ..core.model import YouTubeProject
from .context import AppContext
from .export_sheet import _loader
from .widgets import Segmented, hline, label
from .workers import run_job


def picture_size(path: str) -> tuple[int, int] | None:
    """A screenshot's size the right way up, without reading the whole picture."""
    try:
        with Image.open(path) as im:
            w, h = im.size
            return (h, w) if im.getexif().get(0x0112) in (5, 6, 7, 8) else (w, h)
    except (OSError, ValueError, SyntaxError):
        return None


class YouTubeExportDialog(QDialog):
    def __init__(self, ctx: AppContext, yt: YouTubeProject, on_prefs_changed, parent=None):
        super().__init__(parent)
        self.ctx, self.yt, self.on_prefs_changed = ctx, yt, on_prefs_changed
        self.result_info: tuple[list, list] | None = None
        self.used_shots = list(dict.fromkeys(p.shot for p in yt.pictures() if p.shot))
        self.sizes = [picture_size(p.shot) if p.shot else None for p in yt.pictures()]
        self.setWindowTitle(f"Export {yt.name}")
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        head = QLabel(f"Export {yt.name}")
        head.setObjectName("StepTitle")
        head.setStyleSheet("font-size: 14pt;")
        lay.addWidget(head)
        row = QHBoxLayout()
        self.folder_note = label("", muted=True, wrap=True)
        row.addWidget(self.folder_note, 1)
        self.choose = QPushButton("Choose folder…")
        self.choose.setToolTip("Where YouTube thumbnails are saved. You can also change it in Settings.")
        self.choose.clicked.connect(self._choose)
        row.addWidget(self.choose)
        lay.addLayout(row)
        self.file = label("", field=True, wrap=True)
        lay.addWidget(self.file)
        row = QHBoxLayout()
        self.fmt = Segmented([("png", "PNG"), ("jpg", "JPG")], yt.export.fmt)
        self.fmt.changed.connect(self._fmt)
        row.addWidget(self.fmt)
        self.size = QComboBox()
        self.size.setAccessibleName("Size")
        for text, w, h in youtube.size_options(*youtube.original_size(yt, self.sizes)):
            self.size.addItem(text, (w, h))
            if (w, h) == (yt.export.width, yt.export.height):
                self.size.setCurrentIndex(self.size.count() - 1)
        self.size.activated.connect(self._size)
        row.addWidget(self.size)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(hline())
        self.recycle_note = label("", wrap=True)
        self.recycle_note.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.recycle_note)
        row = QHBoxLayout()
        self.progress = label("", muted=True)
        row.addWidget(self.progress, 1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        self.go = QPushButton("Export")
        self.go.setObjectName("Primary")
        self.go.clicked.connect(self._export)
        row.addWidget(cancel)
        row.addWidget(self.go)
        lay.addLayout(row)
        self.refresh()

    @property
    def folder(self) -> str:
        return self.ctx.settings.youtube_dir

    def _choose(self):
        d = QFileDialog.getExistingDirectory(self, "YouTube folder", self.folder or str(Path.home()))
        if d:
            self.ctx.settings.youtube_dir = str(Path(d))
            self.ctx.save()
            self.refresh()

    def _fmt(self, fmt):
        self.yt.export.fmt = fmt
        self.on_prefs_changed()
        self.refresh()

    def _size(self, _i):
        self.yt.export.width, self.yt.export.height = self.size.currentData()
        self.on_prefs_changed()

    def plan(self):
        return youtube.plan_export(self.folder, self.yt.name, self.yt.export.fmt)

    def missing(self) -> str:
        """Why it can't be exported yet, or ""."""
        for n, (pic, size) in enumerate(zip(self.yt.pictures(), self.sizes), 1):
            which = f"Picture {n}" if len(self.sizes) > 1 else "The thumbnail"
            if not pic.shot:
                return f"{which} has no screenshot yet."
            if size is None:
                return f"{which}'s screenshot can't be opened: {Path(pic.shot).name}"
        return ""

    def refresh(self):
        there = bool(self.folder) and Path(self.folder).is_dir()
        if there:
            self.folder_note.setText(f"To {files.display_path(self.folder)}")
        else:
            self.folder_note.setText(f"{files.display_path(self.folder)} can't be found. Choose a folder."
                                     if self.folder else "Choose where your YouTube thumbnails go. ModShot "
                                                         "remembers it.")
        self.file.setText(youtube.export_name(self.yt.name, self.yt.export.fmt))
        old = self.plan().recycle if there else []
        why = self.missing()
        if why:
            self.recycle_note.setText(why)
        elif old:
            shown = "\n".join(f"  • {p.name}" for p in old)
            self.recycle_note.setText(f"Will go to the Recycle Bin (you can restore it from there):\n{shown}")
        else:
            self.recycle_note.setText("Nothing is replaced.")
        self.go.setEnabled(there and not why)
        self.go.setText("Export and replace" if old else "Export")

    def _busy(self, text: str = ""):
        for w in (self.go, self.choose, self.fmt, self.size):
            w.setEnabled(not text)
        self.progress.setText(text)

    def _export(self):
        plan = self.plan()
        self._busy("Making the thumbnail…")
        run_job(_build, self.yt.clone(), self.ctx.render_ctx(self.yt.name, self.ctx.fonts.copy()), plan,
                done=lambda items: self._built(plan, items), failed=self._failed)

    def _failed(self, msg):
        self._busy()
        self.refresh()
        QMessageBox.warning(self, "ModShot", f"Couldn't export:\n{msg}")

    def _built(self, plan, items):
        item = items[0]
        if item.over_limit:
            box = QMessageBox(self)
            box.setWindowTitle("Over 50 MB")
            box.setText(f"{item.path.name} is {files.human_size(item.data.size)}. YouTube accepts 50 MB at most "
                        f"when you upload from a computer.")
            as_jpg = box.addButton("Export as JPG", QMessageBox.AcceptRole) if item.data.fmt == "png" else None
            anyway = box.addButton("Export anyway", QMessageBox.DestructiveRole)
            box.addButton(QMessageBox.Cancel)
            box.exec()
            if as_jpg is not None and box.clickedButton() is as_jpg:
                self.fmt.set_value("jpg")
                self._fmt("jpg")
                self._export()
                return
            if box.clickedButton() is not anyway:
                self._busy()
                self.refresh()
                return
        self._busy("Saving…")
        run_job(exporting.write_exports, items, plan, self.yt.name, None, youtube.is_this_export,
                done=self._written, failed=self._failed)

    def _written(self, res):
        self.result_info = res
        self.accept()


def _build(yt, rctx, plan):
    return youtube.build_export(yt, rctx, plan, _loader())
