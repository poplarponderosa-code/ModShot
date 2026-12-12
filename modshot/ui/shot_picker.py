"""Temporary screenshot picker (until Library arrives in Phase 2): the
Screenshots folder, newest first, with thumbnails. Exports are hidden, and so
are Photo Mode Overlay's rough previews (…_preview.jpg) and cropped copies
(…_crop.png): they belong with their clean shot, which is the one shown.

With `multi`, several shots can be picked: they're added in the order they
were clicked, and each selected shot shows its number (1, 2, 3…)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QIcon, QPainter
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QFileDialog, QHBoxLayout, QListView, QListWidget,
                               QListWidgetItem, QPushButton, QStyledItemDelegate, QVBoxLayout)

from ..core import files
from ..core.settings import cache_dir
from .context import AppContext
from .widgets import SliderRow, label, pil_to_pixmap
from .workers import gallery_thumb, run_job

SHOT_EXTS = {".png", ".jpg", ".jpeg"}


class OrderBadges(QStyledItemDelegate):
    """Draws the pick number (1, 2, 3…) on each selected shot."""

    def __init__(self, picker, parent=None):
        super().__init__(parent)
        self.picker = picker

    def paint(self, painter: QPainter, option, index):
        super().paint(painter, option, index)
        path = index.data(Qt.UserRole)
        if path not in self.picker.order:
            return
        n = self.picker.order.index(path) + 1
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        r = option.rect
        d = 26
        circle = QRectF(r.right() - d - 8, r.top() + 8, d, d)
        painter.setPen(QColor("#ffffff"))
        painter.setBrush(QColor("#d93a3a"))
        painter.drawEllipse(circle)
        f = QFont(painter.font())
        f.setBold(True)
        f.setPointSizeF(10)
        painter.setFont(f)
        # Centre the digits' own outline in the circle (centring the text line put them low).
        text = str(n)
        ink = QFontMetricsF(f).tightBoundingRect(text)
        c = circle.center()
        painter.drawText(QPointF(c.x() - ink.width() / 2 - ink.left(), c.y() - ink.height() / 2 - ink.top()), text)
        painter.restore()


class ShotPicker(QDialog):
    def __init__(self, ctx: AppContext, title: str = "Pick a screenshot", parent=None, multi: bool = False,
                 limit: int = 0):
        super().__init__(parent)
        self.ctx = ctx
        self.multi = multi
        self.limit = limit if multi else 1          # 0 = no limit
        self.order: list[str] = []                  # picked paths, in the order clicked
        self.setWindowTitle(title)
        self.resize(980, 680)
        self.chosen = ""
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        folder = ctx.screenshots_dir
        where = (f"Newest first, from {files.display_path(folder)}" if folder else
                 "No screenshots folder set. Choose one in Settings.")
        if multi:
            where += (" · Click shots to pick them; they're added in the order you click"
                      + (f" (up to {limit})." if limit else "."))
        self.where = label(where, muted=True, wrap=True)
        top.addWidget(self.where, 1)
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
        if multi:
            self.list.setSelectionMode(QAbstractItemView.MultiSelection)
            self.list.setItemDelegate(OrderBadges(self, self.list))
        else:
            self.list.itemDoubleClicked.connect(lambda it: self._choose(it.data(Qt.UserRole)))
        self.list.itemSelectionChanged.connect(self._selection)
        lay.addWidget(self.list, 1)
        buttons = QHBoxLayout()
        browse = QPushButton("Browse for another image…")
        browse.clicked.connect(self._browse)
        buttons.addWidget(browse)
        buttons.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        self.ok = QPushButton("Add shots" if multi else "Use this shot")
        self.ok.setObjectName("Primary")
        self.ok.setEnabled(False)
        self.ok.clicked.connect(self._ok)
        buttons.addWidget(cancel)
        buttons.addWidget(self.ok)
        lay.addLayout(buttons)
        self._items: dict[str, QListWidgetItem] = {}
        self._resize(ctx.settings.picker_icon)
        self._fill()

    def _selection(self):
        picked = {it.data(Qt.UserRole) for it in self.list.selectedItems() if it.data(Qt.UserRole)}
        self.order = [p for p in self.order if p in picked]
        for it in self.list.selectedItems():               # newly clicked go to the end
            path = it.data(Qt.UserRole)
            if path and path not in self.order:
                if self.limit and len(self.order) >= self.limit:
                    self.list.blockSignals(True)
                    it.setSelected(False)
                    self.list.blockSignals(False)
                    continue
                self.order.append(path)
        n = len(self.order)
        self.ok.setEnabled(n > 0)
        if self.multi:
            self.ok.setText(f"Add {n} shot{'s' if n != 1 else ''}" if n else "Add shots")
        self.list.viewport().update()

    def _ok(self):
        if self.order:
            self.chosen_list = list(self.order)
            self._choose(self.order[0])

    def _resize(self, v):
        self.ctx.settings.picker_icon = int(v)
        self.list.setIconSize(QSize(v, int(v * 9 / 16)))
        self.list.setGridSize(QSize(v + 16, int(v * 9 / 16) + 40))

    def _fill(self):
        entries = [e for e in files.list_images(self.ctx.screenshots_dir)
                   if not files.is_export_name(e.name) and e.path.suffix.lower() in SHOT_EXTS
                   and not files.is_capture_extra(e.name)]     # rough previews and crops go with their shot
        for e in files.sort_entries(entries, "date_desc"):
            it = QListWidgetItem(e.name)
            it.setData(Qt.UserRole, str(e.path))
            it.setToolTip(f"{e.name}\n{files.human_size(e.size)}")
            it.setSizeHint(self.list.gridSize())
            self.list.addItem(it)
            self._items[str(e.path)] = it
            run_job(gallery_thumb, str(e.path), e.created, 240, cache_dir(), done=self._thumb)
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
            self.order = [path]
            self.chosen_list = [path]
            self._choose(path)

    def _choose(self, path):
        if path:
            self.chosen = path
            self.ctx.save()
            self.accept()


def pick_shot(ctx: AppContext, parent=None, title: str = "Pick a screenshot") -> str:
    dlg = ShotPicker(ctx, title, parent)
    return dlg.chosen if dlg.exec() else ""


def pick_shots(ctx: AppContext, parent=None, title: str = "Add images", limit: int = 0) -> list[str]:
    """Several shots, in the order they were clicked."""
    dlg = ShotPicker(ctx, title, parent, multi=True, limit=limit)
    return list(getattr(dlg, "chosen_list", [])) if dlg.exec() else []
