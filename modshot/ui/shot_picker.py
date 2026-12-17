"""Temporary screenshot picker (until Library arrives in Phase 2): the
Screenshots folder, newest first. Exports are hidden, and so are Photo Mode
Overlay's rough previews (…_preview.jpg) and cropped copies (…_crop.png): they
belong with their clean shot, which is the one shown.

Views work like a File Explorer window: List (name and date columns, click a
heading to sort) or Small, Medium and Large pictures with the whole name
underneath. The icon views keep the order chosen in List.

With `multi`, several shots can be picked: they're added in the order they
were clicked, and each selected shot shows its number (1, 2, 3…)."""
from __future__ import annotations

from collections import OrderedDict
from pathlib import Path

from PySide6.QtCore import (QDateTime, QItemSelectionModel, QLocale, QPointF, QRectF, QSize, QSortFilterProxyModel,
                            Qt)
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QPainter, QPen, QPixmap, QStandardItem, QStandardItemModel,
                           QTextLayout, QTextOption)
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QListView,
                               QPushButton, QStackedWidget, QStyle, QStyledItemDelegate, QStyleOptionViewItem,
                               QTreeView, QVBoxLayout)

from ..core import files
from ..core.settings import cache_dir
from . import theme
from .context import AppContext
from .widgets import Segmented, label, pil_to_pixmap
from .workers import gallery_thumb, run_job

SHOT_EXTS = {".png", ".jpg", ".jpeg"}
PATH_ROLE = Qt.UserRole
SORT_ROLE = Qt.UserRole + 1
VIEWS = [("list", "List"), ("small", "Small"), ("medium", "Medium"), ("large", "Large")]
DEFAULT_VIEW = "large"
PICTURE_W = {"small": 120, "medium": 190, "large": 290}      # picture width in each icon view
THUMB_PX = 480              # cached thumbnail size: sharp in Large, also on scaled displays
KEEP_THUMBS = 250           # pictures kept in memory; the rest reload from the cache when scrolled to
MAX_NAME_LINES = 5


def count_text(picked: int, limit: int) -> str:
    """What the top of the window says about how many more images can be picked (0 = no limit)."""
    if not limit:
        return f"{picked} selected" if picked else "Select the images to add"
    left = max(0, limit - picked)
    more = f"{left} more image{'s' if left != 1 else ''}"
    if not picked:
        return f"You can select up to {limit} image{'s' if limit != 1 else ''}"
    if not left:
        return f"{picked} selected · that's the most you can add"
    return f"{picked} selected · you can select {more}"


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


def paint_picture(painter: QPainter, area: QRectF, pix: QPixmap | None):
    """The thumbnail, whole, centred in `area` (a plain box until it has loaded)."""
    if pix is None or pix.isNull():
        painter.fillRect(area, QColor(128, 134, 144, 60))
        return
    scale = min(area.width() / pix.width(), area.height() / pix.height())
    w, h = pix.width() * scale, pix.height() * scale
    painter.setRenderHint(QPainter.SmoothPixmapTransform)
    painter.drawPixmap(QRectF(area.center().x() - w / 2, area.center().y() - h / 2, w, h), pix,
                       QRectF(pix.rect()))


class TileDelegate(QStyledItemDelegate):
    """Small, Medium and Large: the picture with its name underneath."""
    PAD = 8

    def __init__(self, picker, parent=None):
        super().__init__(parent)
        self.picker = picker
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
        colours = self.picker.colours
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
        paint_picture(painter, area, self.picker.thumb(path))
        painter.setFont(option.font)
        painter.setPen(QColor(colours["text"]))
        line_h = QFontMetricsF(option.font).height()
        y = area.bottom() + self.PAD
        for line in wrap_name(index.data() or "", option.font, w, self.lines):
            painter.drawText(QRectF(area.left() - 4, y, w + 8, line_h), Qt.AlignCenter | Qt.TextSingleLine, line)
            y += line_h
        n = self.picker.number(path)
        if n:
            paint_badge(painter, QPointF(area.right() - 19, area.top() + 19), n, 26)
        painter.restore()


class NameDelegate(QStyledItemDelegate):
    """List view's Name column: a small picture, then the name."""
    PICTURE = QSize(57, 32)

    def __init__(self, picker, parent=None):
        super().__init__(parent)
        self.picker = picker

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
        paint_picture(painter, area, self.picker.thumb(path))
        painter.setFont(option.font)
        painter.setPen(QColor(self.picker.colours["text"]))
        box = QRectF(area.right() + 10, r.top(), r.right() - area.right() - 14, r.height())
        shown = QFontMetricsF(option.font).elidedText(text, Qt.ElideMiddle, box.width())
        painter.drawText(box, Qt.AlignVCenter | Qt.AlignLeft | Qt.TextSingleLine, shown)
        n = self.picker.number(path)
        if n:
            paint_badge(painter, area.center(), n, 22)
        painter.restore()


class ShotPicker(QDialog):
    def __init__(self, ctx: AppContext, title: str = "Pick a screenshot", parent=None, multi: bool = False,
                 limit: int = 0):
        super().__init__(parent)
        self.ctx = ctx
        self.multi = multi
        self.limit = limit if multi else 1          # 0 = no limit
        self.order: list[str] = []                  # picked paths, in the order clicked
        self.chosen = ""
        self.chosen_list: list[str] = []
        self.colours = theme.palette_for(ctx.settings.theme)
        self._thumbs: OrderedDict[str, QPixmap] = OrderedDict()
        self._asked: set[str] = set()               # thumbnails on their way, or that can't be read
        self._created: dict[str, float] = {}
        self._syncing = False
        self._closed = False
        self.setWindowTitle(title)
        self.resize(1000, 720)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.count = label("", field=True)
        top.addWidget(self.count, 1)
        self.view_buttons = Segmented(VIEWS, DEFAULT_VIEW)
        self.view_buttons.set_tooltips({"list": "Names and dates; click a heading to sort",
                                        "small": "Small pictures", "medium": "Medium pictures",
                                        "large": "Large pictures"})
        self.view_buttons.changed.connect(self.set_view)
        top.addWidget(self.view_buttons)
        lay.addLayout(top)

        self.source = QStandardItemModel(0, 2, self)
        self.source.setHorizontalHeaderLabels(["Name", "Date"])
        self.model = QSortFilterProxyModel(self)
        self.model.setSourceModel(self.source)
        self.model.setSortRole(SORT_ROLE)

        self.icons = QListView()
        self.icons.setObjectName("Shots")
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
        self.table.setObjectName("Shots")
        self.table.setRootIsDecorated(False)
        self.table.setUniformRowHeights(True)
        self.table.setAllColumnsShowFocus(True)
        self.table.setAccessibleName("Screenshots list")
        self.table.setItemDelegateForColumn(0, NameDelegate(self, self.table))
        self.views = QStackedWidget()
        for view in (self.icons, self.table):
            view.setModel(self.model)
            view.setMouseTracking(True)
            view.setEditTriggers(QAbstractItemView.NoEditTriggers)
            view.setSelectionMode(QAbstractItemView.MultiSelection if multi else QAbstractItemView.SingleSelection)
            view.selectionModel().selectionChanged.connect(lambda *_, v=view: self._selection(v))
            if not multi:
                view.doubleClicked.connect(lambda i: self._choose(i.siblingAtColumn(0).data(PATH_ROLE)))
            self.views.addWidget(view)
        self.table.setSortingEnabled(True)
        head = self.table.header()
        head.setStretchLastSection(False)
        head.setSectionsMovable(False)
        head.setSectionResizeMode(0, QHeaderView.Stretch)
        head.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        head.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.table.sortByColumn(1, Qt.DescendingOrder)          # newest first
        self.nothing = label("No screenshots found yet." if ctx.screenshots_dir else
                             "No screenshots folder set. Choose one in Settings.", muted=True)
        self.nothing.setAlignment(Qt.AlignCenter)
        self.views.addWidget(self.nothing)
        lay.addWidget(self.views, 1)

        buttons = QHBoxLayout()
        browse = QPushButton("Browse for another image…")
        browse.clicked.connect(self._browse)
        buttons.addWidget(browse)
        buttons.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        self.ok = QPushButton("Add images" if multi else "Use this shot")
        self.ok.setObjectName("Primary")
        self.ok.clicked.connect(self._ok)
        buttons.addWidget(cancel)
        buttons.addWidget(self.ok)
        lay.addLayout(buttons)
        self._fill()
        self.set_view(ctx.settings.picker_view)
        self._show_count()

    # -- views --------------------------------------------------------------
    def set_view(self, name: str):
        if name not in dict(VIEWS):
            name = DEFAULT_VIEW
        self.ctx.settings.picker_view = name
        self.view_buttons.set_value(name)
        if name in PICTURE_W:
            self.tiles.width = PICTURE_W[name]
            self._fit_names()
        if not self.source.rowCount():
            self.views.setCurrentWidget(self.nothing)
            return
        view = self.table if name == "list" else self.icons
        self._mark(view)
        self.views.setCurrentWidget(view)
        view.setFocus()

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

    # -- picking ------------------------------------------------------------
    def number(self, path: str) -> int:
        """1, 2, 3… for picked shots, else 0 (always 0 when only one can be picked)."""
        return self.order.index(path) + 1 if self.multi and path in self.order else 0

    def _mark(self, view):
        """Select exactly the picked shots in `view`."""
        self._syncing = True
        sm = view.selectionModel()
        sm.clearSelection()
        first = None
        for row in range(self.model.rowCount()):
            index = self.model.index(row, 0)
            if index.data(PATH_ROLE) in self.order:
                sm.select(index, QItemSelectionModel.Select | QItemSelectionModel.Rows)
                first = first or index
        if first is not None:
            view.scrollTo(first)
        self._syncing = False

    def _selection(self, view):
        if self._syncing:
            return
        picked = [i.data(PATH_ROLE) for i in view.selectionModel().selectedIndexes() if i.column() == 0]
        self.order = [p for p in self.order if p in picked]
        over = False
        for path in picked:                                 # newly clicked go to the end
            if path not in self.order:
                if self.limit and len(self.order) >= self.limit:
                    over = True
                else:
                    self.order.append(path)
        if over:
            at = view.verticalScrollBar().value()
            self._mark(view)
            view.verticalScrollBar().setValue(at)
        self._show_count()
        view.viewport().update()

    def _show_count(self):
        n = len(self.order)
        self.ok.setEnabled(n > 0)
        if self.multi:
            self.count.setText(count_text(n, self.limit))
            self.ok.setText(f"Add {n} image{'s' if n != 1 else ''}" if n else "Add images")
        else:
            self.count.setText("Select one image")

    def _ok(self):
        if self.order:
            self.chosen_list = list(self.order)
            self._choose(self.order[0])

    # -- files and thumbnails -------------------------------------------------
    def _fill(self):
        locale = QLocale.system()
        for e in files.list_images(self.ctx.screenshots_dir):
            if (files.is_export_name(e.name) or e.path.suffix.lower() not in SHOT_EXTS
                    or files.is_capture_extra(e.name)):     # rough previews and crops go with their shot
                continue
            path = str(e.path)
            when = locale.toString(QDateTime.fromSecsSinceEpoch(int(e.created)), QLocale.ShortFormat)
            name, date = QStandardItem(e.name), QStandardItem(when)
            for it, key in ((name, e.name.lower()), (date, e.created)):
                it.setData(path, PATH_ROLE)
                it.setData(key, SORT_ROLE)
                it.setToolTip(f"{e.name}\n{when} · {files.human_size(e.size)}")
            self._created[path] = e.created
            self.source.appendRow([name, date])

    def thumb(self, path: str) -> QPixmap | None:
        """The shot's thumbnail, or None while it loads. Only shots on screen are asked for."""
        pix = self._thumbs.get(path)
        if pix is not None:
            self._thumbs.move_to_end(path)
        elif path not in self._asked:
            self._asked.add(path)
            run_job(gallery_thumb, path, self._created.get(path, 0.0), THUMB_PX, cache_dir(), done=self._thumb)
        return pix

    def _thumb(self, res):
        if self._closed:
            return
        path, img = res
        self._asked.discard(path)
        self._thumbs[path] = pil_to_pixmap(img)
        while len(self._thumbs) > KEEP_THUMBS:
            self._thumbs.popitem(last=False)
        for view in (self.icons, self.table):
            view.viewport().update()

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
            self.accept()

    def done(self, result):
        self._closed = True
        self._thumbs.clear()
        self.ctx.save()                     # remembers the view, also after Cancel
        super().done(result)


def pick_shot(ctx: AppContext, parent=None, title: str = "Pick a screenshot") -> str:
    dlg = ShotPicker(ctx, title, parent)
    chosen = dlg.chosen if dlg.exec() else ""
    dlg.deleteLater()
    return chosen


def pick_shots(ctx: AppContext, parent=None, title: str = "Add images", limit: int = 0) -> list[str]:
    """Several shots, in the order they were clicked."""
    dlg = ShotPicker(ctx, title, parent, multi=True, limit=limit)
    chosen = list(dlg.chosen_list) if dlg.exec() else []
    dlg.deleteLater()
    return chosen
