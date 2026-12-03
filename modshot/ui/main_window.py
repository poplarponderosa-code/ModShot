"""Main window: header with tabs, the Thumbnail workflow, and placeholders for later tabs."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QByteArray, QThreadPool, QTimer, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QButtonGroup, QComboBox, QFileDialog, QFrame, QHBoxLayout,
                               QInputDialog, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox,
                               QPushButton, QScrollArea, QSplitter, QStackedWidget, QVBoxLayout,
                               QWidget)

from .. import APP_NAME, VERSION
from ..core import files
from ..core.export import encode, write_file
from ..core.fonts import FontResolver, pick_default
from ..core.model import (ThumbnailProject, apply_profile, new_project, profile_style,
                          remembered_style)
from ..core.render import clamp_crop, clear_logo_cache, crop_rect, render
from ..core import locations
from ..core import updates
from ..core.history import History
from ..core.layout import SHARED_PREFIX
from ..core.settings import LogoEntry, Settings, cache_dir
from . import theme
from .dialogs import SettingsDialog
from .preview import PreviewCanvas
from .preview_tab import PreviewPage
from .screens_tab import ScreensPage
from .youtube_tab import YouTubePage
from .steps import BorderPanel, CropPanel, ExportPanel, ImagePanel, LogoPanel, TextPanel
from .widgets import (GLYPH, StepCard, ToggleSwitch, UndoBar, WheelGuard, icon_button, icon_font, label,
                      pil_to_qimage)
from .workers import Job, estimate, load_fonts, load_source



TAB_NAMES = ("PDX Thumbnail", "PDX Preview", "YouTube", "Screenshot Manager")

class MainWindow(QMainWindow):
    def __init__(self, settings: Settings):
        super().__init__()
        self.settings = settings
        self.setWindowTitle(APP_NAME)
        self.resize(1360, 860)
        self.setMinimumSize(1000, 680)
        self.pool = QThreadPool.globalInstance()
        self.pool.setMaxThreadCount(max(2, min(4, self.pool.maxThreadCount())))

        self.fonts = FontResolver({})
        self.font_names: list[str] = []
        self.default_font = ""
        self.logos: dict[str, Image.Image] = {}
        self.source_full: Image.Image | None = None
        self.source_proxy: Image.Image | None = None
        self.loading_path = ""
        self.render_size = (600, 600)
        self.estimate_token = 0
        self.palette = theme.palette_for(settings.theme)

        self.project: ThumbnailProject = new_project(settings.style, "", settings.remember_text_style)
        prof = settings.profile(settings.active_profile) if settings.active_profile else None
        if prof:
            apply_profile(self.project, prof.get("style", {}))
        else:
            settings.active_profile = ""
        self._wheel_guard = WheelGuard(self)
        QApplication.instance().installEventFilter(self._wheel_guard)

        self.preview_timer = QTimer(self)
        self.preview_timer.setSingleShot(True)
        self.preview_timer.setInterval(10)
        self.preview_timer.timeout.connect(self._render_preview)
        self.estimate_timer = QTimer(self)
        self.estimate_timer.setSingleShot(True)
        self.estimate_timer.setInterval(600)
        self.estimate_timer.timeout.connect(self._start_estimate)
        self.history = History()
        self._restoring = False
        self.commit_timer = QTimer(self)     # one undo step per pause in editing
        self.commit_timer.setSingleShot(True)
        self.commit_timer.setInterval(400)
        self.commit_timer.timeout.connect(self._commit)

        self._build()
        self._refresh_profiles()
        self._apply_theme()
        self._load_logo_library()
        self._set_project(self.project)

        if settings.window_geometry:
            self.restoreGeometry(QByteArray.fromBase64(settings.window_geometry.encode()))

        job = Job(load_fonts, cache_dir() / "fonts.json")
        job.signals.done.connect(self._fonts_ready)
        self.pool.start(job)
        QTimer.singleShot(0, lambda: self.refresh_images(select_newest=True))
        QTimer.singleShot(0, self.youtube_page.watch)     # live list of mod captures
        if updates.enabled():
            job = Job(updates.check, False, self.settings.last_update_check)
            job.signals.done.connect(self._update_checked)
            self.pool.start(job)

    # ------------------------------------------------------------------ UI
    def _build(self):
        root = QWidget()
        rl = QVBoxLayout(root)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        self.setCentralWidget(root)

        # Header
        header = QWidget()
        header.setObjectName("HeaderBar")
        header.setAttribute(Qt.WA_StyledBackground, True)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(16, 0, 10, 0)
        hl.setSpacing(6)
        name = QLabel(APP_NAME)
        name.setObjectName("AppName")
        hl.addWidget(name)
        hl.addSpacing(18)
        self.tab_group = QButtonGroup(self)
        self.stack = QStackedWidget()
        self.tab_buttons = []
        for i, text in enumerate(TAB_NAMES):
            b = QPushButton(text)
            b.setObjectName("TabButton")
            b.setCheckable(True)
            b.setChecked(i == 0)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, i=i: self.stack.setCurrentIndex(i))
            self.tab_group.addButton(b)
            self.tab_buttons.append(b)
            hl.addWidget(b)
        hl.addStretch(1)
        refresh = QPushButton(f"{GLYPH['refresh']}")
        refresh.setFont(icon_font())
        refresh.setToolTip("Refresh screenshots (F5)")
        refresh.setAccessibleName("Refresh screenshots")
        refresh.clicked.connect(lambda: self.refresh_images())
        hl.addWidget(refresh)
        self.theme_btn = icon_button("sun", "Switch light or dark mode")
        self.theme_btn.clicked.connect(self._toggle_theme)
        hl.addWidget(self.theme_btn)
        gear = icon_button("settings", "Settings")
        gear.clicked.connect(self.open_settings)
        hl.addWidget(gear)
        rl.addWidget(header)
        self.update_banner = QFrame()
        self.update_banner.setObjectName("ExportCard")
        ub = QHBoxLayout(self.update_banner)
        ub.setContentsMargins(16, 6, 8, 6)
        self.update_label = QLabel("")
        ub.addWidget(self.update_label, 1)
        self.update_btn = QPushButton("Download")
        self.update_btn.setObjectName("Primary")
        ub.addWidget(self.update_btn)
        close = QPushButton("✕")
        close.setObjectName("IconButton")
        close.setAccessibleName("Dismiss")
        close.clicked.connect(lambda: self.update_banner.setVisible(False))
        ub.addWidget(close)
        self.update_banner.setVisible(False)
        rl.addWidget(self.update_banner)

        # One name field for both PDX tabs (shown only on those tabs).
        self.name_bar = QFrame()
        self.name_bar.setObjectName("NameBar")
        self.name_bar.setAttribute(Qt.WA_StyledBackground, True)
        nb = QHBoxLayout(self.name_bar)
        nb.setContentsMargins(16, 8, 16, 8)
        nb.setSpacing(10)
        nb.addWidget(label("Map or asset name", field=True))
        self.name_edit = QLineEdit()
        self.name_edit.setObjectName("NameField")
        self.name_edit.setPlaceholderText("e.g. Lyons Bay or Cheeky Benches")
        self.name_edit.setAccessibleName("Map or asset name")
        self.name_edit.setMaximumWidth(420)
        self.name_edit.textEdited.connect(self._name_changed)
        nb.addWidget(self.name_edit, 1)
        nb.addWidget(label("Used for file names and any text that follows the name, on both PDX tabs",
                           muted=True))
        nb.addStretch(1)
        rl.addWidget(self.name_bar)
        rl.addWidget(self.stack, 1)
        QShortcut(QKeySequence(Qt.Key_F5), self).activated.connect(lambda: self.refresh_images())
        QShortcut(QKeySequence("Ctrl+E"), self).activated.connect(self.export)
        QShortcut(QKeySequence.Undo, self).activated.connect(lambda: self._route_undo(False))
        QShortcut(QKeySequence("Ctrl+Y"), self).activated.connect(lambda: self._route_undo(True))
        QShortcut(QKeySequence("Ctrl+Shift+Z"), self).activated.connect(lambda: self._route_undo(True))

        self.thumb_page = self._build_thumbnail_page()
        self.stack.addWidget(self.thumb_page)
        self.preview_page = PreviewPage(self, self.pool, cache_dir() / "thumbs", self.settings)
        self.preview_page.nameChanged.connect(self._name_from_previews)
        self.preview_page.viewChanged.connect(self._view_changed)
        self.stack.addWidget(self.preview_page)
        self.youtube_page = YouTubePage(self, self.pool, cache_dir() / "thumbs", self.settings)
        self.youtube_page.countChanged.connect(self._youtube_count)
        self.youtube_page.filesChanged.connect(lambda: self.refresh_images())
        self.stack.addWidget(self.youtube_page)
        self.screens_page = ScreensPage(self.pool, cache_dir() / "thumbs", self.settings)
        self.screens_page.filesChanged.connect(lambda: self.refresh_images())
        self.stack.addWidget(self.screens_page)
        self.stack.currentChanged.connect(self._tab_changed)
        self.screens_page.goTo.connect(self._go_to)
        start = self.settings.last_tab if 0 <= self.settings.last_tab < self.stack.count() else 0
        self._show_tab(start)            # open on the tab used last time

    def _show_tab(self, index: int):
        self.tab_buttons[index].setChecked(True)
        self.stack.setCurrentIndex(index)
        self.name_bar.setVisible(index in (0, 1))

    def _go_to(self, where: str, path: str):
        """Screenshot Manager's right-click: open a screenshot on another tab."""
        if where in ("thumbnail", "preview") and self.image_panel.key_for(path) is None:
            self.refresh_images()          # a file newer than the list
        if where == "thumbnail":
            self._show_tab(0)
            self.image_panel.select_path(path)
        elif where == "preview":
            self._show_tab(1)
            self.preview_page.add_from_manager(path)
        elif where == "youtube":
            self._show_tab(2)
            self.youtube_page.open_capture(path)

    def _coming_soon(self, title, text) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addStretch(1)
        t = QLabel(title)
        t.setObjectName("StepTitle")
        t.setStyleSheet("font-size: 16pt;")
        t.setAlignment(Qt.AlignCenter)
        lay.addWidget(t)
        s = label(f"{text}\nComing in a future version of ModShot.", muted=True)
        s.setAlignment(Qt.AlignCenter)
        lay.addWidget(s)
        lay.addStretch(1)
        return w

    def _build_thumbnail_page(self) -> QWidget:
        page = QWidget()
        pl = QHBoxLayout(page)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(0)

        # Left: steps
        scroll = QScrollArea()
        scroll.setObjectName("SideScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setMinimumWidth(360)
        inner = QWidget()
        inner.setObjectName("SideInner")
        il = QVBoxLayout(inner)
        il.setContentsMargins(16, 16, 16, 16)
        il.setSpacing(8)

        il.addWidget(label("Style profile", field=True))
        prow = QHBoxLayout()
        self.profile_combo = QComboBox()
        self.profile_combo.setAccessibleName("Style profile")
        self.profile_combo.setToolTip("A saved brand look: images, text lines, fonts, effects and border")
        self.profile_combo.activated.connect(self._profile_picked)
        prow.addWidget(self.profile_combo, 1)
        self.profile_btn = QPushButton("Manage")
        self.profile_btn.setAccessibleName("Manage style profiles")
        self.profile_menu = QMenu(self.profile_btn)
        self.profile_menu.aboutToShow.connect(self._build_profile_menu)
        self.profile_btn.setMenu(self.profile_menu)
        prow.addWidget(self.profile_btn)
        il.addLayout(prow)
        il.addSpacing(6)

        steps_head = QHBoxLayout()
        steps_head.addWidget(label("STEPS", section=True))
        steps_head.addStretch(1)
        new_btn = QPushButton("New thumbnail")
        new_btn.setObjectName("LinkButton")
        new_btn.setToolTip("Start a new thumbnail. Your images, effects and border carry over.")
        new_btn.clicked.connect(self.new_thumbnail)
        steps_head.addWidget(new_btn)
        il.addLayout(steps_head)

        self.image_panel = ImagePanel(self.pool, cache_dir() / "thumbs", self.settings.image_view,
                                      self.settings.image_sort, self.settings.hide_exports,
                                      icon_size=self.settings.gallery_icon)
        self.image_panel.iconSizeChanged.connect(lambda v: setattr(self.settings, "gallery_icon", v))
        (cache_dir() / "thumbs").mkdir(parents=True, exist_ok=True)
        self.image_panel.imageChosen.connect(self._load_image)
        self.image_panel.viewChanged.connect(self._view_changed)
        self.crop_panel = CropPanel()
        self.logo_panel = LogoPanel()
        self.logo_panel.openSettings.connect(self.open_settings)
        self.text_panel = TextPanel()
        self.border_panel = BorderPanel()
        self.panels = [self.image_panel, self.crop_panel, self.logo_panel, self.text_panel,
                       self.border_panel]
        titles = ["Screenshot", "Crop", "Images", "Text", "Border"]
        self.cards: list[StepCard] = []
        for i, (panel, title) in enumerate(zip(self.panels, titles)):
            card = StepCard(i + 1, title + (" · optional" if title == "Border" else ""))
            card.add(panel)
            card.headerClicked.connect(lambda i=i: self._toggle_card(i))
            panel.changed.connect(self._changed)
            il.addWidget(card)
            self.cards.append(card)
        il.addStretch(1)

        export_card = QFrame()
        export_card.setObjectName("ExportCard")
        ecl = QVBoxLayout(export_card)
        ecl.setContentsMargins(14, 12, 14, 14)
        self.export_panel = ExportPanel()
        self.export_panel.changed.connect(self._changed)
        self.export_panel.filenameEdited.connect(self._update_summaries)
        self.export_panel.exportRequested.connect(self.export)
        ecl.addWidget(self.export_panel)
        il.addWidget(export_card)

        scroll.setWidget(inner)
        # The steps panel and the preview sit in a splitter: drag the divider to resize.
        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(6)
        self.splitter.addWidget(scroll)

        # Right: preview
        stage = QWidget()
        stage.setObjectName("Stage")
        stage.setAttribute(Qt.WA_StyledBackground, True)
        sl = QVBoxLayout(stage)
        sl.setContentsMargins(16, 10, 16, 10)
        bar = QHBoxLayout()
        self.preview_label = label("Preview", muted=True)
        bar.addWidget(self.preview_label)
        bar.addStretch(1)
        self.undo_bar = UndoBar()
        self.undo_bar.undo.connect(self.undo)
        self.undo_bar.redo.connect(self.redo)
        bar.addWidget(self.undo_bar)
        sl.addLayout(bar)
        self.canvas = PreviewCanvas()
        self.canvas.layerMoved.connect(self._layer_moved)
        self.canvas.panned.connect(self._panned)
        self.canvas.zoomed.connect(self._zoomed)
        self.canvas.dragFinished.connect(self._drag_finished)
        self.canvas.deleteRequested.connect(self._delete_layer)
        self.canvas.renderSizeChanged.connect(self._render_size_changed)
        sl.addWidget(self.canvas, 1)
        status = QHBoxLayout()
        self.status = label("Drag images or text to move them (Delete removes the selected one). Drag the picture to pan, scroll to zoom.",
                            muted=True)
        status.addWidget(self.status, 1)
        self.show_btn = QPushButton("Show in folder")
        self.show_btn.setVisible(False)
        self.show_btn.clicked.connect(self._show_last_export)
        status.addWidget(self.show_btn)
        sl.addLayout(status)
        self.splitter.addWidget(stage)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([430, 900])
        if self.settings.splitter_state:
            self.splitter.restoreState(QByteArray.fromBase64(self.settings.splitter_state.encode()))
        pl.addWidget(self.splitter)

        self._toggle_card(0)
        self.last_export: Path | None = None
        return page

    # ------------------------------------------------------------- theme
    def _apply_theme(self):
        self.palette = theme.palette_for(self.settings.theme)
        app = QApplication.instance()
        app.setStyleSheet(theme.stylesheet(self.palette))
        is_dark = self.palette is theme.DARK
        self.theme_btn.setText(GLYPH["sun"] if is_dark else GLYPH["moon"])
        for sw in self.findChildren(ToggleSwitch):
            sw.set_colors(self.palette["accent"], self.palette["off"])
        self.canvas.set_accent(self.palette["accent"])

    def _toggle_theme(self):
        is_dark = self.palette is theme.DARK
        self.settings.theme = "light" if is_dark else "dark"
        self._apply_theme()
        self.settings.save()

    # ------------------------------------------------------------- steps
    def _toggle_card(self, index: int):
        opening = not self.cards[index].is_open()
        for i, c in enumerate(self.cards):
            c.set_open(opening and i == index)

    def _set_project(self, project: ThumbnailProject):
        self.project = project
        for line in project.lines:
            if not line.font_key and self.default_font:
                line.font_key = self.default_font
        self.name_edit.setText(project.name)
        if hasattr(self, "preview_page"):
            self.preview_page.set_name(project.name)
        for p in self.panels:
            p.set_project(project)
        self.export_panel.set_project(project)
        self._sync_filename()
        self._show_destination()
        self._changed()

    def _changed(self):
        if not self._restoring:
            self.commit_timer.start()
        self.canvas.set_aspect(self.project.aspect)
        ex = self.project.export
        self.preview_label.setText(f"Preview · {ex.width} × {ex.height}")
        self._update_summaries()
        self.preview_timer.start()
        self.estimate_timer.start()

    # ---------------------------------------------------------- undo/redo
    @staticmethod
    def _state(project: ThumbnailProject) -> ThumbnailProject:
        snap = project.clone()
        snap.source = ""        # changing the screenshot isn't an undo step
        return snap

    def _commit(self):
        self.history.record(self._state(self.project))
        self.undo_bar.set_state(self.history.can_undo(), self.history.can_redo())

    def _reset_history(self):
        self.history.reset(self._state(self.project))
        self.undo_bar.set_state(False, False)

    def _restore(self, state):
        if state is None:
            return
        self.commit_timer.stop()
        state.source = self.project.source
        self._restoring = True
        try:
            self._set_project(state)
        finally:
            self._restoring = False
        self.undo_bar.set_state(self.history.can_undo(), self.history.can_redo())

    def undo(self):
        if self.commit_timer.isActive():     # save the edit in progress first
            self.commit_timer.stop()
            self._commit()
        self._restore(self.history.undo())

    def redo(self):
        self._restore(self.history.redo())

    def _route_undo(self, redo: bool):
        page = self.stack.currentWidget()
        target = self if page is self.thumb_page else page
        if hasattr(target, "undo"):
            (target.redo if redo else target.undo)()

    def _delete_layer(self, kind: str, index: int):
        self._commit()
        if kind == "text" and index < len(self.project.lines):
            del self.project.lines[index]
            self.text_panel.current = max(0, index - 1)
        elif kind == "logo" and index < len(self.project.logos):
            del self.project.logos[index]
            self.logo_panel.current = max(0, index - 1)
        else:
            return
        self.text_panel.refresh()
        self.logo_panel.refresh()
        self._changed()
        self.commit_timer.stop()
        self._commit()
        self.status.setText("Removed. Press Ctrl+Z to undo.")

    def _update_summaries(self):
        for card, panel in zip(self.cards, self.panels):
            if panel.project is not None:
                card.set_summary(panel.summary())

    def _update_checked(self, result: dict):
        import time
        if result.get("checked"):
            self.settings.last_update_check = time.time()
            self.settings.save()
        if result.get("newer"):
            self.update_label.setText(f"ModShot {result['version']} is available (you have {VERSION}).")
            try:
                self.update_btn.clicked.disconnect()
            except (RuntimeError, TypeError):
                pass
            self.update_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(result["url"])))
            self.update_banner.setVisible(True)

    def shared_logo_entries(self):
        """Logos in the shared Logos folder: the only ones layout files can refer to."""
        return list(getattr(self, "_shared_entries", []))

    def _youtube_count(self, n: int):
        self.tab_buttons[2].setText(f"YouTube · {n}" if n else "YouTube")
        self.tab_buttons[2].setToolTip(f"{n} new capture{'s' if n != 1 else ''}" if n else "")

    def _tab_changed(self, index: int):
        self.settings.last_tab = index
        self.name_bar.setVisible(index in (0, 1))
        if self.stack.widget(index) is self.screens_page:
            self.screens_page.refresh()      # always current when you open it

    # -- used by the Preview Images tab ------------------------------------
    def thumbnail_project(self) -> ThumbnailProject:
        return self.project

    def logo_names(self) -> dict[str, str]:
        return {e.id: e.name for e in self.logo_panel.library}

    def _name_from_previews(self, text: str):
        self.name_edit.setText(text)
        self._name_changed(text)

    def _name_changed(self, text: str):
        self.project.name = text
        if hasattr(self, "preview_page"):
            self.preview_page.set_name(text)
        following = [line for line in self.project.lines if line.follow_name]
        for line in following:
            line.text = text
        if following:
            self.text_panel.refresh()
        self._sync_filename()
        self._changed()

    def _sync_filename(self):
        ex = self.project.export
        if not ex.filename_edited:
            ex.filename = files.default_basename("Thumbnail", self.project.name or "Untitled")
            self.export_panel.load_quiet()

    def _view_changed(self, view, sort, hide):
        self.settings.image_view, self.settings.image_sort, self.settings.hide_exports = view, sort, hide

    # ------------------------------------------------------- data loading
    def _fonts_ready(self, resolver: FontResolver):
        self.fonts = resolver
        self.font_names = list(resolver.fonts.keys())
        self.default_font = pick_default(resolver.fonts)
        for line in self.project.lines:
            if not line.font_key or line.font_key not in resolver.fonts:
                line.font_key = self.default_font
        self.text_panel.set_fonts(self.font_names, self.default_font)
        self._changed()
        self.commit_timer.stop()
        self._reset_history()             # filling in fonts isn't an undo step
        self.preview_page.set_fonts(self.font_names, self.default_font)
        self.youtube_page.set_fonts(self.font_names, self.default_font)
        self._changed()

    def _load_logo_library(self):
        """ModShot's own logos plus the shared Logos folder (Video Thumbnail Overlay)."""
        self.logos.clear()
        clear_logo_cache()
        entries = []
        sources = [(e, Settings.logos_dir() / e.file) for e in self.settings.logo_entries()]
        for path in locations.list_shared_logos(self.settings.data_dir):
            sources.append((LogoEntry(SHARED_PREFIX + path.name, f"{path.stem} (shared)", path.name), path))
        for e, path in sources:
            try:
                img = Image.open(path).convert("RGBA")
                if max(img.size) > 1600:
                    img.thumbnail((1600, 1600), Image.LANCZOS)
            except OSError:
                continue
            self.logos[e.id] = img
            entries.append(e)
        self._shared_entries = [e for e in entries if e.id.startswith(SHARED_PREFIX)]
        self.logo_panel.set_library(entries)
        if hasattr(self, "preview_page"):
            self.preview_page.refresh_logos()
        if hasattr(self, "youtube_page"):
            self.youtube_page.refresh_logos()
        self._update_summaries()

    def refresh_images(self, select_newest=False):
        if not select_newest:          # Refresh / F5 also picks up new shared logos
            self._load_logo_library()
            self.logo_panel.set_project(self.project)
        folder = self.settings.source_dir
        entries = files.list_images(folder) if folder else []
        self.image_panel.populate(entries, keep=self.image_panel.current_path, select_newest=select_newest)
        self.preview_page.populate(entries)
        if not select_newest:
            self.youtube_page.rescan(mark_new=True)
        if self.stack.currentWidget() is self.screens_page:
            self.screens_page.refresh()
        if not entries:
            self.canvas.set_image(None)
            self.canvas.set_message("No screenshots found.\nCheck the screenshots folder in Settings."
                                    if folder else "Choose your screenshots folder in Settings.")
        self._update_summaries()

    def _load_image(self, path: str):
        self.loading_path = path
        self.status.setText("Loading screenshot…")
        job = Job(load_source, path)
        job.signals.done.connect(self._image_loaded)
        job.signals.failed.connect(lambda msg: self.status.setText(f"Couldn't open that image ({msg})"))
        self.pool.start(job)

    def _image_loaded(self, result):
        path, full, proxy = result
        if path != self.loading_path:
            return  # the user already picked another one
        self.source_full, self.source_proxy = full, proxy
        self.project.source = path
        self.project.crop.zoom, self.project.crop.cx, self.project.crop.cy = 1.0, 0.5, 0.5
        self.crop_panel.set_project(self.project)
        w, h = full.size
        self.status.setText(f"{Path(path).name} · {w} × {h}")
        self._changed()
        self.commit_timer.stop()
        self._reset_history()          # a new screenshot starts a fresh undo history

    # ------------------------------------------------------------ preview

    def _render_size_changed(self, w, h):
        self.render_size = (w, h)
        self.preview_timer.start()

    def _render_preview(self):
        if self.source_proxy is None:
            return
        clamp_crop(self.project.crop, *self.source_proxy.size, self.project.aspect)
        ex = self.project.export
        w = self.render_size[0]
        h = max(1, int(round(w * ex.height / ex.width)))
        img, hits = render(self.project, self.source_proxy, w, h, self.fonts, self.logos, fast=True)
        self.canvas.set_image(pil_to_qimage(img), hits)

    def _layer_moved(self, kind, index, cx, cy):
        if kind == "text" and index < len(self.project.lines):
            line = self.project.lines[index]
            line.cx, line.cy = cx, cy
            self.text_panel.current = index
        elif kind == "logo" and index < len(self.project.logos):
            layer = self.project.logos[index]
            layer.anchor, layer.cx, layer.cy = "custom", cx, cy
            self.logo_panel.current = index
        self._render_preview()

    def _panned(self, dx, dy):
        if self.source_proxy is None:
            return
        sw, sh = self.source_proxy.size
        l, t, r, b = crop_rect(sw, sh, self.project.aspect, self.project.crop)
        self.project.crop.cx -= dx * (r - l) / sw
        self.project.crop.cy -= dy * (b - t) / sh
        self._render_preview()

    def _zoomed(self, factor):
        self.project.crop.zoom = min(8.0, max(1.0, self.project.crop.zoom * factor))
        self.crop_panel.set_project(self.project)
        self._changed()

    def _drag_finished(self):
        self.logo_panel.refresh()
        self.text_panel.refresh()
        self._changed()

    # ----------------------------------------------------------- estimate
    def _start_estimate(self):
        if self.source_full is None:
            return
        self.estimate_token += 1
        job = Job(estimate, self.project.clone(), self.source_full, self.fonts, self.logos,
                  self.estimate_token)
        job.signals.done.connect(self._estimate_done)
        self.pool.start(job)
        self.export_panel.set_size("Checking size…", False)

    def _estimate_done(self, result):
        token, size, quality, over = result
        if token != self.estimate_token:
            return
        text = f"≈ {files.human_size(size)}"
        if over:
            text += " · over the 2 MB Paradox Mods limit"
        else:
            text += " · under 2 MB"
        self.export_panel.set_size(text, over)

    # ------------------------------------------------------------- export
    def export(self):
        if self.source_full is None:
            QMessageBox.information(self, APP_NAME, "Pick a screenshot first.")
            return
        if not self.project.name.strip():
            self.name_edit.setFocus()
            QMessageBox.information(self, APP_NAME, "Type the map or asset name first. "
                                                    "It's used for the file name.")
            return
        dest = Path(self.settings.export_dir())
        if not dest.is_dir():
            QMessageBox.warning(self, APP_NAME, "The destination folder doesn't exist. "
                                                "Check it in Settings.")
            return
        ex = self.project.export
        base = files.sanitize_name(ex.filename) if ex.filename.strip() else files.default_basename(
            "Thumbnail", self.project.name)
        target = dest / f"{base}.{ex.fmt}"
        if target.exists():
            if ex.filename_edited:
                box = QMessageBox(QMessageBox.Warning, "Replace file?",
                                  f"{target.name} already exists in the destination folder.",
                                  parent=self)
                replace = box.addButton("Replace", QMessageBox.DestructiveRole)
                keep = box.addButton("Save as a new number", QMessageBox.AcceptRole)
                box.addButton(QMessageBox.Cancel)
                box.setDefaultButton(keep)
                box.exec()
                if box.clickedButton() == keep:
                    target = files.unique_path(dest, base, ex.fmt)
                elif box.clickedButton() != replace:
                    return
            else:
                target = files.unique_path(dest, base, ex.fmt)

        self.export_panel.button.setEnabled(False)
        self.status.setText("Exporting…")
        job = Job(self._do_export, self.project.clone(), self.source_full, self.fonts.copy(),
                  dict(self.logos), target)
        job.signals.done.connect(self._export_done)
        job.signals.failed.connect(self._export_failed)
        self.pool.start(job)

    @staticmethod
    def _do_export(project, source, fonts, logos, target: Path):
        ex = project.export
        out, _ = render(project, source, ex.width, ex.height, fonts, logos)
        enc = encode(out, ex.fmt, ex.auto_quality, ex.quality)
        write_file(target, enc.data)
        return target, enc

    def _export_done(self, result):
        target, enc = result
        self.export_panel.button.setEnabled(True)
        self.last_export = target
        q = f", quality {enc.quality}" if enc.quality else ""
        msg = f"Saved {target.name} ({files.human_size(enc.size)}{q})"
        if enc.over_limit:
            msg += " · bigger than 2 MB, so Paradox Mods won't accept it as a thumbnail"
        self.status.setText(msg)
        self.show_btn.setVisible(True)
        self._remember_style()
        self.refresh_images()

    def _export_failed(self, msg):
        self.export_panel.button.setEnabled(True)
        self.status.setText("Export failed")
        QMessageBox.critical(self, APP_NAME, f"Couldn't save the file.\n\n{msg}")

    def _show_last_export(self):
        if not self.last_export:
            return
        if sys.platform == "win32":
            subprocess.Popen(["explorer", f"/select,{self.last_export}"])
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.last_export.parent)))

    # ------------------------------------------------------------ actions
    def new_thumbnail(self):
        self._remember_style()
        project = new_project(self.settings.style, self.default_font, self.settings.remember_text_style)
        prof = self.settings.profile(self.settings.active_profile)
        if prof:
            apply_profile(project, prof.get("style", {}), self.default_font)
        project.source = self.project.source
        self.text_panel.current = 0
        self.logo_panel.current = 0
        self._set_project(project)
        self._reset_history()
        self.name_edit.setFocus()
        self.status.setText("New thumbnail · your images, effects and border carried over" if not prof else
                            f"New thumbnail · using the “{prof['name']}” profile")

    def open_settings(self):
        old_src = self.settings.source_dir
        dlg = SettingsDialog(self.settings, self)
        accepted = dlg.exec()
        # Images (and imported settings) change immediately in the dialog, so always reload them.
        self._load_logo_library()
        if dlg.imported:
            self._refresh_profiles()
            self._apply_theme()
        self.logo_panel.set_project(self.project)
        if accepted:
            self._apply_theme()
            self._show_destination()
            if self.settings.source_dir != old_src:
                self.image_panel.current_path = ""
                self.refresh_images(select_newest=True)
                self.youtube_page.watch()
        self.settings.save()
        self.preview_page._update()
        self._changed()

    # ----------------------------------------------------------- profiles
    def _refresh_profiles(self):
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        self.profile_combo.addItem("Last used settings", "")
        for prof in sorted(self.settings.profiles, key=lambda p: p.get("name", "").lower()):
            self.profile_combo.addItem(prof.get("name", "Profile"), prof.get("id"))
        self.profile_combo.setCurrentIndex(max(0, self.profile_combo.findData(self.settings.active_profile)))
        self.profile_combo.blockSignals(False)

    def _show_destination(self):
        prof = self.settings.profile(self.settings.active_profile)
        own = prof["name"] if prof and prof.get("dest_dir") else ""
        self.export_panel.set_destination(self.settings.export_dir(), own)
        if hasattr(self, "preview_page"):
            self.preview_page._update()

    def _profile_picked(self, index: int):
        pid = self.profile_combo.itemData(index) or ""
        self.settings.active_profile = pid
        prof = self.settings.profile(pid)
        if prof:
            apply_profile(self.project, prof.get("style", {}), self.default_font)
            self.text_panel.current = 0
            self.logo_panel.current = 0
            self._set_project(self.project)
            self.status.setText(f"Using the “{prof['name']}” profile")
        self._show_destination()
        self.settings.save()

    def _build_profile_menu(self):
        m = self.profile_menu
        m.clear()
        m.addAction("Save current look as a new profile…", self._profile_new)
        prof = self.settings.profile(self.settings.active_profile)
        if prof:
            name = prof["name"]
            m.addAction(f"Update “{name}” with the current look", self._profile_update)
            m.addSeparator()
            m.addAction(f"Export folder for “{name}”…", self._profile_folder)
            clear = m.addAction("Use the default export folder", self._profile_folder_clear)
            clear.setEnabled(bool(prof.get("dest_dir")))
            m.addSeparator()
            m.addAction("Rename profile…", self._profile_rename)
            m.addAction("Delete profile…", self._profile_delete)

    def _profile_new(self):
        name, ok = QInputDialog.getText(self, "New profile",
                                        "Name this profile (for example, a set or brand):")
        if not ok or not name.strip():
            return
        prof = self.settings.save_profile(name.strip(), profile_style(self.project))
        self.settings.active_profile = prof["id"]
        self.settings.save()
        self._refresh_profiles()
        self._show_destination()
        self.status.setText(f"Saved the “{prof['name']}” profile")

    def _profile_update(self):
        prof = self.settings.profile(self.settings.active_profile)
        if prof:
            self.settings.save_profile(prof["name"], profile_style(self.project), prof["id"])
            self.settings.save()
            self.status.setText(f"Updated the “{prof['name']}” profile")

    def _profile_folder(self):
        prof = self.settings.profile(self.settings.active_profile)
        if not prof:
            return
        start = prof.get("dest_dir") or self.settings.export_dir() or str(Path.home())
        d = QFileDialog.getExistingDirectory(self, f"Export folder for “{prof['name']}”", start)
        if d:
            prof["dest_dir"] = d
            self.settings.save()
            self._show_destination()

    def _profile_folder_clear(self):
        prof = self.settings.profile(self.settings.active_profile)
        if prof:
            prof["dest_dir"] = ""
            self.settings.save()
            self._show_destination()

    def _profile_rename(self):
        prof = self.settings.profile(self.settings.active_profile)
        if not prof:
            return
        name, ok = QInputDialog.getText(self, "Rename profile", "New name:", text=prof["name"])
        if ok and name.strip():
            prof["name"] = name.strip()
            self.settings.save()
            self._refresh_profiles()
            self._show_destination()

    def _profile_delete(self):
        prof = self.settings.profile(self.settings.active_profile)
        if not prof:
            return
        if QMessageBox.question(self, "Delete profile",
                                f"Delete the “{prof['name']}” profile? Your images "
                                f"are not touched.") == QMessageBox.Yes:
            self.settings.delete_profile(prof["id"])
            self.settings.save()
            self._refresh_profiles()
            self._show_destination()

    def _remember_style(self):
        self.settings.style = remembered_style(self.project, self.settings.remember_text_style)
        self.settings.save()

    def closeEvent(self, e):
        if not self.youtube_page.maybe_save():      # unsaved YouTube layout: Save / Don't save / Cancel
            e.ignore()
            return
        self.settings.window_geometry = bytes(self.saveGeometry().toBase64()).decode()
        self.settings.splitter_state = bytes(self.splitter.saveState().toBase64()).decode()
        self._remember_style()
        super().closeEvent(e)
