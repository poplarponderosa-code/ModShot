"""The editing canvas: shows the rendered picture and handles dragging.

Drag text or an image to move it: while dragging, the distances in pixels (at
export size) to the nearest edges are shown, and the layer snaps to the centre,
the guides, the margin lines (when margins are on) and to equal distances, e.g.
a logo as far from the top as from the left. Hold Alt to drag without snapping.
The selected layer has handles: drag a corner to resize it from the opposite
corner (Shift = from its middle), or the round handle to turn it in 5° steps
(Shift = any angle). Double-click text to edit it.
With margins on, dragging also snaps to a margin that's the same number of
pixels on every side: on a 16:9 image the green lines aren't.
Drag anywhere else to move the picture inside the crop; scroll to zoom. Guides
are drawn like Photo Mode Overlay's and never exported.
"""
from __future__ import annotations

import math
from dataclasses import replace

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QFontMetricsF, QImage, QPainter, QPalette, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..core import guides as guide_rules
from ..core import layout as shared
from ..core.model import snap_angle
from ..core.render import Hit
from . import icons

SNAP_PX = 7           # snap distance, in screen pixels
SPOT_PX = 15          # size of the spotlight's handle
GRAB_PX = 10          # how close to a handle counts as on it
TURN_GAP = 30         # how far the round handle is from the layer
SNAP_COLOUR = QColor("#ff5ad1")
MEASURE_COLOUR = QColor("#33b6ff")


def box_of(hit: Hit) -> tuple[float, float, float, float]:
    """The box around what's visible of the layer (rotation included), fractions of the image."""
    pts = hit.corners(ink=True)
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
    layerScaled = Signal(str, int, float, float, float)     # kind, index, times its size, around x, y
    layerTurned = Signal(str, int, float, float, float)     # kind, index, angle, new anchor x, y
    editRequested = Signal(str, int)              # text was double-clicked: kind, index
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
        self._message = ""
        self._button = "Pick a screenshot…"
        self._guides = dict(guide_rules.DEFAULTS)
        self._selected: tuple[str, int] | None = None
        self.locked_kinds = {"caption"}            # can be selected but not dragged
        self._spot: tuple[float, float] | None = None        # the spotlight's point
        self._zone: tuple[float, float] | None = None        # timestamp zone: width, height
        self._badge = False                                   # the PDX Mods badge (a map's thumbnail)
        self._loading_screen = False                          # the loading screen (a map's Preview Image)
        self._blurred: tuple[int, QImage] | None = None       # (image key, blurred copy) for the loading screen
        self._area: list | None = None                       # outline of the slot being edited
        self._notes: list[tuple[float, float, float, str]] = []      # x, y, width, text in empty slots
        self._note_button = ""              # a button under those notes
        self._line = 0.0
        self._pointer = QPointF()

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
        if self._hover:                         # it may have moved
            self._hover = self.hit_for((self._hover.kind, self._hover.index))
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

    def set_where(self, badge: bool = False, loading_screen: bool = False):
        """"Where it appears": the PDX Mods badge on a map's thumbnail, the loading
        screen over a heavily blurred copy of a map's Preview Image."""
        if (badge, loading_screen) != (self._badge, self._loading_screen):
            self._badge, self._loading_screen = badge, loading_screen
            self.update()

    def _blurred_image(self) -> QImage:
        key = self._img.cacheKey()
        if self._blurred is None or self._blurred[0] != key:
            from PIL import ImageFilter
            from PIL.ImageQt import fromqimage
            from .widgets import pil_to_qimage
            w, h = self._img.width(), self._img.height()
            sw = min(w, 640)                    # a Gaussian blur on a smaller copy: soft, and quick
            small = self._img.scaledToWidth(sw, Qt.SmoothTransformation)
            soft = fromqimage(small).convert("RGB").filter(ImageFilter.GaussianBlur(sw * 0.015))
            self._blurred = key, pil_to_qimage(soft).scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        return self._blurred[1]

    def set_slots(self, area: list | None, notes: list, line: float = 0.0, button: str = ""):
        """The slot being edited (a polygon), what to say in slots with no picture, the
        dividing lines' thickness (the outline stays clear of them) and a button for each note."""
        self._area, self._notes, self._line, self._note_button = area, notes, line, button
        self.update()

    def note_button_rect(self, note) -> QRectF:
        """Where an empty slot's button is drawn (empty when there's none)."""
        if not self._note_button:
            return QRectF()
        x, y, w, text = note
        c, room = self._at(x, y), w * self.image_rect().width() - 12
        fm = QFontMetrics(self.font())
        th = fm.boundingRect(QRect(0, 0, max(20, int(room - 8)), 80), Qt.TextWordWrap, text).height()
        bw = min(room, fm.horizontalAdvance(self._note_button) + 24)
        lines = 1 if bw < room else 2               # a narrow strip: two lines
        return QRectF(c.x() - bw / 2, c.y() + 2 + th + 10, bw, fm.height() * lines + 14)

    def on_note_button(self, x: float, y: float) -> bool:
        return any(self.note_button_rect(n).contains(self._at(x, y)) for n in self._notes)

    def _at(self, x: float, y: float) -> QPointF:
        r = self.image_rect()
        return QPointF(r.left() + x * r.width(), r.top() + y * r.height())

    def _on_spot(self, pos: QPointF) -> bool:
        if self._spot is None:
            return False
        d = pos - self._at(*self._spot)
        return d.x() ** 2 + d.y() ** 2 <= SPOT_PX ** 2

    def set_message(self, text: str, button: str = ""):
        """Words on an empty canvas, and optionally a button under them (a click
        anywhere on the empty canvas does the same)."""
        self._message, self._button = text, button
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

    # -- handles ----------------------------------------------------------
    def _corners(self, hit: Hit) -> list[QPointF]:
        """Top left, top right, bottom right, bottom left (before rotation), on screen."""
        return [self._at(x, y) for x, y in hit.corners()]

    def handles(self) -> dict[str, QPointF]:
        """The selected layer's handles: corners "0".."3" and "turn"."""
        hit = self.hit_for(self._selected)
        if hit is None or hit.kind in self.locked_kinds:
            return {}
        c = self._corners(hit)
        out = {str(i): p for i, p in enumerate(c)}
        out["turn"] = self._turn_spots(hit)[self._turn_side(hit)]
        return out

    def _turn_spots(self, hit: Hit) -> list[QPointF]:
        """Where the round handle can be: above the layer, below it, or inside its top edge."""
        c, a = self._corners(hit), math.radians(hit.angle)
        up = QPointF(math.sin(a), -math.cos(a)) * TURN_GAP
        top, bottom = (c[0] + c[1]) / 2, (c[2] + c[3]) / 2
        return [top + up, bottom - up, top - up]

    def _turn_side(self, hit: Hit) -> int:
        if self._drag and self._drag[0] == "turn":
            return self._drag[-1]                           # it stays on the side it was grabbed
        room = QRectF(self.rect()).adjusted(12, 12, -12, -12)
        return next((i for i, s in enumerate(self._turn_spots(hit)) if room.contains(s)), 2)

    def _handle_at(self, pos: QPointF) -> str | None:
        for name, p in reversed(self.handles().items()):
            d = pos - p
            if math.hypot(d.x(), d.y()) <= GRAB_PX + (2 if name == "turn" else 0):
                return name
        return None

    def _handle_cursor(self, name: str):
        if name == "turn":
            return Qt.PointingHandCursor
        c = self._corners(self.hit_for(self._selected))
        d = c[int(name)] - c[(int(name) + 2) % 4]
        deg = math.degrees(math.atan2(d.y(), d.x())) % 180      # 0 = sideways, 90 = up and down
        return (Qt.SizeHorCursor, Qt.SizeFDiagCursor, Qt.SizeVerCursor, Qt.SizeBDiagCursor)[int((deg + 22.5) // 45) % 4]

    def _grab_handle(self, name: str, pos: QPointF):
        hit = self.hit_for(self._selected)
        if name == "turn":
            c = self._corners(hit)
            mid = (c[0] + c[2]) / 2
            self._drag = ("turn", hit, mid, math.degrees(math.atan2(pos.y() - mid.y(), pos.x() - mid.x())),
                          self._turn_side(hit))
            self.setCursor(Qt.ClosedHandCursor)
            return
        # The outline around a layer keeps its thickness, so measure inside it.
        dx, dy = hit.pad / hit.aspect, hit.pad
        if hit.x1 - hit.x0 > 2.2 * dx and hit.y1 - hit.y0 > 2.2 * dy:
            hit = replace(hit, x0=hit.x0 + dx, y0=hit.y0 + dy, x1=hit.x1 - dx, y1=hit.y1 - dy)
        c = self._corners(hit)
        corner, fixed = c[int(name)], c[(int(name) + 2) % 4]
        self._drag = ("scale", hit, corner, fixed, corner - pos)

    def _drag_handle(self, pos: QPointF, shift: bool):
        hit = self._drag[1]
        if self._drag[0] == "scale":
            _, _, corner, fixed, offset = self._drag
            about = (corner + fixed) / 2 if shift else fixed
            full, now = corner - about, pos + offset - about
            times = (now.x() * full.x() + now.y() * full.y()) / max(1e-6, full.x() ** 2 + full.y() ** 2)
            self.layerScaled.emit(hit.kind, hit.index, max(0.01, times), *self._to_rel(about))
        else:
            _, _, mid, start, _ = self._drag
            angle = snap_angle(hit.angle + math.degrees(math.atan2(pos.y() - mid.y(), pos.x() - mid.x())) - start,
                               free=shift)
            t, d = math.radians(angle - hit.angle), self._at(hit.ax, hit.ay) - mid      # it turns around its middle
            anchor = mid + QPointF(d.x() * math.cos(t) - d.y() * math.sin(t), d.x() * math.sin(t) + d.y() * math.cos(t))
            self.layerTurned.emit(hit.kind, hit.index, angle, *self._to_rel(anchor))

    def _paint_handles(self, p: QPainter):
        handles = self.handles()
        if not handles:
            return
        turn = handles.pop("turn")
        c = [handles[str(i)] for i in range(4)]
        ends = [(c[0] + c[1]) / 2, (c[2] + c[3]) / 2]
        near = min(ends, key=lambda e: (e - turn).manhattanLength())
        p.setPen(QPen(self._accent, 1.5))
        p.drawLine(near, turn)
        p.setPen(QPen(self._accent, 2))
        p.setBrush(QColor("#ffffff"))
        for q in c:
            p.drawRoundedRect(QRectF(q.x() - 5, q.y() - 5, 10, 10), 2, 2)
        p.drawEllipse(turn, 11, 11)
        p.drawPixmap(QPointF(turn.x() - 8, turn.y() - 8), icons.pixmap("rotate", 16, "#22262c"))

    def _paint_badge(self, p: QPainter, hit: Hit):
        """Next to the mouse while a handle is dragged: the size or the angle."""
        W, H = self._out_size
        if self._drag[0] == "turn":
            text = f"{hit.angle:.0f}°"
        else:
            text = f"{(hit.x1 - hit.x0) * W:.0f} × {(hit.y1 - hit.y0) * H:.0f} px"
        font = QFont(p.font())
        font.setPointSizeF(8.5)
        font.setBold(True)
        fm = QFontMetricsF(font)
        box = QRectF(0, 0, fm.horizontalAdvance(text) + 12, fm.height() + 6)
        box.moveTopLeft(self._pointer + QPointF(16, 16))
        if box.right() > self.width():
            box.moveRight(self._pointer.x() - 12)
        if box.bottom() > self.height():
            box.moveBottom(self._pointer.y() - 12)
        p.setFont(font)
        p.setPen(Qt.NoPen)
        p.setBrush(MEASURE_COLOUR)
        p.drawRoundedRect(box, 4, 4)
        p.setPen(QColor("#ffffff"))
        p.drawText(box, Qt.AlignCenter, text)

    # -- painting ---------------------------------------------------------
    def button_rect(self) -> QRectF:
        """Where the empty canvas's button is drawn (empty when there's none)."""
        if not self._button:
            return QRectF()
        fm = QFontMetrics(self.font())
        w, h = fm.horizontalAdvance(self._button) + 36, fm.height() + 18
        y = self.height() / 2 - h / 2 + (self._message_height() / 2 + 8 if self._message else 0)
        return QRectF(self.width() / 2 - w / 2, y, w, h)

    def _message_height(self) -> float:
        fm = QFontMetrics(self.font())
        return fm.boundingRect(QRect(0, 0, max(40, self.width() - 40), 2000), Qt.TextWordWrap, self._message).height()

    def _paint_message(self, p: QPainter):
        pal = self.palette()
        b = self.button_rect()
        if self._message:
            mh = self._message_height()
            top = (b.top() - 12 - mh) if self._button else (self.height() - mh) / 2
            p.setPen(QColor("#888888"))
            p.drawText(QRectF(20, top, self.width() - 40, mh), Qt.AlignHCenter | Qt.TextWordWrap, self._message)
        if self._button:
            line = QColor(pal.color(QPalette.Text))
            line.setAlpha(60)
            p.setPen(QPen(line, 1))
            p.setBrush(pal.color(QPalette.Base))
            p.drawRoundedRect(b.adjusted(0.5, 0.5, -0.5, -0.5), 7, 7)
            p.setPen(pal.color(QPalette.Text))
            p.drawText(b, Qt.AlignCenter, self._button)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = self.image_rect()
        if self._img is None or self._img.isNull():
            self._paint_message(p)
            return
        for i, a in enumerate((26, 18, 10)):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, a))
            g = 4 + i * 4
            p.drawRoundedRect(r.adjusted(-g / 2, -g / 2 + 6, g / 2, g / 2 + 6), 6, 6)
        p.drawImage(r, self._blurred_image() if self._loading_screen else self._img)
        p.save()
        p.setClipRect(r)
        self._paint_notes(p, r)
        self._paint_zone(p, r)
        self._paint_where(p, r)
        self._paint_guides(p, r)
        self._paint_note_buttons(p)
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

        dragging = self._drag[0] if self._drag else ""
        target = self.hit_for(self._selected)
        hover = self._hover if not dragging and self._hover is not target else None
        for hit, style in ((hover, Qt.DashLine), (target, Qt.SolidLine)):
            if hit is not None:
                p.setPen(QPen(self._accent, 1.5, style))
                p.setBrush(Qt.NoBrush)
                p.drawPolygon(QPolygonF(self._corners(hit)))
        if target is not None:
            if dragging == "layer":
                self._paint_distances(p, r, target)
            else:
                self._paint_handles(p)
                if dragging in ("scale", "turn"):
                    self._paint_badge(p, target)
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

    def _paint_note_buttons(self, p: QPainter):
        p.setFont(self.font())
        for note in self._notes:
            b = self.note_button_rect(note)
            if not b.isEmpty():
                p.setPen(QPen(QColor(255, 255, 255, 70), 1))
                p.setBrush(QColor(20, 23, 27))
                p.drawRoundedRect(b.adjusted(0.5, 0.5, -0.5, -0.5), 7, 7)
                p.setPen(QColor("#eceef1"))
                p.drawText(b.adjusted(4, 0, -4, 0), Qt.AlignCenter | Qt.TextWordWrap, self._note_button)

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

    def _paint_where(self, p: QPainter, r: QRectF):
        """The PDX Mods badge and the loading screen, at the sizes in the shared formats doc."""
        def box(x0, y0, x1, y1):
            return QRectF(r.left() + x0 * r.width(), r.top() + y0 * r.height(),
                          (x1 - x0) * r.width(), (y1 - y0) * r.height())

        def font(px, bold=True):
            f = QFont(p.font())
            f.setPixelSize(max(6, int(px)))
            f.setBold(bold)
            return f

        if self._badge:
            bw, bh = shared.PDX_BADGE_ZONE
            zone = box(1 - bw, 1 - bh, 1, 1)
            p.setPen(QPen(QColor(255, 255, 255, 150), 1, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawRect(zone.adjusted(0.5, 0.5, -0.5, -0.5))
            d = min(zone.width(), zone.height()) * 0.86
            circle = QRectF(zone.center().x() - d / 2, zone.center().y() - d / 2, d, d)
            p.setPen(QPen(QColor("#ffffff"), max(1.5, d * 0.04)))
            p.setBrush(QColor(20, 24, 30, 215))
            p.drawEllipse(circle)
            p.setFont(font(d * 0.3))
            p.drawText(circle, Qt.AlignCenter, "PDX")
        if self._loading_screen:
            logo = box(*shared.LOADING_ZONES["logo"])
            tip = box(*shared.LOADING_ZONES["tip"])
            p.setPen(QPen(QColor(255, 255, 255, 170), 1.5, Qt.DashLine))
            p.setBrush(QColor(0, 0, 0, 60))
            p.drawRoundedRect(logo, 6, 6)
            p.setPen(QColor("#ffffff"))
            p.setFont(font(logo.width() * 0.13))
            p.drawText(logo.adjusted(0, logo.height() * 0.15, 0, 0), Qt.AlignHCenter | Qt.AlignTop, "GAME\nLOGO")
            p.setFont(font(logo.width() * 0.09, False))
            p.drawText(logo.adjusted(0, 0, 0, -logo.height() * 0.22), Qt.AlignHCenter | Qt.AlignBottom, "LOADING…")
            s = logo.width() * 0.16
            spin = QRectF(logo.center().x() - s / 2, logo.bottom() - logo.height() * 0.17, s, s)
            p.setPen(QPen(QColor("#ffffff"), max(1.5, s * 0.12), Qt.SolidLine, Qt.RoundCap))
            p.setBrush(Qt.NoBrush)
            p.drawArc(spin, 90 * 16, -270 * 16)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(10, 14, 20, 190))
            p.drawRoundedRect(tip, 6, 6)
            p.setPen(QColor(255, 255, 255, 220))
            p.setFont(font(min(tip.height() * 0.24, tip.width() * 0.045), False))
            p.drawText(tip.adjusted(tip.width() * 0.04, 0, -tip.width() * 0.04, 0),
                       Qt.AlignVCenter | Qt.AlignLeft | Qt.TextWordWrap, "TIP · The game shows a tip here.")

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
            ex, ey = guide_rules.even_margin(g.get("margin_pct", 5), *self._out_size)
            if self._drag and self._drag[0] == "layer" and (ex < m0 or ey < n0):     # only while placing a layer
                p.setPen(QPen(QColor(*guide_rules.MARGIN_RGBA), 1.5, Qt.DashLine))
                p.drawRect(QRectF(self._at(ex, ey), self._at(1 - ex, 1 - ey)))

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
        self._pointer = e.position()
        if self.on_note_button(x, y):           # it's on top of any text or image there
            self.select(None)
            self._start_pan(e.position(), x, y)
            return
        handle = self._handle_at(e.position())
        if handle is not None:
            self._grab_handle(handle, e.position())
            self.update()
            return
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
            self._start_pan(e.position(), x, y)

    def _start_pan(self, pos: QPointF, x: float, y: float):
        self._drag = ("pan", pos)
        self._pressed = pos
        self.setCursor(Qt.SizeAllCursor)
        self.pictureGrabbed.emit(x, y)

    def mouseDoubleClickEvent(self, e):
        """On text: edit it. Anywhere else it's two clicks."""
        if e.button() == Qt.LeftButton and self._img is not None and self._handle_at(e.position()) is None:
            hit = self._hit_at(*self._to_rel(e.position()))
            if hit is not None and hit.kind in ("text", "caption"):
                self.select((hit.kind, hit.index))
                self.editRequested.emit(hit.kind, hit.index)
                return
        self.mousePressEvent(e)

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
            ex, ey = guide_rules.even_margin(g.get("margin_pct", 5), *self._out_size)
            edge_x += [m0, m1, ex, 1 - ex]
            edge_y += [m0, m1, ey, 1 - ey]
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
        else:
            self._equal = abs(min(nx + bl, 1 - nx - br) * W - min(ny + bt, 1 - ny - bb) * H) < 0.5
        self._snapped = (sx, sy)
        return nx, ny

    def mouseMoveEvent(self, e):
        x, y = self._to_rel(e.position())
        self._pointer = e.position()
        if not self._drag:
            if self.on_note_button(x, y):
                self._hover = None
                self.setCursor(Qt.PointingHandCursor)
                self.update()
                return
            handle = self._handle_at(e.position())
            if handle is not None:
                self._hover = None
                self.setCursor(self._handle_cursor(handle))
                self.update()
                return
            if self._on_spot(e.position()):
                self._hover = None
                self.setCursor(Qt.OpenHandCursor)
                self.update()
                return
            hit = self._hit_at(x, y) if self._img is not None else None
            movable = hit is not None and hit.kind not in self.locked_kinds
            self.setCursor(Qt.OpenHandCursor if movable else Qt.ArrowCursor)
            if hit is not self._hover:
                self._hover = hit
                self.update()
            return
        if self._drag[0] in ("scale", "turn"):
            self._drag_handle(e.position(), bool(e.modifiers() & Qt.ShiftModifier))
            self.update()
        elif self._drag[0] == "spot":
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
