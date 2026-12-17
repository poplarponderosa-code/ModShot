"""Pictures to browse like in a File Explorer window, shared by Library and the
Add images window.

Views: List (name and date columns, click a heading to sort) or Small, Medium
and Large pictures with the name underneath. The icon views keep the order
chosen in List. Thumbnails load as they come on screen.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import (QDateTime, QItemSelection, QItemSelectionModel, QLocale, QPoint, QPointF, QRectF, QSize,
                            QSortFilterProxyModel, Qt, Signal)
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QPainter, QPen, QPixmap, QStandardItem, QStandardItemModel,
                           QTextLayout, QTextOption)
from PySide6.QtWidgets import (QAbstractItemView, QHeaderView, QListView, QStackedWidget, QStyle,
                               QStyledItemDelegate, QStyleOptionViewItem, QTreeView, QVBoxLayout, QWidget)

from ..core import files
from ..core.settings import cache_dir
from . import theme
from .context import AppContext
from .widgets import Segmented, label, pil_to_pixmap
from .workers import gallery_thumb, run_job

PATH_ROLE = Qt.UserRole
SORT_ROLE = Qt.UserRole + 1
VIEWS = [("list", "List"), ("small", "Small"), ("medium", "Medium"), ("large", "Large")]
DEFAULT_VIEW = "large"
PICTURE_W = {"small": 120, "medium": 190, "large": 290}      # picture width in each icon view
THUMB_PX = 480              # cached thumbnail size: sharp in Large, also on scaled displays
KEEP_THUMBS = 250           # pictures kept in memory; the rest reload from the cache when scrolled to
MAX_NAME_LINES = 5


@dataclass
class Entry:
    path: str
    name: str
    created: float
    size: int
    used: bool = False


def view_buttons() -> Segmented:
    b = Segmented(VIEWS, DEFAULT_VIEW)
    b.set_tooltips({"list": "Names and dates; click a heading to sort", "small": "Small pictures",
                    "medium": "Medium pictures", "large": "Large pictures"})
    return b


def wrap_name(text: str, font: QFont, width: float, max_lines: int = MAX_NAME_LINES) -> list[str]:
    """Break a file name over several lines, anywhere if it has no spaces or dashes.
    A name that still doesn't fit loses its middle (the ends tell shots apart)."""
    def split(s):
        lay = QTextLayout(s, font)
        opt = QTextOption()
        opt.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        lay.setTextOption(opt)
        lay.beginLayout()
        out = []
        while True:
            line = lay.createLine()
            if not line.isValid():
                break
            line.setLineWidth(width)
            out.append(s[line.textStart(): line.textStart() + line.textLength()].strip())
        lay.endLayout()
        return out
    lines = split(text)
    keep = len(text)
    while len(lines) > max_lines and keep > 8:
        keep -= 4
        lines = split(text[: keep // 2] + "…" + text[-(keep - keep // 2):])
    return lines[:max_lines]


def paint_badge(painter: QPainter, centre: QPointF, n: int, d: float):
    """The pick number, white in a red circle."""
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(QColor("#ffffff"))
    painter.setBrush(QColor("#d93a3a"))
    painter.drawEllipse(QRectF(centre.x() - d / 2, centre.y() - d / 2, d, d))
    f = QFont(painter.font())
    f.setBold(True)
    f.setPointSizeF(10 if d >= 24 else 9)
    painter.setFont(f)
    # Centre the digits' own outline in the circle (centring the text line put them low).
    text = str(n)
    ink = QFontMetricsF(f).tightBoundingRect(text)
    painter.drawText(QPointF(centre.x() - ink.width() / 2 - ink.left(), centre.y() - ink.height() / 2 - ink.top()),
                     text)
    painter.restore()


def paint_used(painter: QPainter, area: QRectF, small: bool = False):
    """A "Used" tag in the picture's top-left corner (just the tick in List)."""
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    f = QFont(painter.font())
    f.setPointSizeF(8)
    f.setBold(True)
    painter.setFont(f)
    h = 16.0 if small else 20.0
    w = h if small else h + QFontMetricsF(f).horizontalAdvance("Used") + 7
    gap = 2 if small else 6
    box = QRectF(area.left() + gap, area.top() + gap, w, h)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(20, 22, 26, 215))
    painter.drawRoundedRect(box, 5, 5)
    # The tick is drawn, not typed: the font's own one looked ragged at this size.
    c = QPointF(box.left() + h / 2 + (0 if small else 1), box.center().y())
    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(QColor("#5cc496"), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    painter.drawPolyline([c + QPointF(-4, 0.2), c + QPointF(-1.2, 3), c + QPointF(4, -3)])
    if not small:
        painter.setPen(QColor("#ffffff"))
        painter.drawText(box.adjusted(h, 0, 0, 0), Qt.AlignVCenter | Qt.AlignLeft, "Used")
    painter.restore()


def paint_picture(painter: QPainter, area: QRectF, pix: QPixmap | None, path: str = ""):
    """The thumbnail, whole, centred in `area` (a plain box until it has loaded, or
    with the file type for files that aren't pictures)."""
    if pix is None or pix.isNull():
        painter.fillRect(area, QColor(128, 134, 144, 60))
        ext = Path(path).suffix.lower()
        if ext and ext not in files.IMAGE_EXTS:
            painter.drawText(area, Qt.AlignCenter, ext[1:].upper())
        return
    scale = min(area.width() / pix.width(), area.height() / pix.height())
    w, h = pix.width() * scale, pix.height() * scale
    painter.setRenderHint(QPainter.SmoothPixmapTransform)
    painter.drawPixmap(QRectF(area.center().x() - w / 2, area.center().y() - h / 2, w, h), pix,
                       QRectF(pix.rect()))


class TileDelegate(QStyledItemDelegate):
    """Small, Medium and Large: the picture with its name underneath."""
    PAD = 8

    def __init__(self, browser, parent=None):
        super().__init__(parent)
        self.browser = browser
        self.width = PICTURE_W[DEFAULT_VIEW]
        self.lines = 2

    def picture_size(self) -> tuple[int, int]:
        return self.width, round(self.width * 9 / 16)

    def cell(self, font: QFont) -> QSize:
        w, h = self.picture_size()
        return QSize(w + 2 * self.PAD, int(h + 3 * self.PAD + self.lines * QFontMetricsF(font).height()) + 1)

    def sizeHint(self, option, index):
        return self.cell(option.font)

    def paint(self, painter: QPainter, option, index):
        path = index.data(PATH_ROLE)
        colours = self.browser.colours
        selected = bool(option.state & QStyle.State_Selected)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        r = QRectF(option.rect).adjusted(1, 1, -1, -1)
        if selected or option.state & (QStyle.State_MouseOver | QStyle.State_HasFocus):
            fill = QColor(colours["accent"] if selected else colours["hover"])
            if selected:
                fill.setAlphaF(0.16)
            painter.setPen(QPen(QColor(colours["accent"]), 1.5) if selected else Qt.NoPen)
            painter.setBrush(fill)
            painter.drawRoundedRect(r, 7, 7)
        w, h = self.picture_size()
        area = QRectF(option.rect.center().x() + 0.5 - w / 2, option.rect.top() + self.PAD, w, h)
        painter.setFont(option.font)
        painter.setPen(QColor(colours["text"]))
        paint_picture(painter, area, self.browser.thumb(path), path)
        line_h = QFontMetricsF(option.font).height()
        y = area.bottom() + self.PAD
        for line in wrap_name(index.data() or "", option.font, w, self.lines):
            painter.drawText(QRectF(area.left() - 4, y, w + 8, line_h), Qt.AlignCenter | Qt.TextSingleLine, line)
            y += line_h
        if self.browser.is_used(path):
            paint_used(painter, area)
        n = self.browser.number(path)
        if n:
            paint_badge(painter, QPointF(area.right() - 19, area.top() + 19), n, 26)
        painter.restore()


class NameDelegate(QStyledItemDelegate):
    """List view's Name column: a small picture, then the name."""
    PICTURE = QSize(57, 32)

    def __init__(self, browser, parent=None):
        super().__init__(parent)
        self.browser = browser

    def sizeHint(self, option, index):
        return QSize(super().sizeHint(option, index).width() + self.PICTURE.width() + 20, 40)

    def paint(self, painter: QPainter, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        text, opt.text = opt.text, ""
        style = opt.widget.style()
        style.drawControl(QStyle.CE_ItemViewItem, opt, painter, opt.widget)      # selection and hover
        path = index.data(PATH_ROLE)
        painter.save()
        r = QRectF(option.rect)
        area = QRectF(r.left() + 6, r.center().y() - self.PICTURE.height() / 2, self.PICTURE.width(),
                      self.PICTURE.height())
        painter.setFont(option.font)
        painter.setPen(QColor(self.browser.colours["text"]))
        paint_picture(painter, area, self.browser.thumb(path), path)
        box = QRectF(area.right() + 10, r.top(), r.right() - area.right() - 14, r.height())
        shown = QFontMetricsF(option.font).elidedText(text, Qt.ElideMiddle, box.width())
        painter.drawText(box, Qt.AlignVCenter | Qt.AlignLeft | Qt.TextSingleLine, shown)
        n = self.browser.number(path)
        if self.browser.is_used(path) and not n:
            paint_used(painter, area, small=True)
        if n:
            paint_badge(painter, area.center(), n, 22)
        painter.restore()


class ShotBrowser(QWidget):
    """`mode`: "single" picks one, "ordered" picks several and numbers them in the order
    clicked (up to `limit`, 0 = no limit), "extended" selects like File Explorer."""
    picked = Signal()                    # the selection changed
    activated = Signal(str)              # double-click or Enter
    menuRequested = Signal(QPoint)       # right-click, in screen coordinates
    thumbLoaded = Signal(str)

    MODES = {"single": QAbstractItemView.SingleSelection, "ordered": QAbstractItemView.MultiSelection,
             "extended": QAbstractItemView.ExtendedSelection}

    def __init__(self, ctx: AppContext, mode: str = "single", limit: int = 0, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.mode = mode
        self.limit = limit
        self.order: list[str] = []                  # picked paths, in the order clicked
        self.colours = theme.palette_for(ctx.settings.theme)
        self._thumbs: OrderedDict[str, QPixmap] = OrderedDict()
        self._asked: set[str] = set()               # thumbnails on their way, or that can't be read
        self._entries: dict[str, Entry] = {}
        self._view = DEFAULT_VIEW
        self._syncing = False
        self._closed = False

        self.source = QStandardItemModel(0, 2, self)
        self.source.setHorizontalHeaderLabels(["Name", "Date"])
        self.model = QSortFilterProxyModel(self)
        self.model.setSourceModel(self.source)
        self.model.setSortRole(SORT_ROLE)

        self.icons = QListView()
        self.icons.setViewMode(QListView.IconMode)
        self.icons.setResizeMode(QListView.Adjust)
        self.icons.setMovement(QListView.Static)
        self.icons.setUniformItemSizes(True)
        self.icons.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.icons.verticalScrollBar().setSingleStep(40)
        self.icons.setAccessibleName("Screenshots")
        self.tiles = TileDelegate(self, self.icons)
        self.icons.setItemDelegate(self.tiles)
        self.table = QTreeView()
        self.table.setRootIsDecorated(False)
        self.table.setUniformRowHeights(True)
        self.table.setAllColumnsShowFocus(True)
        self.table.setAccessibleName("Screenshots list")
        self.table.setItemDelegateForColumn(0, NameDelegate(self, self.table))
        self.views = QStackedWidget()
        for view in (self.icons, self.table):
            view.setObjectName("Shots")
            view.setModel(self.model)
            view.setMouseTracking(True)
            view.setEditTriggers(QAbstractItemView.NoEditTriggers)
            view.setSelectionMode(self.MODES[mode])
            view.setContextMenuPolicy(Qt.CustomContextMenu)
            view.customContextMenuRequested.connect(lambda pos, v=view: self._menu(v, pos))
            view.selectionModel().selectionChanged.connect(lambda *_, v=view: self._selection(v))
            if mode != "ordered":
                view.activated.connect(lambda i: self.activated.emit(i.siblingAtColumn(0).data(PATH_ROLE)))
            self.views.addWidget(view)
        self.table.setSortingEnabled(True)
        head = self.table.header()
        head.setStretchLastSection(False)
        head.setSectionsMovable(False)
        head.setSectionResizeMode(0, QHeaderView.Stretch)
        head.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        head.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.table.sortByColumn(1, Qt.DescendingOrder)          # newest first
        self.nothing = label("", muted=True)
        self.nothing.setAlignment(Qt.AlignCenter)
        self.views.addWidget(self.nothing)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.views)
        ctx.themeChanged.connect(self._theme_changed)

    # -- contents -------------------------------------------------------------
    def set_entries(self, entries: list[Entry], empty_text: str = ""):
        """Show these pictures. Picked ones that are still here stay picked."""
        view = self.current_view()
        at = view.verticalScrollBar().value()
        new = {e.path: e for e in entries}
        for path, e in self._entries.items():           # replaced by another picture: load it again
            if path in new and new[path].created != e.created:
                self._thumbs.pop(path, None)
                self._asked.discard(path)
        self._entries = new
        before = list(self.order)
        self.order = [p for p in self.order if p in self._entries]
        locale = QLocale.system()
        self._syncing = True
        self.source.setRowCount(0)
        for e in entries:
            when = locale.toString(QDateTime.fromSecsSinceEpoch(int(e.created)), QLocale.ShortFormat)
            name, date = QStandardItem(e.name), QStandardItem(when)
            for it, key in ((name, e.name.lower()), (date, e.created)):
                it.setData(e.path, PATH_ROLE)
                it.setData(key, SORT_ROLE)
                it.setToolTip(f"{e.name}\n{when} · {files.human_size(e.size)}{' · Used' if e.used else ''}")
            self.source.appendRow([name, date])
        self._syncing = False
        self.nothing.setText(empty_text)
        self.set_view(self._view, scroll=False)
        view.verticalScrollBar().setValue(at)
        if self.order != before:
            self.picked.emit()

    def entry(self, path: str) -> Entry | None:
        return self._entries.get(path)

    def is_used(self, path: str) -> bool:
        e = self._entries.get(path)
        return bool(e and e.used)

    def set_used(self, paths, used: bool):
        for p in paths:
            if p in self._entries:
                self._entries[p].used = used
        self._repaint()

    # -- views ------------------------------------------------------------------
    def current_view(self):
        return self.table if self._view == "list" else self.icons

    def set_view(self, name: str, scroll: bool = True) -> str:
        self._view = name if name in dict(VIEWS) else DEFAULT_VIEW
        if self._view in PICTURE_W:
            self.tiles.width = PICTURE_W[self._view]
            self._fit_names()
        if not self.source.rowCount():
            self.views.setCurrentWidget(self.nothing)
            return self._view
        view = self.current_view()
        self._mark(view, scroll)
        self.views.setCurrentWidget(view)
        return self._view

    def _fit_names(self):
        """Make the cells tall enough for the names (nearly all of them)."""
        self.icons.ensurePolished()
        font = self.icons.font()
        names = [self.source.item(i, 0).text() for i in range(self.source.rowCount())]
        counts = sorted(len(wrap_name(n, font, self.tiles.width)) for n in names) or [1]
        # A few very long names shouldn't make every cell tall: they're shortened in the middle
        # (the tooltip and List show them whole).
        self.tiles.lines = counts[len(counts) - 1 - int(len(counts) * 0.05)]
        self.icons.setGridSize(self.tiles.cell(font) + QSize(8, 8))

    def _theme_changed(self):
        self.colours = theme.palette_for(self.ctx.settings.theme)
        self._repaint()

    def _repaint(self):
        for view in (self.icons, self.table):
            view.viewport().update()

    # -- picking ------------------------------------------------------------------
    def number(self, path: str) -> int:
        """1, 2, 3… for picked shots in "ordered" mode, else 0."""
        return self.order.index(path) + 1 if self.mode == "ordered" and path in self.order else 0

    def select_paths(self, paths):
        self.order = [p for p in paths if p in self._entries]
        if self.source.rowCount():
            self._mark(self.current_view())
        self.picked.emit()

    def select_all(self):
        self.current_view().selectAll()

    def _mark(self, view, scroll: bool = True):
        """Select exactly the picked shots in `view`."""
        chosen, picks, first = QItemSelection(), set(self.order), None
        if picks:
            for row in range(self.model.rowCount()):
                index = self.model.index(row, 0)
                if index.data(PATH_ROLE) in picks:
                    chosen.select(index, index.siblingAtColumn(1))
                    first = first or index
        self._syncing = True
        view.selectionModel().select(chosen, QItemSelectionModel.ClearAndSelect)
        if first is not None and scroll:
            view.scrollTo(first)
        self._syncing = False

    def _selection(self, view):
        if self._syncing:
            return
        found = [i.data(PATH_ROLE) for i in view.selectionModel().selectedIndexes() if i.column() == 0]
        selected, known = set(found), set(self.order)
        self.order = [p for p in self.order if p in selected]
        over = False
        for path in found:                                  # newly clicked go to the end
            if path in known:
                continue
            if self.mode == "ordered" and self.limit and len(self.order) >= self.limit:
                over = True
            else:
                self.order.append(path)
        if over:
            self._mark(view, scroll=False)
        view.viewport().update()
        self.picked.emit()

    def _menu(self, view, pos):
        if view.indexAt(pos).isValid():
            self.menuRequested.emit(view.viewport().mapToGlobal(pos))

    # -- thumbnails -----------------------------------------------------------------
    def thumb(self, path: str) -> QPixmap | None:
        """The shot's thumbnail, or None while it loads. Only shots on screen are asked for."""
        pix = self._thumbs.get(path)
        if pix is not None:
            self._thumbs.move_to_end(path)
        elif path not in self._asked and Path(path).suffix.lower() in files.IMAGE_EXTS:
            self._asked.add(path)
            e = self._entries.get(path)
            run_job(gallery_thumb, path, e.created if e else 0.0, THUMB_PX, cache_dir(), done=self._thumb)
        return pix

    def _thumb(self, res):
        if self._closed:
            return
        path, img = res
        self._asked.discard(path)
        self._thumbs[path] = pil_to_pixmap(img)
        while len(self._thumbs) > KEEP_THUMBS:
            self._thumbs.popitem(last=False)
        self._repaint()
        self.thumbLoaded.emit(path)

    def close_down(self):
        """The window is closing: thumbnails still on their way are dropped."""
        self._closed = True
        self._thumbs.clear()
