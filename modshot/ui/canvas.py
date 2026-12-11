"""The editing canvas: shows the rendered picture and handles dragging.

Drag text or an image to move it (it snaps to the centre, the guides and the
margins); drag anywhere else to move the picture inside the crop; scroll to
zoom. Guides are drawn like Photo Mode Overlay's and never exported.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..core import guides as guide_rules
from ..core.render import Hit

SNAP = 0.012          # snap distance, as a fraction of the image
SNAP_COLOUR = QColor("#ff5ad1")


class Canvas(QWidget):
    layerMoved = Signal(str, int, float, float)   # kind, index, x, y (0..1 of the crop)
    panned = Signal(float, float)                 # dx, dy as a fraction of the crop size
    zoomed = Signal(float, float, float)          # factor, about x, about y
    dragFinished = Signal()
    renderSizeChanged = Signal(int, int)
    selectionChanged = Signal(str, int)           # kind ("" = nothing), index
    deleteRequested = Signal(str, int)
    emptyClicked = Signal()                       # clicked with no picture shown

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Stage")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(320, 240)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("Canvas. Drag text or images to move them, drag the picture to move it, "
                               "scroll to zoom.")
        self._img: QImage | None = None
        self._aspect = 1.0
        self._hits: list[Hit] = []
        self._drag = None
        self._hover: Hit | None = None
        self._snapped: tuple[float | None, float | None] = (None, None)
        self._accent = QColor("#5cc496")
        self._message = "Pick a screenshot to start"
        self._guides = dict(guide_rules.DEFAULTS)
        self._selected: tuple[str, int] | None = None
        self.locked_kinds = {"caption"}            # can be selected but not dragged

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
            self.select(None)
        self.update()

    def set_guides(self, guides: dict):
        self._guides = dict(guides)
        self.update()

    def set_message(self, text: str):
        self._message = text
        self._img = None
        self._hits = []
        self.update()

    def select(self, sel: tuple[str, int] | None):
        if sel != self._selected:
            self._selected = sel
            self.selectionChanged.emit(*(sel or ("", -1)))
            self.update()

    def selected(self) -> tuple[str, int] | None:
        return self._selected

    # -- geometry ---------------------------------------------------------
    def image_rect(self) -> QRectF:
        margin = 24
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
        return max(64, int(r.width() * dpr)), max(36, int(r.height() * dpr))

    def _emit_size(self):
        self.renderSizeChanged.emit(*self.render_size())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._emit_size()

    def _to_rel(self, pos: QPointF) -> tuple[float, float]:
        r = self.image_rect()
        return (pos.x() - r.x()) / r.width(), (pos.y() - r.y()) / r.height()

    def _hit_at(self, x: float, y: float) -> Hit | None:
        for h in reversed(self._hits):          # the last drawn is on top
            if h.contains(x, y):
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
            p.drawText(self.rect(), Qt.AlignCenter | Qt.TextWordWrap, self._message)
            return
        for i, a in enumerate((26, 18, 10)):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, a))
            g = 4 + i * 4
            p.drawRoundedRect(r.adjusted(-g / 2, -g / 2 + 6, g / 2, g / 2 + 6), 6, 6)
        p.drawImage(r, self._img)
        p.save()
        p.setClipRect(r)
        self._paint_guides(p, r)
        p.restore()

        target = None
        if self._drag and self._drag[0] == "layer":
            target = next((h for h in self._hits if (h.kind, h.index) == (self._drag[1], self._drag[2])), None)
        elif self._hover:
            target = self._hover
        if target is None and self._selected:
            target = next((h for h in self._hits if (h.kind, h.index) == self._selected), None)
        if target:
            solid = self._selected == (target.kind, target.index)
            p.setPen(QPen(self._accent, 1.5, Qt.SolidLine if solid else Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawPolygon(QPolygonF([QPointF(r.x() + x * r.width(), r.y() + y * r.height())
                                     for x, y in target.corners()]))
        sx, sy = self._snapped
        if sx is not None or sy is not None:
            p.setPen(QPen(SNAP_COLOUR, 1.5, Qt.DashLine))
            if sx is not None:
                x = r.left() + sx * r.width()
                p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
            if sy is not None:
                y = r.top() + sy * r.height()
                p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))

    def _paint_guides(self, p: QPainter, r: QRectF):
        """Guides and margins, PMO style: 2 px solid lines, not scaled with the image."""
        g = self._guides
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(*guide_rules.LINE_RGBA), guide_rules.LINE_PX))
        for x0, y0, x1, y1 in guide_rules.lines(g.get("guides")):
            p.drawLine(QPointF(r.left() + x0 * r.width(), r.top() + y0 * r.height()),
                       QPointF(r.left() + x1 * r.width(), r.top() + y1 * r.height()))
        if g.get("margins"):
            m0, n0, m1, n1 = guide_rules.margin_rect(g.get("margin_pct", 5))
            half = guide_rules.LINE_PX / 2          # drawn just inside the inset edge
            p.setPen(QPen(QColor(*guide_rules.MARGIN_RGBA), guide_rules.LINE_PX))
            p.drawRect(QRectF(r.left() + m0 * r.width() + half, r.top() + n0 * r.height() + half,
                              (m1 - m0) * r.width() - 2 * half, (n1 - n0) * r.height() - 2 * half))

    # -- keyboard ---------------------------------------------------------
    def keyPressEvent(self, e):
        """Delete removes the selected layer; arrow keys nudge it (Shift = bigger steps)."""
        if e.key() in (Qt.Key_Delete, Qt.Key_Backspace) and self._selected is not None:
            kind, index = self._selected
            self.select(None)
            self._hover = None
            self.deleteRequested.emit(kind, index)
            return
        steps = {Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0), Qt.Key_Up: (0, -1), Qt.Key_Down: (0, 1)}
        if e.key() not in steps or self._selected is None or self._selected[0] in self.locked_kinds:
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
        if e.button() != Qt.LeftButton:
            return
        if self._img is None:
            self.emptyClicked.emit()
            return
        x, y = self._to_rel(e.position())
        hit = self._hit_at(x, y)
        self.setFocus()
        self.select((hit.kind, hit.index) if hit else None)
        if hit and hit.kind not in self.locked_kinds:
            self._drag = ("layer", hit.kind, hit.index, x - hit.ax, y - hit.ay)
            self.setCursor(Qt.ClosedHandCursor)
        elif not hit:
            self._drag = ("pan", e.position())
            self.setCursor(Qt.SizeAllCursor)

    def _snap(self, v: float, targets: list[float]) -> float | None:
        best = min(targets, key=lambda t: abs(t - v), default=None)
        return best if best is not None and abs(best - v) < SNAP else None

    def mouseMoveEvent(self, e):
        x, y = self._to_rel(e.position())
        if not self._drag:
            hit = self._hit_at(x, y) if self._img is not None else None
            if hit is not self._hover:
                self._hover = hit
                movable = hit is not None and hit.kind not in self.locked_kinds
                self.setCursor(Qt.OpenHandCursor if movable else Qt.ArrowCursor)
                self.update()
            return
        if self._drag[0] == "layer":
            _, kind, index, gx, gy = self._drag
            cx, cy = x - gx, y - gy
            xs, ys = guide_rules.snap_targets(self._guides.get("guides"), bool(self._guides.get("margins")),
                                              self._guides.get("margin_pct", 5))
            if e.modifiers() & Qt.AltModifier:          # Alt: no snapping
                sx = sy = None
            else:
                sx, sy = self._snap(cx, xs), self._snap(cy, ys)
            cx = sx if sx is not None else cx
            cy = sy if sy is not None else cy
            self._snapped = (sx, sy)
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
            self._snapped = (None, None)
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
            x, y = self._to_rel(e.position())
            self.zoomed.emit(1.1 ** steps, min(max(x, 0.0), 1.0), min(max(y, 0.0), 1.0))
            self.dragFinished.emit()
