"""The Screenshot Manager tab: view, sort, filter, back up and clean the screenshots folder.

Every file type is shown. A mod capture (clean shot, layout, rough preview) is
one row that expands to its files. Nothing is ever deleted outright: removals
go to the Windows Recycle Bin after a confirmation that says exactly what goes.
"""
from __future__ import annotations

import datetime as dt
import os
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QThreadPool, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QIcon, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout,
                               QHeaderView, QInputDialog, QLabel, QListView, QListWidget, QListWidgetItem, QMenu, QMessageBox,
                               QPushButton, QScrollArea, QSplitter, QStackedWidget, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

from ..core import files, manage, youtube
from ..core.recycle import RecycleError, send_to_recycle_bin
from .widgets import FlowLayout, Segmented, SliderRow, label
from .workers import Job, gallery_thumb

ROLE_GROUP = Qt.UserRole
ROLE_FILE = Qt.UserRole + 1


def _when(ts: float) -> str:
    d = dt.datetime.fromtimestamp(ts)
    today = dt.date.today()
    if d.date() == today:
        return f"Today {d:%H:%M}"
    if d.date() == today - dt.timedelta(days=1):
        return f"Yesterday {d:%H:%M}"
    return f"{d:%b %d %Y, %H:%M}"


def _show_in_explorer(path: Path):
    if sys.platform == "win32":
        subprocess.Popen(["explorer", f"/select,{path}"])
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))


class SortItem(QTreeWidgetItem):
    """A row that sorts by real values (dates, bytes, yes/no), not by the text shown."""

    def __lt__(self, other):
        col = self.treeWidget().sortColumn() if self.treeWidget() else 0
        a, b = self.data(col, Qt.UserRole + 2), other.data(col, Qt.UserRole + 2)
        if a is None or b is None:
            return self.text(col).lower() < other.text(col).lower()
        return a < b


def _sort_values(item: QTreeWidgetItem, name: str, kind: str, created: float, size: int, backed: bool):
    for col, value in enumerate((name.lower(), kind.lower(), created, size, int(backed))):
        item.setData(col, Qt.UserRole + 2, value)


class ImageDialog(QDialog):
    """A large preview of one image (double-click a row)."""

    def __init__(self, path: Path, parent=None):
        super().__init__(parent)
        self.setWindowTitle(path.name)
        self.resize(1100, 700)
        lay = QVBoxLayout(self)
        self.pix = QPixmap(str(path))
        self.view = QLabel()
        self.view.setAlignment(Qt.AlignCenter)
        self.view.setMinimumSize(320, 200)
        lay.addWidget(self.view, 1)
        row = QHBoxLayout()
        row.addWidget(label(f"{path.name} · {self.pix.width()} × {self.pix.height()}", muted=True))
        row.addStretch(1)
        show = QPushButton("Show in folder")
        show.clicked.connect(lambda: _show_in_explorer(path))
        row.addWidget(show)
        lay.addLayout(row)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if not self.pix.isNull():
            self.view.setPixmap(self.pix.scaled(self.view.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))


class ScreensPage(QWidget):
    filesChanged = Signal()      # something was backed up (moved) or recycled
    goTo = Signal(str, str)      # (tab: thumbnail | preview | youtube, file path)

    def __init__(self, pool: QThreadPool, cache: Path, settings):
        super().__init__()
        self.pool = pool
        self.cache = cache
        self.settings = settings
        self.rows: list[manage.Group] = []
        self.thumbs: dict[str, QPixmap] = {}
        self.busy = False
        self._sorted_once = False
        self.sel_types: set[str] = set()     # stat cards switched on
        self._icon_w = max(96, min(320, int(getattr(settings, "manager_icon", 160) or 160)))
        self._had_selection = False

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        split.setHandleWidth(6)
        outer.addWidget(split)

        # ---- main column
        main = QWidget()
        main.setObjectName("Stage")
        main.setAttribute(Qt.WA_StyledBackground, True)
        ml = QVBoxLayout(main)
        ml.setContentsMargins(16, 14, 16, 12)
        ml.setSpacing(10)
        stats = QWidget()
        self.stats = FlowLayout(stats, spacing=8)
        ml.addWidget(stats)

        bar = QHBoxLayout()
        self.type_box = QComboBox()
        self.type_box.setAccessibleName("File type")
        self.type_box.addItem("All files", "All")
        for t in manage.TYPES:
            self.type_box.addItem(manage.PLURAL[t], t)
        self.type_box.addItem("Orphaned files", "orphans")
        self.age_box = QComboBox()
        self.age_box.setAccessibleName("Date")
        for key, text in (("", "Any time"), ("new7", "Last 7 days"), ("old30", "Older than 30 days"),
                          ("old90", "Older than 90 days")):
            self.age_box.addItem(text, key)
        self.sort_box = QComboBox()
        self.sort_box.setAccessibleName("Sort")
        for key, text in (("date_desc", "Newest first"), ("date_asc", "Oldest first"), ("name_asc", "Name A–Z"),
                          ("name_desc", "Name Z–A"), ("size_desc", "Largest first")):
            self.sort_box.addItem(text, key)
        self.type_box.currentIndexChanged.connect(self._type_picked)
        for box in (self.age_box, self.sort_box):
            box.currentIndexChanged.connect(self._fill)
        for box in (self.type_box, self.age_box, self.sort_box):
            bar.addWidget(box)
        bar.addStretch(1)
        self.size_row = SliderRow("Thumbnail size", 96, 320, self._icon_w, lambda v: f"{v} px")
        self.size_row.setMinimumWidth(240)
        self.size_row.valueChanged.connect(self._icon_size)
        self.size_row.setVisible(False)
        bar.addWidget(self.size_row)
        self.view_seg = Segmented([("list", "List"), ("gallery", "Gallery")], "list")
        self.view_seg.changed.connect(self._set_view)
        bar.addWidget(self.view_seg)
        ml.addLayout(bar)

        self.views = QStackedWidget()
        self.tree = QTreeWidget()
        self.tree.setColumnCount(5)
        self.tree.setHeaderLabels(["Name", "Type", "Date", "Size", "Backed up"])
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tree.setIconSize(QSize(64, 36))
        self.tree.setUniformRowHeights(True)
        self.tree.setSortingEnabled(True)            # click a column heading to sort by it
        self.tree.header().setSortIndicatorShown(True)
        self.tree.header().setToolTip("Click a column heading to sort. Click again to reverse.")
        self.tree.setAlternatingRowColors(False)
        self.tree.setAccessibleName("Files in the screenshots folder")
        hdr = self.tree.header()
        hdr.setSectionResizeMode(0, QHeaderView.Stretch)
        for c in range(1, 5):
            hdr.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        self.tree.itemSelectionChanged.connect(self._selection_changed)
        self.tree.itemDoubleClicked.connect(lambda it, _c: self._open_large(it))
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(lambda pos: self._menu(self.tree, pos))
        self.views.addWidget(self.tree)
        self.gallery = QListWidget()
        self.gallery.setViewMode(QListView.IconMode)
        self._apply_icon_size()
        self.gallery.setResizeMode(QListView.Adjust)
        self.gallery.setMovement(QListView.Static)
        self.gallery.setWordWrap(True)
        self.gallery.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.gallery.itemSelectionChanged.connect(self._selection_changed)
        self.gallery.itemDoubleClicked.connect(self._open_large)
        self.gallery.setContextMenuPolicy(Qt.CustomContextMenu)
        self.gallery.customContextMenuRequested.connect(lambda pos: self._menu(self.gallery, pos))
        self.views.addWidget(self.gallery)
        ml.addWidget(self.views, 1)
        self.footer = label("", muted=True)
        ml.addWidget(self.footer)
        split.addWidget(main)

        # ---- right panel
        scroll = QScrollArea()
        scroll.setObjectName("SideScroll")
        scroll.setWidgetResizable(True)
        scroll.setMinimumWidth(380)
        side = QWidget()
        side.setObjectName("SideInner")
        rl = QVBoxLayout(side)
        rl.setContentsMargins(16, 16, 16, 16)
        rl.setSpacing(12)
        self.sel_label = label("", muted=True, wrap=True)
        rl.addWidget(self.sel_label)

        bk = QFrame()
        bk.setObjectName("ExportCard")
        bl = QVBoxLayout(bk)
        bl.setContentsMargins(14, 12, 14, 14)
        t = QLabel("Backup")
        t.setObjectName("StepTitle")
        bl.addWidget(t)
        frow = QHBoxLayout()
        self.backup_label = label("", muted=True, wrap=True)
        frow.addWidget(self.backup_label, 1)
        change = QPushButton("Change…")
        change.clicked.connect(self._choose_backup)
        frow.addWidget(change)
        bl.addLayout(frow)
        self.mode = Segmented([("copy", "Copy · keep both"), ("move", "Move · free space")],
                              "move" if settings.backup_move else "copy")
        self.mode.changed.connect(self._set_mode)
        bl.addWidget(self.mode)
        self.bk_scope = Segmented([("selected", "Selected"), ("all", "All")], "all")
        self.bk_scope.changed.connect(lambda _v: self._update_backup())
        bl.addWidget(self.bk_scope)
        self.backup_all_btn = QPushButton("Back up all")
        self.backup_all_btn.setObjectName("Primary")
        self.backup_all_btn.clicked.connect(self._backup_clicked)
        bl.addWidget(self.backup_all_btn)
        self.backup_note = label("", muted=True, wrap=True)
        bl.addWidget(self.backup_note)
        rl.addWidget(bk)

        cu = QFrame()
        cu.setObjectName("ExportCard")
        cl = QVBoxLayout(cu)
        cl.setContentsMargins(14, 12, 14, 14)
        t = QLabel("Recycle Bin")
        t.setObjectName("StepTitle")
        cl.addWidget(t)
        cl.addWidget(label("Files go to the Windows Recycle Bin, so you can restore them.", muted=True,
                           wrap=True))
        self.rc_scope = Segmented([("selected", "Selected"), ("rule", "Clean up by rule")], "rule")
        self.rc_scope.changed.connect(lambda _v: self._update_cleanup())
        cl.addWidget(self.rc_scope)
        self.clean_box = QComboBox()
        self.clean_box.setAccessibleName("Which files to clean up")
        for key, text in manage.CLEANUPS.items():
            self.clean_box.addItem(text, key)
        self.clean_box.currentIndexChanged.connect(self._update_cleanup)
        cl.addWidget(self.clean_box)
        self.clean_label = label("", muted=True, wrap=True)
        cl.addWidget(self.clean_label)
        self.clean_btn = QPushButton("Move to Recycle Bin…")
        self.clean_btn.clicked.connect(self._recycle_clicked)
        cl.addWidget(self.clean_btn)
        rl.addWidget(cu)
        rl.addStretch(1)
        scroll.setWidget(side)
        split.addWidget(scroll)
        split.setStretchFactor(0, 1)
        # Open the Backup / Clean up panel wide enough to show everything.
        side_w = max(380, side.sizeHint().width() + 30)
        scroll.setMinimumWidth(min(side_w, 520))
        split.setSizes([1000, side_w])
        self._selection_changed()

    # ---------------------------------------------------------------- data
    def refresh(self):
        folder = self.settings.source_dir
        self.rows = manage.scan(folder, self.settings.backup_dir) if folder else []
        self._fill_stats()
        self._fill()
        self._update_backup()
        self._update_cleanup()

    def _fill_stats(self):
        """Storage cards. Type cards are toggles: switch several on to mix types;
        "All files" clears the selection."""
        self.stats.clear()
        s = manage.summary(self.rows)
        orphans = self.type_box.currentData() == "orphans"
        for key in ["All"] + manage.TYPES:
            n, size = s[key]
            if key != "All" and n == 0 and key not in self.sel_types:
                continue
            card = QPushButton()
            card.setObjectName("StatCard")
            card.setCheckable(True)
            card.setCursor(Qt.PointingHandCursor)
            card.setChecked((key == "All" and not self.sel_types and not orphans) or key in self.sel_types)
            name = "All files" if key == "All" else manage.PLURAL[key]
            card.setAccessibleName(f"{name}: {n} files, {files.human_size(size)}")
            card.setToolTip("Show everything" if key == "All" else f"Show or hide {name.lower()} "
                                                                    "(pick several to mix types)")
            v = QVBoxLayout(card)
            v.setContentsMargins(12, 8, 12, 8)
            v.setSpacing(0)
            v.addWidget(label(name, muted=True))
            num = QLabel(f"{n}")
            num.setStyleSheet("font-size: 14pt; font-weight: 600; background: transparent;")
            v.addWidget(num)
            v.addWidget(label(files.human_size(size), muted=True))
            for i in range(v.count()):
                v.itemAt(i).widget().setAttribute(Qt.WA_TransparentForMouseEvents)
            card.setMinimumSize(card.sizeHint().expandedTo(QSize(110, 70)))
            card.clicked.connect(lambda _=False, k=key: self._card_clicked(k))
            self.stats.addWidget(card)

    def _card_clicked(self, key: str):
        if key == "All":
            self.sel_types.clear()
        elif key in self.sel_types:
            self.sel_types.discard(key)
        else:
            self.sel_types.add(key)
        self._sync_type_box()
        self._fill_stats()
        self._fill()

    def _sync_type_box(self):
        """Keep the type dropdown in step with the cards."""
        box = self.type_box
        box.blockSignals(True)
        multi = box.findData("multi")
        if multi >= 0:
            box.removeItem(multi)
        if len(self.sel_types) > 1:
            box.addItem(f"{len(self.sel_types)} types", "multi")
            box.setCurrentIndex(box.count() - 1)
        elif len(self.sel_types) == 1:
            box.setCurrentIndex(box.findData(next(iter(self.sel_types))))
        elif box.currentData() not in ("orphans",):
            box.setCurrentIndex(box.findData("All"))
        box.blockSignals(False)

    def _type_picked(self, _index):
        """Picking from the dropdown selects just that card (or none)."""
        data = self.type_box.currentData()
        if data == "multi":
            return
        self.sel_types = {data} if data in manage.TYPES else set()
        self._sync_type_box()
        self._fill_stats()
        self._fill()

    def _visible_rows(self) -> list[manage.Group]:
        t = self.type_box.currentData()
        age = self.age_box.currentData()
        if self.sel_types:
            wanted = lambda g: any(f.type in self.sel_types for f in g.files)   # noqa: E731
        elif t == "orphans":
            wanted = lambda g: bool(g.orphan)   # noqa: E731
        else:
            wanted = lambda g: True   # noqa: E731
        rows = [g for g in self.rows if wanted(g) and manage.matches_age(g, age)]
        key = self.sort_box.currentData()
        if key == "date_asc":
            rows.sort(key=lambda g: g.created)
        elif key == "name_asc":
            rows.sort(key=lambda g: g.name.lower())
        elif key == "name_desc":
            rows.sort(key=lambda g: g.name.lower(), reverse=True)
        elif key == "size_desc":
            rows.sort(key=lambda g: -g.size)
        else:
            rows.sort(key=lambda g: -g.created)
        return rows

    def _fill(self, *_):
        rows = self._visible_rows()
        self.tree.setSortingEnabled(False)          # add rows in the dropdown's order first
        self.tree.clear()
        self.gallery.clear()
        for g in rows:
            top = SortItem()
            top.setData(0, ROLE_GROUP, g)
            many = len(g.files) > 1
            top.setText(0, g.name)
            kind = g.type + (f" · {len(g.files)} files" if many else "")
            if g.orphan:
                kind += f" · ⚠ {g.orphan}"
                top.setToolTip(1, g.orphan)
            top.setText(1, kind)
            top.setText(2, _when(g.created))
            top.setText(3, files.human_size(g.size))
            top.setText(4, "✓" if g.backed_up else "—")
            top.setTextAlignment(3, Qt.AlignRight | Qt.AlignVCenter)
            _sort_values(top, g.name, kind, g.created, g.size, g.backed_up)
            self.tree.addTopLevelItem(top)
            if many:
                for f in sorted(g.files, key=lambda f: f.name.lower()):
                    child = SortItem([f.name, f.type, _when(f.created), files.human_size(f.size),
                                      "✓" if f.backed_up else "—"])
                    _sort_values(child, f.name, f.type, f.created, f.size, f.backed_up)
                    child.setData(0, ROLE_FILE, f)
                    child.setTextAlignment(3, Qt.AlignRight | Qt.AlignVCenter)
                    top.addChild(child)
            gi = QListWidgetItem(g.name if not many else f"{g.name}\n{len(g.files)} files")
            gi.setData(ROLE_GROUP, g)
            gi.setToolTip(f"{g.name}\n{kind}\n{files.human_size(g.size)}")
            self.gallery.addItem(gi)
            self._icon_for(g, top, gi)
        col, order = {"date_desc": (2, Qt.DescendingOrder), "date_asc": (2, Qt.AscendingOrder),
                      "name_asc": (0, Qt.AscendingOrder), "name_desc": (0, Qt.DescendingOrder),
                      "size_desc": (3, Qt.DescendingOrder)}.get(self.sort_box.currentData(),
                                                                 (2, Qt.DescendingOrder))
        # The dropdown sets the order; after that, a clicked heading stays until the dropdown changes.
        if self.sender() is self.sort_box or not self._sorted_once:
            self.tree.header().setSortIndicator(col, order)
        self._sorted_once = True
        self.tree.setSortingEnabled(True)
        total = len([f for g in self.rows for f in g.files])
        shown = sum(len(g.files) for g in rows)
        self.footer.setText(f"Showing {shown} of {total} files · double-click for a large preview"
                            if self.settings.source_dir else "Choose your screenshots folder in Settings")
        self._selection_changed()

    def _icon_for(self, g: manage.Group, tree_item, gallery_item):
        main = g.main
        if os.path.splitext(main.name)[1].lower() not in files.IMAGE_EXTS:
            return
        key = str(main.path)
        pix = self.thumbs.get(key)
        if pix is not None:
            tree_item.setIcon(0, QIcon(pix))
            gallery_item.setIcon(QIcon(pix))
            return
        job = Job(gallery_thumb, key, main.created, main.size, self.cache)
        job.signals.done.connect(self._thumb_ready)
        self.pool.start(job)

    def _thumb_ready(self, result):
        from .widgets import pil_to_pixmap
        path, img = result
        pix = pil_to_pixmap(img)
        self.thumbs[path] = pix
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            if str(it.data(0, ROLE_GROUP).main.path) == path:
                it.setIcon(0, QIcon(pix))
        for i in range(self.gallery.count()):
            it = self.gallery.item(i)
            if str(it.data(ROLE_GROUP).main.path) == path:
                it.setIcon(QIcon(pix))

    # ----------------------------------------------------------- selection
    def _set_view(self, view):
        self.views.setCurrentIndex(0 if view == "list" else 1)
        self.size_row.setVisible(view == "gallery")
        self._selection_changed()

    def _apply_icon_size(self):
        w = self._icon_w
        self.gallery.setIconSize(QSize(w, int(w * 9 / 16)))
        self.gallery.setGridSize(QSize(w + 16, int(w * 9 / 16) + 40))

    def _icon_size(self, v):
        self._icon_w = v
        self.settings.manager_icon = v
        self._apply_icon_size()
        self.gallery.doItemsLayout()

    def _target_image(self) -> Path | None:
        """The one image a "Go to" or "Send to" acts on, if exactly one is selected."""
        if self.views.currentIndex() == 0:
            items = self.tree.selectedItems()
            if len(items) != 1:
                return None
            f = items[0].data(0, ROLE_FILE) or items[0].data(0, ROLE_GROUP).main
        else:
            items = self.gallery.selectedItems()
            if len(items) != 1:
                return None
            f = items[0].data(ROLE_GROUP).main
        if os.path.splitext(f.name)[1].lower() not in files.IMAGE_EXTS:
            return None
        return Path(f.path)

    def _menu(self, view, pos):
        item = view.itemAt(pos)
        if item is None:
            return
        if not item.isSelected():
            view.clearSelection()
            item.setSelected(True)
        sel = self._selected_files()
        one = self._target_image()
        m = QMenu(self)
        m.addAction("Open large preview", lambda: self._open_large(item)).setEnabled(
            item is not None)
        m.addAction("Show in Explorer", lambda: _show_in_explorer(sel[0].path)).setEnabled(bool(sel))
        m.addSeparator()
        for text, key in (("Go to PDX Thumbnail", "thumbnail"), ("Go to PDX Preview", "preview")):
            m.addAction(text, lambda k=key: self.goTo.emit(k, str(one))).setEnabled(one is not None)
        m.addAction("Send to YouTube…", lambda: self._send_to_youtube(one)).setEnabled(one is not None)
        m.addSeparator()
        verb = "Move to backup" if self.settings.backup_move else "Back up"
        m.addAction(verb, lambda: self._backup(sel)).setEnabled(bool(sel) and not self.busy)
        m.addAction("Move to Recycle Bin…", lambda: self._recycle(sel)).setEnabled(bool(sel) and not self.busy)
        m.exec(view.viewport().mapToGlobal(pos))

    def _send_to_youtube(self, path: Path | None):
        if path is None:
            return
        name, ok = QInputDialog.getText(
            self, "Send to YouTube", "Project name for this capture (used in the file name):",
            text=youtube.guess_map_name(path))
        if not ok:
            return
        try:
            cap = youtube.make_capture(path, self.settings.source_dir, name.strip())
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Send to YouTube", f"Couldn't make the capture:\n\n{exc}")
            return
        self.refresh()
        self.filesChanged.emit()
        self.footer.setText(f"Made {cap.name} for the YouTube tab")
        self.goTo.emit("youtube", str(cap))

    def _selected_files(self) -> list[manage.FileInfo]:
        """Selected rows: a whole capture by default, or single files picked inside one."""
        out: list[manage.FileInfo] = []
        seen = set()
        if self.views.currentIndex() == 0:
            for it in self.tree.selectedItems():
                f = it.data(0, ROLE_FILE)
                picked = [f] if f is not None else it.data(0, ROLE_GROUP).files
                for f in picked:
                    if f.path not in seen:
                        seen.add(f.path)
                        out.append(f)
        else:
            for it in self.gallery.selectedItems():
                for f in it.data(ROLE_GROUP).files:
                    if f.path not in seen:
                        seen.add(f.path)
                        out.append(f)
        return out

    def _selection_changed(self):
        if not hasattr(self, "rc_scope"):
            return
        sel = self._selected_files()
        if sel:
            self.sel_label.setText(f"{manage.describe(sel)} selected · "
                                   f"{files.human_size(sum(f.size for f in sel))}")
        else:
            self.sel_label.setText("Nothing selected. Ctrl- or Shift-click to pick several; "
                                   "right-click a file for more.")
        if bool(sel) != self._had_selection:    # follow the selection: picked files first
            self._had_selection = bool(sel)
            self.bk_scope.set_value("selected" if sel else "all")
            self.rc_scope.set_value("selected" if sel else "rule")
        self._update_backup()
        self._update_cleanup()

    def _open_selected(self):
        sel = self._selected_files()
        if sel:
            _show_in_explorer(sel[0].path)

    def _open_large(self, item, *_):
        g = item.data(0, ROLE_GROUP) if isinstance(item, QTreeWidgetItem) else item.data(ROLE_GROUP)
        f = item.data(0, ROLE_FILE) if isinstance(item, QTreeWidgetItem) else None
        target = (f or (g.main if g else None))
        if target is None:
            return
        if os.path.splitext(target.name)[1].lower() in files.IMAGE_EXTS:
            ImageDialog(target.path, self).exec()
        else:
            _show_in_explorer(target.path)

    # --------------------------------------------------------------- backup
    def _choose_backup(self):
        start = self.settings.backup_dir or str(Path.home())
        d = QFileDialog.getExistingDirectory(self, "Backup folder", start)
        if d:
            self.settings.backup_dir = d
            self.settings.save()
            self.refresh()

    def _set_mode(self, mode):
        self.settings.backup_move = mode == "move"
        self.settings.save()
        self._update_backup()

    def _update_backup(self):
        b = self.settings.backup_dir
        self.backup_label.setText(files.display_path(b) if b else "No backup folder yet")
        every = [f for g in self.rows for f in g.files]
        new = [f for f in every if not f.backed_up]
        verb = "Move" if self.settings.backup_move else "Back up"
        if self.bk_scope.value() == "selected":
            picked = [f for f in self._selected_files() if not f.backed_up]
            self.backup_all_btn.setEnabled(bool(picked) and not self.busy)
            self.backup_all_btn.setText(f"{verb} {len(picked)} selected" if picked else f"{verb} selected")
        else:
            self.backup_all_btn.setEnabled(bool(b) and bool(new) and not self.busy)
            self.backup_all_btn.setText(f"{verb} all ({len(new)} new)" if b else f"{verb} all")
        if not b:
            self.backup_note.setText("Choose a backup folder to start.")
        else:
            done = len(every) - len(new)
            self.backup_note.setText(f"{done} files are already backed up and will be skipped."
                                     if done else "Files already in the backup folder are skipped.")

    def _backup(self, file_list):
        if not self.settings.backup_dir:
            self._choose_backup()
            if not self.settings.backup_dir:
                return
        todo = [f for f in file_list if not f.backed_up]
        if not todo:
            self.footer.setText("Everything selected is already backed up.")
            return
        move = self.settings.backup_move
        if move:
            size = files.human_size(sum(f.size for f in todo))
            if QMessageBox.question(self, "Move to backup",
                                    f"Move {manage.describe(todo)} ({size}) to the backup folder? "
                                    f"They'll no longer be in the screenshots folder.") != QMessageBox.Yes:
                return
        self._set_busy(True, "Backing up…")
        job = Job(manage.backup, todo, self.settings.backup_dir, move)
        job.signals.done.connect(self._backup_done)
        job.signals.failed.connect(self._failed)
        self.pool.start(job)

    def _backup_done(self, res):
        self._set_busy(False)
        n = res["copied"] + res["moved"]
        text = f"{'Moved' if res['moved'] else 'Backed up'} {n} file{'s' if n != 1 else ''}"
        if res["skipped"]:
            text += f" · {res['skipped']} already backed up"
        if res["renamed"]:
            text += f" · {len(res['renamed'])} saved with a number (name taken)"
        if res["failed"]:
            QMessageBox.warning(self, "Backup", "Some files couldn't be backed up:\n\n" + "\n".join(res["failed"][:10]))
        self.refresh()
        self.footer.setText(text)
        if res["moved"]:
            self.filesChanged.emit()

    # -------------------------------------------------------------- recycle
    def _cleanup_targets(self):
        if self.rc_scope.value() == "selected":
            return self._selected_files()
        return manage.cleanup_files(self.rows, self.clean_box.currentData())

    def _update_cleanup(self, *_):
        by_rule = self.rc_scope.value() != "selected"
        self.clean_box.setVisible(by_rule)
        chosen = self._cleanup_targets()
        if chosen:
            self.clean_label.setText(f"Matches {manage.describe(chosen)} · "
                                     f"{files.human_size(sum(f.size for f in chosen))}")
            self.clean_btn.setText(f"Move {len(chosen)} file{'s' if len(chosen) != 1 else ''} to Recycle Bin…")
        else:
            self.clean_label.setText("Nothing matches." if by_rule else "Select files on the left first.")
            self.clean_btn.setText("Move to Recycle Bin…")
        self.clean_btn.setEnabled(bool(chosen) and not self.busy)

    def _recycle_clicked(self):
        if self.rc_scope.value() == "selected":
            self._recycle(self._selected_files())
            return
        choice = self.clean_box.currentData()
        extra = ("Those shots can no longer be re-edited in the YouTube tab." if choice == "layouts" else "")
        self._recycle(manage.cleanup_files(self.rows, choice), extra)

    def _backup_clicked(self):
        if self.bk_scope.value() == "selected":
            self._backup(self._selected_files())
        else:
            self._backup([f for g in self.rows for f in g.files])

    def _recycle(self, file_list, extra: str = ""):
        if not file_list:
            return
        size = files.human_size(sum(f.size for f in file_list))
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle("Move to Recycle Bin")
        box.setText(f"Move {manage.describe(file_list)} ({size}) to the Recycle Bin?")
        info = ["You can restore them from the Recycle Bin."]
        not_backed = [f for f in file_list if not f.backed_up]
        if extra:
            info.insert(0, extra)
        if self.settings.backup_dir and not_backed:
            info.insert(0, f"{len(not_backed)} of these aren't backed up yet.")
        elif not self.settings.backup_dir:
            info.insert(0, "You haven't set a backup folder, so none of these are backed up.")
        box.setInformativeText("\n".join(info))
        go = box.addButton("Move to Recycle Bin", QMessageBox.DestructiveRole)
        first = box.addButton("Back up first", QMessageBox.ActionRole) if not_backed else None
        box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(QMessageBox.Cancel)
        box.exec()
        clicked = box.clickedButton()
        if first is not None and clicked == first:
            self._backup(not_backed)
            return
        if clicked != go:
            return
        self._set_busy(True, "Moving to the Recycle Bin…")
        job = Job(send_to_recycle_bin, [f.path for f in file_list])
        job.signals.done.connect(lambda _r: self._recycled(len(file_list)))
        job.signals.failed.connect(self._failed)
        self.pool.start(job)

    def _recycled(self, n):
        self._set_busy(False)
        self.refresh()
        self.footer.setText(f"Moved {n} file{'s' if n != 1 else ''} to the Recycle Bin")
        self.filesChanged.emit()

    # ---------------------------------------------------------------- misc
    def _set_busy(self, busy: bool, text: str = ""):
        self.busy = busy
        if text:
            self.footer.setText(text)
        self._selection_changed()
        self._update_backup()
        self._update_cleanup()

    def _failed(self, msg):
        self._set_busy(False)
        self.refresh()
        title = "Recycle Bin" if "Recycle" in msg or "RecycleError" in msg else "ModShot"
        QMessageBox.warning(self, title, f"That didn't work:\n\n{msg}")


__all__ = ["ScreensPage", "RecycleError"]
