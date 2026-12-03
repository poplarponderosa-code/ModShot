"""The YouTube tab: finish captures from the Video Thumbnail Overlay mod.

The mod saves a clean 16:9 shot plus a layout file. This tab lists complete
captures (live, while ModShot is open), places the layout's layers with real
Windows fonts, lets you adjust them, saves the layout back or as a preset, and
exports the final YouTube_<Name> image.
"""
from __future__ import annotations

import copy
import datetime as dt
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QFileSystemWatcher, QSize, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QComboBox, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMenu, QMessageBox, QPushButton, QScrollArea,
                               QSplitter, QToolButton, QVBoxLayout, QWidget, QWidgetAction)

from ..core import files, layout, youtube
from ..core.manage import group_key
from ..core.export import encode, write_file
from ..core.history import History
from ..core.recycle import RecycleError, send_to_recycle_bin
from ..core.model import ExportSettings, ThumbnailProject
from ..core.render import clamp_crop, render
from ..core.youtube import YOUTUBE_LIMIT, Capture, export_path, list_captures, next_free, size_options
from .preview import PreviewCanvas
from .steps import LogoPanel, TextPanel
from .widgets import Collapsible, Segmented, SizePicker, SliderRow, StepCard, SwitchRow, UndoBar, label, pil_to_pixmap, pil_to_qimage
from .workers import Job, gallery_thumb, load_source


def _when(ts: float) -> str:
    d = dt.datetime.fromtimestamp(ts)
    if d.date() == dt.date.today():
        return f"Today {d:%H:%M}"
    return f"{d:%b %d, %H:%M}"


class GuidesPanel(QWidget):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.guides = dict(layout.DEFAULT_GUIDES)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        lay.addWidget(label("Guides only show here; they're never in the exported image.", muted=True,
                            wrap=True))
        self.rows = {}
        for key, text in (("thirds", "Rule of thirds"), ("centre", "Centre lines"),
                          ("safe_margin", "Safe margin"), ("timestamp_zone", "Timestamp zone (bottom-right)")):
            row = SwitchRow(text, False)
            row.switch.toggled.connect(lambda on, k=key: self._set(k, on))
            lay.addWidget(row)
            self.rows[key] = row
        self.margin = SliderRow("Safe margin size", 1, 15, 5, lambda v: f"{v}%")
        self.margin.valueChanged.connect(lambda v: self._set("safe_margin_pct", v))
        lay.addWidget(self.margin)
        self._loading = False

    def load(self, guides: dict):
        self._loading = True
        self.guides = {**layout.DEFAULT_GUIDES, **(guides or {})}
        for key, row in self.rows.items():
            row.switch.setChecked(bool(self.guides.get(key)))
        self.margin.set_value(int(self.guides.get("safe_margin_pct", 5)))
        self._loading = False

    def _set(self, key, value):
        if self._loading:
            return
        self.guides[key] = value
        self.changed.emit()

    def summary(self) -> str:
        on = [n for k, n in (("thirds", "thirds"), ("centre", "centre"), ("safe_margin", "safe margin"),
                             ("timestamp_zone", "timestamp")) if self.guides.get(k)]
        return ", ".join(on).capitalize() if on else "Off"


class YouTubePage(QWidget):
    countChanged = Signal(int)       # new, unopened captures (for the tab name)
    filesChanged = Signal()

    def __init__(self, host, pool: QThreadPool, cache: Path, settings):
        """host provides: fonts, logos, font_names, default_font, shared_logo_entries()."""
        super().__init__()
        self.host = host
        self.pool = pool
        self.cache = cache
        self.settings = settings
        self.captures: list[Capture] = []
        self.known: set[str] | None = None
        self.new_keys: set[str] = set()
        self.thumbs: dict[str, object] = {}
        self.current: Capture | None = None
        self.doc: dict | None = None
        self.project = ThumbnailProject()
        self.project.lines = []
        self.full: Image.Image | None = None
        self.proxy: Image.Image | None = None
        self.dirty = False
        self.opened_without_fonts = False
        self.render_size = (960, 540)

        self.watcher = QFileSystemWatcher(self)
        self.watcher.directoryChanged.connect(lambda _p: self.debounce.start())
        self.debounce = QTimer(self)
        self.debounce.setSingleShot(True)
        self.debounce.setInterval(800)       # Windows sends several events while a file is written
        self.debounce.timeout.connect(lambda: self.rescan(mark_new=True))
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(10)
        self.timer.timeout.connect(self._render)
        self.history = History()
        self._restoring = False
        self.commit_timer = QTimer(self)
        self.commit_timer.setSingleShot(True)
        self.commit_timer.setInterval(400)
        self.commit_timer.timeout.connect(self._commit)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        split.setHandleWidth(6)
        outer.addWidget(split)

        # ---- left: steps
        scroll = QScrollArea()
        scroll.setObjectName("SideScroll")
        scroll.setWidgetResizable(True)
        scroll.setMinimumWidth(380)
        inner = QWidget()
        inner.setObjectName("SideInner")
        il = QVBoxLayout(inner)
        il.setContentsMargins(16, 16, 16, 16)
        il.setSpacing(8)
        il.addWidget(label("Project name", field=True))
        self.name_edit = QLineEdit()
        self.name_edit.setObjectName("NameField")
        self.name_edit.setAccessibleName("Project name for this shot")
        self.name_edit.setPlaceholderText("From the shot's layout file")
        self.name_edit.textEdited.connect(self._name_edited)
        il.addWidget(self.name_edit)
        il.addWidget(label("Used for the YouTube_<Name> file and any text that follows the name", muted=True,
                           wrap=True))
        il.addSpacing(6)
        il.addWidget(label("STEPS", section=True))

        shot = QWidget()
        sl = QVBoxLayout(shot)
        sl.setContentsMargins(0, 0, 0, 0)
        self.shot_list = QListWidget()
        self.shot_list.setIconSize(QSize(96, 54))
        self.shot_list.setMinimumHeight(220)
        self.shot_list.setAccessibleName("Captures from Video Thumbnail Overlay, newest first")
        self.shot_list.currentItemChanged.connect(self._picked)
        sl.addWidget(self.shot_list)
        self.shot_hint = label("", muted=True, wrap=True)
        sl.addWidget(self.shot_hint)
        # Works without the mod too: turn any screenshot into a shot to edit here.
        add_btn = QPushButton("New shot from a screenshot…")
        add_btn.setToolTip("Copy a screenshot into a new YouTube shot (no mod needed)")
        add_btn.clicked.connect(self._new_from_file)
        sl.addWidget(add_btn)

        self.text_panel = TextPanel()
        self.text_panel.changed.connect(self._edited)
        self.logo_panel = LogoPanel(auto_add=False)
        self.logo_panel.changed.connect(self._edited)
        self.guides_panel = GuidesPanel()
        self.guides_panel.changed.connect(self._guides_changed)

        presets = QWidget()
        pl = QVBoxLayout(presets)
        pl.setContentsMargins(0, 0, 0, 0)
        prow = QHBoxLayout()
        self.preset_box = QComboBox()
        self.preset_box.setAccessibleName("Preset")
        prow.addWidget(self.preset_box, 1)
        apply_btn = QPushButton("Apply")
        apply_btn.setToolTip("Replace this shot's layers with the preset's (the project name is kept)")
        apply_btn.clicked.connect(self._apply_preset)
        prow.addWidget(apply_btn)
        del_btn = QPushButton("Delete")
        del_btn.setToolTip("Move this preset to the Recycle Bin")
        del_btn.clicked.connect(self._delete_preset)
        prow.addWidget(del_btn)
        pl.addLayout(prow)
        brow = QHBoxLayout()
        self.save_btn = QPushButton("Save layout")
        self.save_btn.setToolTip("Write your changes back to this shot's layout file")
        self.save_btn.clicked.connect(self.save_layout)
        save_preset = QPushButton("Save as preset…")
        save_preset.clicked.connect(self._save_preset)
        brow.addWidget(self.save_btn)
        brow.addWidget(save_preset)
        pl.addLayout(brow)
        self.preset_hint = label("", muted=True, wrap=True)
        pl.addWidget(self.preset_hint)

        self.cards: list[StepCard] = []
        # Same order as the PDX tabs: picture first, then images, then text.
        for i, (panel, title) in enumerate([(shot, "Shot"), (self.logo_panel, "Images"),
                                            (self.text_panel, "Text"), (presets, "Layout and presets")]):
            card = StepCard(i + 1, title)
            card.add(panel)
            card.headerClicked.connect(lambda i=i: self._toggle_card(i))
            il.addWidget(card)
            self.cards.append(card)
        il.addStretch(1)

        export_card = QFrame()
        export_card.setObjectName("ExportCard")
        el = QVBoxLayout(export_card)
        el.setContentsMargins(14, 12, 14, 14)
        el.setSpacing(10)
        top = QHBoxLayout()
        t = QLabel("Export")
        t.setObjectName("StepTitle")
        top.addWidget(t)
        top.addStretch(1)
        self.fmt = Segmented([("jpg", "JPG"), ("png", "PNG")], "png")
        self.fmt.changed.connect(self._fmt)
        top.addWidget(self.fmt)
        el.addLayout(top)
        self.size_box = SizePicker()
        self.size_box.changed.connect(self._size)
        el.addWidget(self.size_box)
        more = Collapsible("More options · quality")
        self.quality = SliderRow("JPG quality", 40, 100, 92, str)
        self.quality.valueChanged.connect(lambda v: setattr(self.project.export, "quality", v))
        self.quality.setVisible(False)
        more.add(self.quality)
        self.png_note = label("PNG is lossless, so there's no quality setting.", muted=True, wrap=True)
        more.add(self.png_note)
        reset = QPushButton("Reset to defaults")
        reset.clicked.connect(self._reset_export)
        more.add(reset)
        more.add(label("Defaults: original size, PNG.", muted=True, wrap=True))
        el.addWidget(more)
        self.file_label = label("", muted=True, wrap=True)
        el.addWidget(self.file_label)
        self.export_btn = QPushButton("Export YouTube thumbnail")
        self.export_btn.setObjectName("Primary")
        self.export_btn.setCursor(Qt.PointingHandCursor)
        self.export_btn.clicked.connect(self.export)
        el.addWidget(self.export_btn)
        il.addWidget(export_card)
        scroll.setWidget(inner)
        split.addWidget(scroll)

        # ---- right: preview
        stage = QWidget()
        stage.setObjectName("Stage")
        stage.setAttribute(Qt.WA_StyledBackground, True)
        rl = QVBoxLayout(stage)
        rl.setContentsMargins(16, 10, 16, 10)
        top = QHBoxLayout()
        self.top_label = label("Preview", muted=True)
        top.addWidget(self.top_label)
        top.addStretch(1)
        # Guides sit by the preview, where they're seen (never in the exported image).
        self.guides_btn = QToolButton()
        self.guides_btn.setText("Guides")
        self.guides_btn.setToolTip("Guides show only in this preview")
        self.guides_btn.setPopupMode(QToolButton.InstantPopup)
        gmenu = QMenu(self.guides_btn)
        holder = QWidget()
        hl = QVBoxLayout(holder)
        hl.setContentsMargins(12, 10, 12, 10)
        hl.addWidget(self.guides_panel)
        holder.setMinimumWidth(300)
        act = QWidgetAction(gmenu)
        act.setDefaultWidget(holder)
        gmenu.addAction(act)
        self.guides_btn.setMenu(gmenu)
        top.addWidget(self.guides_btn)
        self.undo_bar = UndoBar()
        self.undo_bar.undo.connect(self.undo)
        self.undo_bar.redo.connect(self.redo)
        self.undo_bar.set_state(False, False)
        top.addWidget(self.undo_bar)
        rl.addLayout(top)
        self.warn = QLabel("")
        self.warn.setProperty("warn", True)
        self.warn.setWordWrap(True)
        self.warn.setVisible(False)
        rl.addWidget(self.warn)
        self.canvas = PreviewCanvas()
        self.canvas.set_aspect(16 / 9)
        self.canvas.set_message("Pick a capture in step 1")
        self.canvas.layerMoved.connect(self._moved)
        self.canvas.dragFinished.connect(self._drag_done)
        self.canvas.deleteRequested.connect(self._delete)
        self.canvas.renderSizeChanged.connect(self._render_size)
        rl.addWidget(self.canvas, 1)
        self.status = label("Drag text or images to move them; arrow keys nudge the one you clicked, Delete removes it "
                            "(Shift for bigger steps).", muted=True)
        rl.addWidget(self.status)
        split.addWidget(stage)
        split.setStretchFactor(1, 1)
        split.setSizes([440, 900])

        self._toggle_card(0)
        self._set_editing(False)

    # --------------------------------------------------------------- host
    def set_fonts(self, names, default):
        self.text_panel.set_fonts(names, default)
        if self.current and self.opened_without_fonts and not self.dirty:
            self._open(self.current, force=True)      # place the real fonts now they're known

    def refresh_logos(self):
        self.logo_panel.set_library(self.host.shared_logo_entries())

    def watch(self):
        """(Re)watch the screenshots folder for new captures."""
        folder = self.settings.source_dir
        if self.watcher.directories():
            self.watcher.removePaths(self.watcher.directories())
        if folder and Path(folder).is_dir():
            self.watcher.addPath(folder)
        self.known = None
        self.rescan(mark_new=False)

    # ------------------------------------------------------------- list
    def rescan(self, mark_new: bool = True):
        folder = self.settings.source_dir
        caps = list_captures(folder) if folder else []
        keys = {c.key for c in caps}
        if self.known is not None and mark_new:
            self.new_keys |= keys - self.known
        self.new_keys &= keys
        self.known = keys
        self.captures = caps
        # The mod writes the layout file just after the PNG: if the open shot was blank
        # and untouched, and its layout has now arrived, open it again with its layers.
        if self.current and not self.current.has_layout and not self.dirty:
            fresh = next((c for c in caps if c.key == self.current.key), None)
            if fresh is not None and fresh.has_layout:
                self._open(fresh, force=True)
        self._fill_list()
        self._fill_presets()
        self.countChanged.emit(len(self.new_keys))

    def _fill_list(self):
        keep = self.current.key if self.current else None
        self.shot_list.blockSignals(True)
        self.shot_list.clear()
        for c in self.captures:
            new = c.key in self.new_keys
            it = QListWidgetItem(("●  New shot\n" if new else "") + f"{c.image.stem}\n{_when(c.created)}"
                                 + ("" if c.has_layout else " · no layout yet"))
            it.setData(Qt.UserRole, c.key)
            it.setToolTip(c.image.name)
            pix = self.thumbs.get(str(c.thumb))
            if pix is not None:
                it.setIcon(QIcon(pix))
            else:
                try:
                    st = c.thumb.stat()
                    job = Job(gallery_thumb, str(c.thumb), files.file_created_time(st), st.st_size,
                              self.cache)
                    job.signals.done.connect(self._thumb_ready)
                    self.pool.start(job)
                except OSError:
                    pass
            self.shot_list.addItem(it)
            if c.key == keep:
                self.shot_list.setCurrentItem(it)
        self.shot_list.blockSignals(False)
        n = len(self.captures)
        self.cards[0].set_summary(f"{self.current.image.stem}" if self.current else
                                  (f"{n} capture{'s' if n != 1 else ''} · pick one" if n else "No captures yet"))
        self.shot_hint.setText("" if n else "No shots yet. Take one in photo mode with the Video Thumbnail "
                                            "Overlay mod (it appears here automatically), or start from "
                                            "any screenshot below.")

    def _thumb_ready(self, result):
        path, img = result
        pix = pil_to_pixmap(img)
        self.thumbs[path] = pix
        for i in range(self.shot_list.count()):
            it = self.shot_list.item(i)
            c = self._capture(it.data(Qt.UserRole))
            if c and str(c.thumb) == path:
                it.setIcon(QIcon(pix))

    def _new_from_file(self):
        folder = self.settings.source_dir
        if not folder or not Path(folder).is_dir():
            QMessageBox.information(self, "YouTube", "Choose your screenshots folder in Settings first.")
            return
        path, _ = QFileDialog.getOpenFileName(self, "Pick a screenshot", folder,
                                              "Images (*.png *.jpg *.jpeg)")
        if not path:
            return
        name, ok = QInputDialog.getText(self, "New YouTube shot",
                                        "Project name for this shot (used in the file name):",
                                        text=youtube.guess_map_name(path))
        if not ok:
            return
        try:
            png = youtube.make_capture(path, folder, name.strip())
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "YouTube", f"Couldn't make the shot:\n\n{exc}")
            return
        self.open_capture(png)

    def open_capture(self, image: str | Path):
        """Open a capture by its image file (used by Screenshot Manager's "Send to YouTube")."""
        self.rescan(mark_new=False)
        cap = self._capture(group_key(Path(image).name))
        if cap is None or not self.maybe_save():
            return
        self._open(cap)
        self._fill_list()

    def _capture(self, key) -> Capture | None:
        return next((c for c in self.captures if c.key == key), None)

    def _picked(self, it, _prev=None):
        if it is None:
            return
        cap = self._capture(it.data(Qt.UserRole))
        if cap is None or (self.current and cap.key == self.current.key):
            return
        if not self.maybe_save():
            self._fill_list()     # put the selection back
            return
        self._open(cap)

    # ------------------------------------------------------------- open
    def _open(self, cap: Capture, force: bool = False):
        if cap.has_layout:
            try:
                doc = layout.load(cap.layout)
            except layout.LayoutError as exc:
                QMessageBox.warning(self, "YouTube", str(exc))
                return
        else:     # the mod can skip the layout file: start with no layers (saved on Save layout)
            doc = youtube.blank_layout(cap.image)
        self.current, self.doc = cap, doc
        self.opened_without_fonts = not self.host.font_names
        project = ThumbnailProject(name=doc.get("map_name", "") or "")
        lines, logos, warnings = layout.to_layers(doc, self.host.fonts.fonts, project.name)
        project.lines, project.logos = lines, logos
        img = doc.get("image") or {}
        w, h = int(img.get("width") or 1920), int(img.get("height") or 1080)
        project.export = ExportSettings(fmt="png", width=w, height=h, auto_quality=False, quality=92)
        self.project = project
        self.fmt.set_value("png")
        self.quality.set_value(92)
        self.quality.setVisible(False)
        self.png_note.setVisible(True)
        self.guides_panel.load(doc.get("guides"))
        self._show_warnings([] if self.opened_without_fonts else warnings)
        self.dirty = False
        if cap.key in self.new_keys:
            self.new_keys.discard(cap.key)
            self.countChanged.emit(len(self.new_keys))
            self._fill_list()
        self.name_edit.setText(project.name)
        self._load_panels()
        self._set_editing(True)
        self.commit_timer.stop()
        self.history.reset(self._state())     # each capture has its own undo history
        self.undo_bar.set_state(False, False)
        if not force or self.full is None:
            self.full = self.proxy = None
            self.canvas.set_image(None)
            self.canvas.set_message("Loading…")
            job = Job(load_source, str(cap.image))
            job.signals.done.connect(self._loaded)
            job.signals.failed.connect(lambda msg: self.status.setText(f"Couldn't open the shot ({msg})"))
            self.pool.start(job)
        self._update()

    def _loaded(self, result):
        path, full, proxy = result
        if not self.current or Path(path) != self.current.image:
            return
        self.full, self.proxy = full, proxy
        self.canvas.set_aspect(full.width / full.height)
        self._fill_sizes()
        self.status.setText(f"{self.current.image.name} · {full.width} × {full.height}")
        self._update()

    def _fill_sizes(self):
        w, h = (self.full.size if self.full else (self.project.export.width, self.project.export.height))
        self.size_box.set_options(size_options(w, h), (w, h))     # Original: no resizing
        self.project.export.width, self.project.export.height = w, h

    def _show_warnings(self, warnings: list[str]):
        self.warn.setText("\n".join(f"⚠ {w}" for w in warnings))
        self.warn.setVisible(bool(warnings))

    def _load_panels(self):
        self.text_panel.current = 0
        self.logo_panel.current = 0
        self.text_panel.set_project(self.project)
        self.logo_panel.set_library(self.host.shared_logo_entries())
        self.logo_panel.set_project(self.project)

    def _set_editing(self, on: bool):
        for card in self.cards[1:]:
            card.setEnabled(on)
        self.export_btn.setEnabled(on)
        self.name_edit.setEnabled(on)
        self.guides_btn.setEnabled(on)

    # ------------------------------------------------------------ editing
    def _toggle_card(self, index: int):
        opening = not self.cards[index].is_open()
        for i, c in enumerate(self.cards):
            c.set_open(opening and i == index)

    def _edited(self):
        self.dirty = True
        self._update()

    def _guides_changed(self):
        self.dirty = True
        self._update()

    def _name_edited(self, text):
        self.project.name = text
        for line in self.project.lines:
            if line.follow_name:
                line.text = text
        self.text_panel.refresh()
        self.dirty = True
        self._update()

    def _moved(self, kind, index, cx, cy):
        if kind == "text" and index < len(self.project.lines):
            line = self.project.lines[index]
            line.cx, line.cy = cx, cy
            self.text_panel.current = index
        elif kind == "logo" and index < len(self.project.logos):
            layer = self.project.logos[index]
            layer.anchor, layer.cx, layer.cy = "custom", cx, cy
            self.logo_panel.current = index
        self.dirty = True
        self._render()

    def _drag_done(self):
        self.text_panel.refresh()
        self.logo_panel.refresh()
        self._update()

    def _update(self):
        if self.current and not self._restoring:
            self.commit_timer.start()
        self.canvas.set_layout_guides(self.guides_panel.guides if self.current else None)
        if self.current:
            self.cards[0].set_summary(self.current.image.stem)
            self.cards[1].set_summary(self.logo_panel.summary())
            self.cards[2].set_summary(self.text_panel.summary())
        g = self.guides_panel.summary()
        self.guides_btn.setText("Guides" if g == "Off" else f"Guides · {g.lower()}")
        self.cards[3].set_summary("Unsaved changes" if self.dirty else
                                  (f"From “{self.doc.get('preset')}”" if self.doc and self.doc.get("preset")
                                   else "Saved"))
        self.save_btn.setEnabled(self.dirty)
        ex = self.project.export
        self.top_label.setText(f"Preview · {ex.width} × {ex.height}" + (" · unsaved changes" if self.dirty else ""))
        folder = self.settings.export_dir()
        if self.current and folder:
            target, exists = export_path(folder, self.project.name, ex.fmt)
            self.file_label.setText(f"Saves {target.name}" + (" (already exists: you'll be asked)" if exists
                                                              else "") + f" to {files.display_path(folder)}")
        else:
            self.file_label.setText("")
        self.timer.start()

    # ---------------------------------------------------------- undo/redo
    def _state(self):
        return (self.project, dict(self.guides_panel.guides))

    def _commit(self):
        if self.current is None:
            return
        self.history.record(self._state())
        self.undo_bar.set_state(self.history.can_undo(), self.history.can_redo())

    def _restore(self, state):
        if state is None or self.current is None:
            return
        self.commit_timer.stop()
        self._restoring = True
        try:
            self.project, guides = state
            self.guides_panel.load(guides)
            self.name_edit.setText(self.project.name)
            self._load_panels()
            self.dirty = True
            self._update()
        finally:
            self._restoring = False
        self.undo_bar.set_state(self.history.can_undo(), self.history.can_redo())

    def undo(self):
        if self.commit_timer.isActive():
            self.commit_timer.stop()
            self._commit()
        self._restore(self.history.undo())

    def redo(self):
        self._restore(self.history.redo())

    def _delete(self, kind, index):
        self._commit()                      # anything pending becomes its own step first
        if kind == "text" and index < len(self.project.lines):
            del self.project.lines[index]
        elif kind == "logo" and index < len(self.project.logos):
            del self.project.logos[index]
        else:
            return
        self.text_panel.current = self.logo_panel.current = 0
        self._load_panels()
        self.dirty = True
        self.status.setText("Removed. Ctrl+Z to undo.")
        self._update()
        self.commit_timer.stop()
        self._commit()

    # ------------------------------------------------------------ preview
    def _render_size(self, w, h):
        self.render_size = (w, h)
        self.timer.start()

    def _render(self):
        if self.proxy is None or self.current is None:
            return
        clamp_crop(self.project.crop, *self.proxy.size, self.project.aspect)
        w = self.render_size[0]
        h = max(1, int(round(w * self.project.export.height / self.project.export.width)))
        img, hits = render(self.project, self.proxy, w, h, self.host.fonts, self.host.logos, fast=True)
        self.canvas.set_image(pil_to_qimage(img), hits)

    # ------------------------------------------------------- save / presets
    def save_layout(self) -> bool:
        if not self.current or self.doc is None:
            return False
        doc = layout.make_doc(self.project, self.host.fonts.fonts, base=self.doc,
                              guides=dict(self.guides_panel.guides))
        try:
            layout.save(self.current.layout, doc)
        except (OSError, layout.LayoutError) as exc:
            QMessageBox.warning(self, "YouTube", f"Couldn't save the layout:\n\n{exc}")
            return False
        self.doc = doc
        self.dirty = False
        self.current.has_layout = True
        self.status.setText(f"Saved {self.current.layout.name}")
        self._update()
        return True

    def maybe_save(self) -> bool:
        """Ask about unsaved changes. False means stay put."""
        if not self.dirty or not self.current:
            return True
        box = QMessageBox(QMessageBox.Question, "Unsaved changes",
                          f"Save your changes to {self.current.layout.name}?", parent=self)
        save = box.addButton("Save", QMessageBox.AcceptRole)
        discard = box.addButton("Don't save", QMessageBox.DestructiveRole)
        box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(save)
        box.exec()
        if box.clickedButton() == save:
            return self.save_layout()
        if box.clickedButton() == discard:
            self.dirty = False
            return True
        return False

    def _fill_presets(self):
        current = self.preset_box.currentText()
        self.preset_box.clear()
        newer: list = []
        presets = layout.list_presets(self.settings.data_dir, too_new=newer)
        for name, path in presets:
            self.preset_box.addItem(name, str(path))
        idx = self.preset_box.findText(current)
        if idx >= 0:
            self.preset_box.setCurrentIndex(idx)
        self.preset_hint.setText(("" if presets else "No presets yet. ") +
                                 ("Presets are shared with Video Thumbnail Overlay."
                                  if self.settings.data_dir else "Set the shared data folder in Settings to use presets.") +
                                 (f" {len(newer)} preset{'s' if len(newer) != 1 else ''} made by a newer version "
                                  f"{'are' if len(newer) != 1 else 'is'} hidden. Update ModShot to use "
                                  f"{'them' if len(newer) != 1 else 'it'}." if newer else ""))

    def _apply_preset(self):
        path = self.preset_box.currentData()
        if not path or not self.current:
            return
        try:
            doc = layout.load(path)
        except layout.LayoutError as exc:
            QMessageBox.warning(self, "Preset", str(exc))
            return
        self._commit()
        lines, logos, warnings = layout.to_layers(doc, self.host.fonts.fonts, self.project.name)
        self.project.lines, self.project.logos = lines, logos
        if doc.get("guides"):
            self.guides_panel.load(doc["guides"])
        if self.doc is not None:
            self.doc["preset"] = doc.get("preset") or Path(path).stem
        self._show_warnings(warnings)
        self._load_panels()
        self.dirty = True
        self.status.setText(f"Applied the “{self.preset_box.currentText()}” preset")
        self._update()
        self.commit_timer.stop()
        self._commit()

    def _delete_preset(self):
        path = self.preset_box.currentData()
        name = self.preset_box.currentText()
        if not path:
            return
        if QMessageBox.question(
                self, "Delete preset",
                f"Delete the “{name}” preset?\n\nIt goes to the Recycle Bin, and it's removed from Video "
                f"Thumbnail Overlay too (they share the folder). Shots that used it keep their layouts.") \
                != QMessageBox.Yes:
            return
        try:
            send_to_recycle_bin([path])
        except RecycleError as exc:
            QMessageBox.warning(self, "Delete preset", str(exc))
            return
        self._fill_presets()
        self.status.setText(f"Moved the “{name}” preset to the Recycle Bin")

    def _save_preset(self):
        if not self.current:
            return
        if not self.settings.data_dir:
            QMessageBox.information(self, "Preset", "Set the shared data folder in Settings first.")
            return
        name, ok = QInputDialog.getText(self, "Save as preset", "Preset name:",
                                        text=(self.doc or {}).get("preset", ""))
        if not ok or not name.strip():
            return
        name = name.strip()
        path = layout.preset_path(self.settings.data_dir, name)
        if path.exists() and QMessageBox.question(
                self, "Replace preset?", f"A preset called “{name}” already exists. Replace it?") != QMessageBox.Yes:
            return
        doc = layout.make_doc(self.project, self.host.fonts.fonts, preset=name,
                              guides=dict(self.guides_panel.guides), for_preset=True)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            layout.save(path, doc)
        except (OSError, layout.LayoutError) as exc:
            QMessageBox.warning(self, "Preset", f"Couldn't save the preset:\n\n{exc}")
            return
        self._fill_presets()
        self.preset_box.setCurrentIndex(max(0, self.preset_box.findText(name)))
        self.status.setText(f"Saved the “{name}” preset")

    # --------------------------------------------------------------- export
    def _fmt(self, f):
        self.project.export.fmt = f
        self.quality.setVisible(f == "jpg")
        self.png_note.setVisible(f != "jpg")
        self._update()

    def _size(self, w, h):
        self.project.export.width, self.project.export.height = w, h
        self._update()

    def _reset_export(self):
        ex = self.project.export
        ex.fmt, ex.quality = "png", 92
        self.fmt.set_value("png")
        self.quality.set_value(92)
        self._fmt("png")
        self._fill_sizes()
        self._update()

    def export(self):
        if not self.current or self.full is None:
            return
        folder = self.settings.export_dir()
        if not folder or not Path(folder).is_dir():
            QMessageBox.warning(self, "YouTube", "The export folder doesn't exist. Check it in Settings.")
            return
        if not self.project.name.strip():
            self.name_edit.setFocus()
            QMessageBox.information(self, "YouTube", "Type the project name first. It's used for the file name.")
            return
        target, exists = export_path(folder, self.project.name, self.project.export.fmt)
        if exists:
            box = QMessageBox(QMessageBox.Warning, "Replace file?",
                              f"{target.name} already exists in the export folder.", parent=self)
            replace = box.addButton("Replace", QMessageBox.DestructiveRole)
            keep = box.addButton("Save as a new number", QMessageBox.AcceptRole)
            box.addButton(QMessageBox.Cancel)
            box.setDefaultButton(keep)
            box.exec()
            if box.clickedButton() == keep:
                target = next_free(folder, self.project.name, self.project.export.fmt)
            elif box.clickedButton() != replace:
                return
        self.export_btn.setEnabled(False)
        self.status.setText("Exporting…")
        job = Job(export_youtube, copy.deepcopy(self.project), self.full, self.host.fonts.copy(),
                  dict(self.host.logos), target)
        job.signals.done.connect(self._exported)
        job.signals.failed.connect(self._export_failed)
        self.pool.start(job)

    def _exported(self, result):
        target, size = result
        self.export_btn.setEnabled(True)
        msg = f"Saved {target.name} ({files.human_size(size)})"
        if size > YOUTUBE_LIMIT:
            msg += " · over YouTube's 50 MB limit: try JPG or a smaller size"
            QMessageBox.warning(self, "YouTube", f"{target.name} is {files.human_size(size)}, over YouTube's "
                                                 f"50 MB limit for thumbnails. Try JPG or a smaller size.")
        self.status.setText(msg)
        self._update()
        self.filesChanged.emit()

    def _export_failed(self, msg):
        self.export_btn.setEnabled(True)
        self.status.setText("Export failed")
        QMessageBox.critical(self, "YouTube", f"Couldn't save the thumbnail.\n\n{msg}")


def export_youtube(project: ThumbnailProject, source: Image.Image, fonts, logos, target: Path):
    ex = project.export
    out, _ = render(project, source, ex.width, ex.height, fonts, logos)
    enc = encode(out, ex.fmt, auto_quality=False, quality=ex.quality)
    write_file(target, enc.data)
    return target, enc.size
