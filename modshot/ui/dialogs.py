"""Settings and first-run setup."""
from __future__ import annotations

import os
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout,
                               QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMessageBox, QPushButton, QSizePolicy, QVBoxLayout, QWidget)

from .. import VERSION
from ..core import locations, settings_io, updates
from ..core.files import display_path, expand_path
from ..core.logo import crop_circle
from ..core.settings import Settings, default_screenshot_dir
from .widgets import SliderRow, SwitchRow, hline, label, pil_to_pixmap, pil_to_qimage


def _open_folder(folder):
    folder = str(folder)
    Path(folder).mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        os.startfile(folder)  # noqa: S606 - opens File Explorer
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(folder))


class FolderRow(QWidget):
    def __init__(self, title: str, path: str, hint: str = "", parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        lay.addWidget(label(title, field=True))
        row = QHBoxLayout()
        self.edit = QLineEdit(display_path(path))   # shows ~ instead of the user folder
        self.edit.setAccessibleName(title)
        row.addWidget(self.edit, 1)
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse)
        row.addWidget(browse)
        lay.addLayout(row)
        if hint:
            lay.addWidget(label(hint, muted=True, wrap=True))
        self._title = title

    def _browse(self):
        start = self.path() or str(Path.home())
        d = QFileDialog.getExistingDirectory(self, self._title, start)
        if d:
            self.edit.setText(display_path(str(Path(d))))

    def set_path(self, path: str):
        self.edit.setText(display_path(path))

    def path(self) -> str:
        return expand_path(self.edit.text())


def _detected_folder() -> str:
    d = default_screenshot_dir()
    return str(d) if d.is_dir() else ""


class FirstRunDialog(QDialog):
    """Shown once: pick the screenshots, export and shared data folders.

    Also shown to existing users when the Video Thumbnail Overlay locations file
    doesn't exist yet (`shared_only=True`), so both apps agree on the folders.
    """

    def __init__(self, settings: Settings, parent=None, shared_only: bool = False):
        super().__init__(parent)
        heading = "Set up shared folders" if shared_only else "Welcome to ModShot"
        self.setWindowTitle(heading)
        self.setMinimumWidth(580)
        self.settings = settings
        self.shared_only = shared_only
        lay = QVBoxLayout(self)
        lay.setSpacing(14)
        title = QLabel(heading)
        title.setObjectName("StepTitle")
        title.setStyleSheet("font-size: 15pt;")
        lay.addWidget(title)
        found = _detected_folder()
        if shared_only:
            intro = ("ModShot and the Video Thumbnail Overlay mod share a screenshots folder and a data "
                     "folder for presets and images. Check both below; either app can change them later.")
        elif found:
            intro = ("Pick where your screenshots are and where finished images should be saved. "
                     "Both default to your Cities: Skylines II screenshots folder.")
        else:
            intro = ("We couldn't find the Cities: Skylines II screenshots folder automatically. "
                     "Please choose it below.")
        lay.addWidget(label(intro, wrap=True))
        default = found or str(default_screenshot_dir())
        self.src = FolderRow("Screenshots folder", settings.source_dir or default)
        lay.addWidget(self.src)
        self.dst = FolderRow("Save exports to", settings.dest_dir or default,
                             "Exports are named Thumbnail_<Name> so they're easy to filter out.")
        if not shared_only:
            lay.addWidget(self.dst)
        self.data = FolderRow("Shared data folder (presets and images)",
                              settings.data_dir or str(locations.default_data_dir()),
                              "Used with the Video Thumbnail Overlay mod. Images you put in its Images "
                              "folder show up in ModShot too.")
        lay.addWidget(self.data)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok)
        buttons.button(QDialogButtonBox.Ok).setText("Save" if shared_only else "Start")
        buttons.button(QDialogButtonBox.Ok).setObjectName("Primary")
        buttons.accepted.connect(self._accept)
        lay.addWidget(buttons)

    def _accept(self):
        src, dst, data = self.src.path(), self.dst.path(), self.data.path()
        if not src or not Path(src).is_dir():
            QMessageBox.warning(self, "ModShot", "Please choose a screenshots folder that exists.")
            return
        if not dst:
            dst = src
        try:
            Path(dst).mkdir(parents=True, exist_ok=True)
            if data:
                locations.ensure_data_dirs(data)
        except OSError as exc:
            QMessageBox.warning(self, "ModShot", f"Couldn't create a folder:\n{exc}")
            return
        self.settings.source_dir, self.settings.dest_dir = src, dst
        self.settings.data_dir = data
        self.settings.first_run_done = True
        if locations.game_installed():
            try:
                locations.write_locations(src, data)
            except locations.LocationsTooNew as exc:
                QMessageBox.information(self, "ModShot", str(exc))
            except OSError:
                pass   # the app still works with its own settings
        self.accept()


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(600)
        self.settings = settings
        lay = QVBoxLayout(self)
        lay.setSpacing(12)

        lay.addWidget(label("FOLDERS", section=True))
        self.src = FolderRow("Screenshots folder (source)", settings.source_dir)
        self.dst = FolderRow("Save exports to (destination)", settings.dest_dir)
        lay.addWidget(self.src)
        lay.addWidget(self.dst)
        reset = QPushButton("Use the CS2 screenshots folder for both")
        reset.setObjectName("LinkButton")
        reset.clicked.connect(self._use_default)
        lay.addWidget(reset)
        self.data = FolderRow("Shared data folder (presets and images)",
                              settings.data_dir or str(locations.default_data_dir()),
                              "Shared with the Video Thumbnail Overlay mod. Changing this or the "
                              "screenshots folder updates the mod too.")
        lay.addWidget(self.data)
        self.backup = FolderRow("Backup folder (Screenshot Manager)", settings.backup_dir,
                                "Optional. Used by Back up in the Screenshot Manager.")
        lay.addWidget(self.backup)
        open_logos = QPushButton("Open images folder")
        open_logos.setToolTip("Images in this folder show up in the image list as “shared”")
        open_logos.clicked.connect(self._open_logos)
        lay.addWidget(open_logos, 0, Qt.AlignLeft)
        lay.addWidget(hline())

        lay.addWidget(label("IMAGES", section=True))
        lay.addWidget(label("PNG with a transparent background works best. Bigger is better: "
                            "at least 512 px wide keeps them sharp. Logos, badges, arrows: anything you place on a thumbnail.", muted=True, wrap=True))
        self.logo_list = QListWidget()
        self.logo_list.setIconSize(QSize(48, 48))
        self.logo_list.setMinimumHeight(150)
        self.logo_list.setAccessibleName("Saved images")
        lay.addWidget(self.logo_list)
        row = QHBoxLayout()
        add = QPushButton("Add image…")
        add.clicked.connect(self._add_logo)
        ren = QPushButton("Rename")
        ren.clicked.connect(self._rename_logo)
        rem = QPushButton("Remove")
        rem.clicked.connect(self._remove_logo)
        row.addWidget(add)
        row.addWidget(ren)
        row.addWidget(rem)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(hline())

        lay.addWidget(label("APPEARANCE", section=True))
        trow = QHBoxLayout()
        trow.addWidget(QLabel("Theme"))
        self.theme = QComboBox()
        for key, text in (("system", "Follow Windows"), ("light", "Light"), ("dark", "Dark")):
            self.theme.addItem(text, key)
        self.theme.setCurrentIndex(max(0, self.theme.findData(settings.theme)))
        trow.addWidget(self.theme)
        trow.addStretch(1)
        lay.addLayout(trow)
        self.remember = SwitchRow("Remember text style (font, size, colour) for the next thumbnail",
                                  settings.remember_text_style)
        lay.addWidget(self.remember)
        lay.addWidget(hline())

        lay.addWidget(label("MOVE TO ANOTHER PC", section=True))
        lay.addWidget(label("Export your profiles, saved images and preferences to one .zip, then import it "
                            "on the other PC. Folder locations stay as they are on each PC.", muted=True,
                            wrap=True))
        self.include_shared = QCheckBox("Include the shared presets and images (Video Thumbnail Overlay)")
        self.include_shared.setChecked(settings.export_shared)
        lay.addWidget(self.include_shared)
        mrow = QHBoxLayout()
        exp = QPushButton("Export settings…")
        exp.clicked.connect(self._export)
        imp = QPushButton("Import settings…")
        imp.clicked.connect(self._import)
        openf = QPushButton("Open settings folder")
        openf.setToolTip(display_path(str(Settings.path().parent)))
        openf.clicked.connect(lambda: _open_folder(Settings.path().parent))
        mrow.addWidget(exp)
        mrow.addWidget(imp)
        mrow.addWidget(openf)
        mrow.addStretch(1)
        lay.addLayout(mrow)
        lay.addWidget(hline())

        lay.addWidget(label("UPDATES", section=True))
        urow = QHBoxLayout()
        urow.addWidget(QLabel(f"ModShot {VERSION}"))
        urow.addStretch(1)
        self.check_btn = QPushButton("Check for updates now")
        self.check_btn.clicked.connect(self._check_updates)
        urow.addWidget(self.check_btn)
        lay.addLayout(urow)
        if not updates.enabled():
            self.check_btn.setEnabled(False)
            lay.addWidget(label("Update checks aren't set up yet.", muted=True))
        self.imported = False

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self._fill_logos()

    def _export(self):
        start = str(locations.documents_dir() / "ModShot settings.zip")
        path, _ = QFileDialog.getSaveFileName(self, "Export settings", start, "ModShot settings (*.zip)")
        if not path:
            return
        self.settings.export_shared = self.include_shared.isChecked()
        try:
            c = settings_io.export_zip(self.settings, path, self.include_shared.isChecked())
        except OSError as exc:
            QMessageBox.warning(self, "Export settings", f"Couldn't save the file:\n\n{exc}")
            return
        extra = (f", {c['presets']} presets and {c['shared_images']} shared images"
                 if self.include_shared.isChecked() else "")
        QMessageBox.information(self, "Export settings",
                                f"Saved {Path(path).name} with {len(self.settings.profiles)} profiles, "
                                f"{c['images']} saved images{extra}.")

    def _import(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import settings", str(locations.documents_dir()),
                                              "ModShot settings (*.zip)")
        if not path:
            return
        if QMessageBox.question(self, "Import settings",
                                "Import profiles, saved images and preferences from this file? Profiles and "
                                "images with the same name are updated; your folder locations stay as they "
                                "are. Shared presets and images that already exist are kept.") != QMessageBox.Yes:
            return
        try:
            c = settings_io.import_zip(self.settings, path, self.include_shared.isChecked())
        except (OSError, ValueError, KeyError) as exc:
            QMessageBox.warning(self, "Import settings", f"Couldn't import that file:\n\n{exc}")
            return
        self.imported = True
        self._fill_logos()
        self.theme.setCurrentIndex(max(0, self.theme.findData(self.settings.theme)))
        self.remember.switch.setChecked(self.settings.remember_text_style)
        extra = (f", {c['presets']} presets, {c['shared_images']} shared images"
                 + (f" ({c['skipped']} already here)" if c["skipped"] else "")) if self.include_shared.isChecked() else ""
        QMessageBox.information(self, "Import settings",
                                f"Imported {c['profiles']} profiles, {c['images']} saved images{extra}.")

    def _check_updates(self):
        self.check_btn.setEnabled(False)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            r = updates.check(force=True)
        finally:
            QApplication.restoreOverrideCursor()
            self.check_btn.setEnabled(True)
        if r["error"]:
            QMessageBox.information(self, "Updates", f"Couldn't check for updates right now.\n\n{r['error']}")
        elif r["newer"]:
            if QMessageBox.question(self, "Update available",
                                    f"ModShot {r['version']} is available (you have {VERSION}). "
                                    f"Open the download page?") == QMessageBox.Yes:
                QDesktopServices.openUrl(QUrl(r["url"]))
        else:
            QMessageBox.information(self, "Updates", f"You have the latest version ({VERSION}).")

    def _open_logos(self):
        data = self.data.path()
        if not data:
            return
        try:
            locations.ensure_data_dirs(data)
        except OSError:
            return
        _open_folder(locations.logos_dir(data))

    def _use_default(self):
        d = str(default_screenshot_dir())
        self.src.set_path(d)
        self.dst.set_path(d)

    def _fill_logos(self):
        self.logo_list.clear()
        for e in self.settings.logo_entries():
            item = QListWidgetItem(e.name)
            item.setData(Qt.UserRole, e.id)
            try:
                img = Image.open(Settings.logos_dir() / e.file).convert("RGBA")
                img.thumbnail((96, 96))
                item.setIcon(QIcon(pil_to_pixmap(img)))
            except OSError:
                item.setText(f"{e.name} (file missing)")
            self.logo_list.addItem(item)

    def _add_logo(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose an image", str(Path.home()),
                                              "Images (*.png *.jpg *.jpeg *.webp)")
        if not path:
            return
        try:
            img = Image.open(path)
            img.load()
        except OSError:
            QMessageBox.warning(self, "Image", "That file couldn't be opened as an image.")
            return
        box = QMessageBox(QMessageBox.Question, "Add image", "How should this image be added?", parent=self)
        as_is = box.addButton("Use as is", QMessageBox.AcceptRole)
        circle = box.addButton("Crop to circle…", QMessageBox.AcceptRole)
        box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(as_is)
        box.exec()
        clicked = box.clickedButton()
        cropped = None
        if clicked == circle:
            dlg = CircleCropDialog(img, self)
            if not dlg.exec():
                return
            cropped = dlg.result_image()
        elif clicked != as_is:
            return
        name, ok = QInputDialog.getText(self, "Image name", "Name this image:", text=Path(path).stem)
        if not ok:
            return
        name = name.strip() or Path(path).stem
        if cropped is not None:
            self.settings.add_logo_image(cropped, name)
        else:
            self.settings.add_logo(path, name)
        self._fill_logos()

    def _selected_id(self):
        item = self.logo_list.currentItem()
        return item.data(Qt.UserRole) if item else None

    def _rename_logo(self):
        lid = self._selected_id()
        if not lid:
            return
        name, ok = QInputDialog.getText(self, "Rename image", "New name:",
                                        text=self.logo_list.currentItem().text())
        if ok and name.strip():
            self.settings.rename_logo(lid, name.strip())
            self._fill_logos()

    def _remove_logo(self):
        lid = self._selected_id()
        if not lid:
            return
        if QMessageBox.question(self, "Remove image",
                                "Remove this image from ModShot? Your original file is not touched."
                                ) == QMessageBox.Yes:
            self.settings.remove_logo(lid)
            self._fill_logos()

    def _save(self):
        src, dst = self.src.path(), self.dst.path()
        if src and not Path(src).is_dir():
            QMessageBox.warning(self, "Settings", "The screenshots folder doesn't exist.")
            return
        if dst:
            try:
                Path(dst).mkdir(parents=True, exist_ok=True)
            except OSError:
                QMessageBox.warning(self, "Settings", "Couldn't create the destination folder.")
                return
        data = self.data.path()
        if data:
            try:
                locations.ensure_data_dirs(data)
            except OSError:
                QMessageBox.warning(self, "Settings", "Couldn't create the shared data folder.")
                return
        changed_src = src != self.settings.source_dir
        changed_data = data != self.settings.data_dir
        self.settings.source_dir = src
        self.settings.dest_dir = dst or src
        self.settings.data_dir = data
        self.settings.backup_dir = self.backup.path()
        if (changed_src or changed_data) and (locations.game_installed()
                                              or locations.locations_path().exists()):
            try:   # only the fields that changed, so the mod's other setting is kept
                locations.write_locations(src if changed_src else None, data if changed_data else None)
            except locations.LocationsTooNew as exc:
                QMessageBox.information(self, "Settings", f"Your folders were saved in ModShot only.\n\n{exc}")
            except OSError:
                pass
        self.settings.theme = self.theme.currentData()
        self.settings.remember_text_style = self.remember.switch.isChecked()
        self.settings.export_shared = self.include_shared.isChecked()
        self.accept()


class _CircleView(QWidget):
    """Shows the image with a circle you can drag (move) and scroll (resize)."""

    def __init__(self, img: Image.Image, dialog: "CircleCropDialog"):
        super().__init__(dialog)
        self.dialog = dialog
        self.qimg = pil_to_qimage(img)
        self.iw, self.ih = img.size
        self.setMinimumSize(420, 420)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setCursor(Qt.OpenHandCursor)
        self.setAccessibleName("Circle crop. Drag to move the circle, scroll to resize it.")
        self._drag = None

    def _fit(self) -> tuple[float, float, float]:
        scale = min((self.width() - 20) / self.iw, (self.height() - 20) / self.ih)
        ox = (self.width() - self.iw * scale) / 2
        oy = (self.height() - self.ih * scale) / 2
        return scale, ox, oy

    def paintEvent(self, _):
        d = self.dialog
        scale, ox, oy = self._fit()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor("#202326"))
        p.drawImage(QRectF(ox, oy, self.iw * scale, self.ih * scale), self.qimg)
        centre = QPointF(ox + d.cx * scale, oy + d.cy * scale)
        r = d.r * scale
        shade = QPainterPath()
        shade.addRect(QRectF(self.rect()))
        hole = QPainterPath()
        hole.addEllipse(centre, r, r)
        p.fillPath(shade.subtracted(hole), QColor(0, 0, 0, 150))
        p.setPen(QPen(QColor("#ffffff"), 2))
        p.drawEllipse(centre, r, r)

    def mousePressEvent(self, e):
        self._drag = e.position()
        self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        if self._drag is None:
            return
        scale, _, _ = self._fit()
        delta = e.position() - self._drag
        self._drag = e.position()
        self.dialog.move_by(delta.x() / scale, delta.y() / scale)

    def mouseReleaseEvent(self, _):
        self._drag = None
        self.setCursor(Qt.OpenHandCursor)

    def wheelEvent(self, e):
        steps = e.angleDelta().y() / 120
        if steps:
            self.dialog.set_radius(self.dialog.r * (1.06 ** steps))


class CircleCropDialog(QDialog):
    """Crop a logo to a transparent circle."""

    def __init__(self, img: Image.Image, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Crop image to circle")
        self.img = img.convert("RGBA")
        w, h = self.img.size
        self.cx, self.cy = w / 2, h / 2
        self.max_r = max(w, h) / 2
        self.r = min(w, h) / 2
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        lay.addWidget(label("Drag to move the circle. Scroll or use the slider to resize it. "
                            "Everything outside the circle becomes transparent.", muted=True, wrap=True))
        self.view = _CircleView(self.img, self)
        lay.addWidget(self.view, 1)
        self.size_row = SliderRow("Circle size", 5, 100, int(round(self.r / self.max_r * 100)),
                                  lambda v: f"{v}%")
        self.size_row.valueChanged.connect(lambda v: self.set_radius(self.max_r * v / 100, from_slider=True))
        lay.addWidget(self.size_row)
        centre = QPushButton("Center the circle")
        centre.clicked.connect(self._centre)
        lay.addWidget(centre)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Crop")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self.resize(560, 640)

    def _centre(self):
        self.cx, self.cy = self.img.width / 2, self.img.height / 2
        self.view.update()

    def move_by(self, dx: float, dy: float):
        self.cx = min(max(self.cx + dx, 0), self.img.width)
        self.cy = min(max(self.cy + dy, 0), self.img.height)
        self.view.update()

    def set_radius(self, r: float, from_slider: bool = False):
        self.r = min(max(r, self.max_r * 0.05), self.max_r)
        if not from_slider:
            self.size_row.set_value(int(round(self.r / self.max_r * 100)))
        self.view.update()

    def result_image(self) -> Image.Image:
        return crop_circle(self.img, self.cx, self.cy, self.r)
