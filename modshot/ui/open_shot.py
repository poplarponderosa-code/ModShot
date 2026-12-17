"""Opening a shot from Library: which mod it goes in, and as what.

Nothing that's already in a mod changes without being asked: a shot's own text
and images are only used over an existing design when the switch is on."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QComboBox, QDialog, QHBoxLayout, QLineEdit, QPushButton, QVBoxLayout, QWidget

from ..core import library, projects
from ..core.fonts import pick_default, split_key
from ..core.model import MAX_PREVIEWS, PREVIEW, THUMB, ModProject
from .context import AppContext
from .widgets import KIND_TIPS, Segmented, SwitchRow, label


class OpenShotDialog(QDialog):
    """After accept(): `mod` is the mod, `is_new` says whether it was just made, and
    `role` / `use_layout` are the choices for `library.add_to_mod`."""

    def __init__(self, ctx: AppContext, path: str, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.shot = library.read_shot(path, ctx.settings.brand.logo_file)
        self.mod: ModProject | None = None
        self.is_new = True
        self.role = THUMB
        self._loaded: ModProject | None = None
        self.setWindowTitle("Use this shot")
        self.setMinimumWidth(480)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        lay.addWidget(label(Path(path).name, field=True, wrap=True))
        if self.shot.format == library.YOUTUBE:
            lay.addWidget(label("YouTube thumbnails arrive in the next phase. Until then you can use this shot "
                                "in a mod.", muted=True, wrap=True))
        if self.shot.problem:
            lay.addWidget(label(self.shot.problem, muted=True, wrap=True))

        lay.addWidget(label("Use it as", field=True))
        self.role_pick = Segmented([(THUMB, "Thumbnail"), (PREVIEW, "Preview Image or Screenshot")],
                                   PREVIEW if self.shot.format == PREVIEW else THUMB)
        self.role_pick.changed.connect(lambda _: self._refresh(True))
        lay.addWidget(self.role_pick)

        lay.addWidget(label("In", field=True))
        self.target = QComboBox()
        self.target.setAccessibleName("Mod")
        self.target.addItem("A new mod", None)
        for r in projects.list_recent():
            if r.status == "ok":
                self.target.addItem(f"{r.name} · {'Asset' if r.kind == 'asset' else 'Map'}", str(r.path))
                if self.shot.name and r.name.lower() == self.shot.name.lower() and self.target.currentIndex() == 0:
                    self.target.setCurrentIndex(self.target.count() - 1)
        self.target.currentIndexChanged.connect(lambda _: self._refresh(True))
        lay.addWidget(self.target)

        self.new_box = QWidget()
        row = QHBoxLayout(self.new_box)
        row.setContentsMargins(0, 0, 0, 0)
        self.name = QLineEdit(self.shot.name)
        self.name.setObjectName("NameField")
        self.name.setPlaceholderText("e.g. Pine Harbour or Garden Benches")
        self.name.setAccessibleName("Map or asset name")
        self.name.textChanged.connect(lambda _: self._refresh())
        row.addWidget(self.name, 1)
        self.kind = Segmented([("map", "Map"), ("asset", "Asset")], "map")
        self.kind.set_tooltips(KIND_TIPS)
        row.addWidget(self.kind)
        lay.addWidget(self.new_box)

        self.layout_row = SwitchRow("Use the shot's own text and images", True)
        self.layout_row.switch.toggled.connect(lambda _: self._refresh())
        lay.addWidget(self.layout_row)
        self.note = label("", muted=True, wrap=True)
        lay.addWidget(self.note)
        lay.addSpacing(6)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        self.ok = QPushButton("Open")
        self.ok.setObjectName("Primary")
        self.ok.setDefault(True)
        self.ok.clicked.connect(self._open)
        row.addWidget(cancel)
        row.addWidget(self.ok)
        lay.addLayout(row)
        self._refresh(True)

    @property
    def use_layout(self) -> bool:
        return self.shot.layout is not None and self.layout_row.switch.isChecked()

    def _has_design(self, mod: ModProject) -> bool:
        """Would the shot's design replace one that's in use?"""
        if self.role == THUMB:
            return bool(mod.thumb.shot)
        return bool(mod.thumb.shot) or any(p.kind == "branded" for p in mod.previews)

    def _refresh(self, choice_changed: bool = False):
        self.role = self.role_pick.value()
        path = self.target.currentData()
        note = ""
        if choice_changed:
            self._loaded = None
            if path:
                try:
                    self._loaded = projects.load(path)
                except projects.ProjectError as exc:
                    note = str(exc)
            has_design = self._loaded is not None and self._has_design(self._loaded)
            self.layout_row.switch.blockSignals(True)
            self.layout_row.switch.setChecked(not has_design)       # never replace a design unasked
            self.layout_row.switch.blockSignals(False)
        mod = self._loaded
        self.new_box.setVisible(not path)
        self.layout_row.setVisible(self.shot.layout is not None)
        ok = mod is not None if path else bool(self.name.text().strip())
        if mod is not None:
            if self.role == PREVIEW and not mod.can_add_preview():
                ok, note = False, f"{mod.name} already has {MAX_PREVIEWS} images. Remove one first."
            elif self.use_layout and self._has_design(mod):
                note = ("This replaces the thumbnail's picture, text and images." if self.role == THUMB else
                        "This replaces the text and images on every Branded image.")
                note += " Ctrl+Z in the mod brings them back."
            elif self.role == THUMB and mod.thumb.shot:
                note = "This replaces the thumbnail's picture. Ctrl+Z in the mod brings it back."
        self.note.setText(note)
        self.note.setVisible(bool(note))
        self.ok.setEnabled(ok)

    def _open(self):
        if self._loaded is not None:
            self.mod, self.is_new = self._loaded, False
        else:
            fonts = self.ctx.fonts.fonts
            family, style = ((self.shot.title_font if self.use_layout else None)
                             or split_key(fonts, pick_default(fonts)))
            self.mod = projects.create(self.name.text().strip(), self.kind.value(), self.ctx.settings.brand,
                                       family, style)
        self.accept()
