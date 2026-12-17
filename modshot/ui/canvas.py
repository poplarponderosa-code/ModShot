"""The editing canvas: shows the rendered picture and handles dragging.

Drag text or an image to move it: while dragging, the distances in pixels (at
export size) to the nearest edges are shown, and the layer snaps to the centre,
the guides, the margin lines (when margins are on) and to equal distances, e.g.
a logo as far from the top as from the left. Hold Alt to drag without snapping.
Drag anywhere else to move the picture inside the crop; scroll to zoom. Guides
are drawn like Photo Mode Overlay's and never exported.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..core import guides as guide_rules
from ..core.render import Hit

SNAP_PX = 7           # snap distance, in screen pixels
SPOT_PX = 15          # size of the spotlight's handle
SNAP_COLOUR = QColor("#ff5ad1")
MEASURE_COLOUR = QColor("#33b6ff")


def box_of(hit: Hit) -> tuple[float, float, float, float]:
    """The layer's bounding box (rotation included), fractions of the image."""
    pts = hit.corners()
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def snap_axis(pos: float, lo: float, hi: float, centre_targets, edge_targets, tol: float):
    """Snap one axis of a dragged box. `pos` is the anchor; lo/hi are the box's
    edges relative to it. Returns (new pos, line drawn) or (pos, None)."""
    best = None
    mid = (lo + hi) / 2
    for t in centre_targets:
        d = t - (pos + mid)
        if abs(d) < tol and (best is None or abs(d) < abs(best[0])):
            best = (d, t)
    for t in edge_targets:
        for edge in (lo, hi):
            d = t - (pos + edge)
            if abs(d) < tol and (best is None or abs(d) < abs(best[0])):
                best = (d, t)
    return (pos + best[0], best[1]) if best else (pos, None)


def equal_gap(pos: float, lo: float, hi: float, gap: float, tol: float) -> float | None:
    """The position that puts the box's nearer edge `gap` (a fraction of this axis)
    from the image edge, if that's within `tol`."""
    options = [gap - lo, 1 - gap - hi]
    best = min(options, key=lambda p: abs(p - pos))
    return best if abs(best - pos) < tol else None


class Canvas(QWidget):
    layerMoved = Signal(str, int, float, float)   # kind, index, x, y (0..1 of the crop)
    panned = Signal(float, float)                 # dx, dy as a fraction of the crop size
    zoomed = Signal(float, float, float)          # factor, about x, about y
    layerGrabbed = Signal()                       # the mouse went down on a layer that can be moved
    dragFinished = Signal()
    renderSizeChanged = Signal(int, int)
    selectionChanged = Signal(str, int)           # kind ("" = nothing), index
    deleteRequested = Signal(str, int)
    emptyClicked = Signal()                       # clicked with no picture shown
    pictureGrabbed = Signal(float, float)         # the mouse went down on the picture, x, y
    pictureClicked = Signal(float, float)         # and came up again without moving
    spotMoved = Signal(float, float)              # the spotlight's handle was dragged to x, y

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
        self._equal = False                      # snapped to equal distances
        self._out_size = (1024, 1024)            # export size, for distances in pixels
        self._accent = QColor("#5cc496")
        self._message = "Pick a screenshot to start"
        self._guides = dict(guide_rules.DEFAULTS)
        self._selected: tuple[str, int] | None = None
        self.locked_kinds = {"caption"}            # can be selected but not dragged
        self._spot: tuple[float, float] | None = None        # the spotlight's point
        self._zone: tuple[float, float] | None = None        # timestamp zone: width, height
        self._area: list | None = None                       # outline of the slot being edited
        self._notes: list[tuple[float, float, float, str]] = []      # x, y, width, text in empty slots
        self._line = 0.0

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

    def set_spot(self, spot: tuple[float, float] | None):
        self._spot = spot
        self.update()

    def set_timestamp_zone(self, zone: tuple[float, float] | None):
        self._zone = zone
        self.update()

    def set_slots(self, area: list | None, notes: list, line: float = 0.0):
        """The slot being edited (a polygon), what to say in slots with no picture, and the
        dividing lines' thickness (the outline stays clear of them)."""
        self._area, self._notes, self._line = area, notes, line
        self.update()

    def _at(self, x: float, y: float) -> QPointF:
        r = self.image_rect()
        return QPointF(r.left() + x * r.width(), r.top() + y * r.height())

    def _on_spot(self, pos: QPointF) -> bool:
        if self._spot is None:
            return False
        d = pos - self._at(*self._spot)
        return d.x() ** 2 + d.y() ** 2 <= SPOT_PX ** 2

    def set_message(self, text: str):
        self._message = text
        self._img = None
        self._hits = []
        self.update()

    def set_output_size(self, w: int, h: int):
        self._out_size = (max(1, int(w)), max(1, int(h)))

    def output_size(self) -> tuple[int, int]:
        return self._out_size

    def hit_for(self, sel: tuple[str, int] | None) -> Hit | None:
        if sel is None:
            return None
        return next((h for h in self._hits if (h.kind, h.index) == tuple(sel)), None)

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
        self._paint_notes(p, r)
        self._paint_zone(p, r)
        self._paint_guides(p, r)
        if self._area:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(self._accent, 2))
            corners = QPolygonF([self._at(x, y) for x, y in self._area])
            box, inset = corners.boundingRect(), self._line * r.height() / 2 + 2
            c, kx, ky = box.center(), 1 - 2 * inset / box.width(), 1 - 2 * inset / box.height()
            p.drawPolygon(QPolygonF([QPointF(c.x() + (q.x() - c.x()) * kx, c.y() + (q.y() - c.y()) * ky)
                                     for q in corners]))
        p.restore()
        self._paint_spot(p)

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
        if self._drag and self._drag[0] == "layer" and target is not None:
            self._paint_distances(p, r, target)
        sx, sy = self._snapped
        if sx is not None or sy is not None:
            p.setPen(QPen(SNAP_COLOUR, 1.5, Qt.DashLine))
            if sx is not None:
                x = r.left() + sx * r.width()
                p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
            if sy is not None:
                y = r.top() + sy * r.height()
                p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))

    def _gaps(self, hit: Hit) -> tuple[float, float, float, float]:
        """Left, top, right, bottom gaps in export pixels."""
        x0, y0, x1, y1 = box_of(hit)
        W, H = self._out_size
        return x0 * W, y0 * H, (1 - x1) * W, (1 - y1) * H

    def _paint_distances(self, p: QPainter, r: QRectF, hit: Hit):
        """Lines from the layer to the nearest left/right and top/bottom edges, with
        their length in export pixels."""
        x0, y0, x1, y1 = box_of(hit)
        left, top, right, bottom = self._gaps(hit)
        colour = SNAP_COLOUR if self._equal else MEASURE_COLOUR
        p.save()
        font = QFont(p.font())
        font.setPointSizeF(8.5)
        font.setBold(True)
        p.setFont(font)
        fm = QFontMetricsF(font)
        cy = r.top() + (y0 + y1) / 2 * r.height()
        cx = r.left() + (x0 + x1) / 2 * r.width()
        lines = []
        if left <= right:
            lines.append((QPointF(r.left(), cy), QPointF(r.left() + x0 * r.width(), cy), left))
        else:
            lines.append((QPointF(r.left() + x1 * r.width(), cy), QPointF(r.right(), cy), right))
        if top <= bottom:
            lines.append((QPointF(cx, r.top()), QPointF(cx, r.top() + y0 * r.height()), top))
        else:
            lines.append((QPointF(cx, r.top() + y1 * r.height()), QPointF(cx, r.bottom()), bottom))
        for a, b, px in lines:
            p.setPen(QPen(colour, 1.5, Qt.SolidLine, Qt.FlatCap))
            p.drawLine(a, b)
            horizontal = abs(a.y() - b.y()) < 0.5
            for end in (a, b):                       # small end ticks
                if horizontal:
                    p.drawLine(QPointF(end.x(), end.y() - 4), QPointF(end.x(), end.y() + 4))
                else:
                    p.drawLine(QPointF(end.x() - 4, end.y()), QPointF(end.x() + 4, end.y()))
            text = f"{int(round(px))} px"
            tw, th = fm.horizontalAdvance(text) + 10, fm.height() + 4
            mid = QPointF((a.x() + b.x()) / 2, (a.y() + b.y()) / 2)
            box = QRectF(mid.x() - tw / 2, mid.y() - th / 2, tw, th)
            if horizontal:
                box.moveTop(mid.y() - th - 4)
            else:
                box.moveLeft(mid.x() + 6)
            p.setPen(Qt.NoPen)
            p.setBrush(colour)
            p.drawRoundedRect(box, 4, 4)
            p.setPen(QColor("#ffffff"))
            p.drawText(box, Qt.AlignCenter, text)
        p.restore()

    def _paint_notes(self, p: QPainter, r: QRectF):
        for x, y, w, text in self._notes:
            c, half = self._at(x, y), w * r.width() / 2 - 10
            p.setPen(QPen(QColor("#c4c8ce"), 2, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(c + QPointF(-11, -18), c + QPointF(11, -18))
            p.drawLine(c + QPointF(0, -29), c + QPointF(0, -7))
            p.drawText(QRectF(c.x() - half, c.y() + 2, half * 2, 80), Qt.AlignHCenter | Qt.TextWordWrap, text)

    def _paint_zone(self, p: QPainter, r: QRectF):
        """YouTube's video length badge, like Photo Mode Overlay's (shared formats doc)."""
        if self._zone is None:
            return
        w, h = self._zone[0] * r.width(), self._zone[1] * r.height()
        box = QRectF(r.right() - w, r.bottom() - h, w, h)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#FF0000"))
        p.drawRoundedRect(box, 0.22 * h, 0.22 * h)
        f = QFont(p.font())
        f.setPixelSize(max(6, int(h * 0.5)))
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor("#ffffff"))
        p.drawText(box, Qt.AlignCenter, "00:00")

    def _paint_spot(self, p: QPainter):
        if self._spot is None:
            return
        c = self._at(*self._spot)
        for colour, width in ((QColor(0, 0, 0, 170), 4.5), (QColor("#ffffff"), 2)):
            p.setPen(QPen(colour, width))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(c, SPOT_PX - 3, SPOT_PX - 3)
            p.drawEllipse(c, 1.5, 1.5)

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
        self.setFocus()
        if self._on_spot(e.position()):
            self._drag = ("spot",)
            self.setCursor(Qt.ClosedHandCursor)
            return
        hit = self._hit_at(x, y)
        self.select((hit.kind, hit.index) if hit else None)
        if hit and hit.kind not in self.locked_kinds:
            x0, y0, x1, y1 = box_of(hit)
            box = (x0 - hit.ax, y0 - hit.ay, x1 - hit.ax, y1 - hit.ay)   # box edges around the anchor
            self._drag = ("layer", hit.kind, hit.index, x - hit.ax, y - hit.ay, box)
            self.setCursor(Qt.ClosedHandCursor)
            self.layerGrabbed.emit()
        elif not hit:
            self._drag = ("pan", e.position())
            self._pressed = e.position()
            self.setCursor(Qt.SizeAllCursor)
            self.pictureGrabbed.emit(x, y)

    def snap_position(self, cx: float, cy: float, box) -> tuple[float, float]:
        """Snap a dragged layer's anchor (cx, cy). Sets what to draw: snap lines and
        whether it snapped to equal distances."""
        bl, bt, br, bb = box
        r = self.image_rect()
        tol_x, tol_y = SNAP_PX / max(1.0, r.width()), SNAP_PX / max(1.0, r.height())
        g = self._guides
        lines_x, lines_y = guide_rules.snap_targets(g.get("guides"), False, 0)
        lines_x = [v for v in lines_x if v != 0.5]
        lines_y = [v for v in lines_y if v != 0.5]
        edge_x, edge_y = list(lines_x), list(lines_y)
        if g.get("margins"):
            m0, _, m1, _ = guide_rules.margin_rect(g.get("margin_pct", 5))
            edge_x += [m0, m1]
            edge_y += [m0, m1]
        nx, sx = snap_axis(cx, bl, br, [0.5] + lines_x, edge_x, tol_x)
        ny, sy = snap_axis(cy, bt, bb, [0.5] + lines_y, edge_y, tol_y)
        self._equal = False
        W, H = self._out_size
        if sx is None or sy is None:
            # Equal distances: the nearer side gap matches the other axis's nearer gap.
            gap_y_px = min(ny + bt, 1 - (ny + bb)) * H
            gap_x_px = min(nx + bl, 1 - (nx + br)) * W
            ex = equal_gap(nx, bl, br, gap_y_px / W, tol_x) if sx is None else None
            ey = equal_gap(ny, bt, bb, gap_x_px / H, tol_y) if sy is None else None
            if ex is not None and (ey is None or abs(ex - nx) / tol_x <= abs(ey - ny) / tol_y):
                nx, self._equal = ex, True
            elif ey is not None:
                ny, self._equal = ey, True
        self._snapped = (sx, sy)
        return nx, ny

    def mouseMoveEvent(self, e):
        x, y = self._to_rel(e.position())
        if not self._drag:
            if self._on_spot(e.position()):
                self._hover = None
                self.setCursor(Qt.OpenHandCursor)
                self.update()
                return
            hit = self._hit_at(x, y) if self._img is not None else None
            if hit is None and self._hover is None:
                self.setCursor(Qt.ArrowCursor)
            if hit is not self._hover:
                self._hover = hit
                movable = hit is not None and hit.kind not in self.locked_kinds
                self.setCursor(Qt.OpenHandCursor if movable else Qt.ArrowCursor)
                self.update()
            return
        if self._drag[0] == "spot":
            self.spotMoved.emit(min(max(x, 0.0), 1.0), min(max(y, 0.0), 1.0))
        elif self._drag[0] == "layer":
            _, kind, index, gx, gy, box = self._drag
            cx, cy = x - gx, y - gy
            if e.modifiers() & Qt.AltModifier:          # Alt: no snapping
                self._snapped, self._equal = (None, None), False
            else:
                cx, cy = self.snap_position(cx, cy, box)
            self.layerMoved.emit(kind, index, cx, cy)
            self.update()
        else:
            last = self._drag[1]
            r = self.image_rect()
            dx = (e.position().x() - last.x()) / r.width()
            dy = (e.position().y() - last.y()) / r.height()
            self._drag = ("pan", e.position())
            self.panned.emit(dx, dy)

    def mouseReleaseEvent(self, e):
        if self._drag:
            clicked = self._drag[0] == "pan" and (e.position() - self._pressed).manhattanLength() < 4
            self._drag = None
            self._snapped = (None, None)
            self._equal = False
            self.setCursor(Qt.ArrowCursor)
            self.dragFinished.emit()
            self.update()
            if clicked:
                self.pictureClicked.emit(*self._to_rel(e.position()))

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
