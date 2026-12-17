"""Export: the format decides size, file type and aspect; names are automatic.

The sheet lists the files it will write and, next to the Export button, the
old files that will go to the Recycle Bin. Pressing Export is the confirmation.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageOps
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton,
                               QVBoxLayout)

from ..core import exporting, files
from ..core.model import ModProject
from .context import AppContext
from .widgets import Collapsible, Segmented, SliderRow, SwitchRow, hline, label
from .workers import run_job


def _loader():
    cache: dict[str, Image.Image] = {}

    def load(path: str) -> Image.Image:
        if path not in cache:
            with Image.open(path) as img:
                cache[path] = ImageOps.exif_transpose(img).convert("RGB")
        return cache[path]
    return load


class ExportDialog(QDialog):
    def __init__(self, ctx: AppContext, mod: ModProject, on_prefs_changed, parent=None):
        super().__init__(parent)
        self.ctx, self.mod, self.on_prefs_changed = ctx, mod, on_prefs_changed
        self.folder = ctx.screenshots_dir
        self.result_info: tuple[list, list] | None = None
        self.used_shots: list[str] = []         # the screenshots that went into the export
        self.setWindowTitle(f"Export {mod.name}")
        self.setMinimumWidth(620)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        head = QLabel(f"Export {mod.name}")
        head.setObjectName("StepTitle")
        head.setStyleSheet("font-size: 14pt;")
        lay.addWidget(head)
        lay.addWidget(label(f"To {files.display_path(self.folder)}, ready to pick when you publish.", muted=True,
                            wrap=True))

        self.thumb = QCheckBox("Thumbnail")
        self.thumb.setChecked(bool(mod.thumb.shot))
        self.thumb.setEnabled(bool(mod.thumb.shot))
        self.thumb_files = label("", muted=True, wrap=True)
        images = "Preview Image and Screenshots" if mod.is_map else "Screenshots"
        self.previews = QCheckBox(images)
        self.previews.setChecked(bool(mod.previews))
        self.previews.setEnabled(bool(mod.previews))
        self.preview_files = label("", muted=True, wrap=True)
        for w in (self.thumb, self.thumb_files, self.previews, self.preview_files):
            lay.addWidget(w)
        self.thumb.toggled.connect(self.refresh)
        self.previews.toggled.connect(self.refresh)

        adv = Collapsible("Advanced")
        p = mod.export
        adv.add(label("Thumbnail", field=True))
        row = QHBoxLayout()
        self.thumb_fmt = Segmented([("png", "PNG"), ("jpg", "JPG")], p.thumb_fmt)
        self.thumb_fmt.changed.connect(lambda v: self._pref("thumb_fmt", v))
        row.addWidget(self.thumb_fmt)
        self.thumb_size = QComboBox()
        for s in exporting.THUMB_SIZES:
            self.thumb_size.addItem(f"{s} × {s}", s)
        self.thumb_size.setCurrentIndex(max(0, self.thumb_size.findData(p.thumb_size)))
        self.thumb_size.activated.connect(lambda _i: self._pref("thumb_size", self.thumb_size.currentData()))
        row.addWidget(self.thumb_size)
        row.addStretch(1)
        adv.add(row)
        adv.add(label(images, field=True))
        row = QHBoxLayout()
        self.preview_fmt = Segmented([("jpg", "JPG"), ("png", "PNG")], p.preview_fmt)
        self.preview_fmt.changed.connect(lambda v: self._pref("preview_fmt", v))
        row.addWidget(self.preview_fmt)
        self.preview_size = QComboBox()
        for w, h in exporting.PREVIEW_SIZES:
            self.preview_size.addItem(exporting.size_label(w, h), (w, h))
        self.preview_size.setCurrentIndex(max(0, self.preview_size.findData((p.preview_w, p.preview_h))))
        self.preview_size.activated.connect(self._preview_size)
        row.addWidget(self.preview_size)
        row.addStretch(1)
        adv.add(row)
        self.auto = SwitchRow("JPG: best quality under 2 MB", p.jpg_auto)
        self.auto.setToolTip("Picks the highest JPG quality that keeps each file under Paradox Mods' 2 MB limit")
        self.auto.switch.toggled.connect(lambda on: self._pref("jpg_auto", on))
        adv.add(self.auto)
        self.quality = SliderRow("JPG quality", 40, 100, p.jpg_quality)
        self.quality.valueChanged.connect(lambda v: self._pref("jpg_quality", v))
        adv.add(self.quality)
        lay.addWidget(adv)

        lay.addWidget(hline())
        self.recycle_note = label("", wrap=True)
        self.recycle_note.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.recycle_note)
        row = QHBoxLayout()
        self.progress = label("", muted=True)
        row.addWidget(self.progress, 1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        self.go = QPushButton("Export")
        self.go.setObjectName("Primary")
        self.go.clicked.connect(self._export)
        row.addWidget(cancel)
        row.addWidget(self.go)
        lay.addLayout(row)
        self.refresh()

    # -- state ------------------------------------------------------------------
    def _pref(self, key, value):
        setattr(self.mod.export, key, value)
        self.on_prefs_changed()
        self.refresh()

    def _preview_size(self, _i):
        w, h = self.preview_size.currentData()
        self.mod.export.preview_w, self.mod.export.preview_h = w, h
        self.on_prefs_changed()
        self.refresh()

    def plan(self):
        return exporting.plan_for(self.mod, self.folder, self.thumb.isChecked(), self.previews.isChecked())

    def refresh(self, *_):
        p = self.mod.export
        self.quality.setVisible(not p.jpg_auto)
        plan = self.plan()
        if plan.thumb:
            self.thumb_files.setText(f"{plan.thumb.name} · {p.thumb_size} × {p.thumb_size} {p.thumb_fmt.upper()}")
        else:
            self.thumb_files.setText("Pick a screenshot for the thumbnail first." if not self.mod.thumb.shot
                                     else "Not exported this time.")
        if plan.previews:
            first, last = plan.previews[0].name, plan.previews[-1].name
            names = first if len(plan.previews) == 1 else f"{first} … {last}"
            size = exporting.size_label(p.preview_w, p.preview_h)
            self.preview_files.setText(f"{len(plan.previews)} image(s) · {names} · {size} {p.preview_fmt.upper()}")
        else:
            self.preview_files.setText("Add images in the filmstrip first." if not self.mod.previews
                                       else "Not exported this time.")
        if plan.recycle:
            shown = "\n".join(f"  • {r.name}" for r in plan.recycle)
            self.recycle_note.setText(f"Will go to the Recycle Bin (you can restore them from there):\n{shown}")
        else:
            self.recycle_note.setText("Nothing is replaced.")
        n = len(plan.targets)
        self.go.setEnabled(n > 0 and bool(self.folder) and Path(self.folder).is_dir())
        self.go.setText(f"Export {n} image{'s' if n != 1 else ''}" +
                        (f" and replace {len(plan.recycle)}" if plan.recycle else ""))

    # -- exporting ----------------------------------------------------------------
    def _busy(self, on: bool, text: str = ""):
        self.go.setEnabled(not on)
        self.progress.setText(text)

    def _export(self):
        plan = self.plan()
        self._busy(True, "Making the images…")
        run_job(_build, self.mod.clone(), self.ctx.settings.brand.clone(),
                self.ctx.render_ctx(self.mod.name, self.ctx.fonts.copy()), plan,
                done=lambda items: self._built(plan, items), failed=self._failed)

    def _failed(self, msg):
        self._busy(False)
        self.refresh()
        QMessageBox.warning(self, "ModShot", f"Couldn't export:\n{msg}")

    def _built(self, plan, items):
        big = [i for i in items if i.over_limit]
        png_thumb = next((i for i in big if i.kind == "thumb" and i.data.fmt == "png"), None)
        if png_thumb is not None:
            box = QMessageBox(self)
            box.setWindowTitle("Thumbnail over 2 MB")
            box.setText(f"{png_thumb.path.name} is {files.human_size(png_thumb.data.size)}. Paradox Mods "
                        f"accepts 2 MB at most.")
            as_jpg = box.addButton("Export as JPG", QMessageBox.AcceptRole)
            box.addButton("Export anyway", QMessageBox.DestructiveRole)
            cancel = box.addButton(QMessageBox.Cancel)
            box.exec()
            if box.clickedButton() is cancel:
                self._busy(False)
                self.refresh()
                return
            if box.clickedButton() is as_jpg:
                self.thumb_fmt.set_value("jpg")
                self._pref("thumb_fmt", "jpg")
                self._export()
                return
        elif big:
            names = ", ".join(i.path.name for i in big)
            if QMessageBox.question(self, "Over 2 MB", f"{names} {'is' if len(big) == 1 else 'are'} over Paradox "
                                    f"Mods' 2 MB limit. Export anyway?") != QMessageBox.Yes:
                self._busy(False)
                self.refresh()
                return
        self._busy(True, "Saving…")
        shots = [self.mod.thumb.shot] if plan.thumb else []
        shots += [p.shot for p, _ in zip(self.mod.previews, plan.previews)]
        self.used_shots = list(dict.fromkeys(shots))
        run_job(exporting.write_exports, items, plan, self.mod.name, done=self._written, failed=self._failed)

    def _written(self, res):
        self.result_info = res
        self.accept()


def _build(mod, brand, rctx, plan):
    return exporting.build_exports(mod, brand, rctx, plan, _loader())
