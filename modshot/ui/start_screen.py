"""The start screen: New Mod, and recent mods to reopen."""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMenu, QMessageBox,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

from ..core import files, projects, recycle
from ..core.fonts import pick_default, split_key
from ..core.model import ModProject
from ..core.settings import cache_dir
from .context import AppContext
from .widgets import KIND_TIPS, FontCombo, Segmented, label, pil_to_pixmap
from .workers import gallery_thumb, run_job

NAME_PLACEHOLDER = "e.g. Pine Harbour or Garden Benches"


class NewModCard(QFrame):
    created = Signal(object)          # ModProject

    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("ExportCard")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 18)
        lay.setSpacing(10)
        title = QLabel("New Mod")
        title.setObjectName("StepTitle")
        title.setStyleSheet("font-size: 13pt;")
        lay.addWidget(title)
        lay.addWidget(label("One mod makes its PDX Mods thumbnail and preview images together.",
                            muted=True, wrap=True))
        lay.addWidget(label("Name", field=True))
        self.name = QLineEdit()
        self.name.setObjectName("NameField")
        self.name.setPlaceholderText(NAME_PLACEHOLDER)
        self.name.setAccessibleName("Map or asset name")
        self.name.returnPressed.connect(self._create)
        lay.addWidget(self.name)
        self.kind = Segmented([("map", "Map"), ("asset", "Asset")], "map")
        self.kind.set_tooltips(KIND_TIPS)
        lay.addWidget(self.kind)
        lay.addWidget(label("Title font", field=True))
        lay.addWidget(label("Picked fresh for each map or asset.", muted=True))
        self.font = FontCombo(ctx.fonts, "Title font")
        default = pick_default(ctx.fonts.fonts)
        self.font.set_font(*split_key(ctx.fonts.fonts, default))
        self.font.lineEdit().textChanged.connect(self._sample)
        self.name.textChanged.connect(self._sample)
        lay.addWidget(self.font)
        self.sample = QLabel()
        self.sample.setMinimumHeight(54)
        self.sample.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        lay.addWidget(self.sample)
        create = QPushButton("Create")
        create.setObjectName("Primary")
        create.clicked.connect(self._create)
        lay.addWidget(create)
        self._sample()

    def _font_choice(self) -> tuple[str, str]:
        key = self.font.currentText()
        if key in self.ctx.fonts.fonts:
            return split_key(self.ctx.fonts.fonts, key)
        return split_key(self.ctx.fonts.fonts, pick_default(self.ctx.fonts.fonts))

    def _sample(self, *_):
        family, style = self._font_choice()
        f = self.sample.font()
        f.setFamily(family)
        f.setStyleName(style)
        f.setPointSize(22)
        self.sample.setFont(f)
        self.sample.setText(self.name.text().strip() or "Pine Harbour")

    def _create(self):
        name = self.name.text().strip()
        if not name:
            self.name.setFocus()
            self.name.setPlaceholderText("Type a name first, " + NAME_PLACEHOLDER)
            return
        family, style = self._font_choice()
        mod = projects.create(name, self.kind.value(), self.ctx.settings.brand, family, style)
        try:
            projects.save(mod)
        except (OSError, projects.ProjectError) as exc:
            QMessageBox.warning(self, "ModShot", f"Couldn't save the new mod:\n{exc}")
            return
        self.name.clear()
        self.created.emit(mod)


class RecentCard(QFrame):
    opened = Signal(object)            # projects.Recent
    menuRequested = Signal(object, object)

    def __init__(self, recent: projects.Recent, parent=None):
        super().__init__(parent)
        self.recent = recent
        self.setObjectName("ExportCard")
        self.setCursor(Qt.PointingHandCursor)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(12)
        self.thumb = QLabel()
        self.thumb.setFixedSize(QSize(64, 64))
        self.thumb.setAlignment(Qt.AlignCenter)
        self.thumb.setStyleSheet("background: rgba(127,127,127,0.18); border-radius: 6px;")
        lay.addWidget(self.thumb)
        texts = QVBoxLayout()
        name = QLabel(recent.name)
        name.setObjectName("StepTitle")
        texts.addWidget(name)
        if recent.status == "too_new":
            detail = "Update needed: saved by a newer ModShot"
        elif recent.status == "broken":
            detail = "Can't be read"
        else:
            detail = f"{'Asset' if recent.kind == 'asset' else 'Map'} · edited {files.ago(recent.modified)}"
        texts.addWidget(label(detail, muted=True))
        lay.addLayout(texts, 1)
        from . import icons
        more = QPushButton()
        icons.set_icon(more, "more", 18)
        more.setToolTip("Rename or move this mod to the Recycle Bin")
        more.setObjectName("IconButton")
        more.setAccessibleName(f"More for {recent.name}")
        more.setFixedSize(36, 36)
        more.clicked.connect(lambda: self.menuRequested.emit(self, more.mapToGlobal(more.rect().bottomLeft())))
        lay.addWidget(more)
        self.setAccessibleName(f"{recent.name}, {detail}")

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.recent.status == "ok":
            self.opened.emit(self.recent)


class StartScreen(QWidget):
    openProject = Signal(object)       # ModProject

    def __init__(self, ctx: AppContext, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        outer = QHBoxLayout(self)
        outer.setContentsMargins(32, 28, 32, 28)
        outer.setSpacing(28)
        self.new_card = NewModCard(ctx)
        self.new_card.setFixedWidth(380)
        self.new_card.created.connect(self.openProject)
        left = QVBoxLayout()
        left.addWidget(self.new_card)
        left.addStretch(1)
        outer.addLayout(left)

        right = QVBoxLayout()
        right.addWidget(label("RECENT MODS", section=True))
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.list_host = QWidget()
        self.list_layout = QVBoxLayout(self.list_host)
        self.list_layout.setContentsMargins(0, 0, 8, 0)
        self.list_layout.setSpacing(8)
        self.scroll.setWidget(self.list_host)
        right.addWidget(self.scroll, 1)
        outer.addLayout(right, 1)
        self._cards: dict[str, RecentCard] = {}
        self.refresh()

    def refresh(self):
        while self.list_layout.count():
            w = self.list_layout.takeAt(0).widget()
            if w:
                w.deleteLater()
        self._cards.clear()
        recents = projects.list_recent()
        if not recents:
            self.list_layout.addWidget(label("Your mods appear here. Start with New Mod.", muted=True))
        for r in recents:
            card = RecentCard(r)
            card.opened.connect(self._open)
            card.menuRequested.connect(self._menu)
            self.list_layout.addWidget(card)
            self._cards[str(r.path)] = card
            if r.thumb_shot and Path(r.thumb_shot).is_file():
                try:
                    mtime = os.path.getmtime(r.thumb_shot)
                except OSError:
                    continue
                run_job(gallery_thumb, r.thumb_shot, mtime, 240, cache_dir(),
                        done=lambda res, key=str(r.path): self._thumb(key, res))
        self.list_layout.addStretch(1)

    def _thumb(self, key, res):
        card = self._cards.get(key)
        if card is None:
            return
        _path, img = res
        side = min(img.size)
        img = img.crop(((img.width - side) // 2, (img.height - side) // 2,
                        (img.width + side) // 2, (img.height + side) // 2)).resize((64, 64))
        try:
            card.thumb.setPixmap(pil_to_pixmap(img))
        except RuntimeError:
            pass   # the card was rebuilt meanwhile

    def _open(self, recent: projects.Recent):
        try:
            mod = projects.load(recent.path)
        except projects.ProjectError as exc:
            QMessageBox.information(self, "ModShot", str(exc))
            self.refresh()
            return
        self.openProject.emit(mod)

    def _menu(self, card: RecentCard, pos):
        r = card.recent
        menu = QMenu(self)
        if r.status == "ok":
            menu.addAction("Open", lambda: self._open(r))
            menu.addAction("Rename…", lambda: self._rename(r))
        menu.addAction("Move to Recycle Bin…", lambda: self._recycle(r))
        menu.exec(pos)

    def _rename(self, r: projects.Recent):
        name, ok = QInputDialog.getText(self, "Rename mod", "Name", text=r.name)
        if not ok or not name.strip():
            return
        try:
            mod = projects.load(r.path)
            mod.set_name(name.strip())
            mod.touch()
            projects.save(mod)
        except (OSError, projects.ProjectError) as exc:
            QMessageBox.warning(self, "ModShot", str(exc))
        self.refresh()

    def _recycle(self, r: projects.Recent):
        answer = QMessageBox.question(
            self, "Move to Recycle Bin",
            f"Move the mod “{r.name}” to the Recycle Bin?\n\nIts screenshots and exported images stay "
            f"where they are. You can restore the mod from the Recycle Bin.")
        if answer != QMessageBox.Yes:
            return
        try:
            recycle.send_to_recycle_bin([r.path])
        except recycle.RecycleError as exc:
            QMessageBox.warning(self, "ModShot", str(exc))
        self.refresh()
