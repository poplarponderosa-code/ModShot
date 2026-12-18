"""Small dialogs and rows shared by several screens: folder rows, circle crop,
opening a folder in File Explorer."""
from __future__ import annotations

import os
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QPointF, QRectF, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLineEdit, QPushButton,
                               QSizePolicy, QVBoxLayout, QWidget)

from ..core.files import display_path, expand_path
from ..core.logo import crop_circle
from .widgets import SliderRow, label, pil_to_qimage


def open_folder(folder) -> None:
    """Show a folder in File Explorer (it must already exist)."""
    folder = str(folder)
    if not Path(folder).is_dir():
        return
    if os.name == "nt":
        os.startfile(folder)  # noqa: S606 - opens File Explorer
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(folder))


def show_files(paths) -> None:
    """Open File Explorer on the files' folder with the files selected, so new exports
    are easy to spot whatever the folder is sorted by."""
    paths = [Path(p) for p in paths if Path(p).exists()]
    if not paths:
        return
    if os.name != "nt":
        open_folder(paths[0].parent)
        return
    try:
        import ctypes
        sh, ole = ctypes.windll.shell32, ctypes.windll.ole32
        sh.ILCreateFromPathW.restype = ctypes.c_void_p
        sh.ILCreateFromPathW.argtypes = [ctypes.c_wchar_p]
        sh.ILFree.argtypes = [ctypes.c_void_p]
        sh.SHOpenFolderAndSelectItems.argtypes = [ctypes.c_void_p, ctypes.c_uint,
                                                  ctypes.POINTER(ctypes.c_void_p), ctypes.c_ulong]
        ole.CoInitialize(None)
        folder = sh.ILCreateFromPathW(str(paths[0].parent))
        items = [sh.ILCreateFromPathW(str(p)) for p in paths]
        try:
            arr = (ctypes.c_void_p * len(items))(*items)
            if sh.SHOpenFolderAndSelectItems(folder, len(items), arr, 0) != 0:
                raise OSError
        finally:
            for pidl in [folder, *items]:
                if pidl:
                    sh.ILFree(pidl)
    except Exception:
        import subprocess
        subprocess.Popen(f'explorer /select,"{paths[0]}"')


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
