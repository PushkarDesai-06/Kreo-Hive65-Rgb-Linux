"""The on-screen keyboard, drawn like the real thing seen from above (keys
come from the profile's visual layout, or the plain col/row grid when a
profile has none) and lit with the live frame.

The physical board never changes color: a graphite case with a bevel, a
recessed plate and opaque charcoal keycaps with a visible top surface. Only
light does: each LED sits under its key toward the front, so it glows on the
plate in the gaps, catches the cap's front skirt and shines through the
legend. With light bleed on, the plate glow is soft and blends between
neighbours, as it does in a dark room.

Everything unlit is rendered once per size into two cached layers (case and
plate below the light, keycaps above it), so a frame only paints light and
legends. Clicking a key sends a press/release, which drives the typing
effects."""
import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QImage, QLinearGradient, QPainter,
                           QPainterPath, QPen, QPixmap, QRadialGradient)
from PySide6.QtWidgets import QSizePolicy, QWidget

from gui import legends, theme
from gui.widgets.tooltip import tip
from kbd_profiles import KeyCap

PAD = 0.42       # case padding around the keys, in key units
GAP = 0.06       # gap between neighbouring keycaps, in key units
PLATE = 0.12     # plate margin around the keys, in key units

CASE_TOP, CASE_BOTTOM = QColor("#26272b"), QColor("#1b1c1f")
CASE_EDGE = QColor("#0b0b0c")
PLATE_COLOR = QColor("#0c0c0e")
SKIRT_BACK, SKIRT_FRONT = QColor("#151618"), QColor("#24252a")
SKIRT_SIDE = QColor(0, 0, 0, 60)
TOP_BACK, TOP_FRONT = QColor("#2c2d32"), QColor("#26272b")
CAP_EDGE = QColor("#09090a")
LEGEND_OFF = QColor("#6b6d73")
WHITE = QColor(255, 255, 255)


def _mix(a, b, t):
    return QColor(int(a.red() + (b.red() - a.red()) * t),
                  int(a.green() + (b.green() - a.green()) * t),
                  int(a.blue() + (b.blue() - a.blue()) * t))


class KeyboardView(QWidget):
    keyPressed = Signal(str, bool)   # key name, down
    boardMoved = Signal()            # the board's rectangle changed
    strokeStarted = Signal()         # paint mode: a click or drag begins...
    strokeEnded = Signal()           # ...and ends
    painted = Signal(str, bool)      # paint mode: key, erase
    colorPicked = Signal(str)        # paint mode: take this key's color

    def __init__(self, parent=None):
        super().__init__(parent)
        self.profile = None
        self.caps = {}
        self.order = []
        self.colors = {}
        self.hover = None
        self.pressed = None
        self.paint_mode = False
        self._stroke = None   # paint mode: (button, last position) while dragging
        self.show_legends = True
        self.glow = True
        self._layers = None   # (key, case pixmap, keycaps pixmap)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.ClickFocus)
        self.setMinimumHeight(200)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setAttribute(Qt.WA_TranslucentBackground)
        theme.ThemeManager.get().changed.connect(self._invalidate)

    def set_legends(self, on):
        self.show_legends = on
        self.update()

    def set_paint_mode(self, on):
        """Clicks and drags paint keys instead of simulating key presses."""
        self.paint_mode = on
        self._end_stroke()

    def set_glow(self, on):
        self.glow = on
        self.update()

    def board_rect(self):
        if not self.caps:
            return QRectF()
        return self._metrics()[1]

    # -- data -------------------------------------------------------------
    def set_profile(self, profile):
        self.profile = profile
        if profile.visual:
            self.caps = dict(profile.visual)
        else:
            self.caps = {n: KeyCap(float(c), float(r), 1.0, 1.0, "rect", None,
                                   n not in profile.unlit)
                         for n, c, r in profile.keys_tuples}
        self.order = [n for n, _c, _r in profile.keys_tuples]
        self.colors = {n: (0, 0, 0) for n in self.order}
        self.hover = self.pressed = None
        self._invalidate()
        self.boardMoved.emit()

    def set_frame(self, colors):
        if self.profile is None or colors is None:
            return
        self.colors = dict(zip(self.order, colors))
        self.update()

    # -- geometry -----------------------------------------------------------
    def _metrics(self):
        caps = self.caps.values()
        tw = max(c.x + c.w for c in caps) + 2 * PAD
        th = max(c.y + c.h for c in caps) + 2 * PAD
        avail = QRectF(self.rect()).adjusted(24, 24, -24, -24)
        u = min(avail.width() / tw, avail.height() / th, 64.0)
        w, h = tw * u, th * u
        ox = round(avail.left() + (avail.width() - w) / 2)
        oy = round(avail.top() + (avail.height() - h) / 2)
        return u, QRectF(ox, oy, w, h)

    def _top_rect(self, rect, u):
        """The keycap's top surface: inset from the footprint, more at the
        front, where the sculpted skirt is taller."""
        return rect.adjusted(u * 0.1, u * 0.055, -u * 0.1, -u * 0.16)

    def _cap_rect(self, cap, u, case):
        g = GAP * u / 2
        return QRectF(case.left() + (PAD + cap.x) * u + g, case.top() + (PAD + cap.y) * u + g,
                      cap.w * u - 2 * g, cap.h * u - 2 * g)

    def key_at(self, pos):
        if not self.caps:
            return None
        u, case = self._metrics()
        for name, cap in self.caps.items():
            if self._cap_rect(cap, u, case).contains(pos):
                return name
        return None

    def tooltip_at(self, pos):
        name = self.key_at(QPointF(pos))
        if name is None:
            return None
        if not self.caps[name].lit:
            return tip("Volume knob", "Turn it to change the volume. It has no light, so "
                       "effects never color it.")
        r, g, b = self.colors.get(name, (0, 0, 0))
        return tip(legends.friendly(name), f"LED color #{r:02x}{g:02x}{b:02x}",
                   "Click to paint, right-click to erase, Ctrl+click to pick up this color"
                   if self.paint_mode else "Click to simulate a key press")

    # -- input --------------------------------------------------------------
    def _paint_to(self, pos):
        """Paint every key between the last position and this one, so a fast
        drag doesn't skip any."""
        btn, last = self._stroke
        self._stroke = (btn, pos)
        delta = pos - last
        n = int(max(abs(delta.x()), abs(delta.y())) // 6) + 1
        done = None
        for i in range(n + 1):
            name = self.key_at(last + delta * (i / n))
            if name and name != done and self.caps[name].lit:
                self.painted.emit(name, btn == Qt.RightButton)
            done = name

    def _end_stroke(self):
        if self._stroke is not None:
            self._stroke = None
            self.strokeEnded.emit()

    def mouseMoveEvent(self, e):
        if self._stroke is not None:
            self._paint_to(e.position())
        name = self.key_at(e.position())
        if name != self.hover:
            self.hover = name
            clickable = name is not None and self.caps[name].lit
            self.setCursor(Qt.PointingHandCursor if clickable else Qt.ArrowCursor)
            self.update()

    def leaveEvent(self, e):
        self.hover = None
        self.update()

    def mousePressEvent(self, e):
        if self.paint_mode:
            name = self.key_at(e.position())
            if e.button() == Qt.LeftButton and e.modifiers() & Qt.ControlModifier:
                if name and self.caps[name].lit:
                    self.colorPicked.emit(name)
            elif e.button() in (Qt.LeftButton, Qt.RightButton) and self._stroke is None:
                self._stroke = (e.button(), e.position())
                self.strokeStarted.emit()
                self._paint_to(e.position())
            return
        if e.button() != Qt.LeftButton:
            return
        name = self.key_at(e.position())
        if name and self.caps[name].lit:
            self.pressed = name
            self.keyPressed.emit(name, True)
            self.update()

    def mouseReleaseEvent(self, e):
        if self._stroke is not None and e.button() == self._stroke[0]:
            self._end_stroke()
        if self.pressed:
            self.keyPressed.emit(self.pressed, False)
            self.pressed = None
            self.update()

    # -- painting -----------------------------------------------------------
    def _invalidate(self):
        self._layers = None
        self.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._layers = None
        self.boardMoved.emit()
        self.update()

    def paintEvent(self, _ev):
        if not self.caps:
            return
        u, case = self._metrics()
        dpr = self.devicePixelRatioF()
        key = (self.width(), self.height(), dpr)
        if self._layers is None or self._layers[0] != key:
            self._layers = (key, self._render(self._paint_case, u, case, dpr),
                            self._render(self._paint_caps, u, case, dpr))
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.drawPixmap(0, 0, self._layers[1])
        self._paint_plate_light(p, u, case)
        p.drawPixmap(0, 0, self._layers[2])
        self._paint_cap_light(p, u, case)
        self._paint_legends(p, u, case)
        self._paint_states(p, u, case)

    def _render(self, paint, u, case, dpr):
        pm = QPixmap(max(1, int(self.width() * dpr)), max(1, int(self.height() * dpr)))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        paint(p, u, case)
        p.end()
        return pm

    def _plate_rect(self, u, case):
        m = (PAD - PLATE) * u
        return case.adjusted(m, m, -m, -m)

    def _lit_caps(self, u, case):
        for name, cap in self.caps.items():
            if not cap.lit or cap.shape == "knob":
                continue
            r, g, b = self.colors.get(name, (0, 0, 0))
            if max(r, g, b) >= 6:
                yield name, cap, self._cap_rect(cap, u, case), QColor(r, g, b), max(r, g, b) / 255.0

    # -- static layers --------------------------------------------------------
    def _paint_case(self, p, u, case):
        dark = theme.ThemeManager.get().theme.dark
        rad = 0.2 * u
        for i, a in ((14, 10), (9, 16), (5, 24), (2, 34)):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, a if dark else a // 2))
            p.drawRoundedRect(case.adjusted(-i * 0.6, -i * 0.2 + i * 0.5, i * 0.6, i * 0.9), rad + i, rad + i)
        body = QLinearGradient(case.topLeft(), case.bottomLeft())
        body.setColorAt(0, CASE_TOP)
        body.setColorAt(1, CASE_BOTTOM)
        p.setPen(QPen(CASE_EDGE, 1))
        p.setBrush(body)
        p.drawRoundedRect(case.adjusted(0.5, 0.5, -0.5, -0.5), rad, rad)
        bevel = QLinearGradient(case.topLeft(), case.bottomLeft())
        bevel.setColorAt(0, QColor(255, 255, 255, 34))
        bevel.setColorAt(0.08, QColor(255, 255, 255, 8))
        bevel.setColorAt(1, QColor(255, 255, 255, 0))
        p.setPen(QPen(bevel, 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(case.adjusted(1.5, 1.5, -1.5, -1.5), rad - 1, rad - 1)

        plate = self._plate_rect(u, case)
        prad = 0.08 * u
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 14))
        p.drawRoundedRect(plate.adjusted(-1, -1, 1, 1.5), prad + 1, prad + 1)
        p.setBrush(PLATE_COLOR)
        p.drawRoundedRect(plate, prad, prad)
        lip = QLinearGradient(plate.topLeft(), QPointF(plate.left(), plate.top() + u * 0.3))
        lip.setColorAt(0, QColor(0, 0, 0, 150))
        lip.setColorAt(1, QColor(0, 0, 0, 0))
        p.setBrush(lip)
        p.drawRoundedRect(plate, prad, prad)

    def _paint_caps(self, p, u, case):
        for name, cap in self.caps.items():
            rect = self._cap_rect(cap, u, case)
            if cap.shape == "knob" or not cap.lit:
                self._paint_knob(p, rect, u)
            elif cap.shape == "circle":
                self._paint_round_cap(p, rect, u)
            else:
                self._paint_cap(p, rect, u)

    def _paint_cap(self, p, rect, u):
        rad = 0.09 * u
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 90))
        p.drawRoundedRect(rect.translated(0, u * 0.025), rad, rad)
        skirt = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        skirt.setColorAt(0, SKIRT_BACK)
        skirt.setColorAt(1, SKIRT_FRONT)
        p.setPen(QPen(CAP_EDGE, 1))
        p.setBrush(skirt)
        p.drawRoundedRect(rect, rad, rad)
        sides = QLinearGradient(rect.topLeft(), rect.topRight())
        sides.setColorAt(0, SKIRT_SIDE)
        sides.setColorAt(0.12, QColor(0, 0, 0, 0))
        sides.setColorAt(0.88, QColor(0, 0, 0, 0))
        sides.setColorAt(1, SKIRT_SIDE)
        p.setPen(Qt.NoPen)
        p.setBrush(sides)
        p.drawRoundedRect(rect, rad, rad)

        top = self._top_rect(rect, u)
        trad = 0.07 * u
        face = QLinearGradient(top.topLeft(), top.bottomLeft())
        face.setColorAt(0, TOP_BACK)
        face.setColorAt(1, TOP_FRONT)
        p.setBrush(face)
        p.setPen(QPen(QColor(0, 0, 0, 70), 1))
        p.drawRoundedRect(top, trad, trad)
        dish = QRadialGradient(top.center(), max(top.width(), top.height()) * 0.6)
        dish.setColorAt(0, QColor(0, 0, 0, 18))
        dish.setColorAt(1, QColor(0, 0, 0, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(dish)
        p.drawRoundedRect(top, trad, trad)
        p.setPen(QPen(QColor(255, 255, 255, 16), 1))
        p.drawLine(QPointF(top.left() + trad, top.top() + 1.5), QPointF(top.right() - trad, top.top() + 1.5))

    def _paint_round_cap(self, p, rect, u):
        d = min(rect.width(), rect.height())
        cr = QRectF(rect.center().x() - d / 2, rect.center().y() - d / 2, d, d)
        skirt = QLinearGradient(cr.topLeft(), cr.bottomLeft())
        skirt.setColorAt(0, SKIRT_BACK)
        skirt.setColorAt(1, SKIRT_FRONT)
        p.setPen(QPen(CAP_EDGE, 1))
        p.setBrush(skirt)
        p.drawEllipse(cr)
        top = cr.adjusted(d * 0.12, d * 0.08, -d * 0.12, -d * 0.16)
        face = QLinearGradient(top.topLeft(), top.bottomLeft())
        face.setColorAt(0, TOP_BACK)
        face.setColorAt(1, TOP_FRONT)
        p.setPen(QPen(QColor(0, 0, 0, 70), 1))
        p.setBrush(face)
        p.drawEllipse(top)

    def _paint_knob(self, p, rect, u):
        """A volume knob: no LED, so it ignores the frame and stays machined metal."""
        d = min(rect.width(), rect.height()) * 0.96
        c = rect.center()
        cr = QRectF(c.x() - d / 2, c.y() - d / 2, d, d)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 110))
        p.drawEllipse(cr.translated(0, u * 0.04))
        rim = QLinearGradient(cr.topLeft(), cr.bottomRight())
        rim.setColorAt(0, QColor("#5a5c62"))
        rim.setColorAt(0.5, QColor("#2e2f33"))
        rim.setColorAt(1, QColor("#45474c"))
        p.setPen(QPen(CAP_EDGE, 1))
        p.setBrush(rim)
        p.drawEllipse(cr)
        p.setPen(QPen(QColor(0, 0, 0, 70), max(1.0, u * 0.012)))
        for i in range(40):
            a = i * math.pi / 20
            p.drawLine(QPointF(c.x() + math.cos(a) * d * 0.42, c.y() + math.sin(a) * d * 0.42),
                       QPointF(c.x() + math.cos(a) * d * 0.49, c.y() + math.sin(a) * d * 0.49))
        face = QRadialGradient(QPointF(c.x() - d * 0.12, c.y() - d * 0.16), d * 0.5)
        face.setColorAt(0, QColor("#4a4c51"))
        face.setColorAt(1, QColor("#2a2b2f"))
        p.setPen(QPen(QColor(0, 0, 0, 90), 1))
        p.setBrush(face)
        p.drawEllipse(c, d * 0.38, d * 0.38)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#8a8c92"))
        p.drawRoundedRect(QRectF(c.x() - d * 0.018, c.y() - d * 0.33, d * 0.036, d * 0.12), 1, 1)

    # -- light ------------------------------------------------------------------
    def _paint_plate_light(self, p, u, case):
        """LED light on the plate, seen in the gaps between the caps. Each key's
        light is a block in a tiny image (a few pixels per key) placed toward
        the front of the key, where its LED sits; smooth upscaling turns the
        blocks into soft light that blends between neighbours. Light bleed off
        uses a finer image, so the light stays close to its own key."""
        plate = self._plate_rect(u, case)
        px = 3.0 if self.glow else 6.0            # pixels per key unit
        w = int(math.ceil(plate.width() / u * px)) + 1
        h = int(math.ceil(plate.height() / u * px)) + 1
        img = QImage(w, h, QImage.Format_RGB32)
        img.fill(Qt.black)
        gp = QPainter(img)
        for _name, cap, _rect, led, _lvl in self._lit_caps(u, case):
            y0 = cap.y + cap.h * 0.3
            gp.fillRect(QRectF((cap.x + PLATE - 0.04) * px, (y0 + PLATE) * px,
                               (cap.w + 0.08) * px, (cap.y + cap.h - y0 + 0.08) * px), led)
        gp.end()
        soft = img.scaled(max(1, w // 2), max(1, h // 2), Qt.IgnoreAspectRatio, Qt.SmoothTransformation) \
            if self.glow else img
        clip = QPainterPath()
        clip.addRoundedRect(plate, 0.08 * u, 0.08 * u)
        p.save()
        p.setClipPath(clip)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        p.drawImage(QRectF(plate.left(), plate.top(), w / px * u, h / px * u), soft)
        p.restore()

    def _paint_cap_light(self, p, u, case):
        """Light from below catching each cap's front skirt."""
        p.save()
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        p.setPen(Qt.NoPen)
        for _name, cap, rect, led, lvl in self._lit_caps(u, case):
            rad = 0.09 * u
            if cap.shape == "circle":
                continue
            band_top = self._top_rect(rect, u).bottom() - u * 0.04
            band = QRectF(rect.left(), band_top, rect.width(), rect.bottom() - band_top)
            g = QLinearGradient(QPointF(0, band.top()), QPointF(0, band.bottom()))
            col = QColor(led)
            col.setAlphaF(0.0)
            g.setColorAt(0, col)
            col.setAlphaF(0.55)
            g.setColorAt(1, col)
            p.setBrush(g)
            p.drawRoundedRect(band, rad, rad)
        p.restore()

    def _paint_legends(self, p, u, case):
        if not self.show_legends:
            return
        font = QFont(theme.FONT_FAMILY)
        font.setWeight(QFont.Medium)
        for name, cap in self.caps.items():
            if not cap.lit or cap.shape == "knob":
                continue
            text = legends.legend(name, cap.legend)
            if not text:
                continue
            rect = self._cap_rect(cap, u, case)
            top = self._top_rect(rect, u)
            if name == self.pressed:
                top = top.translated(0, u * 0.015)
            size = u * (0.2 if len(text) <= 2 else 0.14)
            font.setPixelSize(max(7, int(size)))
            p.setFont(font)
            text = QFontMetricsF(font).elidedText(text, Qt.ElideRight, top.width() - 4)
            r, g, b = self.colors.get(name, (0, 0, 0))
            lvl = max(r, g, b) / 255.0
            if lvl < 0.04:
                col = LEGEND_OFF
            else:
                col = _mix(QColor(r, g, b), WHITE, 0.45)
                col = _mix(LEGEND_OFF, col, min(1.0, lvl * 1.6))
            p.setPen(col)
            p.drawText(top, Qt.AlignCenter, text)

    def _paint_states(self, p, u, case):
        if self.pressed in self.caps:
            rect = self._cap_rect(self.caps[self.pressed], u, case)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 70))
            p.drawRoundedRect(rect, 0.09 * u, 0.09 * u)
        if self.hover in self.caps and self.hover != self.pressed:
            rect = self._cap_rect(self.caps[self.hover], u, case)
            p.setPen(QPen(QColor(255, 255, 255, 120), 1))
            p.setBrush(Qt.NoBrush)
            if self.caps[self.hover].shape in ("knob", "circle") or not self.caps[self.hover].lit:
                d = min(rect.width(), rect.height())
                p.drawEllipse(rect.center(), d / 2, d / 2)
            else:
                p.drawRoundedRect(rect.adjusted(-1, -1, 1, 1), 0.09 * u + 1, 0.09 * u + 1)
