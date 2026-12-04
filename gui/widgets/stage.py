"""The stage: a dark showroom around the keyboard preview.

The live frame spills out of the board as ambient light: every lit key is
drawn into a tiny image, blurred by scaling it down and back up, eased over
time and laid behind the board, so the whole stage takes on the colors the
keyboard is showing. A faint perspective floor gives the board somewhere to
sit. The effect's title floats in the top left, view toggles in the top
right, and along the bottom a strip of the frame's dominant colors and a
graph of its brightness over the last few seconds."""
import collections
import time

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from gui import theme
from gui.widgets.controls import IconTile, button, label, qc
from gui.widgets.keyboard_view import KeyboardView
from gui.widgets.tooltip import set_tip, tip

AMBIENT_W, AMBIENT_H = 12, 5     # resolution of the blurred light field
AMBIENT_EASE = 0.22              # how far the light moves toward a new frame per update
STATS_HZ = 30.0


def dominant_colors(colors, n=5):
    """The few colors that cover most of the lit keys, brightest-weighted."""
    buckets = collections.defaultdict(lambda: [0.0, 0.0, 0.0, 0.0])
    for r, g, b in colors:
        lvl = max(r, g, b)
        if lvl < 24:
            continue
        key = (r >> 5, g >> 5, b >> 5)
        acc = buckets[key]
        w = lvl / 255.0
        acc[0] += r * w
        acc[1] += g * w
        acc[2] += b * w
        acc[3] += w
    ranked = sorted(buckets.values(), key=lambda a: -a[3])
    out = []
    for acc in ranked:
        c = tuple(int(acc[i] / acc[3]) for i in range(3))
        if all(sum(abs(c[i] - o[i]) for i in range(3)) > 70 for o in out):
            out.append(c)
        if len(out) == n:
            break
    return out


class PaletteStrip(QWidget):
    """The frame's dominant colors as dots; click one to copy its hex."""

    copied = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.colors = []
        self.setFixedHeight(26)
        self.setCursor(Qt.PointingHandCursor)
        self.setMouseTracking(True)
        self._hover = -1

    def sizeHint(self):
        return QSize(5 * 24 + 4, 26)

    def set_colors(self, colors):
        if colors != self.colors:
            self.colors = colors
            self.update()

    def _dot_rects(self):
        return [QRectF(2 + i * 24, 3, 20, 20) for i in range(len(self.colors))]

    def _index_at(self, pos):
        return next((i for i, r in enumerate(self._dot_rects()) if r.contains(pos)), -1)

    def tooltip_at(self, pos):
        i = self._index_at(QPointF(pos))
        if i < 0:
            return tip("Colors on the board", "The main colors the keyboard is showing right now. "
                       "Click one to copy it.")
        r, g, b = self.colors[i]
        return tip(f"#{r:02x}{g:02x}{b:02x}", "Click to copy this color.")

    def mouseMoveEvent(self, e):
        i = self._index_at(e.position())
        if i != self._hover:
            self._hover = i
            self.update()

    def leaveEvent(self, e):
        self._hover = -1
        self.update()

    def mousePressEvent(self, e):
        i = self._index_at(e.position())
        if i >= 0:
            r, g, b = self.colors[i]
            self.copied.emit(f"#{r:02x}{g:02x}{b:02x}")

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        for i, (rect, (r, g, b)) in enumerate(zip(self._dot_rects(), self.colors)):
            hot = i == self._hover
            p.setPen(QPen(qc("fg") if hot else QColor(255, 255, 255, 40), 1.5 if hot else 1))
            p.setBrush(QColor(r, g, b))
            p.drawEllipse(rect if hot else rect.adjusted(1.5, 1.5, -1.5, -1.5))


class ActivityGraph(QWidget):
    """Average brightness of the frame over the last few seconds, filled with
    the frame's average color. Music effects draw their beat here."""

    def __init__(self, seconds=4.0, parent=None):
        super().__init__(parent)
        self.samples = collections.deque(maxlen=int(seconds * STATS_HZ))
        self.color = QColor(255, 255, 255)
        self.setFixedSize(168, 28)
        set_tip(self, "Activity", "How bright the whole board has been over the last few "
                "seconds. Music effects show their beat here.")

    def push(self, level, color):
        self.samples.append(level)
        self.color = color
        self.update()

    def paintEvent(self, _ev):
        if len(self.samples) < 2:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 3, -1, -2)
        n = self.samples.maxlen - 1
        start = n - (len(self.samples) - 1)
        hi = max(0.2, max(self.samples) * 1.15)
        lo = min(self.samples) * 0.85
        span = max(1e-3, hi - lo)
        pts = [QPointF(r.left() + r.width() * (start + i) / n,
                       r.bottom() - r.height() * (v - lo) / span)
               for i, v in enumerate(self.samples)]
        p.setPen(QPen(qc("border"), 1, Qt.DotLine))
        p.drawLine(QPointF(r.left(), r.bottom() + 0.5), QPointF(r.right(), r.bottom() + 0.5))
        line = QPainterPath(pts[0])
        for a, b in zip(pts, pts[1:]):
            mid = (a.x() + b.x()) / 2
            line.cubicTo(QPointF(mid, a.y()), QPointF(mid, b.y()), b)
        area = QPainterPath(line)
        area.lineTo(pts[-1].x(), r.bottom())
        area.lineTo(pts[0].x(), r.bottom())
        area.closeSubpath()
        c = QColor(self.color)
        g = QLinearGradient(0, r.top(), 0, r.bottom())
        c.setAlpha(110)
        g.setColorAt(0, c)
        c.setAlpha(0)
        g.setColorAt(1, c)
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawPath(area)
        c.setAlpha(230)
        p.setPen(QPen(c, 1.6))
        p.setBrush(Qt.NoBrush)
        p.drawPath(line)
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawEllipse(pts[-1], 2.5, 2.5)


class Stage(QWidget):
    snapshotRequested = Signal()
    focusRequested = Signal()
    zonesChanged = Signal(list)   # six (r, g, b): the board in 3 columns x 2 rows

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumHeight(340)
        self._field = [[0.0, 0.0, 0.0] for _ in range(AMBIENT_W * AMBIENT_H)]
        self._ambient = None
        self._static = None
        self._last_stats = 0.0
        self._ticks = 0
        self._colors = None
        self._sampler = QTimer(self, interval=int(1000 / STATS_HZ), timeout=self._sample)
        self._sampler.start()
        self.ambient_on = True

        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 22, 22, 16)
        lay.setSpacing(0)

        top = QHBoxLayout()
        top.setSpacing(0)
        self.title_block = QWidget()
        head = QHBoxLayout(self.title_block)
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(16)
        self.mode_icon = IconTile("keyboard", 46, 22)
        head.addWidget(self.mode_icon, 0, Qt.AlignTop | Qt.AlignLeft)
        tcol = QVBoxLayout()
        tcol.setSpacing(2)
        self.eyebrow = label("", "eyebrow")
        tcol.addWidget(self.eyebrow)
        self.title = label("", "hero")
        tcol.addWidget(self.title)
        self.desc = label("", "muted", wrap=True)
        tcol.addWidget(self.desc)
        head.addLayout(tcol, 1)
        self.title_block.setMaximumWidth(600)
        top.addWidget(self.title_block, 1)
        top.addStretch(0)

        self.toolbar = QWidget()
        tb = QHBoxLayout(self.toolbar)
        tb.setContentsMargins(0, 0, 0, 0)
        tb.setSpacing(6)
        self.legends_btn = self._tool("type", "Key labels", "Show or hide the letters on the keys.",
                                      checkable=True)
        self.glow_btn = self._tool("sun", "Glow and reflection",
                                   "Light spilling around the board, and its reflection on the "
                                   "desk. Turn off for a flat view.", checkable=True)
        self.snap_btn = self._tool("camera", "Snapshot",
                                   "Copy a picture of the preview to the clipboard and save it "
                                   "to your Pictures folder.")
        self.focus_btn = self._tool("maximize", "Focus mode (F11)",
                                    "Hide everything but the keyboard. Press F11 or Esc to come back.")
        for b in (self.legends_btn, self.glow_btn, self.snap_btn, self.focus_btn):
            tb.addWidget(b)
        self.legends_btn.setChecked(True)
        self.glow_btn.setChecked(True)
        top.addWidget(self.toolbar, 0, Qt.AlignTop)
        lay.addLayout(top)

        self.keyboard = KeyboardView()
        self.keyboard.setMinimumHeight(220)
        lay.addWidget(self.keyboard, 1)

        bottom = QHBoxLayout()
        bottom.setSpacing(14)
        self.caption = label("", "small")
        bottom.addWidget(self.caption)
        bottom.addStretch(1)
        self.live_caption = label("", "small")
        bottom.addWidget(self.live_caption)
        self.palette = PaletteStrip()
        bottom.addWidget(self.palette)
        self.activity = ActivityGraph()
        bottom.addWidget(self.activity)
        lay.addLayout(bottom)

        self.keyboard.boardMoved.connect(self._invalidate)
        self.legends_btn.toggled.connect(self.keyboard.set_legends)
        self.glow_btn.toggled.connect(self._set_glow)
        self.snap_btn.clicked.connect(self.snapshotRequested)
        self.focus_btn.clicked.connect(self.focusRequested)
        theme.ThemeManager.get().changed.connect(self._invalidate)

    def _tool(self, icon, title, body, checkable=False):
        b = button(icon=icon, variant="glass", size="icon", tip=title, tip_body=body)
        b.setFixedSize(34, 34)
        b.setCheckable(checkable)
        b.setFocusPolicy(Qt.TabFocus)
        return b

    def apply_view(self, prefs):
        self.legends_btn.setChecked(prefs.get("legends", True))
        self.glow_btn.setChecked(prefs.get("glow", True))
        self.keyboard.set_legends(self.legends_btn.isChecked())
        self._set_glow(self.glow_btn.isChecked())

    def view_prefs(self):
        return {"legends": self.legends_btn.isChecked(), "glow": self.glow_btn.isChecked()}

    def _set_glow(self, on):
        self.ambient_on = on
        self.keyboard.set_glow(on)

    # -- frames ----------------------------------------------------------------
    def set_frame(self, colors):
        """Show a new frame. The light, palette and graph sample it on their own
        clock, so a still effect that sends one frame still settles fully."""
        self.keyboard.set_frame(colors)
        if colors is not None:
            self._colors = colors

    def _sample(self):
        colors = self._colors
        if colors is None or not self.isVisible():
            return
        now = time.monotonic()
        self._update_field()
        lit = [c for c in colors if max(c) > 8] or [(0, 0, 0)]
        n = float(len(colors) or 1)
        level = sum(max(c) for c in colors) / (255.0 * n)
        avg = [sum(c[i] for c in lit) / len(lit) for i in range(3)]
        peak = max(avg) or 1.0
        boost = 255.0 / peak if peak > 0 else 1.0
        self.activity.push(level, QColor(*(int(min(255, v * boost)) for v in avg)))
        if now - self._last_stats > 0.25:
            self._last_stats = now
            self.palette.set_colors(dominant_colors(colors))

    def _update_field(self):
        """Ease the light field toward the board's current colors."""
        board = self.keyboard.board_rect()
        if board.isEmpty():
            return
        sums = [[0.0, 0.0, 0.0, 0] for _ in range(AMBIENT_W * AMBIENT_H)]
        zones = [[0.0, 0.0, 0.0, 0] for _ in range(6)]
        origin = self.keyboard.mapTo(self, QPointF(0, 0))
        w, h = max(1.0, self.width()), max(1.0, self.height())
        bw, bh = max(1.0, board.width()), max(1.0, board.height())
        for pt, (r, g, b) in self.keyboard.glow_points():
            zx = min(2, max(0, int(3 * (pt.x() - board.left()) / bw)))
            zy = min(1, max(0, int(2 * (pt.y() - board.top()) / bh)))
            z = zones[zy * 3 + zx]
            z[0] += r
            z[1] += g
            z[2] += b
            z[3] += 1
            x = (pt.x() + origin.x()) / w
            y = (pt.y() + origin.y()) / h
            ix = min(AMBIENT_W - 1, max(0, int(x * AMBIENT_W)))
            iy = min(AMBIENT_H - 1, max(0, int(y * AMBIENT_H)))
            acc = sums[iy * AMBIENT_W + ix]
            acc[0] += r
            acc[1] += g
            acc[2] += b
            acc[3] += 1
        for cell, acc in zip(self._field, sums):
            target = [acc[i] / acc[3] for i in range(3)] if acc[3] else [0.0, 0.0, 0.0]
            for i in range(3):
                cell[i] += (target[i] - cell[i]) * AMBIENT_EASE
        self._ticks += 1
        if self._ticks % 3 == 0:
            self.zonesChanged.emit([tuple(int(z[i] / z[3]) if z[3] else 0 for i in range(3))
                                    for z in zones])
        self._rebuild_ambient()

    def _rebuild_ambient(self):
        """Blur the light field up to the stage's size. Runs at most 30 times a
        second; the floor and vignette are cached separately in _static."""
        self._ambient = None
        if self.ambient_on and self.width() > 2:
            img = QImage(AMBIENT_W, AMBIENT_H, QImage.Format_RGB32)
            for i, (r, g, b) in enumerate(self._field):
                img.setPixelColor(i % AMBIENT_W, i // AMBIENT_W, QColor(int(r), int(g), int(b)))
            mid = img.scaled(AMBIENT_W * 4, AMBIENT_H * 4, Qt.IgnoreAspectRatio,
                             Qt.SmoothTransformation)
            self._ambient = QPixmap.fromImage(mid.scaled(
                self.width(), self.height(), Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
        self.update()

    def _invalidate(self):
        self._static = None
        self._rebuild_ambient()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._invalidate()

    # -- painting ------------------------------------------------------------------
    def _shape(self):
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        shape = QPainterPath()
        shape.addRoundedRect(r, 18, 18)
        return r, shape

    def _base_color(self):
        t = theme.tokens()
        return QColor(t["bg"]).darker(130) if theme.ThemeManager.get().theme.dark else QColor(t["surface2"])

    def _render_static(self):
        """Floor grid, vignette and border: everything that only changes with
        the size or the theme."""
        t = theme.tokens()
        dark = theme.ThemeManager.get().theme.dark
        dpr = self.devicePixelRatioF()
        pm = QPixmap(int(self.width() * dpr), int(self.height() * dpr))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        r, shape = self._shape()
        p.setClipPath(shape)
        self._paint_floor(p, r, dark)
        edge = self._base_color()
        for x0, y0, x1, y1, stops in ((0, 0, 0, 1, ((0.0, 0.55), (0.3, 0.0), (0.82, 0.0), (1.0, 0.7))),
                                      (0, 0, 1, 0, ((0.0, 0.6), (0.18, 0.0), (0.82, 0.0), (1.0, 0.6)))):
            g = QLinearGradient(r.left() + r.width() * x0, r.top() + r.height() * y0,
                                r.left() + r.width() * x1, r.top() + r.height() * y1)
            for pos, a in stops:
                edge.setAlphaF(a)
                g.setColorAt(pos, edge)
            p.fillRect(r, g)
        p.setClipping(False)
        p.setPen(QPen(QColor(t["border"]), 1))
        p.setBrush(Qt.NoBrush)
        p.drawPath(shape)
        hl = QLinearGradient(r.left(), 0, r.right(), 0)
        c = QColor(t["fg"])
        c.setAlphaF(0.0)
        hl.setColorAt(0, c)
        c.setAlphaF(0.16 if dark else 0.5)
        hl.setColorAt(0.5, c)
        c.setAlphaF(0.0)
        hl.setColorAt(1, c)
        p.setPen(QPen(hl, 1))
        p.drawLine(QPointF(r.left() + 18, r.top()), QPointF(r.right() - 18, r.top()))
        p.end()
        return pm

    def paintEvent(self, ev):
        if self._static is None:
            self._static = self._render_static()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setClipRect(ev.rect())
        r, shape = self._shape()
        p.save()
        p.setClipPath(shape, Qt.IntersectClip)
        p.fillRect(r, self._base_color())
        if self._ambient is not None:
            p.setOpacity(0.62 if theme.ThemeManager.get().theme.dark else 0.35)
            p.drawPixmap(0, 0, self._ambient)
            p.setOpacity(1.0)
        p.restore()
        p.drawPixmap(0, 0, self._static)

    def _paint_floor(self, p, r, dark):
        """A perspective grid fading toward the horizon behind the board."""
        board = self.keyboard.board_rect()
        if board.isEmpty():
            return
        origin = self.keyboard.mapTo(self, QPointF(0, 0))
        board = board.translated(origin)
        horizon = board.center().y()
        vx = board.center().x()
        floor = QRectF(r.left(), horizon, r.width(), r.bottom() - horizon)
        p.save()
        p.setClipRect(floor)
        c = QColor(theme.tokens()["fg"])
        base_alpha = 0.07 if dark else 0.09
        for i in range(-14, 15):
            x_bottom = vx + i * r.width() / 9.0
            g = QLinearGradient(0, horizon, 0, r.bottom())
            c.setAlphaF(0.0)
            g.setColorAt(0, c)
            c.setAlphaF(base_alpha)
            g.setColorAt(1, c)
            p.setPen(QPen(g, 1))
            p.drawLine(QPointF(vx + i * 6, horizon), QPointF(x_bottom, r.bottom()))
        depth = r.bottom() - horizon
        for j in range(1, 9):
            k = (j / 9.0) ** 2.2
            y = horizon + depth * k
            c.setAlphaF(base_alpha * k * 1.3)
            p.setPen(QPen(c, 1))
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
        p.restore()

    def snapshot(self):
        """The stage as a picture, without the toolbar."""
        self.toolbar.hide()
        pm = self.grab()
        self.toolbar.show()
        return pm
