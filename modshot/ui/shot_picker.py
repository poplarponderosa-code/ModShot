"""Temporary screenshot picker (until Library arrives in Phase 2): the
Screenshots folder, newest first, with thumbnails. Exports are hidden."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QThreadPool
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QListView, QListWidget, QListWidgetItem,
                               QPushButton, QVBoxLayout)

from ..core import files
from ..core.settings import cache_dir
from .context import AppContext
from .widgets import SliderRow, label, pil_to_pixmap
from .workers import Job, gallery_thumb

SHOT_EXTS = {".png", ".jpg", ".jpeg"}


class ShotPicker(QDialog):
    def __init__(self, ctx: AppContext, title: str = "Pick a screenshot", parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle(title)
        self.resize(980, 680)
        self.chosen = ""
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        folder = ctx.screenshots_dir
        top.addWidget(label(f"Newest first, from {files.display_path(folder)}" if folder else
                            "No screenshots folder set. Choose one in Settings.", muted=True), 1)
        self.size_row = SliderRow("Size", 90, 260, ctx.settings.picker_icon, lambda v: f"{v} px")
        self.size_row.setFixedWidth(200)
        self.size_row.valueChanged.connect(self._resize)
        top.addWidget(self.size_row)
        lay.addLayout(top)
        self.list = QListWidget()
        self.list.setViewMode(QListView.IconMode)
        self.list.setResizeMode(QListView.Adjust)
        self.list.setMovement(QListView.Static)
        self.list.setUniformItemSizes(True)
        self.list.setSpacing(6)
        self.list.setAccessibleName("Screenshots")
        self.list.itemDoubleClicked.connect(lambda it: self._choose(it.data(Qt.UserRole)))
        self.list.itemSelectionChanged.connect(lambda: self.ok.setEnabled(bool(self.list.selectedItems())))
        lay.addWidget(self.list, 1)
        buttons = QHBoxLayout()
        browse = QPushButton("Browse for another image…")
        browse.clicked.connect(self._browse)
        buttons.addWidget(browse)
        buttons.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        self.ok = QPushButton("Use this shot")
        self.ok.setObjectName("Primary")
        self.ok.setEnabled(False)
        self.ok.clicked.connect(lambda: self._choose(self.list.selectedItems()[0].data(Qt.UserRole)))
        buttons.addWidget(cancel)
        buttons.addWidget(self.ok)
        lay.addLayout(buttons)
        self._items: dict[str, QListWidgetItem] = {}
        self._resize(ctx.settings.picker_icon)
        self._fill()

    def _resize(self, v):
        self.ctx.settings.picker_icon = int(v)
        self.list.setIconSize(QSize(v, int(v * 9 / 16)))
        self.list.setGridSize(QSize(v + 16, int(v * 9 / 16) + 40))

    def _fill(self):
        entries = [e for e in files.list_images(self.ctx.screenshots_dir)
                   if not files.is_export_name(e.name) and e.path.suffix.lower() in SHOT_EXTS]
        for e in files.sort_entries(entries, "date_desc"):
            it = QListWidgetItem(e.name)
            it.setData(Qt.UserRole, str(e.path))
            it.setToolTip(f"{e.name}\n{files.human_size(e.size)}")
            it.setSizeHint(self.list.gridSize())
            self.list.addItem(it)
            self._items[str(e.path)] = it
            job = Job(gallery_thumb, str(e.path), e.created, 240, cache_dir())
            job.signals.done.connect(self._thumb)
            QThreadPool.globalInstance().start(job)
        if not entries:
            self.list.addItem(QListWidgetItem("No screenshots found yet."))

    def _thumb(self, res):
        path, img = res
        it = self._items.get(path)
        if it is not None:
            try:
                it.setIcon(QIcon(pil_to_pixmap(img)))
            except RuntimeError:
                pass

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose an image", self.ctx.screenshots_dir or str(Path.home()),
                                              "Images (*.png *.jpg *.jpeg)")
        if path:
            self._choose(path)

    def _choose(self, path):
        if path:
            self.chosen = path
            self.ctx.save()
            self.accept()


def pick_shot(ctx: AppContext, parent=None, title: str = "Pick a screenshot") -> str:
    dlg = ShotPicker(ctx, title, parent)
    return dlg.chosen if dlg.exec() else ""
