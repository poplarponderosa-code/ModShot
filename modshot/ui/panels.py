"""The editor's side panel sections.

Each section works on the editor (see editor.ModEditor): it reads the current
mod and selection in `load()` (without emitting anything) and reports edits
through `editor.layout_edited()` or `editor.picture_edited()`.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QComboBox, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QListWidget,
                               QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget)

from ..core import guides as guide_rules
from ..core import images as image_rules
from ..core import layout as shared
from ..core import shapes, styles
from ..core.model import TONE_FIELDS, YOUTUBE, ImageLayer, Outline, TextLayer
from .widgets import (ColorButton, Collapsible, FlowLayout, FontCombo, NumberBox, RotationRow, Segmented,
                      SliderRow, SwitchRow, ToggleSwitch, hline, label)


class Section(QFrame):
    """A titled block in the side panel."""

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.setObjectName("ExportCard")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(14, 12, 14, 14)
        self.lay.setSpacing(8)
        self.head = QLabel(title)
        self.head.setObjectName("StepTitle")
        self.lay.addWidget(self.head)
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

def _signed(v):
    return f"{v:+d}%" if v else "0%"


class PictureSection(Section):
    def __init__(self, editor, parent=None):
        super().__init__("Picture", parent)
        self.ed = editor
        self.shot = label("", muted=True, wrap=True)
        self.add(self.shot)
        row = QHBoxLayout()
        change = QPushButton("Change shot…")
        change.setToolTip("Pick a different screenshot for this image")
        change.clicked.connect(editor.change_shot)
        reset = QPushButton("Reset crop")
        reset.setToolTip("Show the whole screenshot again, centred")
        reset.clicked.connect(editor.reset_crop)
        row.addWidget(change)
        row.addWidget(reset)
        row.addStretch(1)
        self.add(row)
        self.add(label("Drag the picture to move it; scroll to zoom.", muted=True))
        self.boost = SliderRow("Picture boost", 0, 100, 0, _pct)
        self.boost.setToolTip("A little more colour and contrast in one slider")
        self.boost.valueChanged.connect(lambda v: self._tone("boost", v / 100))
        self.add(self.boost)
        self.spotlight = SliderRow("Spotlight", 0, 100, 0, lambda v: "off" if v == 0 else f"{v}%")
        self.spotlight.setToolTip("Darkens the picture's edges. Drag the round handle in the picture onto your "
                                  "subject.")
        self.spotlight.valueChanged.connect(self._spotlight)
        self.add(self.spotlight)
        self.advanced = Collapsible("Advanced")
        self.brightness = SliderRow("Brightness", -50, 50, 0, _signed)
        self.contrast = SliderRow("Contrast", -50, 50, 0, _signed)
        self.saturation = SliderRow("Saturation", -50, 50, 0, _signed)
        self.saturation.setToolTip("How strong the colours are")
        for key, row in (("brightness", self.brightness), ("contrast", self.contrast),
                         ("saturation", self.saturation)):
            row.valueChanged.connect(lambda v, k=key: self._tone(k, v / 50))
            self.advanced.add(row)
        self.add(self.advanced)
        row = QHBoxLayout()
        self.reset_tone = QPushButton("Reset")
        self.reset_tone.setToolTip("Set picture boost, spotlight, brightness, contrast and saturation back "
                                   "to their defaults (unchanged picture)")
        self.reset_tone.clicked.connect(editor.reset_tone)
        row.addWidget(self.reset_tone)
        self.boost_all = QPushButton("Use on every image")
        self.boost_all.setToolTip("Copy the picture boost and Advanced settings to the Preview Image and every "
                                  "Screenshot (not the thumbnail)")
        self.boost_all.clicked.connect(editor.boost_all_previews)
        row.addWidget(self.boost_all, 1)
        self.add(row)

    def load(self):
        pic = self.ed.current_picture()
        self.shot.setText(Path(pic.shot).name if pic and pic.shot else "No shot yet")
        self.boost.set_value(int(round((pic.boost if pic else 0) * 100)))
        for key, row in (("brightness", self.brightness), ("contrast", self.contrast),
                         ("saturation", self.saturation)):
            row.set_value(int(round((getattr(pic, key) if pic else 0) * 50)))
        self.spotlight.set_value(int(round((pic.spotlight if pic else 0) * 100)))
        self.boost_all.setVisible(self.ed.current[0] == "preview")
        self._update_reset()

    def _update_reset(self):
        pic = self.ed.current_picture()
        self.reset_tone.setEnabled(bool(pic) and any(getattr(pic, k) for k in (*TONE_FIELDS, "spotlight")))

    def _spotlight(self, v):
        self._tone("spotlight", v / 100)
        self.ed.canvas.set_spot(self.ed.spot_point())

    def _tone(self, key, value):
        pic = self.ed.current_picture()
        if pic:
            setattr(pic, key, value)
            self._update_reset()
            self.ed.picture_edited()


# ---------------------------------------------------------------------------
# Preview kind and caption
# ---------------------------------------------------------------------------

class PreviewSection(Section):
    def __init__(self, editor, parent=None):
        super().__init__("This image", parent)
        self.ed = editor
        self.kind = Segmented([("branded", "Branded"), ("caption", "Caption"), ("plain", "Plain")], "plain")
        self.kind.set_tooltips({"branded": "The thumbnail's look, reworked for 16:9 (shared by every branded image)",
                                "caption": "The picture with a short caption",
                                "plain": "Just the picture"})
        self.kind.changed.connect(self._kind)
        self.add(self.kind)
        self.note = label("", muted=True, wrap=True)
        self.add(self.note)
        self.reset = QPushButton("Reset from thumbnail")
        self.reset.setToolTip("Make the branded layout follow the thumbnail again (your changes here are replaced)")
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
        self.note.setText(("Every branded image shares one 16:9 layout. "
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
            b.setToolTip(STYLE_TIPS.get(name, f"The {name} style"))
            b.clicked.connect(lambda _=False, n=name: editor.apply_builtin(n))
            flow.addWidget(b)
        self.add(chips)
        self.add(label("Pick a style, then adjust anything below.", muted=True))
        row = QHBoxLayout()
        self.mine = QComboBox()
        self.mine.setAccessibleName("My styles")
        self.mine.setToolTip("Styles you saved (shared with Photo Mode Overlay)")
        row.addWidget(self.mine, 1)
        apply = QPushButton("Apply")
        apply.setToolTip("Use the chosen saved style on this image")
        apply.clicked.connect(self._apply_mine)
        row.addWidget(apply)
        self.add(row)
        save = QPushButton("Save as new style…")
        save.setToolTip("Save the current look as a style you can reuse on other mods.")
        save.clicked.connect(self._save)
        self.add(save)
        self.palette_apply = QPushButton("Apply palette")
        self.palette_apply.clicked.connect(editor.apply_palette)
        self.add(self.palette_apply)
        self.hidden = label("", muted=True, wrap=True)
        self.add(self.hidden)

        self.add(hline())
        self.frame_col = ColorButton("#FFFFFF", "Frame colour")
        self.frame = SwitchRow("Frame", False, [self.frame_col])
        self.frame.setToolTip("A border around the whole image")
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
        has = bool(self.ed.mod.palette.colors)
        self.palette_apply.setEnabled(has)
        self.palette_apply.setToolTip(
            "Banner and label boxes and the frame take the palette's first colour; text on boxes turns black or white"
            if has else "Choose a palette at the top first")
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
            self.mine.addItem("No saved styles yet", "")
        self.hidden.setText(f"{len(too_new)} style(s) need a newer ModShot." if too_new else "")
        self.hidden.setVisible(bool(too_new))

    def _apply_mine(self):
        path = self.mine.currentData()
        if path:
            self.ed.apply_preset_file(Path(path))

    def _save(self):
        if not self.ed.ctx.data_dir:
            return
        name, ok = QInputDialog.getText(self, "Save as new style", "Style name")
        name = name.strip()
        if not ok or not name:
            return
        target = shared.preset_path(self.ed.ctx.data_dir, name)
        if target.exists() and QMessageBox.question(
                self, "Save as new style", f"Replace your style “{name}”?") != QMessageBox.Yes:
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
    if isinstance(layer, ImageLayer) and layer.shape in shapes.NAMES:
        return f"Shape · {shapes.NAMES[layer.shape]}"
    if isinstance(layer, ImageLayer):
        return "Logo" if layer.brand_logo else f"Image · {layer.file or 'none'}"
    return f"{layer.get('type', 'Layer')} (kept, not shown)"


class LayersSection(Section):
    def __init__(self, editor, parent=None):
        super().__init__("Layers", parent)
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
        add_image.setToolTip("Add your logo or another image from the shared Images folder")
        add_image.clicked.connect(editor.add_image)
        add_shape = QPushButton("Add shape")
        add_shape.setToolTip("Add an arrow, circle, underline or map pin")
        menu = QMenu(add_shape)
        for key, name in shapes.NAMES.items():
            menu.addAction(name, lambda k=key: editor.add_shape(k))
        add_shape.setMenu(menu)
        self.remove = QPushButton("Remove")
        self.remove.setToolTip("Remove the selected layer (Delete)")
        self.remove.clicked.connect(editor.remove_selected)
        for b in (add_text, add_image, add_shape):
            row.addWidget(b)
        self.add(row)
        row = QHBoxLayout()
        row.addWidget(self.remove)
        self.front = QPushButton("To front")
        self.front.setToolTip("Bring the selected layer to the front")
        self.front.clicked.connect(lambda: editor.reorder_selected(True))
        self.back = QPushButton("To back")
        self.back.setToolTip("Send the selected layer to the back")
        self.back.clicked.connect(lambda: editor.reorder_selected(False))
        row.addWidget(self.front)
        row.addWidget(self.back)
        self.add(row)
        self.pos_row = QWidget()
        pr = QHBoxLayout(self.pos_row)
        pr.setContentsMargins(0, 2, 0, 0)
        pr.setSpacing(6)
        pr.addWidget(QLabel("Position"))
        pr.addStretch(1)
        self.pos_x = NumberBox(accessible_name="X position in pixels")
        self.pos_y = NumberBox(accessible_name="Y position in pixels")
        for name, box in (("X", self.pos_x), ("Y", self.pos_y)):
            box.setFixedWidth(84)
            box.setToolTip(f"{'Left' if name == 'X' else 'Top'} edge of the layer, in pixels from the "
                           f"{'left' if name == 'X' else 'top'} of the image (at export size). Type a number and "
                           f"press Enter.")
            pr.addWidget(QLabel(name))
            pr.addWidget(box)
        self.pos_x.committed.connect(lambda v: editor.set_layer_position(x=v))
        self.pos_y.committed.connect(lambda v: editor.set_layer_position(y=v))
        self.add(self.pos_row)

    def update_position(self):
        pos = self.ed.layer_position()
        self.pos_row.setVisible(pos is not None)
        if pos is not None:
            self.pos_x.set_quiet(pos[0])
            self.pos_y.set_quiet(pos[1])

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
        self.update_position()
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
        self.follow = SwitchRow(f"Show the {editor.NAME_OF}'s name", False)
        self.follow.setToolTip("The text follows the name (and the title font), so renaming updates it")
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
        self.colour_label = QLabel("Colour")
        row.addWidget(self.colour_label)
        row.addWidget(self.colour)
        row.addStretch(1)
        self.align = Segmented([("left", "Left"), ("center", "Centre"), ("right", "Right")], "center")
        self.align.changed.connect(lambda a: self._set("align", a))
        row.addWidget(self.align)
        self.add(row)
        self.lines_switch = SwitchRow("Colour for each line", False)
        self.lines_switch.setToolTip("Give every line of this text its own colour")
        self.lines_switch.switch.toggled.connect(self._per_line_colours)
        self.add(self.lines_switch)
        self.line_row = QWidget()
        lr = QVBoxLayout(self.line_row)          # one row per line: its colour, number and words
        lr.setContentsMargins(0, 0, 0, 0)
        lr.setSpacing(4)
        self.line_cols, self.line_names, self.line_boxes = [], [], []
        for n in range(MAX_LINE_COLOURS):
            box = QWidget()
            bl = QHBoxLayout(box)
            bl.setContentsMargins(0, 0, 0, 0)
            b = ColorButton("#FFFFFF", f"Colour of line {n + 1}")
            b.colorChanged.connect(lambda c, n=n: self._line_colour(n, c))
            name = QLabel()
            name.setTextFormat(Qt.PlainText)
            bl.addWidget(b)
            bl.addWidget(name, 1)
            lr.addWidget(box)
            self.line_cols.append(b)
            self.line_names.append(name)
            self.line_boxes.append(box)
        self.add(self.line_row)
        self.size = SliderRow("Size", 20, 400, 120, _tenths)
        self.size.valueChanged.connect(lambda v: self._set("size", v / 1000))
        self.add(self.size)
        self.caps = SwitchRow("ALL CAPS", False)
        self.caps.setToolTip("Shows the text in capitals without retyping it")
        self.caps.switch.toggled.connect(lambda on: self._set("all_caps", on))
        self.add(self.caps)
        self.spacing = SliderRow("Letter spacing", 0, 60, 0, lambda v: "normal" if v == 0 else f"{v}%", reset=0)
        self.spacing.valueChanged.connect(lambda v: self._set("letter_spacing", v / 100))
        self.add(self.spacing)
        self.lines = SliderRow("Line spacing", 70, 200, 100, _pct, reset=100)
        self.lines.valueChanged.connect(lambda v: self._set("line_spacing", v / 100))
        self.add(self.lines)
        self.rotation = RotationRow()
        self.rotation.valueChanged.connect(lambda a: self._set("rotation", a))
        self.add(self.rotation)

        self.add(hline())
        self.out_col = ColorButton("#000000", "Outline colour")
        self.outline = SwitchRow("Outline", False, [self.out_col])
        self.outline.setToolTip("A line around each letter. New text uses the outline setting you used last.")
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
        self.banner.setToolTip("A box behind the text")
        self.banner.switch.toggled.connect(lambda on: self._sub("banner", "enabled", on))
        self.bn_col.colorChanged.connect(lambda c: self._sub("banner", "color", c))
        self.add(self.banner)
        self.bn_more = QWidget()
        bl = QVBoxLayout(self.bn_more)
        bl.setContentsMargins(0, 0, 0, 0)
        self.per_line = Segmented([("block", "Whole block"), ("line", "Each line")], "block")
        self.per_line.set_tooltips({"block": "One box behind all the lines",
                                    "line": "A box sized to each line, stacked with no gap"})
        self.per_line.changed.connect(lambda k: self._sub("banner", "per_line", k == "line"))
        bl.addWidget(self.per_line)
        self.bn_op = SliderRow("Opacity", 10, 100, 45, _pct)
        self.bn_op.valueChanged.connect(lambda v: self._sub("banner", "opacity", v / 100))
        bl.addWidget(self.bn_op)
        self.bn_width_mode = Segmented([("full", "Full width"), ("fit", "Fit text"), ("set", "Set width")], "full")
        self.bn_width_mode.set_tooltips({"full": "Across the whole image", "fit": "Just wide enough for the text",
                                         "set": "A width you choose"})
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
        self.join.setToolTip("Banners that touch or nearly touch become one box")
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
        self._load_lines(t)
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
        if key == "color" and "\n" not in t.shown_text(self.ed.mod.name):
            t.line_colors = []                  # down to one line: the main colour is the only one
        if key in ("text", "color"):
            self._load_lines(t)
        self._edited()

    def _load_lines(self, t):
        lines = t.shown_text(self.ed.mod.name).split("\n")
        n = len(lines)
        on = any(t.line_colors)
        self.lines_switch.setVisible(n > 1)
        self.line_row.setVisible(n > 1 and on)
        self.lines_switch.switch.blockSignals(True)
        self.lines_switch.switch.setChecked(on)
        self.lines_switch.switch.blockSignals(False)
        own = on and 1 < n <= MAX_LINE_COLOURS      # every line has its own button below
        self.colour.setVisible(not own)
        self.colour_label.setVisible(not own)
        self.colour.set_color(t.line_color(0) if n == 1 else t.color)
        for i, b in enumerate(self.line_cols):
            self.line_boxes[i].setVisible(i < n)
            b.set_color(t.line_color(i))
            words = lines[i].strip() if i < n else ""
            shown = words if len(words) <= 26 else words[:25] + "…"
            self.line_names[i].setText(f"Line {i + 1}: {shown or '(empty)'}")

    def _per_line_colours(self, on):
        t = self.layer()
        if self._loading or t is None:
            return
        t.line_colors = [t.color] if on else []
        self._load_lines(t)
        self._edited()

    def _line_colour(self, n, colour):
        t = self.layer()
        if self._loading or t is None:
            return
        t.line_colors += [""] * (n + 1 - len(t.line_colors))
        t.line_colors[n] = colour
        self._edited()

    def _sub(self, part, key, value):
        t = self.layer()
        if self._loading or t is None:
            return
        setattr(getattr(t, part), key, value)
        if part == "outline":                    # remembered for new text, also next session
            self.ed.ctx.settings.text_outline.update(enabled=t.outline.enabled, color=t.outline.color,
                                                     width=t.outline.width)
            self.ed.ctx.save()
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
        self.shape_box = QWidget()
        sl = QVBoxLayout(self.shape_box)
        sl.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.shape = QComboBox()
        self.shape.setAccessibleName("Shape")
        for key, name in shapes.NAMES.items():
            self.shape.addItem(name, key)
        self.shape.activated.connect(lambda _i: self._shape(self.shape.currentData()))
        row.addWidget(self.shape, 1)
        row.addWidget(QLabel("Colour"))
        self.fill = ColorButton(shapes.OWN_COLOUR, "Shape colour")
        self.fill.colorChanged.connect(lambda c: self._set("fill", c))
        row.addWidget(self.fill)
        sl.addLayout(row)
        row = QHBoxLayout()
        for text, key in (("Flip left to right", "flip_x"), ("Flip top to bottom", "flip_y")):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, k=key: self._flip(k))
            row.addWidget(b)
        sl.addLayout(row)
        self.add(self.shape_box)
        self.file_box = QWidget()
        fl = QVBoxLayout(self.file_box)
        fl.setContentsMargins(0, 0, 0, 0)
        self.add(self.file_box)
        self.brand = SwitchRow("Use my brand logo", True)
        self.brand.setToolTip("Always shows the logo from your brand kit, even after you change it there")
        self.brand.switch.toggled.connect(self._brand)
        fl.addWidget(self.brand)
        row = QHBoxLayout()
        self.file = QComboBox()
        self.file.setAccessibleName("Image file")
        self.file.activated.connect(self._file)
        row.addWidget(self.file, 1)
        add = QPushButton("Add…")
        add.setToolTip("Copy an image into the shared Images folder")
        add.clicked.connect(self._add_file)
        row.addWidget(add)
        fl.addLayout(row)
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
        is_shape = im.shape in shapes.NAMES
        self.head.setText("Shape" if is_shape else "Image")
        self.shape_box.setVisible(is_shape)
        self.file_box.setVisible(not is_shape)
        if is_shape:
            self.shape.setCurrentIndex(self.shape.findData(im.shape))
            self.fill.set_color(im.fill)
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

    def _shape(self, shape):
        im = self.layer()
        if self._loading or im is None:
            return
        im.file = self.ed.share_shape(shape)
        self._set("shape", shape)
        self.ed.sec_layers.load()

    def _flip(self, key):
        im = self.layer()
        if im is not None:
            self._set(key, not getattr(im, key))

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


# ---------------------------------------------------------------------------
# Guides and margins (one app-wide setting, like Photo Mode Overlay's), shown in
# the bar above the canvas: each switch with its choice right beside it.
# ---------------------------------------------------------------------------

class GuidesBar(QWidget):
    def __init__(self, editor, parent=None):
        super().__init__(parent)
        self.ed = editor
        self._loading = False
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        tip = "Lines to help you place things. They're never in the exported images."
        g_label = QLabel("Guides")
        g_label.setToolTip(tip)
        self.guides = ToggleSwitch(True, "Guides")
        self.guides.setToolTip(tip)
        self.guides.toggled.connect(self._on)
        self.type = QComboBox()
        self.type.setAccessibleName("Guide type")
        self.type.setToolTip("Which guides to show")
        for kind in guide_rules.TYPES:
            self.type.addItem(guide_rules.NAMES[kind], kind)
        self.type.activated.connect(lambda _i: self._type(self.type.currentData()))
        m_tip = "Green lines inset from the edges: keep important things inside them"
        m_label = QLabel("Margins")
        m_label.setToolTip(m_tip)
        self.margins = ToggleSwitch(False, "Margins")
        self.margins.setToolTip(m_tip)
        self.margins.toggled.connect(self._margins)
        self.pct = NumberBox(0, 25, " %", "Margin size")
        self.pct.setFixedWidth(64)
        self.pct.setToolTip("Margin size: % of the width and height, from each edge")
        self.pct.committed.connect(self._pct)
        for w in (g_label, self.guides, self.type):
            lay.addWidget(w)
        lay.addSpacing(14)
        for w in (m_label, self.margins, self.pct):
            lay.addWidget(w)
        # YouTube mode only, as in Photo Mode Overlay.
        self.zone_row = SwitchRow("Timestamp", True)
        self.zone_row.setToolTip("Where YouTube puts the video's length. It's never in the exported image.")
        self.zone_row.switch.toggled.connect(self._zone)
        self.layers_row = SwitchRow("Text and images", True)
        self.layers_row.setToolTip("Hide the text and images for a moment to see the picture. They're always "
                                   "exported.")
        self.layers_row.switch.toggled.connect(lambda on: self._loading or editor.show_layers(on))
        for w in (self.zone_row, self.layers_row):
            lay.addSpacing(10)
            lay.addWidget(w)
            w.setVisible(editor.FORMAT == YOUTUBE)
        # Where it appears (maps): the badge on the thumbnail, the loading screen on the Preview Image.
        self.badge_row = SwitchRow("PDX badge", True)
        self.badge_row.setToolTip("Where the PDX Mods badge sits on your thumbnail in the game's Select Map list. "
                                  "It's never in the exported image.")
        self.badge_row.switch.toggled.connect(lambda on: self._where("pdx_badge", on))
        self.loading_row = SwitchRow("Loading screen", False)
        self.loading_row.setToolTip("How the Preview Image looks behind the map's loading screen: heavily blurred, "
                                    "with the game's logo and a tip on top. Never in the exported image.")
        self.loading_row.switch.toggled.connect(lambda on: self._where("loading_screen", on))
        for w in (self.badge_row, self.loading_row):
            lay.addSpacing(10)
            lay.addWidget(w)
            w.hide()

    def load(self):
        g = self.ed.ctx.settings.guides
        self._loading = True
        on = guide_rules.is_on(g)
        self.guides.setChecked(on)
        self.type.setCurrentIndex(max(0, self.type.findData(guide_rules.current_type(g))))
        self.type.setEnabled(on)
        self.margins.setChecked(bool(g.get("margins")))
        self.pct.set_quiet(int(g.get("margin_pct", 5)))
        self.pct.setEnabled(bool(g.get("margins")))
        self.zone_row.switch.setChecked(g.get("timestamp_zone", True) is not False)
        self.layers_row.switch.setChecked(self.ed.layers_shown)
        badge, loading = self.ed.where_rows()
        self.badge_row.setVisible(badge)
        self.loading_row.setVisible(loading)
        self.badge_row.switch.setChecked(g.get("pdx_badge", True) is not False)
        self.loading_row.switch.setChecked(bool(g.get("loading_screen")))
        self._loading = False

    def _where(self, key, on):
        if not self._loading:
            self.ed.ctx.settings.guides[key] = on
            self.ed.guides_edited()

    def _zone(self, on):
        if not self._loading:
            self.ed.ctx.settings.guides["timestamp_zone"] = on
            self.ed.guides_edited()

    def _on(self, on):
        if not self._loading:
            guide_rules.set_on(self.ed.ctx.settings.guides, on)
            self.ed.guides_edited()

    def _type(self, kind):
        if not self._loading:
            guide_rules.set_type(self.ed.ctx.settings.guides, kind)
            self.ed.guides_edited()

    def _margins(self, on):
        if not self._loading:
            self.ed.ctx.settings.guides["margins"] = on
            self.ed.guides_edited()

    def _pct(self, v):
        if not self._loading:
            self.ed.ctx.settings.guides["margin_pct"] = int(v)
            self.ed.guides_edited()


MAX_LINE_COLOURS = 6

STYLE_TIPS = {
    "Clean": "Logo with a white outline; title with an outline and a soft shadow",
    "Banner": "Title on a semi-transparent band across the image, plus the logo",
    "Framed": "Clean, plus a thin border around the image",
    "Label": "Spaced capitals, each line on its own solid box, top-left",
    styles.SCRATCH: "A blank base with no effects, to build your own look",
}


def new_text_layer(editor) -> TextLayer:
    """New text uses the brand kit's body font and the outline setting used last
    (off until you turn it on)."""
    b = editor.ctx.settings.brand
    o = editor.ctx.settings.text_outline
    outline = Outline(enabled=bool(o.get("enabled")), color=str(o.get("color") or "#000000"),
                      width=float(o.get("width") or 0.003))
    return TextLayer(id="text", role="body", text="New text", font_family=b.body_family, font_style=b.body_style,
                     size=0.07, y=0.5, outline=outline)


def new_shape_layer(editor, shape: str) -> ImageLayer:
    w = shapes.WIDTHS[shape] * (1.6 if editor.current_aspect() == 1.0 else 1.0)
    return ImageLayer(id="shape", file=editor.share_shape(shape), shape=shape, fill=shapes.OWN_COLOUR, width=w,
                      outline=Outline(enabled=True, color="#FFFFFF", width=0.006))


def new_image_layer(editor) -> ImageLayer:
    b = editor.ctx.settings.brand
    names = editor.ctx.image_names()
    file = b.logo_file or (names[0] if names else "")
    return ImageLayer(id="image", file=file, brand_logo=bool(b.logo_file), width=0.2,
                      outline=Outline(enabled=b.logo_outline, color=b.logo_outline_color, width=b.logo_outline_width))
