"""shadcn-style primitives painted with QPainter so they follow the theme
tokens exactly: Switch, Slider, Segmented, color swatches, badges, banners,
toasts and a few button helpers."""
import math

from PySide6.QtCore import (QEasingCurve, QPointF, QPropertyAnimation, QRectF, QSize, Qt,
                            QTimer, QVariantAnimation, Signal)
from PySide6.QtGui import (QColor, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen,
                           QRadialGradient)
from PySide6.QtWidgets import (QAbstractButton, QColorDialog, QFrame, QGraphicsOpacityEffect,
                               QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QSizePolicy, QVBoxLayout, QWidget)

from gui import icons, theme
from gui.widgets.tooltip import set_tip


def tok(name):
    return theme.tokens()[name]


def qc(name, alpha=None):
    return theme.qcolor(name, alpha)


# ------------------------------------------------------------------ buttons --
def button(text="", icon=None, variant=None, size=None, tip=None, tip_body=None):
    b = QPushButton(text)
    if variant:
        b.setProperty("variant", variant)
    if size:
        b.setProperty("size", size)
    b.setCursor(Qt.PointingHandCursor)
    if icon:
        b.setProperty("icon_name", icon)
        _refresh_icon(b)
        b.setIconSize(QSize(15, 15) if size != "sm" else QSize(14, 14))
    if tip:
        set_tip(b, tip, tip_body)
    return b


def _refresh_icon(b):
    name = b.property("icon_name")
    if not name:
        return
    color = tok("accent_fg") if b.property("variant") == "primary" else (
        tok("danger") if b.property("variant") == "danger" else tok("fg"))
    b.setIcon(icons.icon(name, color, 16))


def refresh_icons(root):
    """Re-tint every icon button under `root` after a theme change."""
    for b in root.findChildren(QPushButton):
        _refresh_icon(b)


def icon_label(name, color_token="muted", size=16):
    lbl = QLabel()
    lbl.setPixmap(icons.pixmap(name, tok(color_token), size))
    lbl.setFixedSize(size, size)
    return lbl


def label(text, role=None, wrap=False):
    lbl = QLabel(text)
    if role:
        lbl.setProperty("role", role)
    lbl.setWordWrap(wrap)
    return lbl


def separator():
    f = QFrame()
    f.setProperty("role", "separator")
    return f


# ------------------------------------------------------------------- switch --
def _lerp_color(a, b, k):
    return QColor(int(a.red() + (b.red() - a.red()) * k),
                  int(a.green() + (b.green() - a.green()) * k),
                  int(a.blue() + (b.blue() - a.blue()) * k),
                  int(a.alpha() + (b.alpha() - a.alpha()) * k))


class Switch(QAbstractButton):
    """Pill toggle with a sliding knob that glows when on. Emits toggled(bool)
    like any checkable button."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self._pos = 0.0
        self._anim = QVariantAnimation(self, duration=220, easingCurve=QEasingCurve.OutBack)
        self._anim.valueChanged.connect(self._set_pos)
        self.toggled.connect(self._animate)

    def sizeHint(self):
        return QSize(42, 24)

    def _set_pos(self, v):
        self._pos = v
        self.update()

    def _animate(self, on):
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def setChecked(self, on):
        super().setChecked(on)
        self._anim.stop()
        self._pos = 1.0 if on else 0.0
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(1, 0, 40, 22).translated(0, (self.height() - 22) / 2)
        k = max(0.0, min(1.0, self._pos))
        track = _lerp_color(qc("surface3"), qc("accent"), k)
        if not self.isEnabled():
            track.setAlphaF(0.5)
        if k > 0.01 and self.isEnabled():
            p.setPen(Qt.NoPen)
            p.setBrush(qc("accent", 0.18 * k))
            p.drawRoundedRect(r.adjusted(-1, -1, 1, 1), 12, 12)
        if self.hasFocus():
            p.setPen(QPen(qc("ring"), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r.adjusted(-2, -2, 2, 2), 13, 13)
        p.setPen(QPen(_lerp_color(qc("border_strong"), qc("accent_hi"), k), 1))
        p.setBrush(track)
        p.drawRoundedRect(r, 11, 11)
        d = 16
        x = r.left() + 3 + (r.width() - d - 6) * self._pos
        knob = QRectF(x, r.top() + 3, d, d)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 60))
        p.drawEllipse(knob.translated(0, 1))
        p.setBrush(_lerp_color(qc("fg"), qc("accent_fg"), k))
        p.drawEllipse(knob)


# ------------------------------------------------------------------- slider --
class Slider(QWidget):
    """Track with a gradient accent range, a tick at the default value and a
    thumb that swells and glows while you drag. Emits valueChanged continuously
    while dragging and resetRequested on double-click."""

    valueChanged = Signal(float)
    resetRequested = Signal()

    def __init__(self, minimum, maximum, step=None, value=None, default=None, parent=None):
        super().__init__(parent)
        self.lo, self.hi = float(minimum), float(maximum)
        self.step = step
        self.default = default
        self._v = self.lo if value is None else float(value)
        self._hover = False
        self._drag = False
        self._grow = 0.0
        self._grow_anim = QVariantAnimation(self, duration=160, easingCurve=QEasingCurve.OutCubic)
        self._grow_anim.valueChanged.connect(self._set_grow)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setMouseTracking(True)
        self.setMinimumHeight(28)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def sizeHint(self):
        return QSize(200, 28)

    def value(self):
        return self._v

    def setValue(self, v, emit=False):
        v = self._snap(v)
        if v != self._v:
            self._v = v
            self.update()
            if emit:
                self.valueChanged.emit(v)

    def _snap(self, v):
        v = min(self.hi, max(self.lo, float(v)))
        if self.step:
            v = self.lo + round((v - self.lo) / self.step) * self.step
            v = round(min(self.hi, max(self.lo, v)), 6)
        return v

    def _set_grow(self, v):
        self._grow = v
        self.update()

    def _grow_to(self, target):
        self._grow_anim.stop()
        self._grow_anim.setStartValue(self._grow)
        self._grow_anim.setEndValue(target)
        self._grow_anim.start()

    def _track(self):
        return QRectF(10, self.height() / 2 - 2.5, self.width() - 20, 5)

    def _frac_of(self, v):
        return 0.0 if self.hi == self.lo else (v - self.lo) / (self.hi - self.lo)

    def _from_x(self, x):
        tr = self._track()
        f = min(1.0, max(0.0, (x - tr.left()) / tr.width()))
        self.setValue(self.lo + f * (self.hi - self.lo), emit=True)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag = True
            self._grow_to(1.0)
            self._from_x(e.position().x())

    def mouseMoveEvent(self, e):
        if self._drag:
            self._from_x(e.position().x())

    def mouseReleaseEvent(self, e):
        self._drag = False
        self._grow_to(0.0)

    def mouseDoubleClickEvent(self, e):
        self.resetRequested.emit()

    def enterEvent(self, e):
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self.update()

    def wheelEvent(self, e):
        e.ignore()  # never hijack the panel's scrolling

    def keyPressEvent(self, e):
        step = self.step or (self.hi - self.lo) / 100.0
        k = e.key()
        if k in (Qt.Key_Right, Qt.Key_Up):
            self.setValue(self._v + step, emit=True)
        elif k in (Qt.Key_Left, Qt.Key_Down):
            self.setValue(self._v - step, emit=True)
        elif k == Qt.Key_PageUp:
            self.setValue(self._v + step * 10, emit=True)
        elif k == Qt.Key_PageDown:
            self.setValue(self._v - step * 10, emit=True)
        elif k == Qt.Key_Home:
            self.setValue(self.lo, emit=True)
        elif k == Qt.Key_End:
            self.setValue(self.hi, emit=True)
        else:
            super().keyPressEvent(e)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        tr = self._track()
        p.setPen(Qt.NoPen)
        p.setBrush(qc("surface3"))
        p.drawRoundedRect(tr, 2.5, 2.5)
        if self.default is not None and self.lo <= self.default <= self.hi:
            dx = tr.left() + tr.width() * self._frac_of(self.default)
            p.setBrush(qc("subtle"))
            p.drawRoundedRect(QRectF(dx - 1, tr.top() - 4, 2, tr.height() + 8), 1, 1)
        x = tr.left() + tr.width() * self._frac_of(self._v)
        fill = QRectF(tr.left(), tr.top(), max(0.0, x - tr.left()), tr.height())
        g = QLinearGradient(tr.left(), 0, tr.right(), 0)
        g.setColorAt(0, qc("accent2"))
        g.setColorAt(1, qc("accent"))
        p.setBrush(g)
        p.drawRoundedRect(fill, 2.5, 2.5)
        c = QPointF(x, tr.center().y())
        hot = self._hover or self._drag or self.hasFocus()
        if hot or self._grow > 0:
            halo = QRadialGradient(c, 16 + 4 * self._grow)
            halo.setColorAt(0, qc("accent", 0.35 + 0.15 * self._grow))
            halo.setColorAt(1, qc("accent", 0.0))
            p.setBrush(halo)
            p.drawEllipse(c, 16 + 4 * self._grow, 16 + 4 * self._grow)
        rad = 7.0 + 2.0 * self._grow
        p.setBrush(QColor(0, 0, 0, 70))
        p.drawEllipse(c + QPointF(0, 1), rad, rad)
        p.setBrush(qc("fg"))
        p.setPen(QPen(qc("accent"), 2.5))
        p.drawEllipse(c, rad, rad)


# ---------------------------------------------------------------- segmented --
class Segmented(QWidget):
    """Tabs-style single choice with a selection pill that slides between
    options. items: [(value, label)]."""

    valueChanged = Signal(object)

    def __init__(self, items, value=None, parent=None):
        super().__init__(parent)
        self.items = list(items)
        self._v = value if value is not None else self.items[0][0]
        self._hover = -1
        self._pill = None
        self._anim = QVariantAnimation(self, duration=240, easingCurve=QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._set_pill)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(36)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def sizeHint(self):
        fm = QFontMetrics(self.font())
        return QSize(sum(fm.horizontalAdvance(lbl) + 26 for _, lbl in self.items) + 8, 36)

    def minimumSizeHint(self):
        return self.sizeHint()

    def value(self):
        return self._v

    def setValue(self, v):
        self._v = v
        self._pill = None
        self.update()

    def _values(self):
        return [v for v, _ in self.items]

    def _rects(self):
        r = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        fm = QFontMetrics(self.font())
        widths = [fm.horizontalAdvance(lbl) + 26 for _, lbl in self.items]
        extra = max(0.0, r.width() - sum(widths)) / len(widths)
        x, out = r.left(), []
        for w in widths:
            out.append(QRectF(x, r.top(), w + extra, r.height()))
            x += w + extra
        return out

    def _sel_rect(self):
        vals = self._values()
        return self._rects()[vals.index(self._v)] if self._v in vals else None

    def _set_pill(self, r):
        self._pill = r
        self.update()

    def _index_at(self, pos):
        for i, rr in enumerate(self._rects()):
            if rr.contains(pos):
                return i
        return -1

    def mouseMoveEvent(self, e):
        i = self._index_at(e.position())
        if i != self._hover:
            self._hover = i
            self.update()

    def leaveEvent(self, e):
        self._hover = -1
        self.update()

    def resizeEvent(self, e):
        self._pill = None
        super().resizeEvent(e)

    def mousePressEvent(self, e):
        i = self._index_at(e.position())
        if i >= 0:
            self._select(i)

    def keyPressEvent(self, e):
        vals = self._values()
        idx = vals.index(self._v) if self._v in vals else 0
        if e.key() in (Qt.Key_Right, Qt.Key_Down):
            self._select(min(len(self.items) - 1, idx + 1))
        elif e.key() in (Qt.Key_Left, Qt.Key_Up):
            self._select(max(0, idx - 1))
        else:
            super().keyPressEvent(e)

    def _select(self, i):
        v = self.items[i][0]
        if v != self._v:
            start = self._pill or self._sel_rect()
            self._v = v
            end = self._sel_rect()
            if start is not None and end is not None:
                self._anim.stop()
                self._anim.setStartValue(start)
                self._anim.setEndValue(end)
                self._anim.start()
            self.update()
            self.valueChanged.emit(v)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        outer = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(qc("ring") if self.hasFocus() else qc("border"), 1))
        p.setBrush(qc("surface2"))
        p.drawRoundedRect(outer, 9, 9)
        rects = self._rects()
        for i, rr in enumerate(rects):
            if i == self._hover and self.items[i][0] != self._v:
                p.setPen(Qt.NoPen)
                p.setBrush(qc("surface3"))
                p.drawRoundedRect(rr, 7, 7)
        pill = self._pill if self._anim.state() == QVariantAnimation.Running and self._pill else self._sel_rect()
        if pill is not None:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 50))
            p.drawRoundedRect(pill.translated(0, 1), 7, 7)
            p.setPen(QPen(qc("border_strong"), 1))
            p.setBrush(qc("bg"))
            p.drawRoundedRect(pill, 7, 7)
            p.setPen(Qt.NoPen)
            p.setBrush(qc("accent"))
            p.drawRoundedRect(QRectF(pill.center().x() - 8, pill.bottom() - 3, 16, 2), 1, 1)
        for rr, (v, lbl) in zip(rects, self.items):
            sel = v == self._v
            p.setPen(qc("fg") if sel else qc("muted"))
            f = self.font()
            f.setWeight(f.Weight.DemiBold if sel else f.Weight.Medium)
            p.setFont(f)
            p.drawText(rr, Qt.AlignCenter, lbl)


# ------------------------------------------------------------------- colors --
PRESET_COLORS = (
    "ffffff", "ff4242", "f97316", "f0ec57", "84cc16", "22c55e", "10b981", "06b6d4",
    "009bde", "3b82f6", "6366f1", "7c3aed", "a855f7", "ec4899", "f43f5e", "eab308",
)


class ColorPopover(QFrame):
    """Popup with preset chips, a hex field and the full color dialog."""

    picked = Signal(str)

    def __init__(self, anchor, value):
        super().__init__(anchor.window(), Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.value = value
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)
        grid = QGridLayout()
        grid.setSpacing(6)
        for i, hx in enumerate(PRESET_COLORS):
            chip = ChipButton(hx, size=24)
            set_tip(chip, f"#{hx}")
            chip.clicked.connect(lambda _=False, h=hx: self._choose(h, close=True))
            grid.addWidget(chip, i // 8, i % 8)
        lay.addLayout(grid)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.hex = QLineEdit("#" + value)
        self.hex.setMaxLength(7)
        self.hex.setFixedWidth(104)
        self.hex.setFont(theme.mono_font(12))
        set_tip(self.hex, "Hex color", "Type a color like #ff8800 and press Enter.")
        self.hex.returnPressed.connect(self._from_hex)
        row.addWidget(self.hex)
        more = button("Custom…", icon="palette", size="sm",
                      tip="Custom color", tip_body="Open the full color picker.")
        more.clicked.connect(self._dialog)
        row.addWidget(more)
        lay.addLayout(row)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(qc("border"), 1))
        p.setBrush(qc("surface"))
        p.drawRoundedRect(r, 10, 10)

    def _choose(self, hx, close=False):
        self.value = hx
        self.hex.setText("#" + hx)
        self.picked.emit(hx)
        if close:
            self.close()

    def _from_hex(self):
        s = self.hex.text().strip().lstrip("#")
        if len(s) == 6 and all(c in "0123456789abcdefABCDEF" for c in s):
            self._choose(s.lower(), close=True)

    def _dialog(self):
        start = self.value
        self.close()
        dlg = QColorDialog(QColor("#" + start), self.parentWidget())
        dlg.setOption(QColorDialog.DontUseNativeDialog, True)
        dlg.setWindowTitle("Pick a color")
        dlg.currentColorChanged.connect(lambda c: self.picked.emit(c.name()[1:]))
        if dlg.exec():
            self.picked.emit(dlg.selectedColor().name()[1:])
        else:
            self.picked.emit(start)

    def popup_below(self, anchor):
        self.adjustSize()
        pos = anchor.mapToGlobal(anchor.rect().bottomLeft())
        pos.setY(pos.y() + 6)
        self.move(pos)
        self.show()


class ChipButton(QAbstractButton):
    """A round color chip that rings on hover."""

    def __init__(self, hx, size=22, parent=None):
        super().__init__(parent)
        self.hx = hx
        self.setFixedSize(size, size)
        self.setCursor(Qt.PointingHandCursor)

    def set_color(self, hx):
        self.hx = hx
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        hot = self.underMouse()
        if self.isChecked():
            p.setPen(QPen(qc("fg"), 1.5))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(r)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#" + self.hx))
            p.drawEllipse(r.adjusted(3, 3, -3, -3))
            return
        p.setPen(QPen(qc("fg") if hot else qc("border_strong"), 1.5 if hot else 1))
        p.setBrush(QColor("#" + self.hx))
        p.drawEllipse(r if hot else r.adjusted(1, 1, -1, -1))


class ColorSwatch(QPushButton):
    """Chip + hex label; opens the ColorPopover. Emits colorChanged(hex)."""

    colorChanged = Signal(str)

    def __init__(self, value, compact=False, parent=None):
        super().__init__(parent)
        self._v = value
        self.compact = compact
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(38 if compact else 32)
        if compact:
            self.setFixedWidth(38)
            self.setStyleSheet("background: transparent; border: none;")
        self.clicked.connect(self._open)

    def sizeHint(self):
        if self.compact:
            return QSize(38, 38)
        # measured with the font the hex is painted in (QSS overrides setFont)
        text_w = QFontMetrics(theme.mono_font(12)).horizontalAdvance("#" + self._v)
        return QSize(7 + 18 + 8 + text_w + 14, 32)

    def minimumSizeHint(self):
        return self.sizeHint()

    def value(self):
        return self._v

    def setValue(self, v):
        self._v = v
        self.update()

    def _open(self):
        pop = ColorPopover(self, self._v)
        pop.picked.connect(self._picked)
        pop.popup_below(self)

    def _picked(self, hx):
        if hx != self._v:
            self._v = hx
            self.update()
            self.colorChanged.emit(hx)

    def paintEvent(self, ev):
        if self.compact:
            self._paint_compact()
            return
        super().paintEvent(ev)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        h = self.height()
        chip = QRectF(8, (h - 18) / 2, 18, 18)
        p.setPen(QPen(qc("border_strong"), 1))
        p.setBrush(QColor("#" + self._v))
        p.drawEllipse(chip)
        p.setFont(theme.mono_font(12))
        p.setPen(qc("fg"))
        p.drawText(QRectF(chip.right() + 8, 0, self.width(), h), Qt.AlignVCenter, "#" + self._v)

    def _paint_compact(self):
        """A glossy color dot with a soft halo of its own color."""
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QRectF(self.rect()).center()
        col = QColor("#" + self._v)
        hot = self.underMouse() or self.isDown()
        halo = QRadialGradient(c, 19)
        glow = QColor(col)
        glow.setAlpha(110 if hot else 60)
        halo.setColorAt(0.45, glow)
        glow.setAlpha(0)
        halo.setColorAt(1, glow)
        p.setPen(Qt.NoPen)
        p.setBrush(halo)
        p.drawEllipse(c, 19, 19)
        rad = 12.5 if hot else 11.5
        p.setPen(QPen(qc("fg") if hot else qc("border_strong"), 2 if hot else 1))
        p.setBrush(col)
        p.drawEllipse(c, rad, rad)
        shine = QLinearGradient(c.x(), c.y() - rad, c.x(), c.y())
        shine.setColorAt(0, QColor(255, 255, 255, 70))
        shine.setColorAt(1, QColor(255, 255, 255, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(shine)
        p.drawEllipse(c, rad - 2, rad - 2)
        if self.hasFocus():
            p.setPen(QPen(qc("ring"), 2))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(c, rad + 3, rad + 3)

    def enterEvent(self, e):
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.update()
        super().leaveEvent(e)


# -------------------------------------------------------------------- badge --
class Badge(QWidget):
    """Status pill with a colored dot. kind: success | warning | danger | muted | accent.
    With pulse on, a ring breathes out of the dot (used while something is live)."""

    def __init__(self, text="", kind="muted", parent=None):
        super().__init__(parent)
        self._text, self._kind = text, kind
        self._phase = 0.0
        self._pulse = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=1600,
                                        loopCount=-1)
        self._pulse.valueChanged.connect(self._tick)
        self.setFixedHeight(28)

    def _tick(self, v):
        self._phase = v
        self.update()

    def set(self, text, kind, pulse=False):
        self._text, self._kind = text, kind
        if pulse and self._pulse.state() != QVariantAnimation.Running:
            self._pulse.start()
        elif not pulse:
            self._pulse.stop()
            self._phase = 0.0
        self.updateGeometry()
        self.update()

    def sizeHint(self):
        f = self.font()
        f.setPixelSize(12)
        f.setWeight(f.Weight.Medium)
        return QSize(QFontMetrics(f).horizontalAdvance(self._text) + 38, 28)

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        dot = {"success": "success", "warning": "warning", "danger": "danger",
               "accent": "accent"}.get(self._kind, "subtle")
        tinted = self._kind != "muted"
        p.setPen(QPen(qc(dot, 0.35) if tinted else qc("border"), 1))
        p.setBrush(qc(dot, 0.08) if tinted else qc("surface"))
        p.drawRoundedRect(r, 14, 14)
        c = QPointF(15, r.center().y())
        if self._pulse.state() == QVariantAnimation.Running:
            k = self._phase
            p.setPen(Qt.NoPen)
            p.setBrush(qc(dot, 0.45 * (1 - k)))
            p.drawEllipse(c, 3.5 + 6 * k, 3.5 + 6 * k)
        elif tinted:
            p.setPen(Qt.NoPen)
            p.setBrush(qc(dot, 0.25))
            p.drawEllipse(c, 6, 6)
        p.setPen(Qt.NoPen)
        p.setBrush(qc(dot))
        p.drawEllipse(c, 3.5, 3.5)
        f = self.font()
        f.setPixelSize(12)
        f.setWeight(f.Weight.Medium)
        p.setFont(f)
        p.setPen(qc("fg"))
        p.drawText(QRectF(26, 0, r.width() - 28, r.height()), Qt.AlignVCenter, self._text)


# ------------------------------------------------------------------- banner --
class Banner(QFrame):
    """Inline notice with an icon, text, optional action buttons and a close X.
    kind: info | warning | danger."""

    dismissed = Signal()

    def __init__(self, kind, title, text, actions=(), parent=None):
        super().__init__(parent)
        self.kind = kind
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 11, 10, 11)
        lay.setSpacing(12)
        ic = {"info": "info", "warning": "alert", "danger": "alert"}[kind]
        color = {"info": "info", "warning": "warning", "danger": "danger"}[kind]
        icl = icon_label(ic, color, 18)
        lay.addWidget(icl, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(2)
        t = label(title)
        t.setStyleSheet("font-weight: 600;")
        col.addWidget(t)
        body = label(text, "muted", wrap=True)
        body.setTextInteractionFlags(Qt.TextSelectableByMouse)
        col.addWidget(body)
        lay.addLayout(col, 1)
        for text_, cb, tip_ in actions:
            b = button(text_, size="sm", tip=text_, tip_body=tip_)
            b.clicked.connect(cb)
            lay.addWidget(b, 0, Qt.AlignVCenter)
        close = button(icon="x", variant="ghost", size="icon", tip="Dismiss")
        close.setFixedSize(28, 28)
        close.clicked.connect(self._close)
        lay.addWidget(close, 0, Qt.AlignTop)
        self._color = color

    def _close(self):
        self.hide()
        self.dismissed.emit()
        self.deleteLater()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(qc(self._color, 0.4), 1))
        p.setBrush(qc(self._color, 0.08))
        p.drawRoundedRect(r, 10, 10)


# -------------------------------------------------------------------- toast --
class Toast(QFrame):
    """A notification card with a colored edge and a bar that drains until it
    goes away."""

    def __init__(self, host, text, kind, ms):
        super().__init__(host)
        self.kind = kind
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 12, 18, 14)
        lay.setSpacing(11)
        ic = {"success": "check", "danger": "alert", "warning": "alert"}.get(kind, "info")
        self._color = {"success": "success", "danger": "danger", "warning": "warning"}.get(kind, "info")
        lay.addWidget(icon_label(ic, self._color, 16), 0, Qt.AlignTop)
        lbl = label(text, wrap=True)
        lbl.setMaximumWidth(340)
        lay.addWidget(lbl)
        self.opacity = QGraphicsOpacityEffect(self)
        self.opacity.setOpacity(0.0)
        self.setGraphicsEffect(self.opacity)
        self.fade = QPropertyAnimation(self.opacity, b"opacity", self)
        self.fade.setDuration(220)
        self.slide = QVariantAnimation(self, startValue=40.0, endValue=0.0, duration=320,
                                       easingCurve=QEasingCurve.OutCubic)
        self.offset = 40.0
        self.slide.valueChanged.connect(self._slid)
        self.left = 1.0
        self.life = QVariantAnimation(self, startValue=1.0, endValue=0.0, duration=ms)
        self.life.valueChanged.connect(self._aged)

    def _slid(self, v):
        self.offset = v
        host = self.parentWidget()
        if host is not None:
            host._layout()

    def _aged(self, v):
        self.left = v
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(r, 12, 12)
        p.setPen(QPen(qc("border_strong"), 1))
        p.setBrush(qc("surface"))
        p.drawPath(path)
        p.setClipPath(path)
        p.fillRect(QRectF(r.left(), r.top(), 3, r.height()), qc(self._color))
        p.fillRect(QRectF(r.left(), r.bottom() - 2, r.width() * self.left, 2), qc(self._color, 0.6))


class ToastHost(QWidget):
    """Transparent overlay that stacks toasts in the bottom-right corner of its
    parent and lets clicks through everywhere else."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.toasts = []
        parent.installEventFilter(self)
        self.resize(parent.size())

    def eventFilter(self, obj, ev):
        if ev.type() == ev.Type.Resize:
            self.resize(obj.size())
            self._layout()
        return False

    def show_toast(self, text, kind="info", ms=3600):
        t = Toast(self, text, kind, ms)
        t.adjustSize()
        t.show()
        self.toasts.append(t)
        self._layout()
        self.raise_()
        t.fade.setStartValue(0.0)
        t.fade.setEndValue(1.0)
        t.fade.start()
        t.slide.start()
        t.life.start()
        QTimer.singleShot(ms, lambda: self._dismiss(t))

    def _dismiss(self, t):
        if t not in self.toasts:
            return
        t.fade.stop()
        t.fade.setStartValue(t.opacity.opacity())
        t.fade.setEndValue(0.0)
        t.fade.finished.connect(lambda: self._remove(t))
        t.fade.start()

    def _remove(self, t):
        if t in self.toasts:
            self.toasts.remove(t)
            t.deleteLater()
            self._layout()

    def _layout(self):
        y = self.height() - 22
        for t in reversed(self.toasts):
            t.adjustSize()
            y -= t.height()
            t.move(int(self.width() - t.width() - 22 + t.offset), y)
            y -= 10


# --------------------------------------------------------------------- card --
class IconTile(QWidget):
    """An icon on a softly tinted rounded square, used as a card or mode badge."""

    def __init__(self, name, size=26, icon_size=15, tone="accent", parent=None):
        super().__init__(parent)
        self.name, self.icon_size, self.tone = name, icon_size, tone
        self.setFixedSize(size, size)
        theme.ThemeManager.get().changed.connect(self.update)

    def set_icon(self, name):
        self.name = name
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        rad = r.width() * 0.3
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, qc(self.tone, 0.24))
        g.setColorAt(1, qc(self.tone, 0.08))
        p.setPen(QPen(qc(self.tone, 0.35), 1))
        p.setBrush(g)
        p.drawRoundedRect(r, rad, rad)
        s = self.icon_size
        p.drawPixmap(int((self.width() - s) / 2), int((self.height() - s) / 2),
                     icons.pixmap(self.name, tok(self.tone), s))


class Card(QFrame):
    """Rounded bordered panel with an optional title row; collapsible cards
    toggle their body when the header is clicked."""

    def __init__(self, title=None, icon=None, collapsible=False, collapsed=False, parent=None):
        super().__init__(parent)
        self.setProperty("role", "card")
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(18, 16, 18, 18)
        self.outer.setSpacing(14)
        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(16)
        self.collapsible = collapsible
        if title:
            head = QHBoxLayout()
            head.setSpacing(10)
            if icon:
                head.addWidget(IconTile(icon, 26, 14))
            self.title = label(title, "h2")
            head.addWidget(self.title)
            head.addStretch(1)
            if collapsible:
                self.chev = button(icon="chevron-down", variant="ghost", size="icon",
                                   tip="Show or hide these settings")
                self.chev.setFixedSize(26, 26)
                self.chev.clicked.connect(self.toggle)
                head.addWidget(self.chev)
            self.outer.addLayout(head)
        self.outer.addWidget(self.body)
        if collapsible and collapsed:
            self.body.hide()

    def toggle(self):
        self.body.setVisible(not self.body.isVisible())
        self.chev.setProperty("icon_name", "chevron-down" if self.body.isVisible() else "chevron-right")
        _refresh_icon(self.chev)

    def mousePressEvent(self, e):
        if self.collapsible and e.position().y() < 44:
            self.toggle()
        super().mousePressEvent(e)


# ------------------------------------------------------------- live toggle --
class LiveToggle(QAbstractButton):
    """The big "Live on keyboard" pill: a switch and a label in one target.
    While on it tints green and a halo breathes around it, so it is obvious
    from across the room that the physical board follows the preview."""

    def __init__(self, text="Live on keyboard", parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self._text = text
        self._pos = 0.0
        self._phase = 0.0
        self._anim = QVariantAnimation(self, duration=240, easingCurve=QEasingCurve.OutBack)
        self._anim.valueChanged.connect(self._set_pos)
        self._breath = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=2200,
                                         loopCount=-1)
        self._breath.valueChanged.connect(self._set_phase)
        self.toggled.connect(self._animate)

    def sizeHint(self):
        f = self._font()
        return QSize(QFontMetrics(f).horizontalAdvance(self._text) + 70, 38)

    def minimumSizeHint(self):
        return self.sizeHint()

    def _font(self):
        f = self.font()
        f.setPixelSize(13)
        f.setWeight(f.Weight.DemiBold)
        return f

    def set_text(self, text):
        if text != self._text:
            self._text = text
            self.updateGeometry()
            self.update()

    def _set_pos(self, v):
        self._pos = v
        self.update()

    def _set_phase(self, v):
        self._phase = v
        self.update()

    def _animate(self, on):
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()
        self._breathe(on)

    def _breathe(self, on):
        if on:
            self._breath.start()
        else:
            self._breath.stop()
            self._phase = 0.0

    def setChecked(self, on):
        super().setChecked(on)
        self._anim.stop()
        self._pos = 1.0 if on else 0.0
        self._breathe(on)
        self.update()

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        k = max(0.0, min(1.0, self._pos))
        r = QRectF(self.rect()).adjusted(4, 3, -4, -3)
        rad = r.height() / 2
        if k > 0.01:
            pulse = 0.5 + 0.5 * math.sin(self._phase * math.tau)
            for i, a in ((6, 0.05), (3.5, 0.09), (1.5, 0.16)):
                p.setPen(Qt.NoPen)
                p.setBrush(qc("success", a * k * (0.6 + 0.4 * pulse)))
                p.drawRoundedRect(r.adjusted(-i, -i, i, i), rad + i, rad + i)
        border = _lerp_color(qc("border_strong") if self.underMouse() else qc("border"),
                             qc("success", 0.7), k)
        p.setPen(QPen(qc("ring"), 2) if self.hasFocus() else QPen(border, 1))
        p.setBrush(_lerp_color(qc("surface"), qc("success", 0.12), k))
        p.drawRoundedRect(r, rad, rad)

        track = QRectF(r.left() + 9, r.center().y() - 9, 32, 18)
        p.setPen(Qt.NoPen)
        p.setBrush(_lerp_color(qc("surface3"), qc("success"), k))
        p.drawRoundedRect(track, 9, 9)
        d = 12
        x = track.left() + 3 + (track.width() - d - 6) * self._pos
        p.setBrush(QColor(0, 0, 0, 60))
        p.drawEllipse(QRectF(x, track.top() + 3.5, d, d))
        p.setBrush(QColor("#ffffff") if k > 0.5 else qc("fg"))
        p.drawEllipse(QRectF(x, track.top() + 3, d, d))

        p.setFont(self._font())
        p.setPen(_lerp_color(qc("muted"), qc("fg"), max(k, 0.6 if self.underMouse() else 0.0)))
        p.drawText(QRectF(track.right() + 10, r.top(), r.width(), r.height()),
                   Qt.AlignVCenter, self._text)


# ----------------------------------------------------------- command button --
class CommandButton(QAbstractButton):
    """Looks like a search field; opens the command palette."""

    def __init__(self, text="Search or jump to…", shortcut="Ctrl K", parent=None):
        super().__init__(parent)
        self._text, self._shortcut = text, shortcut
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(36)
        self.setMinimumWidth(220)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def sizeHint(self):
        return QSize(320, 36)

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        hot = self.underMouse()
        p.setPen(QPen(qc("ring") if self.hasFocus() else qc("border_strong") if hot else qc("border"), 1))
        p.setBrush(qc("surface2") if hot else qc("surface"))
        p.drawRoundedRect(r, 10, 10)
        p.drawPixmap(12, int(r.center().y() - 8), icons.pixmap("search", tok("muted"), 16))
        f = self.font()
        f.setPixelSize(13)
        p.setFont(f)
        p.setPen(qc("muted"))
        mono = theme.mono_font(11)
        kw = QFontMetrics(mono).horizontalAdvance(self._shortcut) + 14
        text = QFontMetrics(f).elidedText(self._text, Qt.ElideRight, int(r.width() - 52 - kw))
        p.drawText(QRectF(38, r.top(), r.width() - 48 - kw, r.height()), Qt.AlignVCenter, text)
        chip = QRectF(r.right() - kw - 8, r.center().y() - 10, kw, 20)
        p.setPen(QPen(qc("border_strong"), 1))
        p.setBrush(qc("surface2"))
        p.drawRoundedRect(chip, 5, 5)
        p.setFont(mono)
        p.setPen(qc("muted"))
        p.drawText(chip, Qt.AlignCenter, self._shortcut)
