"""The preview canvas: the keyboard on a plain backdrop, a slim toolbar along
the top (key labels, light bleed, snapshot, focus mode) and, along the bottom,
a hint and the frame's dominant colors."""
import collections
import time

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from gui import theme
from gui.widgets.controls import button, label, qc
from gui.widgets.keyboard_view import KeyboardView
from gui.widgets.tooltip import tip

PALETTE_SEC = 0.25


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
    """The frame's dominant colors as small squares; click one to copy its hex."""

    copied = Signal(str)
    CHIP, STEP = 12, 16

    def __init__(self, parent=None):
        super().__init__(parent)
        self.colors = []
        self.setFixedHeight(20)
        self.setCursor(Qt.PointingHandCursor)
        self.setMouseTracking(True)
        self._hover = -1

    def sizeHint(self):
        return QSize(5 * self.STEP, 20)

    def set_colors(self, colors):
        if colors != self.colors:
            self.colors = colors
            self.update()

    def _rects(self):
        right = self.width()
        n = len(self.colors)
        return [QRectF(right - (n - i) * self.STEP + 2.5, 4.5, self.CHIP - 1, self.CHIP - 1)
                for i in range(n)]

    def _index_at(self, pos):
        return next((i for i, r in enumerate(self._rects()) if r.adjusted(-2, -2, 2, 2).contains(pos)), -1)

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
        for i, (rect, (r, g, b)) in enumerate(zip(self._rects(), self.colors)):
            p.setPen(QPen(qc("fg") if i == self._hover else qc("border_strong"), 1))
            p.setBrush(QColor(r, g, b))
            p.drawRoundedRect(rect, 2, 2)


class Stage(QWidget):
    snapshotRequested = Signal()
    focusRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumHeight(300)
        self._colors = None
        self._last_palette = 0.0
        self._sampler = QTimer(self, interval=100, timeout=self._sample)
        self._sampler.start()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.toolbar = QWidget()
        self.toolbar.setFixedHeight(36)
        tb = QHBoxLayout(self.toolbar)
        tb.setContentsMargins(12, 0, 8, 0)
        tb.setSpacing(2)
        self.heading = label("Preview", "small")
        tb.addWidget(self.heading)
        tb.addStretch(1)
        self.legends_btn = self._tool("type", "Key labels", "Show or hide the letters on the keys.",
                                      checkable=True)
        self.glow_btn = self._tool("sun", "Light bleed",
                                   "Let each key's light spread softly onto its neighbours, like the "
                                   "real board in a dark room. Off keeps the light close to each key.", checkable=True)
        self.snap_btn = self._tool("camera", "Snapshot",
                                   "Copy a picture of the preview to the clipboard and save it "
                                   "to your Pictures folder.")
        self.focus_btn = self._tool("maximize", "Focus mode (F11)",
                                    "Hide everything but the keyboard. Press F11 or Esc to come back.")
        for b in (self.legends_btn, self.glow_btn, self.snap_btn, self.focus_btn):
            tb.addWidget(b)
        self.legends_btn.setChecked(True)
        self.glow_btn.setChecked(True)
        lay.addWidget(self.toolbar)

        self.keyboard = KeyboardView()
        self.keyboard.setMinimumHeight(220)
        lay.addWidget(self.keyboard, 1)

        self.footer = QWidget()
        self.footer.setFixedHeight(32)
        bottom = QHBoxLayout(self.footer)
        bottom.setContentsMargins(12, 0, 12, 0)
        bottom.setSpacing(10)
        self.caption = label("", "small")
        bottom.addWidget(self.caption)
        bottom.addStretch(1)
        self.palette = PaletteStrip()
        bottom.addWidget(self.palette)
        lay.addWidget(self.footer)

        self.legends_btn.toggled.connect(self.keyboard.set_legends)
        self.glow_btn.toggled.connect(self.keyboard.set_glow)
        self.snap_btn.clicked.connect(self.snapshotRequested)
        self.focus_btn.clicked.connect(self.focusRequested)

    def _tool(self, icon, title, body, checkable=False):
        b = button(icon=icon, variant="ghost", size="icon", tip=title, tip_body=body)
        b.setCheckable(checkable)
        b.setFocusPolicy(Qt.TabFocus)
        return b

    def apply_view(self, prefs):
        self.legends_btn.setChecked(prefs.get("legends", True))
        self.glow_btn.setChecked(prefs.get("glow", True))
        self.keyboard.set_legends(self.legends_btn.isChecked())
        self.keyboard.set_glow(self.glow_btn.isChecked())

    def view_prefs(self):
        return {"legends": self.legends_btn.isChecked(), "glow": self.glow_btn.isChecked()}

    def set_frame(self, colors):
        self.keyboard.set_frame(colors)
        if colors is not None:
            self._colors = colors

    def _sample(self):
        if self._colors is None or not self.isVisible():
            return
        now = time.monotonic()
        if now - self._last_palette > PALETTE_SEC:
            self._last_palette = now
            self.palette.set_colors(dominant_colors(self._colors))

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.tokens()["canvas"]))

    def snapshot(self):
        """The board alone, as a picture."""
        board = self.keyboard.board_rect()
        if board.isEmpty():
            return self.keyboard.grab()
        pad = 24
        return self.keyboard.grab(board.toAlignedRect().adjusted(-pad, -pad, pad, pad))
