"""Brand kit sections, used by first-run setup and Settings: the logo, the body
font and caption style, and the usual colours. Each edits the BrandKit in place
and emits `changed`."""
from __future__ import annotations

from pathlib import Path

from PIL import Image
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout,
                               QWidget)

from ..core import images as image_rules
from ..core.model import BrandKit, ImageLayer, Layout, Outline, Crop
from ..core.render import render
from .context import AppContext
from .dialogs import CircleCropDialog, open_folder
from .widgets import (ColorButton, ColourRow, FontCombo, Segmented, SliderRow, SwitchRow, label, pil_to_pixmap,
                      set_usual_colours)

CHECKER = (70, 74, 80)


class LogoSection(QWidget):
    """Pick the logo (copied into the shared Images folder) and its outline."""
    changed = Signal()

    def __init__(self, ctx: AppContext, brand: BrandKit, parent=None):
        super().__init__(parent)
        self.ctx, self.brand = ctx, brand
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        row = QHBoxLayout()
        self.preview = QLabel()
        self.preview.setFixedSize(150, 150)
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setAccessibleName("Logo preview")
        row.addWidget(self.preview)
        side = QVBoxLayout()
        self.name = label("", muted=True, wrap=True)
        side.addWidget(self.name)
        pick = QPushButton("Choose logo…")
        pick.clicked.connect(self._choose)
        side.addWidget(pick)
        self.circle = QPushButton("Crop to circle…")
        self.circle.setToolTip("Make a round copy of the logo (saved as a new image; the original stays)")
        self.circle.clicked.connect(self._crop_circle)
        side.addWidget(self.circle)
        self.clear = QPushButton("No logo")
        self.clear.setToolTip("Don't use a logo on new mods (the image stays in the Images folder)")
        self.clear.clicked.connect(self._no_logo)
        side.addWidget(self.clear)
        folder = QPushButton("Open images folder")
        folder.setToolTip("The shared Images folder, also used by Photo Mode Overlay")
        folder.clicked.connect(lambda: open_folder(self.ctx.images_dir()) if self.ctx.images_dir() else None)
        side.addWidget(folder)
        side.addStretch(1)
        row.addLayout(side, 1)
        lay.addLayout(row)
        lay.addWidget(label("PNG with a transparent background works best (at least 512 px wide). "
                            "PNG, JPG or WebP, up to 20 MB. It's copied into the shared Images folder, "
                            "so Photo Mode Overlay can use it too.", muted=True, wrap=True))
        self.outline_colour = ColorButton(brand.logo_outline_color, "Outline colour")
        self.outline = SwitchRow("Outline around the logo", brand.logo_outline, [self.outline_colour])
        self.outline.switch.toggled.connect(self._outline_on)
        self.outline_colour.colorChanged.connect(self._outline_col)
        lay.addWidget(self.outline)
        self.width_row = SliderRow("Outline width", 1, 20, int(round(brand.logo_outline_width * 1000)),
                                   lambda v: f"{v / 10:.1f}%")
        self.width_row.valueChanged.connect(self._outline_width)
        lay.addWidget(self.width_row)
        self.refresh()

    def refresh(self):
        b = self.brand
        has = bool(b.logo_file)
        self.name.setText(b.logo_file if has else "No logo yet. You can add one later in Settings.")
        self.circle.setEnabled(has)
        self.clear.setEnabled(has)
        self.width_row.setEnabled(b.logo_outline)
        bg = Image.new("RGB", (300, 300), CHECKER)
        lay = Layout(layers=[ImageLayer(file=b.logo_file, width=0.62,
                                        outline=Outline(enabled=b.logo_outline, color=b.logo_outline_color,
                                                        width=b.logo_outline_width * 3))]) if has else Layout()
        img, _ = render(bg, Crop(x=0, y=0, w=1, h=1), lay, 300, 300, self.ctx.render_ctx())
        self.preview.setPixmap(pil_to_pixmap(img.resize((150, 150), Image.LANCZOS)))

    def _set_logo(self, name: str):
        self.brand.logo_file = name
        self.ctx.reload_images()
        self.refresh()
        self.changed.emit()

    def _choose(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose your logo", str(Path.home()),
                                              "Images (*.png *.jpg *.jpeg *.webp)")
        if not path:
            return
        if not self.ctx.data_dir:
            QMessageBox.information(self, "ModShot", "Choose the shared data folder first.")
            return
        try:
            name = image_rules.add_to_images(path, self.ctx.data_dir)
        except image_rules.ImageRuleError as exc:
            QMessageBox.information(self, "ModShot", str(exc))
            return
        except OSError as exc:
            QMessageBox.warning(self, "ModShot", f"Couldn't copy the logo:\n{exc}")
            return
        self._set_logo(name)

    def _crop_circle(self):
        img = self.ctx.images.get(self.brand.logo_file)
        if img is None:
            return
        dlg = CircleCropDialog(img, self)
        if dlg.exec():
            try:
                name = image_rules.save_png_to_images(dlg.result_image(),
                                                      Path(self.brand.logo_file).stem + " circle",
                                                      self.ctx.data_dir)
            except OSError as exc:
                QMessageBox.warning(self, "ModShot", f"Couldn't save the cropped logo:\n{exc}")
                return
            self._set_logo(name)

    def _no_logo(self):
        self.brand.logo_file = ""
        self.refresh()
        self.changed.emit()

    def _outline_on(self, on):
        self.brand.logo_outline = on
        self.refresh()
        self.changed.emit()

    def _outline_col(self, c):
        self.brand.logo_outline_color = c
        self.refresh()
        self.changed.emit()

    def _outline_width(self, v):
        self.brand.logo_outline_width = v / 1000
        self.refresh()
        self.changed.emit()


class TextSection(QWidget):
    """Body font and caption style."""
    changed = Signal()

    def __init__(self, ctx: AppContext, brand: BrandKit, parent=None):
        super().__init__(parent)
        self.ctx, self.brand = ctx, brand
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(label("Body font", field=True))
        lay.addWidget(label("For captions and small text. A plain, readable font works best. "
                            "Each mod picks its own title font.", muted=True, wrap=True))
        self.font = FontCombo(ctx.fonts, "Body font")
        self.font.set_font(brand.body_family, brand.body_style)
        self.font.fontChosen.connect(self._font)
        lay.addWidget(self.font)
        lay.addWidget(label("Caption style", field=True))
        cs = brand.caption
        self.mode = Segmented([("strip", "Strip along the bottom"), ("over", "Text over the image")], cs.mode)
        self.mode.changed.connect(self._mode)
        lay.addWidget(self.mode)
        self.text_col = ColorButton(cs.color, "Caption text colour")
        self.text_col.colorChanged.connect(lambda c: self._set("color", c))
        self.strip_col = ColorButton(cs.strip_color, "Strip colour")
        self.strip_col.colorChanged.connect(lambda c: self._set("strip_color", c))
        cols = QHBoxLayout()
        cols.addWidget(QLabel("Text"))
        cols.addWidget(self.text_col)
        cols.addSpacing(16)
        self.strip_label = QLabel("Strip")
        cols.addWidget(self.strip_label)
        cols.addWidget(self.strip_col)
        cols.addStretch(1)
        lay.addLayout(cols)
        self.opacity = SliderRow("Strip opacity", 10, 100, int(cs.strip_opacity * 100), lambda v: f"{v}%")
        self.opacity.valueChanged.connect(lambda v: self._set("strip_opacity", v / 100))
        lay.addWidget(self.opacity)
        self.size = SliderRow("Caption size", 25, 90, int(cs.size * 1000), lambda v: f"{v / 10:.1f}%")
        self.size.valueChanged.connect(lambda v: self._set("size", v / 1000))
        lay.addWidget(self.size)
        self._sync()

    def _sync(self):
        strip = self.brand.caption.mode == "strip"
        for w in (self.strip_col, self.strip_label, self.opacity):
            w.setVisible(strip)

    def _font(self, family, style):
        self.brand.body_family, self.brand.body_style = family, style
        self.changed.emit()

    def _mode(self, m):
        self.brand.caption.mode = m
        self._sync()
        self.changed.emit()

    def _set(self, key, value):
        setattr(self.brand.caption, key, value)
        self.changed.emit()


class ColoursSection(QWidget):
    changed = Signal()

    def __init__(self, brand: BrandKit, parent=None):
        super().__init__(parent)
        self.brand = brand
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        lay.addWidget(label("Usual colours", field=True))
        lay.addWidget(label("Shown first in every colour picker. The first one colours banner boxes "
                            "and frames when a mod has no accent colour.", muted=True, wrap=True))
        self.row = ColourRow(brand.colors)
        self.row.changed.connect(self._changed)
        lay.addWidget(self.row)
        set_usual_colours(brand.colors)

    def _changed(self, colours):
        self.brand.colors = colours
        set_usual_colours(colours)
        self.changed.emit()
