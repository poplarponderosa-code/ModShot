"""The filmstrip under the canvas: the 1:1 thumbnail, then up to 10 16:9
previews (drag to reorder; the first is the hero), then a "+" slot."""
from __future__ import annotations

from PIL import Image, ImageDraw
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QHBoxLayout, QListView, QListWidget, QListWidgetItem,
                               QMenu, QToolButton, QVBoxLayout)

from ..core.model import MAX_PREVIEWS
from .widgets import ToggleSwitch, label, pil_to_pixmap

TILE_H = 84
TILE_W = int(TILE_H * 16 / 9)
BADGE = {"branded": "B", "caption": "C", "plain": "P"}
BADGE_NAME = {"branded": "Branded", "caption": "Caption", "plain": "Plain"}


def with_badge(img: Image.Image, kind: str, hero: bool) -> Image.Image:
    img = img.convert("RGB").copy()
    d = ImageDraw.Draw(img)
    text = BADGE.get(kind, "")
    if hero:
        text = f"{text} · Hero"
    w = 14 + 8 * len(text)
    d.rounded_rectangle([4, 4, 4 + w, 22], radius=6, fill=(20, 22, 26))
    d.text((11, 7), text, fill=(255, 255, 255))
    return img


class Filmstrip(QFrame):
    selectThumb = Signal()
    selectPreview = Signal(str)          # preview id
    addPreview = Signal()
    reordered = Signal(list)             # preview ids in the new order
    previewMenu = Signal(str, object)    # preview id, global pos
    brandAllToggled = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("NameBar")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(10)

        self.thumb = QToolButton()
        self.thumb.setCheckable(True)
        self.thumb.setIconSize(QSize(TILE_H, TILE_H))
        self.thumb.setFixedSize(TILE_H + 12, TILE_H + 12)
        self.thumb.setToolTip("Thumbnail (1:1)")
        self.thumb.setAccessibleName("Thumbnail")
        self.thumb.clicked.connect(self._thumb_clicked)
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(label("THUMBNAIL", section=True))
        col.addWidget(self.thumb)
        lay.addLayout(col)
        sep = QFrame()
        sep.setFrameShape(QFrame.VLine)
        lay.addWidget(sep)

        col = QVBoxLayout()
        col.setSpacing(2)
        head = QHBoxLayout()
        self.count = label("PREVIEWS", section=True)
        head.addWidget(self.count)
        head.addStretch(1)
        head.addWidget(label("Brand all", muted=True))
        self.brand_all = ToggleSwitch(False, "Brand all previews")
        self.brand_all.toggled.connect(self.brandAllToggled)
        head.addWidget(self.brand_all)
        col.addLayout(head)
        self.list = QListWidget()
        self.list.setFlow(QListView.LeftToRight)
        self.list.setViewMode(QListView.IconMode)
        self.list.setWrapping(False)
        self.list.setIconSize(QSize(TILE_W, TILE_H))
        self.list.setGridSize(QSize(TILE_W + 10, TILE_H + 26))
        self.list.setFixedHeight(TILE_H + 34)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setDragDropMode(QAbstractItemView.InternalMove)
        self.list.setDefaultDropAction(Qt.MoveAction)
        self.list.setMovement(QListView.Snap)
        self.list.setSpacing(4)
        self.list.setAccessibleName("Preview images. Drag to reorder; the first is the hero.")
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        self.list.itemClicked.connect(self._clicked)
        self.list.model().rowsMoved.connect(self._moved)
        col.addWidget(self.list)
        lay.addLayout(col, 1)
        self._ids: list[str] = []
        self._building = False
        self._blank = QIcon(pil_to_pixmap(Image.new("RGB", (TILE_W, TILE_H), (90, 94, 100))))
        self._selected: tuple[str, str] = ("thumb", "")

    # -- building -------------------------------------------------------------
    def set_items(self, previews: list, selected: tuple[str, str]):
        """previews: [(id, kind)]."""
        self._building = True
        self.list.blockSignals(True)
        self.list.clear()
        self._ids = [pid for pid, _ in previews]
        for n, (pid, kind) in enumerate(previews):
            it = QListWidgetItem(f"{n + 1:02d} · {BADGE_NAME.get(kind, '')}")
            it.setData(Qt.UserRole, pid)
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsDragEnabled)
            it.setToolTip("Hero image (shown first)" if n == 0 else f"Preview {n + 1}")
            it.setIcon(self._blank)
            it.setSizeHint(QSize(TILE_W + 6, TILE_H + 22))
            self.list.addItem(it)
        if len(previews) < MAX_PREVIEWS:
            plus = QListWidgetItem("+ Add")
            plus.setData(Qt.UserRole, "+")
            plus.setFlags(Qt.ItemIsEnabled)
            plus.setTextAlignment(Qt.AlignCenter)
            plus.setToolTip("Add a preview image")
            plus.setSizeHint(QSize(TILE_W + 6, TILE_H + 22))
            self.list.addItem(plus)
        self.count.setText(f"PREVIEWS · {len(previews)} of {MAX_PREVIEWS}")
        self.list.blockSignals(False)
        self._building = False
        self.set_selected(selected)

    def set_selected(self, selected: tuple[str, str]):
        self._selected = selected
        self.thumb.setChecked(selected[0] == "thumb")
        self.list.blockSignals(True)
        self.list.clearSelection()
        if selected[0] == "preview":
            for i in range(self.list.count()):
                if self.list.item(i).data(Qt.UserRole) == selected[1]:
                    self.list.item(i).setSelected(True)
        self.list.blockSignals(False)

    def set_thumb_image(self, img: Image.Image):
        self.thumb.setIcon(QIcon(pil_to_pixmap(img)))

    def set_preview_image(self, pid: str, img: Image.Image):
        for i in range(self.list.count()):
            it = self.list.item(i)
            if it.data(Qt.UserRole) == pid:
                it.setIcon(QIcon(pil_to_pixmap(img)))

    def set_brand_all(self, on: bool):
        self.brand_all.blockSignals(True)
        self.brand_all.setChecked(on)
        self.brand_all.blockSignals(False)

    # -- events ---------------------------------------------------------------
    def _thumb_clicked(self):
        self.thumb.setChecked(True)
        self.selectThumb.emit()

    def _clicked(self, it: QListWidgetItem):
        pid = it.data(Qt.UserRole)
        if pid == "+":
            self.addPreview.emit()
            self.set_selected(self._selected)
        else:
            self.selectPreview.emit(pid)

    def _moved(self, *_):
        if self._building:
            return
        ids = [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())]
        ids = [i for i in ids if i != "+"]
        if ids != self._ids:
            self._ids = ids
            self.reordered.emit(ids)

    def _menu(self, pos):
        it = self.list.itemAt(pos)
        if it is None or it.data(Qt.UserRole) == "+":
            return
        self.previewMenu.emit(it.data(Qt.UserRole), self.list.viewport().mapToGlobal(pos))


def preview_menu(parent, kind: str) -> tuple[QMenu, dict]:
    """The right-click menu of a preview tile: returns the menu and its actions by key."""
    menu = QMenu(parent)
    acts = {}
    for k in ("branded", "caption", "plain"):
        a = menu.addAction(BADGE_NAME[k])
        a.setCheckable(True)
        a.setChecked(k == kind)
        acts[k] = a
    menu.addSeparator()
    acts["shot"] = menu.addAction("Change shot…")
    acts["first"] = menu.addAction("Make it the hero (first)")
    acts["remove"] = menu.addAction("Remove from the set")
    return menu, acts
