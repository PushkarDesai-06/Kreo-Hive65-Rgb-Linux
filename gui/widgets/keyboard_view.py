"""The on-screen keyboard: realistic keycaps (from the profile's visual layout,
or the plain col/row grid when a profile has none) lit with the live frame.

Each key gets an additive underglow in its LED color, a tinted keycap and a
shine-through legend, so the preview reads like the real board in a dark room.
The board sits on a glossy desk that reflects it. Hovered keys lift, pressed
keys sink and send a ring of light outward. Clicking a key sends a
press/release, which drives the typing effects."""
import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QImage, QLinearGradient, QPainter,
                           QPen, QPixmap, QRadialGradient)
from PySide6.QtWidgets import QSizePolicy, QWidget

from gui import legends, theme
from gui.widgets.tooltip import tip
from kbd_profiles import KeyCap

PAD = 0.42       # case padding around the keys, in key units
GAP = 0.075      # gap between neighbouring keycaps, in key units
REFLECT = 0.95   # desk reflection below the case, in key units
RIPPLE_SEC = 0.7


def _mix(a, b, t):
    return QColor(int(a.red() + (b.red() - a.red()) * t),
                  int(a.green() + (b.green() - a.green()) * t),
                  int(a.blue() + (b.blue() - a.blue()) * t))


class KeyboardView(QWidget):
    keyPressed = Signal(str, bool)   # key name, down
    boardMoved = Signal()            # the board's rectangle changed

    def __init__(self, parent=None):
        super().__init__(parent)
        self.profile = None
        self.caps = {}
        self.order = []
        self.colors = {}
        self.hover = None
        self.pressed = None
        self.show_legends = True
        self.glow = True
        self.ripples = []   # (key name, start time)
        self._sweep = None  # (start time, duration) of a shine passing over the board
        self._ripple_timer = QTimer(self, interval=16, timeout=self._tick_ripples)
        self.setMouseTracking(True)
        self.setMinimumHeight(200)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setAttribute(Qt.WA_TranslucentBackground)
        theme.ThemeManager.get().changed.connect(self.update)

    def set_legends(self, on):
        self.show_legends = on
        self.update()

    def set_glow(self, on):
        self.glow = on
        self.boardMoved.emit()
        self.update()

    def ripple(self, name):
        if name in self.caps and self.caps[name].lit:
            self.ripples.append((name, time.monotonic()))
            self._ripple_timer.start()

    def sweep(self, seconds=0.9):
        """A band of light glides across the board, e.g. when the effect changes."""
        self._sweep = (time.monotonic(), seconds)
        self._ripple_timer.start()

    def _tick_ripples(self):
        now = time.monotonic()
        self.ripples = [r for r in self.ripples if now - r[1] < RIPPLE_SEC]
        if self._sweep and now - self._sweep[0] > self._sweep[1]:
            self._sweep = None
        if not self.ripples and not self._sweep:
            self._ripple_timer.stop()
        self.update()

    def glow_points(self):
        """(center, (r, g, b)) of every lit key, for the stage's ambient light."""
        if not self.caps:
            return []
        u, case = self._metrics()
        return [(self._cap_rect(cap, u, case).center(), self.colors.get(n, (0, 0, 0)))
                for n, cap in self.caps.items() if cap.lit]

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
        self.boardMoved.emit()
        self.update()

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
        extra = REFLECT if self.glow else 0.0
        avail = QRectF(self.rect()).adjusted(12, 12, -12, -12)
        u = min(avail.width() / tw, avail.height() / (th + extra), 72.0)
        w, h = tw * u, th * u
        ox = avail.left() + (avail.width() - w) / 2
        oy = avail.top() + (avail.height() - h - extra * u) / 2
        return u, QRectF(ox, oy, w, h)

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
                   "Click to simulate a key press")

    # -- input --------------------------------------------------------------
    def mouseMoveEvent(self, e):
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
        if e.button() != Qt.LeftButton:
            return
        name = self.key_at(e.position())
        if name and self.caps[name].lit:
            self.pressed = name
            self.ripple(name)
            self.keyPressed.emit(name, True)
            self.update()

    def mouseReleaseEvent(self, e):
        if self.pressed:
            self.keyPressed.emit(self.pressed, False)
            self.pressed = None
            self.update()

    # -- painting -----------------------------------------------------------
    def paintEvent(self, _ev):
        if not self.caps:
            return
        u, case = self._metrics()
        margin = u * 0.7
        area = case.adjusted(-margin, -margin, margin, margin)
        dpr = self.devicePixelRatioF()
        pm = QPixmap(max(1, int(area.width() * dpr)), max(1, int(area.height() * dpr)))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        bp = QPainter(pm)
        bp.setRenderHint(QPainter.Antialiasing)
        bp.translate(-area.topLeft())
        self._paint_board(bp, u, case)
        bp.end()

        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        if self.glow:
            self._paint_reflection(p, pm, area, case, u, dpr)
        p.drawPixmap(area.topLeft(), pm)

    def _paint_reflection(self, p, pm, area, case, u, dpr):
        """The bottom of the board mirrored onto a glossy desk, fading out."""
        depth = u * REFLECT
        src_h = min(area.height(), (area.bottom() - case.bottom()) + depth * 1.6)
        src = pm.copy(0, int((area.height() - src_h) * dpr), pm.width(), int(src_h * dpr))
        img = src.toImage().mirrored(False, True).convertToFormat(QImage.Format_ARGB32_Premultiplied)
        mp = QPainter(img)
        mp.setCompositionMode(QPainter.CompositionMode_DestinationIn)
        fade = QLinearGradient(0, 0, 0, img.height())
        dark = theme.ThemeManager.get().theme.dark
        fade.setColorAt(0.0, QColor(0, 0, 0, 95 if dark else 60))
        fade.setColorAt(0.55, QColor(0, 0, 0, 18))
        fade.setColorAt(1.0, QColor(0, 0, 0, 0))
        mp.fillRect(img.rect(), fade)
        mp.end()
        top = case.bottom() + u * 0.06
        target = QRectF(area.left(), top - (area.bottom() - case.bottom()) * 0.62,
                        area.width(), src_h * 0.62)
        p.save()
        p.setClipRect(QRectF(area.left(), top, area.width(), depth + u * 0.4))
        p.drawImage(target, img)
        p.restore()

    def _paint_board(self, p, u, case):
        t = theme.tokens()
        dark = theme.ThemeManager.get().theme.dark

        # soft drop shadow under the case
        for i in range(6, 0, -1):
            sh = QColor(0, 0, 0, 10 if dark else 6)
            p.setPen(Qt.NoPen)
            p.setBrush(sh)
            p.drawRoundedRect(case.adjusted(-i, -i + 4, i, i + 4), 0.36 * u + i, 0.36 * u + i)

        grad = QLinearGradient(case.topLeft(), case.bottomLeft())
        grad.setColorAt(0, QColor(t["case_edge"]))
        grad.setColorAt(0.04, QColor(t["case"]))
        grad.setColorAt(1, _mix(QColor(t["case"]), QColor(t["bg"]), 0.35))
        p.setBrush(grad)
        p.setPen(QPen(QColor(t["case_edge"]), 1))
        p.drawRoundedRect(case, 0.36 * u, 0.36 * u)

        if self.glow:
            self._paint_underglow(p, u, case, dark)

        cap_base = QColor(t["cap"])
        edge = QColor(t["cap_edge"])
        white = QColor(255, 255, 255)
        legend_off = QColor(t["subtle"])
        font = QFont(theme.FONT_FAMILY)
        font.setWeight(QFont.Medium)
        for name, cap in self.caps.items():
            r, g, b = self.colors.get(name, (0, 0, 0))
            led = QColor(r, g, b)
            lvl = max(r, g, b) / 255.0
            rect = self._cap_rect(cap, u, case)
            down = name == self.pressed
            if down:
                rect = rect.translated(0, u * 0.035)
            elif name == self.hover and cap.lit:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(0, 0, 0, 90 if dark else 40))
                p.drawRoundedRect(rect.translated(0, u * 0.03), 0.13 * u, 0.13 * u)
                rect = rect.translated(0, -u * 0.04)
            rad = 0.13 * u
            if cap.shape == "knob" or not cap.lit:
                self._paint_knob(p, rect, u, name == self.hover)
                continue
            skirt = _mix(cap_base, led, 0.5 * lvl ** 0.8)
            top = _mix(_mix(cap_base, white, 0.05 if dark else 0.0), led, 0.3 * lvl ** 0.8)

            if cap.shape == "circle":
                d = min(rect.width(), rect.height())
                cr = QRectF(rect.center().x() - d / 2, rect.center().y() - d / 2, d, d)
                p.setPen(QPen(edge, 1))
                p.setBrush(skirt)
                p.drawEllipse(cr)
                p.setBrush(top)
                p.drawEllipse(cr.adjusted(d * 0.14, d * 0.14, -d * 0.14, -d * 0.14))
                p.setPen(QPen(_mix(edge, led, 0.5 * lvl), max(1.0, u * 0.02)))
                c = cr.center()
                for i in range(12):
                    a = i * math.pi / 6
                    p.drawLine(QPointF(c.x() + math.cos(a) * d * 0.36, c.y() + math.sin(a) * d * 0.36),
                               QPointF(c.x() + math.cos(a) * d * 0.46, c.y() + math.sin(a) * d * 0.46))
                continue

            p.setPen(QPen(_mix(edge, led, 0.35 * lvl), 1))
            p.setBrush(skirt)
            p.drawRoundedRect(rect, rad, rad)
            inner = rect.adjusted(u * 0.1, u * 0.05, -u * 0.1, -u * 0.16)
            tg = QLinearGradient(inner.topLeft(), inner.bottomLeft())
            tg.setColorAt(0, _mix(top, white, 0.06 if dark else 0.25))
            tg.setColorAt(1, top)
            p.setPen(Qt.NoPen)
            p.setBrush(tg)
            p.drawRoundedRect(inner, rad * 0.85, rad * 0.85)

            if name == self.hover:
                p.setPen(QPen(theme.qcolor("accent", 0.9), 1.6))
                p.setBrush(Qt.NoBrush)
                p.drawRoundedRect(rect.adjusted(-1, -1, 1, 1), rad + 1, rad + 1)

            text = legends.legend(name, cap.legend) if self.show_legends else None
            if text:
                size = u * (0.22 if len(text) <= 2 else 0.17 if len(text) <= 5 else 0.15)
                font.setPixelSize(max(8, int(size)))
                p.setFont(font)
                fm = QFontMetricsF(font)
                text = fm.elidedText(text, Qt.ElideRight, inner.width() - 4)
                if lvl < 0.06:
                    lc = legend_off
                else:
                    lc = _mix(led, white, 0.55)
                    lc.setAlpha(int(140 + 115 * min(1.0, lvl * 1.4)))
                p.setPen(lc)
                p.drawText(inner, Qt.AlignCenter, text)

        self._paint_ripples(p, u, case)
        self._paint_sweep(p, u, case)

    def _paint_underglow(self, p, u, case, dark):
        """Additive light under every key, so neighbouring LEDs blend like light
        does. Drawn at half resolution: it is a blur, and that quarters its cost."""
        scale = 0.5
        layer = QImage(int(case.width() * scale) + 2, int(case.height() * scale) + 2,
                       QImage.Format_ARGB32_Premultiplied)
        layer.fill(Qt.transparent)
        gp = QPainter(layer)
        gp.setRenderHint(QPainter.Antialiasing)
        gp.scale(scale, scale)
        gp.translate(-case.topLeft())
        gp.setCompositionMode(QPainter.CompositionMode_Plus if dark
                              else QPainter.CompositionMode_SourceOver)
        gp.setPen(Qt.NoPen)
        for name, cap in self.caps.items():
            r, g, b = self.colors.get(name, (0, 0, 0))
            if max(r, g, b) < 5 or not cap.lit:
                continue
            rect = self._cap_rect(cap, u, case)
            rad = max(rect.width(), rect.height()) * 0.5 + u * 0.55
            rg = QRadialGradient(rect.center(), rad)
            rg.setColorAt(0.0, QColor(r, g, b, 150 if dark else 90))
            rg.setColorAt(0.55, QColor(r, g, b, 55 if dark else 30))
            rg.setColorAt(1.0, QColor(r, g, b, 0))
            gp.setBrush(rg)
            gp.drawEllipse(rect.center(), rad, rad * (0.75 if cap.w > 1.5 else 1.0))
        gp.end()
        p.save()
        p.setClipRect(case.adjusted(2, 2, -2, -2))
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setCompositionMode(QPainter.CompositionMode_Plus if dark
                             else QPainter.CompositionMode_SourceOver)
        p.drawImage(QRectF(case.left(), case.top(), layer.width() / scale, layer.height() / scale),
                    layer)
        p.restore()

    def _paint_sweep(self, p, u, case):
        if not self._sweep:
            return
        t0, dur = self._sweep
        k = min(1.0, (time.monotonic() - t0) / dur)
        ease = 1 - (1 - k) ** 2
        band = u * 2.6
        x = case.left() - band + (case.width() + 2 * band) * ease
        g = QLinearGradient(x - band, case.top(), x + band, case.bottom())
        c = theme.qcolor("accent")
        strength = 0.42 * math.sin(math.pi * k)
        for pos, a in ((0.0, 0.0), (0.42, 0.35), (0.5, 1.0), (0.58, 0.35), (1.0, 0.0)):
            c.setAlphaF(a * strength)
            g.setColorAt(pos, c)
        p.save()
        dark = theme.ThemeManager.get().theme.dark
        p.setCompositionMode(QPainter.CompositionMode_Plus if dark
                             else QPainter.CompositionMode_SourceOver)
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawRoundedRect(case, 0.36 * u, 0.36 * u)
        p.restore()

    def _paint_ripples(self, p, u, case):
        if not self.ripples:
            return
        now = time.monotonic()
        p.save()
        p.setClipRect(case.adjusted(-u, -u, u, u))
        p.setCompositionMode(QPainter.CompositionMode_Plus
                             if theme.ThemeManager.get().theme.dark
                             else QPainter.CompositionMode_SourceOver)
        p.setBrush(Qt.NoBrush)
        for name, t0 in self.ripples:
            k = min(1.0, (now - t0) / RIPPLE_SEC)
            ease = 1 - (1 - k) ** 3
            c = self._cap_rect(self.caps[name], u, case).center()
            r, g, b = self.colors.get(name, (0, 0, 0))
            col = QColor(r, g, b) if max(r, g, b) > 40 else theme.qcolor("accent")
            col.setAlphaF(0.75 * (1 - k))
            p.setPen(QPen(col, max(1.5, u * 0.07 * (1 - k) + 1)))
            rad = u * (0.35 + 2.4 * ease)
            p.drawEllipse(c, rad, rad * 0.92)
        p.restore()

    def _paint_knob(self, p, rect, u, hover):
        """A volume knob: no LED, so it ignores the frame and stays brushed metal."""
        t = theme.tokens()
        d = min(rect.width(), rect.height()) * 0.96
        c = rect.center()
        cr = QRectF(c.x() - d / 2, c.y() - d / 2, d, d)
        base = QColor(t["cap"])
        light = _mix(base, QColor(255, 255, 255), 0.22)
        shadow = QColor(0, 0, 0, 90)
        p.setPen(Qt.NoPen)
        p.setBrush(shadow)
        p.drawEllipse(cr.translated(0, u * 0.03))
        body = QRadialGradient(QPointF(c.x() - d * 0.18, c.y() - d * 0.22), d * 0.75)
        body.setColorAt(0, light)
        body.setColorAt(1, base)
        p.setBrush(body)
        p.setPen(QPen(theme.qcolor("accent", 0.9) if hover else QColor(t["cap_edge"]),
                      1.6 if hover else 1))
        p.drawEllipse(cr)
        # knurled grip around the rim
        p.setPen(QPen(_mix(base, QColor(0, 0, 0), 0.35), max(1.0, u * 0.018)))
        for i in range(28):
            a = i * math.pi / 14
            p.drawLine(QPointF(c.x() + math.cos(a) * d * 0.40, c.y() + math.sin(a) * d * 0.40),
                       QPointF(c.x() + math.cos(a) * d * 0.48, c.y() + math.sin(a) * d * 0.48))
        cap_top = QRadialGradient(QPointF(c.x() - d * 0.1, c.y() - d * 0.14), d * 0.45)
        cap_top.setColorAt(0, _mix(light, QColor(255, 255, 255), 0.12))
        cap_top.setColorAt(1, _mix(base, QColor(255, 255, 255), 0.06))
        p.setPen(Qt.NoPen)
        p.setBrush(cap_top)
        inner = d * 0.34
        p.drawEllipse(c, inner, inner)
        # position marker
        p.setBrush(QColor(t["subtle"]))
        p.drawEllipse(QPointF(c.x(), c.y() - inner * 0.62), d * 0.035, d * 0.035)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.boardMoved.emit()
        self.update()
