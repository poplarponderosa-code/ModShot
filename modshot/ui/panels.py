"""The editor's side panel sections.

Each section works on the editor (see editor.ModEditor): it reads the current
mod and selection in `load()` (without emitting anything) and reports edits
through `editor.layout_edited()` or `editor.picture_edited()`.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QComboBox, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QListWidget,
                               QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget)

from ..core import images as image_rules
from ..core import layout as shared
from ..core import styles
from ..core.model import ImageLayer, Outline, TextLayer
from .widgets import (ColorButton, Collapsible, FlowLayout, FontCombo, RotationRow, Segmented, SliderRow,
                      SwitchRow, hline, label)


class Section(QFrame):
    """A titled block in the side panel."""

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.setObjectName("ExportCard")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(14, 12, 14, 14)
        self.lay.setSpacing(8)
        head = QLabel(title)
        head.setObjectName("StepTitle")
        self.lay.addWidget(head)
        self._loading = False

    def add(self, w):
        if isinstance(w, QWidget):
            self.lay.addWidget(w)
        else:
            self.lay.addLayout(w)
        return w


def _pct(v):
    return f"{v}%"


def _tenths(v):
    return f"{v / 10:.1f}%"


# ---------------------------------------------------------------------------
# Picture: shot, zoom, boost
# ---------------------------------------------------------------------------

class PictureSection(Section):
    def __init__(self, editor, parent=None):
        super().__init__("Picture", parent)
        self.ed = editor
        self.shot = label("", muted=True, wrap=True)
        self.add(self.shot)
        row = QHBoxLayout()
        change = QPushButton("Change shot…")
        change.clicked.connect(editor.change_shot)
        reset = QPushButton("Reset crop")
        reset.clicked.connect(editor.reset_crop)
        row.addWidget(change)
        row.addWidget(reset)
        row.addStretch(1)
        self.add(row)
        self.add(label("Drag the picture to move it; scroll to zoom.", muted=True))
        self.boost = SliderRow("Picture boost", 0, 100, 0, _pct)
        self.boost.slider.setToolTip("A little more colour and contrast")
        self.boost.valueChanged.connect(self._boost)
        self.add(self.boost)
        self.boost_all = QPushButton("Use this boost on every preview")
        self.boost_all.clicked.connect(editor.boost_all_previews)
        self.add(self.boost_all)

    def load(self):
        pic = self.ed.current_picture()
        self.shot.setText(Path(pic.shot).name if pic and pic.shot else "No shot yet")
        self.boost.set_value(int(round((pic.boost if pic else 0) * 100)))
        self.boost_all.setVisible(self.ed.current[0] == "preview")

    def _boost(self, v):
        pic = self.ed.current_picture()
        if pic:
            pic.boost = v / 100
            self.ed.picture_edited()


# ---------------------------------------------------------------------------
# Preview kind and caption
# ---------------------------------------------------------------------------

class PreviewSection(Section):
    def __init__(self, editor, parent=None):
        super().__init__("This preview", parent)
        self.ed = editor
        self.kind = Segmented([("branded", "Branded"), ("caption", "Caption"), ("plain", "Plain")], "plain")
        self.kind.changed.connect(self._kind)
        self.add(self.kind)
        self.note = label("", muted=True, wrap=True)
        self.add(self.note)
        self.reset = QPushButton("Reset from thumbnail")
        self.reset.clicked.connect(editor.reset_branded)
        self.add(self.reset)
        self.caption_label = label("Caption", field=True)
        self.add(self.caption_label)
        self.caption = QPlainTextEdit()
        self.caption.setPlaceholderText("e.g. The harbour district at sunset")
        self.caption.setFixedHeight(64)
        self.caption.setAccessibleName("Caption text")
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self._caption)
        self.caption.textChanged.connect(lambda: None if self._loading else self._timer.start())
        self.add(self.caption)
        self.mode_label = label("Caption style for the whole set", field=True)
        self.add(self.mode_label)
        self.mode = Segmented([("strip", "Strip along the bottom"), ("over", "Text over the image")], "strip")
        self.mode.changed.connect(self._mode)
        self.add(self.mode)

    def load(self):
        item = self.ed.current_item()
        if item is None:
            return
        self._loading = True
        self.kind.set_value(item.kind)
        branded = item.kind == "branded"
        cap = item.kind == "caption"
        linked = self.ed.mod.branded_linked
        self.note.setText(("Every branded preview shares one 16:9 layout. "
                           + ("It follows the thumbnail until you change it here."
                              if linked else "It no longer follows the thumbnail."))
                          if branded else "")
        self.note.setVisible(branded)
        self.reset.setVisible(branded and not linked)
        for w in (self.caption_label, self.caption, self.mode_label, self.mode):
            w.setVisible(cap)
        if self.caption.toPlainText() != item.caption:
            self.caption.setPlainText(item.caption)
        self.mode.set_value(self.ed.mod.caption_mode)
        self._loading = False

    def _kind(self, k):
        item = self.ed.current_item()
        if item:
            item.kind = k
            self.ed.structure_edited()

    def _caption(self):
        item = self.ed.current_item()
        if item:
            item.caption = self.caption.toPlainText()
            self.ed.picture_edited()

    def _mode(self, m):
        self.ed.mod.caption_mode = m
        self.ed.picture_edited()


# ---------------------------------------------------------------------------
# Style presets and frame
# ---------------------------------------------------------------------------

class StyleSection(Section):
    def __init__(self, editor, parent=None):
        super().__init__("Style", parent)
        self.ed = editor
        chips = QWidget()
        flow = FlowLayout(chips, spacing=6)
        for name in (*styles.BUILTIN, styles.SCRATCH):
            b = QPushButton(name)
            b.setObjectName("Chip")
            b.setToolTip("A blank base with no effects" if name == styles.SCRATCH else f"The {name} preset")
            b.clicked.connect(lambda _=False, n=name: editor.apply_builtin(n))
            flow.addWidget(b)
        self.add(chips)
        self.add(label("Pick a style, then adjust anything below.", muted=True))
        row = QHBoxLayout()
        self.mine = QComboBox()
        self.mine.setAccessibleName("My presets")
        row.addWidget(self.mine, 1)
        apply = QPushButton("Apply")
        apply.clicked.connect(self._apply_mine)
        row.addWidget(apply)
        self.add(row)
        save = QPushButton("Save as my preset…")
        save.clicked.connect(self._save)
        self.add(save)
        self.hidden = label("", muted=True, wrap=True)
        self.add(self.hidden)

        self.add(hline())
        self.frame_col = ColorButton("#FFFFFF", "Frame colour")
        self.frame = SwitchRow("Frame", False, [self.frame_col])
        self.frame.switch.toggled.connect(lambda on: self._border("enabled", on))
        self.frame_col.colorChanged.connect(lambda c: self._border("color", c))
        self.add(self.frame)
        self.frame_more = Collapsible("Frame options")
        self.f_width = SliderRow("Thickness", 2, 60, 12, _tenths)
        self.f_width.valueChanged.connect(lambda v: self._border("width", v / 1000))
        self.f_radius = SliderRow("Rounded corners", 0, 20, 0, _pct)
        self.f_radius.valueChanged.connect(lambda v: self._border("radius", v / 100))
        self.f_inset = SliderRow("Inset", 0, 10, 0, _pct)
        self.f_inset.valueChanged.connect(lambda v: self._border("inset", v / 100))
        for w in (self.f_width, self.f_radius, self.f_inset):
            self.frame_more.add(w)
        self.add(self.frame_more)

    def load(self):
        lay = self.ed.current_layout()
        if lay is None:
            return
        self._loading = True
        self._fill_mine()
        b = lay.border
        self.frame.switch.setChecked(b.enabled)
        self.frame_col.set_color(b.color)
        self.f_width.set_value(int(round(b.width * 1000)))
        self.f_radius.set_value(int(round(b.radius * 100)))
        self.f_inset.set_value(int(round(b.inset * 100)))
        self._loading = False

    def _fill_mine(self):
        self.mine.clear()
        too_new: list = []
        fmt = self.ed.current_format()
        for name, path, pf in shared.list_presets(self.ed.ctx.data_dir, fmt, too_new):
            self.mine.addItem(name + ("" if pf else "  (any format)"), str(path))
        if not self.mine.count():
            self.mine.addItem("No saved presets yet", "")
        self.hidden.setText(f"{len(too_new)} preset(s) need a newer ModShot." if too_new else "")
        self.hidden.setVisible(bool(too_new))

    def _apply_mine(self):
        path = self.mine.currentData()
        if path:
            self.ed.apply_preset_file(Path(path))

    def _save(self):
        if not self.ed.ctx.data_dir:
            return
        name, ok = QInputDialog.getText(self, "Save as my preset", "Preset name")
        name = name.strip()
        if not ok or not name:
            return
        target = shared.preset_path(self.ed.ctx.data_dir, name)
        if target.exists() and QMessageBox.question(
                self, "Save as my preset", f"Replace your preset “{name}”?") != QMessageBox.Yes:
            return
        try:
            shared.save_preset(self.ed.ctx.data_dir, self.ed.current_layout(), name, self.ed.current_format())
        except (OSError, shared.LayoutError) as exc:
            QMessageBox.warning(self, "ModShot", str(exc))
            return
        self._fill_mine()

    def _border(self, key, value):
        if self._loading:
            return
        lay = self.ed.current_layout()
        if lay is not None:
            setattr(lay.border, key, value)
            self.ed.layout_edited()


# ---------------------------------------------------------------------------
# Layers
# ---------------------------------------------------------------------------

def layer_title(layer, name: str) -> str:
    if isinstance(layer, TextLayer):
        if layer.follow_name:
            return f"Title · {name or 'name'}"
        first = (layer.text.strip().splitlines() or [""])[0]
        return f"Text · {first[:28] or 'empty'}"
    if isinstance(layer, ImageLayer):
        return "Logo" if layer.brand_logo else f"Image · {layer.file or 'none'}"
    return f"{layer.get('type', 'Layer')} (kept, not shown)"


class LayersSection(Section):
    def __init__(self, editor, parent=None):
        super().__init__("Text and images", parent)
        self.ed = editor
        self.list = QListWidget()
        self.list.setFixedHeight(120)
        self.list.setAccessibleName("Layers, front at the top")
        self.list.currentRowChanged.connect(self._picked)
        self.add(self.list)
        row = QHBoxLayout()
        add_text = QPushButton("Add text")
        add_text.clicked.connect(editor.add_text)
        add_image = QPushButton("Add image")
        add_image.clicked.connect(editor.add_image)
        self.remove = QPushButton("Remove")
        self.remove.clicked.connect(editor.remove_selected)
        for b in (add_text, add_image, self.remove):
            row.addWidget(b)
        self.add(row)
        row = QHBoxLayout()
        self.front = QPushButton("Bring to front")
        self.front.clicked.connect(lambda: editor.reorder_selected(True))
        self.back = QPushButton("Send to back")
        self.back.clicked.connect(lambda: editor.reorder_selected(False))
        row.addWidget(self.front)
        row.addWidget(self.back)
        self.add(row)

    def load(self):
        lay = self.ed.current_layout()
        self._loading = True
        self.list.clear()
        self._rows: list[int] = []
        if lay is not None:
            for i in reversed(range(len(lay.layers))):        # front first
                it = QListWidgetItem(layer_title(lay.layers[i], self.ed.mod.name))
                if isinstance(lay.layers[i], dict):
                    it.setFlags(Qt.NoItemFlags)
                self.list.addItem(it)
                self._rows.append(i)
        sel = self.ed.selected_index()
        if sel is not None and sel in self._rows:
            self.list.setCurrentRow(self._rows.index(sel))
        for b in (self.remove, self.front, self.back):
            b.setEnabled(sel is not None)
        self._loading = False

    def _picked(self, row):
        if self._loading or row < 0 or row >= len(self._rows):
            return
        self.ed.select_layer(self._rows[row])


# ---------------------------------------------------------------------------
# Selected text layer
# ---------------------------------------------------------------------------

class TextSection(Section):
    def __init__(self, editor, parent=None):
        super().__init__("Text", parent)
        self.ed = editor
        self.follow = SwitchRow("Show the mod's name", False)
        self.follow.switch.toggled.connect(self._follow)
        self.add(self.follow)
        self.text = QPlainTextEdit()
        self.text.setFixedHeight(60)
        self.text.setAccessibleName("Text")
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(200)
        self._timer.timeout.connect(lambda: self._set("text", self.text.toPlainText()))
        self.text.textChanged.connect(lambda: None if self._loading else self._timer.start())
        self.add(self.text)
        self.font = FontCombo(editor.ctx.fonts, "Font")
        self.font.fontChosen.connect(self._font)
        self.add(self.font)
        row = QHBoxLayout()
        self.colour = ColorButton("#FFFFFF", "Text colour")
        self.colour.colorChanged.connect(lambda c: self._set("color", c))
        row.addWidget(QLabel("Colour"))
        row.addWidget(self.colour)
        row.addStretch(1)
        self.align = Segmented([("left", "Left"), ("center", "Centre"), ("right", "Right")], "center")
        self.align.changed.connect(lambda a: self._set("align", a))
        row.addWidget(self.align)
        self.add(row)
        self.size = SliderRow("Size", 20, 400, 120, _tenths)
        self.size.valueChanged.connect(lambda v: self._set("size", v / 1000))
        self.add(self.size)
        self.caps = SwitchRow("ALL CAPS", False)
        self.caps.switch.toggled.connect(lambda on: self._set("all_caps", on))
        self.add(self.caps)
        self.spacing = SliderRow("Letter spacing", 0, 60, 0, lambda v: "normal" if v == 0 else f"{v}%")
        self.spacing.valueChanged.connect(lambda v: self._set("letter_spacing", v / 100))
        self.add(self.spacing)
        self.lines = SliderRow("Line spacing", 70, 200, 100, _pct)
        self.lines.valueChanged.connect(lambda v: self._set("line_spacing", v / 100))
        self.add(self.lines)
        self.rotation = RotationRow()
        self.rotation.valueChanged.connect(lambda a: self._set("rotation", a))
        self.add(self.rotation)

        self.add(hline())
        self.out_col = ColorButton("#000000", "Outline colour")
        self.outline = SwitchRow("Outline", False, [self.out_col])
        self.outline.switch.toggled.connect(lambda on: self._sub("outline", "enabled", on))
        self.out_col.colorChanged.connect(lambda c: self._sub("outline", "color", c))
        self.add(self.outline)
        self.out_w = SliderRow("Outline width", 1, 30, 6, _tenths)
        self.out_w.valueChanged.connect(lambda v: self._sub("outline", "width", v / 1000))
        self.add(self.out_w)

        self.sh_col = ColorButton("#000000", "Shadow colour")
        self.shadow = SwitchRow("Shadow", False, [self.sh_col])
        self.shadow.switch.toggled.connect(lambda on: self._sub("shadow", "enabled", on))
        self.sh_col.colorChanged.connect(lambda c: self._sub("shadow", "color", c))
        self.add(self.shadow)
        self.sh_more = Collapsible("Shadow options")
        self.sh_op = SliderRow("Opacity", 0, 100, 60, _pct)
        self.sh_op.valueChanged.connect(lambda v: self._sub("shadow", "opacity", v / 100))
        self.sh_blur = SliderRow("Softness", 0, 40, 8, _tenths)
        self.sh_blur.valueChanged.connect(lambda v: self._sub("shadow", "blur", v / 1000))
        self.sh_dist = SliderRow("Distance", 0, 30, 6, _tenths)
        self.sh_dist.valueChanged.connect(self._shadow_distance)
        for w in (self.sh_op, self.sh_blur, self.sh_dist):
            self.sh_more.add(w)
        self.add(self.sh_more)

        self.add(hline())
        self.bn_col = ColorButton("#000000", "Banner colour")
        self.banner = SwitchRow("Banner", False, [self.bn_col])
        self.banner.switch.toggled.connect(lambda on: self._sub("banner", "enabled", on))
        self.bn_col.colorChanged.connect(lambda c: self._sub("banner", "color", c))
        self.add(self.banner)
        self.bn_more = QWidget()
        bl = QVBoxLayout(self.bn_more)
        bl.setContentsMargins(0, 0, 0, 0)
        self.per_line = Segmented([("block", "Whole block"), ("line", "Each line")], "block")
        self.per_line.changed.connect(lambda k: self._sub("banner", "per_line", k == "line"))
        bl.addWidget(self.per_line)
        self.bn_op = SliderRow("Opacity", 10, 100, 45, _pct)
        self.bn_op.valueChanged.connect(lambda v: self._sub("banner", "opacity", v / 100))
        bl.addWidget(self.bn_op)
        self.bn_width_mode = Segmented([("full", "Full width"), ("fit", "Fit text"), ("set", "Set width")], "full")
        self.bn_width_mode.changed.connect(self._width_mode)
        bl.addWidget(self.bn_width_mode)
        self.bn_width = SliderRow("Width", 10, 100, 60, _pct)
        self.bn_width.valueChanged.connect(lambda v: self._sub("banner", "width", v / 100))
        bl.addWidget(self.bn_width)
        self.bn_height = SliderRow("Height", 0, 50, 0, lambda v: "fit text" if v == 0 else f"{v}%")
        self.bn_height.valueChanged.connect(lambda v: self._sub("banner", "height", v / 100))
        bl.addWidget(self.bn_height)
        self.pad_x = SliderRow("Padding left and right", 0, 150, 30, _pct)
        self.pad_x.valueChanged.connect(lambda v: self._sub("banner", "pad_x", v / 100))
        bl.addWidget(self.pad_x)
        self.pad_y = SliderRow("Padding top and bottom", 0, 150, 20, _pct)
        self.pad_y.valueChanged.connect(lambda v: self._sub("banner", "pad_y", v / 100))
        bl.addWidget(self.pad_y)
        self.join = SwitchRow("Join touching banners", True)
        self.join.switch.toggled.connect(self._join)
        bl.addWidget(self.join)
        self.add(self.bn_more)

    def layer(self) -> TextLayer | None:
        lay = self.ed.current_layout()
        i = self.ed.selected_index()
        if lay is None or i is None or i >= len(lay.layers) or not isinstance(lay.layers[i], TextLayer):
            return None
        return lay.layers[i]

    def load(self):
        t = self.layer()
        if t is None:
            return
        self._loading = True
        self.follow.switch.setChecked(t.follow_name)
        if self.text.toPlainText() != t.text:
            self.text.setPlainText(t.text)
        self.text.setEnabled(not t.follow_name)
        self.font.set_font(t.font_family, t.font_style)
        self.colour.set_color(t.color)
        self.align.set_value(t.align)
        self.size.set_value(int(round(t.size * 1000)))
        self.caps.switch.setChecked(t.all_caps)
        self.spacing.set_value(int(round(t.letter_spacing * 100)))
        self.lines.set_value(int(round(t.line_spacing * 100)))
        self.rotation.set_value(t.rotation)
        self.outline.switch.setChecked(t.outline.enabled)
        self.out_col.set_color(t.outline.color)
        self.out_w.set_value(int(round(t.outline.width * 1000)))
        self.out_w.setVisible(t.outline.enabled)
        self.shadow.switch.setChecked(t.shadow.enabled)
        self.sh_col.set_color(t.shadow.color)
        self.sh_op.set_value(int(round(t.shadow.opacity * 100)))
        self.sh_blur.set_value(int(round(t.shadow.blur * 1000)))
        self.sh_dist.set_value(int(round(max(t.shadow.offset_x, t.shadow.offset_y) * 1000)))
        self.sh_more.setVisible(t.shadow.enabled)
        b = t.banner
        self.banner.switch.setChecked(b.enabled)
        self.bn_col.set_color(b.color)
        self.bn_more.setVisible(b.enabled)
        self.per_line.set_value("line" if b.per_line else "block")
        self.bn_op.set_value(int(round(b.opacity * 100)))
        mode = "full" if b.width >= 0.999 else "fit" if b.width <= 0 else "set"
        self.bn_width_mode.set_value(mode)
        self.bn_width_mode.setVisible(not b.per_line)
        self.bn_width.setVisible(mode == "set" and not b.per_line)
        self.bn_width.set_value(int(round(b.width * 100)) if mode == "set" else 60)
        self.bn_height.set_value(int(round(b.height * 100)))
        self.bn_height.setVisible(not b.per_line)
        self.pad_x.set_value(int(round(b.pad_x * 100)))
        self.pad_y.set_value(int(round(b.pad_y * 100)))
        self.join.switch.setChecked(self.ed.current_layout().banner_join)
        self._loading = False

    def _edited(self, reload=False):
        self.ed.layout_edited()
        if reload:
            self.load()

    def _set(self, key, value):
        t = self.layer()
        if self._loading or t is None:
            return
        setattr(t, key, value)
        self._edited()

    def _sub(self, part, key, value):
        t = self.layer()
        if self._loading or t is None:
            return
        setattr(getattr(t, part), key, value)
        self._edited(reload=key in ("enabled", "per_line"))

    def _follow(self, on):
        t = self.layer()
        if self._loading or t is None:
            return
        t.follow_name = on
        if on:
            t.text = self.ed.mod.name
            t.role = "title" if t.role in ("", "body") else t.role
        self._edited(reload=True)

    def _font(self, family, style):
        t = self.layer()
        if self._loading or t is None:
            return
        t.font_family, t.font_style = family, style
        if t.role == "title":
            t.role = "body"          # its own font now, so it stops following the title font
        self._edited()

    def _shadow_distance(self, v):
        t = self.layer()
        if self._loading or t is None:
            return
        t.shadow.offset_x = t.shadow.offset_y = v / 1000
        self._edited()

    def _width_mode(self, mode):
        t = self.layer()
        if self._loading or t is None:
            return
        t.banner.width = {"full": 1.0, "fit": 0.0, "set": 0.6}[mode]
        self._edited(reload=True)

    def _join(self, on):
        lay = self.ed.current_layout()
        if self._loading or lay is None:
            return
        lay.banner_join = on
        self._edited()


# ---------------------------------------------------------------------------
# Selected image layer
# ---------------------------------------------------------------------------

class ImageSection(Section):
    def __init__(self, editor, parent=None):
        super().__init__("Image", parent)
        self.ed = editor
        self.brand = SwitchRow("Use my brand logo", True)
        self.brand.switch.toggled.connect(self._brand)
        self.add(self.brand)
        row = QHBoxLayout()
        self.file = QComboBox()
        self.file.setAccessibleName("Image file")
        self.file.activated.connect(self._file)
        row.addWidget(self.file, 1)
        add = QPushButton("Add…")
        add.setToolTip("Copy an image into the shared Images folder")
        add.clicked.connect(self._add_file)
        row.addWidget(add)
        self.add(row)
        self.width = SliderRow("Size", 3, 80, 20, _pct)
        self.width.valueChanged.connect(lambda v: self._set("width", v / 100))
        self.add(self.width)
        self.out_col = ColorButton("#FFFFFF", "Outline colour")
        self.outline = SwitchRow("Outline", True, [self.out_col])
        self.outline.switch.toggled.connect(lambda on: self._outline("enabled", on))
        self.out_col.colorChanged.connect(lambda c: self._outline("color", c))
        self.add(self.outline)
        self.out_w = SliderRow("Outline width", 1, 30, 6, _tenths)
        self.out_w.valueChanged.connect(lambda v: self._outline("width", v / 1000))
        self.add(self.out_w)
        self.rotation = RotationRow()
        self.rotation.valueChanged.connect(lambda a: self._set("rotation", a))
        self.add(self.rotation)

    def layer(self) -> ImageLayer | None:
        lay = self.ed.current_layout()
        i = self.ed.selected_index()
        if lay is None or i is None or i >= len(lay.layers) or not isinstance(lay.layers[i], ImageLayer):
            return None
        return lay.layers[i]

    def load(self):
        im = self.layer()
        if im is None:
            return
        self._loading = True
        self.brand.switch.setChecked(im.brand_logo)
        self.file.clear()
        names = self.ed.ctx.image_names()
        self.file.addItems(names)
        if im.file and im.file not in names:
            self.file.addItem(f"{im.file} (missing)")
        shown = self.ed.ctx.settings.brand.logo_file if im.brand_logo else im.file
        idx = self.file.findText(shown)
        self.file.setCurrentIndex(max(0, idx))
        self.file.setEnabled(not im.brand_logo)
        self.width.set_value(int(round(im.width * 100)))
        self.outline.switch.setChecked(im.outline.enabled)
        self.out_col.set_color(im.outline.color)
        self.out_w.set_value(int(round(im.outline.width * 1000)))
        self.out_w.setVisible(im.outline.enabled)
        self.rotation.set_value(im.rotation)
        self._loading = False

    def _set(self, key, value):
        im = self.layer()
        if self._loading or im is None:
            return
        setattr(im, key, value)
        self.ed.layout_edited()

    def _outline(self, key, value):
        im = self.layer()
        if self._loading or im is None:
            return
        setattr(im.outline, key, value)
        self.ed.layout_edited()
        if key == "enabled":
            self.load()

    def _brand(self, on):
        im = self.layer()
        if self._loading or im is None:
            return
        im.brand_logo = on
        if on:
            im.file = self.ed.ctx.settings.brand.logo_file
        self.ed.layout_edited()
        self.load()

    def _file(self, _i):
        name = self.file.currentText()
        if name in self.ed.ctx.images:
            self._set("file", name)

    def _add_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Add an image", str(Path.home()),
                                              "Images (*.png *.jpg *.jpeg *.webp)")
        if not path or not self.ed.ctx.data_dir:
            return
        try:
            name = image_rules.add_to_images(path, self.ed.ctx.data_dir)
        except image_rules.ImageRuleError as exc:
            QMessageBox.information(self, "ModShot", str(exc))
            return
        except OSError as exc:
            QMessageBox.warning(self, "ModShot", f"Couldn't copy the image:\n{exc}")
            return
        self.ed.ctx.reload_images()
        im = self.layer()
        if im is not None:
            im.brand_logo = False
            im.file = name
            self.ed.layout_edited()
        self.load()


def new_text_layer(editor) -> TextLayer:
    b = editor.ctx.settings.brand
    return TextLayer(id="text", role="body", text="New text", font_family=b.body_family, font_style=b.body_style,
                     size=0.07, y=0.5, outline=Outline(enabled=True, color="#000000", width=0.003))


def new_image_layer(editor) -> ImageLayer:
    b = editor.ctx.settings.brand
    names = editor.ctx.image_names()
    file = b.logo_file or (names[0] if names else "")
    return ImageLayer(id="image", file=file, brand_logo=bool(b.logo_file), width=0.2,
                      outline=Outline(enabled=b.logo_outline, color=b.logo_outline_color, width=b.logo_outline_width))
