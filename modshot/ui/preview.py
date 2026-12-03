"""The live preview: shows the rendered image and handles dragging.

Drag a logo or a text line to move it (with centre snapping); drag anywhere
else to pan the image inside the crop frame; scroll to zoom.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..core.layout import TIMESTAMP_ZONE
from ..core.render import Hit

SNAP = 0.015          # snap distance, as a fraction of the image
GUIDE = QColor("#ff5ad1")


class PreviewCanvas(QWidget):
    layerMoved = Signal(str, int, float, float)   # kind, index, cx, cy (0..1)
    panned = Signal(float, float)                 # dx, dy as a fraction of the output size
    zoomed = Signal(float)                        # multiply zoom by this factor
    dragFinished = Signal()
    renderSizeChanged = Signal(int, int)
    deleteRequested = Signal(str, int)            # Delete / Backspace on the selected layer

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Stage")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(320, 320)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("Preview. Drag text or images to move them, drag the picture to pan, "
                               "scroll to zoom.")
        self._img: QImage | None = None
        self._aspect = 1.0
        self._hits: list[Hit] = []
        self._drag = None          # ("layer", kind, index, grab_dx, grab_dy) | ("pan", last_pos)
        self._hover: Hit | None = None
        self._guides = (False, False)
        self._accent = QColor("#5cc496")
        self._message = "Pick a screenshot to start"
        self.show_guides = True
        self._layout_guides: dict | None = None   # YouTube tab: thirds, centre, safe margin, timestamp
        self._selected: tuple[str, int] | None = None

    # -- state ------------------------------------------------------------
    def set_accent(self, color: str):
        self._accent = QColor(color)
        self.update()

    def set_aspect(self, aspect: float):
        if abs(aspect - self._aspect) > 1e-6:
            self._aspect = aspect
            self._emit_size()
            self.update()

    def set_image(self, img: QImage | None, hits: list[Hit] | None = None):
        self._img = img
        self._hits = hits or []
        if self._selected and not any((h.kind, h.index) == self._selected for h in self._hits):
            self._selected = None
        self.update()

    def set_layout_guides(self, guides: dict | None):
        """Composition guides drawn over the preview (never exported)."""
        self._layout_guides = guides
        self.update()

    def set_message(self, text: str):
        self._message = text
        self.update()

    # -- geometry ---------------------------------------------------------
    def image_rect(self) -> QRectF:
        margin = 28
        w = max(10, self.width() - margin * 2)
        h = max(10, self.height() - margin * 2)
        if w / h > self._aspect:
            ih, iw = h, h * self._aspect
        else:
            iw, ih = w, w / self._aspect
        return QRectF((self.width() - iw) / 2, (self.height() - ih) / 2, iw, ih)

    def render_size(self) -> tuple[int, int]:
        r = self.image_rect()
        dpr = self.devicePixelRatioF()
        return max(64, int(r.width() * dpr)), max(64, int(r.height() * dpr))

    def _emit_size(self):
        self.renderSizeChanged.emit(*self.render_size())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._emit_size()

    def _to_rel(self, pos: QPointF) -> tuple[float, float]:
        r = self.image_rect()
        return (pos.x() - r.x()) / r.width(), (pos.y() - r.y()) / r.height()

    def _hit_at(self, x: float, y: float) -> Hit | None:
        # Logos are drawn on top of text, so test them first; last drawn wins.
        for kind in ("logo", "text"):
            for h in reversed(self._hits):
                if h.kind == kind and h.contains(x, y):
                    return h
        return None

    # -- painting ---------------------------------------------------------
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = self.image_rect()
        if self._img is None or self._img.isNull():
            p.setPen(QColor("#888888"))
            p.drawText(self.rect(), Qt.AlignCenter, self._message)
            return
        # soft shadow
        for i, a in enumerate((26, 18, 10)):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, a))
            g = 4 + i * 4
            p.drawRoundedRect(r.adjusted(-g / 2, -g / 2 + 6, g / 2, g / 2 + 6), 6, 6)
        p.drawImage(r, self._img)

        # hover / drag outline
        target = None
        if self._drag and self._drag[0] == "layer":
            target = next((h for h in self._hits if h.kind == self._drag[1] and h.index == self._drag[2]),
                          None)
        elif self._hover:
            target = self._hover
        elif self._selected and self.hasFocus():
            target = next((h for h in self._hits if (h.kind, h.index) == self._selected), None)
        if target:
            pen = QPen(self._accent, 1.5, Qt.DashLine)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            # follows rotated layers
            p.drawPolygon(QPolygonF([QPointF(r.x() + x * r.width(), r.y() + y * r.height())
                                     for x, y in target.corners()]))

        if self._layout_guides:
            self._paint_layout_guides(p, r)

        # centre guides while snapped
        if self.show_guides and (self._guides[0] or self._guides[1]):
            pen = QPen(GUIDE, 1.5, Qt.DashLine)
            p.setPen(pen)
            if self._guides[0]:
                x = r.center().x()
                p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
            if self._guides[1]:
                y = r.center().y()
                p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))

    def _paint_layout_guides(self, p: QPainter, r: QRectF):
        g = self._layout_guides
        line = QPen(QColor(255, 255, 255, 150), 1, Qt.DashLine)
        p.setBrush(Qt.NoBrush)
        if g.get("thirds"):
            p.setPen(line)
            for k in (1, 2):
                x = r.left() + r.width() * k / 3
                y = r.top() + r.height() * k / 3
                p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
                p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
        if g.get("centre"):
            p.setPen(QPen(QColor(255, 255, 255, 150), 1, Qt.DotLine))
            c = r.center()
            p.drawLine(QPointF(c.x(), r.top()), QPointF(c.x(), r.bottom()))
            p.drawLine(QPointF(r.left(), c.y()), QPointF(r.right(), c.y()))
        if g.get("safe_margin"):
            m = max(0.0, min(25.0, float(g.get("safe_margin_pct", 5)))) / 100
            p.setPen(QPen(QColor(255, 210, 63, 190), 1.2, Qt.DashLine))
            p.drawRect(r.adjusted(r.width() * m, r.height() * m, -r.width() * m, -r.height() * m))
        if g.get("timestamp_zone"):
            # Where YouTube puts the video length badge. Shared spec: bottom-right corner,
            # TIMESTAMP_ZONE of the image width x height (same size in the mod).
            zw, zh = r.width() * TIMESTAMP_ZONE[0], r.height() * TIMESTAMP_ZONE[1]
            zone = QRectF(r.right() - zw, r.bottom() - zh, zw, zh)
            p.setPen(QPen(QColor(255, 90, 90, 220), 1.2, Qt.DashLine))
            p.setBrush(QColor(255, 90, 90, 40))
            p.drawRect(zone)
            p.setPen(QColor(255, 255, 255, 220))
            p.drawText(zone, Qt.AlignCenter, "12:34")
            p.setBrush(Qt.NoBrush)

    # -- keyboard ---------------------------------------------------------
    def keyPressEvent(self, e):
        """Arrow keys nudge the last clicked layer (Shift = bigger steps)."""
        if e.key() in (Qt.Key_Delete, Qt.Key_Backspace) and self._selected is not None:
            kind, index = self._selected
            self._selected = None
            self._hover = None
            self.deleteRequested.emit(kind, index)
            return
        steps = {Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0), Qt.Key_Up: (0, -1), Qt.Key_Down: (0, 1)}
        if e.key() not in steps or self._selected is None:
            return super().keyPressEvent(e)
        hit = next((h for h in self._hits if (h.kind, h.index) == self._selected), None)
        if hit is None:
            return super().keyPressEvent(e)
        step = 0.01 if e.modifiers() & Qt.ShiftModifier else 0.002
        dx, dy = steps[e.key()]
        self.layerMoved.emit(hit.kind, hit.index, hit.ax + dx * step, hit.ay + dy * step * self._aspect)
        self.dragFinished.emit()

    # -- mouse ------------------------------------------------------------
    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton or self._img is None:
            return
        x, y = self._to_rel(e.position())
        hit = self._hit_at(x, y)
        self.setFocus()
        self._selected = (hit.kind, hit.index) if hit else None
        if hit:
            self._drag = ("layer", hit.kind, hit.index, x - hit.ax, y - hit.ay)
            self.setCursor(Qt.ClosedHandCursor)
        else:
            self._drag = ("pan", e.position())
            self.setCursor(Qt.SizeAllCursor)

    def mouseMoveEvent(self, e):
        x, y = self._to_rel(e.position())
        if not self._drag:
            hit = self._hit_at(x, y) if self._img is not None else None
            if hit is not self._hover:
                self._hover = hit
                self.setCursor(Qt.OpenHandCursor if hit else Qt.ArrowCursor)
                self.update()
            return
        if self._drag[0] == "layer":
            _, kind, index, gx, gy = self._drag
            cx, cy = x - gx, y - gy
            snap_x = abs(cx - 0.5) < SNAP
            snap_y = abs(cy - 0.5) < SNAP
            if snap_x:
                cx = 0.5
            if snap_y:
                cy = 0.5
            self._guides = (snap_x, snap_y)
            self.layerMoved.emit(kind, index, cx, cy)
        else:
            last = self._drag[1]
            r = self.image_rect()
            dx = (e.position().x() - last.x()) / r.width()
            dy = (e.position().y() - last.y()) / r.height()
            self._drag = ("pan", e.position())
            self.panned.emit(dx, dy)

    def mouseReleaseEvent(self, e):
        if self._drag:
            self._drag = None
            self._guides = (False, False)
            self.setCursor(Qt.ArrowCursor)
            self.dragFinished.emit()
            self.update()

    def leaveEvent(self, e):
        if self._hover and not self._drag:
            self._hover = None
            self.update()

    def wheelEvent(self, e):
        if self._img is None:
            return
        steps = e.angleDelta().y() / 120
        if steps:
            self.zoomed.emit(1.1 ** steps)
