"""The filmstrip under the canvas: the 1:1 thumbnail, then up to 10 16:9 images,
then a "+" slot (gone at 10).

For a map, the first image is the Preview Image (shown in the new-game menu) and
the rest are Screenshots; for an asset, every image is a Screenshot. Drag tiles
to reorder them: for a map, whichever image is first becomes the Preview Image.
"""
from __future__ import annotations

from PIL import Image, ImageDraw
from PySide6.QtCore import QByteArray, QMimeData, QPoint, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QDrag, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QFrame, QHBoxLayout, QListView, QListWidget,
                               QListWidgetItem, QMenu, QToolButton, QVBoxLayout, QWidget)

from ..core.model import MAX_PREVIEWS
from .widgets import ToggleSwitch, label, pil_to_pixmap

TILE_H = 84
TILE_W = int(TILE_H * 16 / 9)
BADGE = {"branded": "B", "caption": "C", "plain": "P"}
BADGE_NAME = {"branded": "Branded", "caption": "Caption", "plain": "Plain"}
PLUS = "+"
HEAD_H = 26             # the headings above the tiles
TILE_TOP = 8            # from the top of the images' box to a tile


def short_label(image_label: str) -> str:
    """"Preview Image" stays; "Screenshot 03" becomes "03" on the small tile."""
    return image_label.replace("Screenshot ", "")


def with_badge(img: Image.Image, kind: str, image_label: str) -> Image.Image:
    """The tile picture with a small label: "Preview Image · B" or "03 · P"."""
    img = img.convert("RGB").copy()
    d = ImageDraw.Draw(img)
    text = f"{short_label(image_label)} · {BADGE.get(kind, '')}"
    w = 12 + 6 * len(text)
    d.rounded_rectangle([4, 4, 4 + w, 20], radius=5, fill=(20, 22, 26))
    d.text((10, 6), text, fill=(255, 255, 255))
    return img


TILE_MIME = "application/x-modshot-tile"


class TileList(QListWidget):
    """A horizontal row of tiles you reorder by dragging. The drag is handled here
    (not by Qt's own list moves, which in this layout only shuffled tiles on screen
    without changing the order). A drop reports the new order; the filmstrip is
    then rebuilt from the mod."""
    orderChanged = Signal(list)          # ids in the new order
    removeRequested = Signal(str)        # Delete pressed on a tile

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setViewMode(QListView.ListMode)
        self.setFlow(QListView.LeftToRight)
        self.setWrapping(False)
        self.setMovement(QListView.Static)
        self.setDragEnabled(False)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self._press: tuple[QPoint, str] | None = None
        self._drop_at: int | None = None

    def ids(self) -> list[str]:
        out = [self.item(i).data(Qt.UserRole) for i in range(self.count())]
        return [i for i in out if i != PLUS]

    def keyPressEvent(self, e):
        """Delete (or Backspace) takes the selected image out of the mod. No file is
        deleted, so there's no question; Ctrl+Z brings it back."""
        if e.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            it = next(iter(self.selectedItems()), None)
            pid = it.data(Qt.UserRole) if it is not None else None
            if pid and pid != PLUS:
                self.removeRequested.emit(pid)
            return
        super().keyPressEvent(e)

    # -- starting a drag ------------------------------------------------------
    def mousePressEvent(self, e):
        it = self.itemAt(e.position().toPoint())
        pid = it.data(Qt.UserRole) if it is not None else None
        self._press = (e.position().toPoint(), pid) if e.button() == Qt.LeftButton and pid not in (None, PLUS) \
            else None
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._press and e.buttons() & Qt.LeftButton:
            start, pid = self._press
            if (e.position().toPoint() - start).manhattanLength() >= QApplication.startDragDistance():
                self._press = None
                self._start_drag(pid)
                return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        self._press = None
        super().mouseReleaseEvent(e)

    def _start_drag(self, pid: str):
        mime = QMimeData()
        mime.setData(TILE_MIME, QByteArray(pid.encode()))
        drag = QDrag(self)
        drag.setMimeData(mime)
        row = self.ids().index(pid) if pid in self.ids() else -1
        if row >= 0:
            px = self.item(row).icon().pixmap(self.iconSize())
            if not px.isNull():
                px = px.scaled(px.width() * 3 // 4, px.height() * 3 // 4, Qt.KeepAspectRatio,
                               Qt.SmoothTransformation)
                drag.setPixmap(px)
                drag.setHotSpot(QPoint(px.width() // 2, px.height() // 2))
        drag.exec(Qt.MoveAction)
        self._set_drop(None)

    # -- dropping ---------------------------------------------------------------
    def insert_index(self, pos: QPoint) -> int:
        """Where a tile dropped at `pos` goes, among the tiles (the "+" slot excluded)."""
        ids = self.ids()
        for i in range(len(ids)):
            if pos.x() < self.visualItemRect(self.item(i)).center().x():
                return i
        return len(ids)

    @staticmethod
    def moved(ids: list[str], pid: str, index: int) -> list[str]:
        """`ids` with `pid` moved to insertion point `index` (counted before the move)."""
        if pid not in ids:
            return list(ids)
        old = ids.index(pid)
        out = [i for i in ids if i != pid]
        out.insert(index - 1 if index > old else index, pid)
        return out

    def _set_drop(self, index):
        if index != self._drop_at:
            self._drop_at = index
            self.viewport().update()

    def dragEnterEvent(self, e):
        if e.mimeData().hasFormat(TILE_MIME):
            e.setDropAction(Qt.MoveAction)
            e.accept()
            self._set_drop(self.insert_index(e.position().toPoint()))
        else:
            e.ignore()

    def dragMoveEvent(self, e):
        if e.mimeData().hasFormat(TILE_MIME):
            e.setDropAction(Qt.MoveAction)
            e.accept()
            self._set_drop(self.insert_index(e.position().toPoint()))
        else:
            e.ignore()

    def dragLeaveEvent(self, e):
        self._set_drop(None)

    def dropEvent(self, e):
        if not e.mimeData().hasFormat(TILE_MIME):
            e.ignore()
            return
        pid = bytes(e.mimeData().data(TILE_MIME)).decode()
        e.setDropAction(Qt.MoveAction)
        e.accept()
        before = self.ids()
        after = self.moved(before, pid, self.insert_index(e.position().toPoint()))
        self._set_drop(None)
        if after != before:
            # Rebuilding the list from inside the drop would pull it out from under Qt.
            QTimer.singleShot(0, lambda: self.orderChanged.emit(after))

    def paintEvent(self, e):
        super().paintEvent(e)
        if self._drop_at is None or not self.ids():
            return
        n = len(self.ids())
        if self._drop_at < n:
            x = self.visualItemRect(self.item(self._drop_at)).left() - 2
        else:
            x = self.visualItemRect(self.item(n - 1)).right() + 2
        p = QPainter(self.viewport())
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor("#5cc496"), 3, Qt.SolidLine, Qt.RoundCap))
        r = self.viewport().rect()
        p.drawLine(QPoint(x, r.top() + 6), QPoint(x, r.bottom() - 6))
        p.end()


class Filmstrip(QFrame):
    selectThumb = Signal()
    pickThumb = Signal()                 # the thumbnail's "+": no screenshot yet
    selectPreview = Signal(str)          # image id
    addPreview = Signal()
    reordered = Signal(list)             # image ids in the new order
    previewMenu = Signal(str, object)    # image id, global pos
    brandAllToggled = Signal(bool)
    removePreview = Signal(str)          # image id (Delete key)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("NameBar")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(10)

        self.thumb = QToolButton()
        self.thumb.setObjectName("ThumbTile")
        self.thumb.setCheckable(True)
        self.thumb.setIconSize(QSize(TILE_H, TILE_H))
        self.thumb.setFixedSize(TILE_H + 8, TILE_H + 14)      # as tall as a selected image
        self.thumb.setAccessibleName("Thumbnail")
        self.thumb.clicked.connect(self._thumb_clicked)
        col = QVBoxLayout()
        col.setSpacing(2)
        title = label("THUMBNAIL", section=True)
        title.setFixedHeight(HEAD_H)
        col.addWidget(title)
        # The same box as the images' row, with the tile at the same height in it.
        box = QWidget()
        box.setFixedSize(TILE_H + 8, TILE_H + 30)
        self.thumb.setParent(box)
        self.thumb.move(0, TILE_TOP)
        col.addWidget(box)
        lay.addLayout(col)
        sep = QFrame()
        sep.setFrameShape(QFrame.VLine)
        lay.addWidget(sep)

        col = QVBoxLayout()
        col.setSpacing(2)
        top = QWidget()
        top.setFixedHeight(HEAD_H)
        head = QHBoxLayout(top)
        head.setContentsMargins(0, 0, 0, 0)
        self.count = label("PREVIEW IMAGE AND SCREENSHOTS", section=True)
        head.addWidget(self.count)
        head.addStretch(1)
        brand_label = label("Brand all", muted=True)
        head.addWidget(brand_label)
        self.brand_all = ToggleSwitch(False, "Brand all images")
        tip = "Use the branded 16:9 layout (the thumbnail's look) on every image"
        self.brand_all.setToolTip(tip)
        brand_label.setToolTip(tip)
        self.brand_all.toggled.connect(self.brandAllToggled)
        head.addWidget(self.brand_all)
        col.addWidget(top)
        self.list = TileList()
        self.list.setIconSize(QSize(TILE_W, TILE_H))
        self.list.setFixedHeight(TILE_H + 30)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setSpacing(3)
        self.list.setAccessibleName("Images. Drag to reorder.")
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        self.list.itemClicked.connect(self._clicked)
        self.list.orderChanged.connect(self._moved)
        self.list.removeRequested.connect(self.removePreview)
        col.addWidget(self.list)
        lay.addLayout(col, 1)
        self._building = False
        self._blank = QIcon(pil_to_pixmap(Image.new("RGB", (TILE_W, TILE_H), (90, 94, 100))))
        self._plus: dict[int, QIcon] = {}
        self._thumb_empty = False
        self.set_thumb_empty(True)
        self._selected: tuple[str, str] = ("thumb", "")

    # -- building -------------------------------------------------------------
    def set_items(self, previews: list, selected: tuple[str, str], is_map: bool = True):
        """previews: [(id, kind, label)] in order, label e.g. "Preview Image"."""
        self._building = True
        self.list.blockSignals(True)
        self.list.clear()
        for pid, kind, name in previews:
            it = QListWidgetItem()
            it.setData(Qt.UserRole, pid)
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            it.setToolTip(f"{name} · {BADGE_NAME.get(kind, '')}. Drag to reorder; Delete takes it out of the "
                          f"mod (Ctrl+Z brings it back); right-click for more.")
            it.setIcon(self._blank)
            it.setSizeHint(QSize(TILE_W + 8, TILE_H + 8))
            self.list.addItem(it)
        if len(previews) < MAX_PREVIEWS:
            plus = QListWidgetItem()
            plus.setData(Qt.UserRole, PLUS)
            plus.setFlags(Qt.ItemIsEnabled)
            plus.setIcon(self._plus_icon(TILE_W))
            plus.setToolTip("Add images (pick several at once)")
            plus.setSizeHint(QSize(TILE_W + 8, TILE_H + 8))
            self.list.addItem(plus)
        n = len(previews)
        head = "PREVIEW IMAGE AND SCREENSHOTS" if is_map else "SCREENSHOTS"
        self.count.setText(f"{head} · {n} of {MAX_PREVIEWS}")
        self.list.blockSignals(False)
        self._building = False
        self.set_selected(selected)

    def _plus_icon(self, width: int) -> QIcon:
        """The "+" slot, `width` wide: the same for the thumbnail and the images."""
        if width not in self._plus:
            pix = QPixmap(width * 3, TILE_H * 3)          # drawn large, so it's smooth on any display
            pix.setDevicePixelRatio(3)
            pix.fill(Qt.transparent)
            p = QPainter(pix)
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QPen(QColor(128, 132, 140), 1.75, Qt.SolidLine, Qt.RoundCap))
            p.drawRoundedRect(QRectF(2, 2, width - 4, TILE_H - 4), 8, 8)
            cx, cy = width / 2, TILE_H / 2
            p.drawLine(QPointF(cx - 10, cy), QPointF(cx + 10, cy))
            p.drawLine(QPointF(cx, cy - 10), QPointF(cx, cy + 10))
            p.end()
            self._plus[width] = QIcon(pix)
        return self._plus[width]

    def set_thumb_empty(self, empty: bool):
        """No screenshot picked for the thumbnail yet: its tile is a "+" slot."""
        if empty:
            self.thumb.setIcon(self._plus_icon(TILE_H))
        elif self._thumb_empty:
            self.thumb.setIcon(self._blank)
        self._thumb_empty = empty
        self.thumb.setToolTip("Pick the thumbnail's screenshot" if empty else
                              "Thumbnail (1:1): the square image in the PDX Mods list")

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
        self.thumb.setChecked(self._selected[0] == "thumb" or not self._thumb_empty)
        (self.pickThumb if self._thumb_empty else self.selectThumb).emit()

    def _clicked(self, it: QListWidgetItem):
        pid = it.data(Qt.UserRole)
        if pid == PLUS:
            self.addPreview.emit()
            self.set_selected(self._selected)
        else:
            self.selectPreview.emit(pid)

    def _moved(self, ids: list):
        if not self._building:
            self.reordered.emit(ids)

    def _menu(self, pos):
        it = self.list.itemAt(pos)
        if it is None or it.data(Qt.UserRole) == PLUS:
            return
        self.previewMenu.emit(it.data(Qt.UserRole), self.list.viewport().mapToGlobal(pos))


def preview_menu(parent, kind: str, is_map: bool, first: bool) -> tuple[QMenu, dict]:
    """The right-click menu of an image tile: returns the menu and its actions by key."""
    menu = QMenu(parent)
    acts = {}
    for k in ("branded", "caption", "plain"):
        a = menu.addAction(BADGE_NAME[k])
        a.setCheckable(True)
        a.setChecked(k == kind)
        acts[k] = a
    menu.addSeparator()
    acts["shot"] = menu.addAction("Change shot…")
    acts["first"] = menu.addAction("Make it the Preview Image" if is_map else "Move to the front")
    acts["first"].setEnabled(not first)
    acts["remove"] = menu.addAction("Remove from the set")
    return menu, acts
