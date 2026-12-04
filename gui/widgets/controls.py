"""Primitives painted with QPainter so they follow the theme tokens exactly:
Switch, Slider, Segmented, color swatches, status text, banners, toasts,
inspector sections and a few button helpers. Everything is flat: hairline
borders, one accent for state, no glows or gradients."""
from PySide6.QtCore import (QEasingCurve, QPointF, QPropertyAnimation, QRectF, QSize, Qt, QTimer,
                            QVariantAnimation, Signal)
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (QAbstractButton, QColorDialog, QFrame, QGraphicsOpacityEffect,
                               QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QSizePolicy, QVBoxLayout, QWidget)

from gui import icons, theme
from gui.widgets.tooltip import set_tip


def tok(name):
    return theme.tokens()[name]


def qc(name, alpha=None):
    return theme.qcolor(name, alpha)


def _font(px, weight=None):
    f = theme.app_font(px)
    if weight is not None:
        f.setWeight(weight)
    return f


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
        b.setIconSize(QSize(16, 16))
    if size == "icon":
        b.setFixedSize(26, 26)
    if tip:
        set_tip(b, tip, tip_body)
    return b


def _refresh_icon(b):
    name = b.property("icon_name")
    if not name:
        return
    variant = b.property("variant")
    if variant == "primary":
        color = tok("accent_fg")
    elif variant == "danger":
        color = tok("danger")
    elif variant in ("ghost", "glass") and not b.text():
        color = tok("muted")
    else:
        color = tok("fg")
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


def _lerp_color(a, b, k):
    return QColor(int(a.red() + (b.red() - a.red()) * k),
                  int(a.green() + (b.green() - a.green()) * k),
                  int(a.blue() + (b.blue() - a.blue()) * k),
                  int(a.alpha() + (b.alpha() - a.alpha()) * k))


# ------------------------------------------------------------------- switch --
class Switch(QAbstractButton):
    """Small toggle. Emits toggled(bool) like any checkable button."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self._pos = 0.0
        self._anim = QVariantAnimation(self, duration=120, easingCurve=QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._set_pos)
        self.toggled.connect(self._animate)

    def sizeHint(self):
        return QSize(32, 18)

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
        r = QRectF(0.5, (self.height() - 16) / 2 + 0.5, 29, 15)
        k = self._pos
        if self.hasFocus():
            p.setPen(QPen(qc("ring"), 1.5))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r.adjusted(-1.5, -1.5, 1.5, 1.5), 9, 9)
        on = self.isChecked()
        p.setPen(QPen(qc("accent") if on else qc("border_strong"), 1))
        p.setBrush(_lerp_color(qc("surface3"), qc("accent"), k))
        if not self.isEnabled():
            p.setOpacity(0.5)
        p.drawRoundedRect(r, 7.5, 7.5)
        d = 11
        x = r.left() + 2 + (r.width() - d - 4) * k
        p.setPen(Qt.NoPen)
        p.setBrush(_lerp_color(qc("muted"), qc("accent_fg"), k))
        p.drawEllipse(QRectF(x, r.top() + 2, d, d))


# ------------------------------------------------------------------- slider --
class Slider(QWidget):
    """Thin track with an accent range and a tick at the default value. Emits
    valueChanged continuously while dragging and resetRequested on double-click."""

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
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setMouseTracking(True)
        self.setFixedHeight(20)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def sizeHint(self):
        return QSize(180, 20)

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

    def _track(self):
        return QRectF(6, self.height() / 2 - 1.5, self.width() - 12, 3)

    def _frac_of(self, v):
        return 0.0 if self.hi == self.lo else (v - self.lo) / (self.hi - self.lo)

    def _from_x(self, x):
        tr = self._track()
        f = min(1.0, max(0.0, (x - tr.left()) / tr.width()))
        self.setValue(self.lo + f * (self.hi - self.lo), emit=True)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag = True
            self._from_x(e.position().x())
            self.update()

    def mouseMoveEvent(self, e):
        if self._drag:
            self._from_x(e.position().x())

    def mouseReleaseEvent(self, e):
        self._drag = False
        self.update()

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
        p.drawRoundedRect(tr, 1.5, 1.5)
        if self.default is not None and self.lo <= self.default <= self.hi:
            dx = round(tr.left() + tr.width() * self._frac_of(self.default)) + 0.5
            p.setPen(QPen(qc("subtle"), 1))
            p.drawLine(QPointF(dx, tr.top() - 3), QPointF(dx, tr.bottom() + 3))
            p.setPen(Qt.NoPen)
        x = tr.left() + tr.width() * self._frac_of(self._v)
        p.setBrush(qc("accent"))
        p.drawRoundedRect(QRectF(tr.left(), tr.top(), max(0.0, x - tr.left()), tr.height()), 1.5, 1.5)
        c = QPointF(x, tr.center().y())
        if self.hasFocus():
            p.setPen(QPen(qc("ring"), 1.5))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(c, 8.5, 8.5)
        hot = self._hover or self._drag
        p.setPen(QPen(qc("accent") if hot else qc("border_strong"), 1))
        p.setBrush(qc("fg"))
        p.drawEllipse(c, 6, 6)


# ---------------------------------------------------------------- segmented --
class Segmented(QWidget):
    """Single choice laid out as joined buttons. items: [(value, label)]."""

    valueChanged = Signal(object)

    def __init__(self, items, value=None, parent=None):
        super().__init__(parent)
        self.items = list(items)
        self._v = value if value is not None else self.items[0][0]
        self._hover = -1
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(26)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def _metrics(self):
        return QFontMetrics(_font(12))

    def sizeHint(self):
        fm = self._metrics()
        return QSize(sum(fm.horizontalAdvance(lbl) + 18 for _, lbl in self.items) + 2, 26)

    def minimumSizeHint(self):
        return self.sizeHint()

    def value(self):
        return self._v

    def setValue(self, v):
        self._v = v
        self.update()

    def _values(self):
        return [v for v, _ in self.items]

    def _rects(self):
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        fm = self._metrics()
        widths = [fm.horizontalAdvance(lbl) + 18 for _, lbl in self.items]
        extra = max(0.0, r.width() - sum(widths)) / len(widths)
        x, out = r.left(), []
        for w in widths:
            out.append(QRectF(x, r.top(), w + extra, r.height()))
            x += w + extra
        return out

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
            self._v = v
            self.update()
            self.valueChanged.emit(v)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        outer = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(qc("ring") if self.hasFocus() else qc("border"), 1))
        p.setBrush(qc("canvas"))
        p.drawRoundedRect(outer, 5, 5)
        rects = self._rects()
        p.setFont(_font(12))
        for i, (rr, (v, lbl)) in enumerate(zip(rects, self.items)):
            sel = v == self._v
            if sel or i == self._hover:
                p.setPen(QPen(qc("border_strong"), 1) if sel else Qt.NoPen)
                p.setBrush(qc("surface3") if sel else qc("surface"))
                p.drawRoundedRect(rr.adjusted(1.5, 1.5, -1.5, -1.5), 3.5, 3.5)
            p.setPen(qc("fg") if sel else qc("muted"))
            p.drawText(rr, Qt.AlignCenter, lbl)


# ------------------------------------------------------------------- colors --
PRESET_COLORS = (
    "ffffff", "ff4242", "f97316", "f0ec57", "84cc16", "22c55e", "10b981", "06b6d4",
    "009bde", "3b82f6", "6366f1", "7c3aed", "a855f7", "ec4899", "f43f5e", "eab308",
)


def _paint_chip(p, r, hx, outline):
    p.setPen(QPen(outline, 1))
    p.setBrush(QColor("#" + hx))
    p.drawRoundedRect(r, 3, 3)


class ColorPopover(QFrame):
    """Popup with preset chips, a hex field and the full color dialog."""

    picked = Signal(str)

    def __init__(self, anchor, value):
        super().__init__(anchor.window(), Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.value = value
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)
        grid = QGridLayout()
        grid.setSpacing(4)
        for i, hx in enumerate(PRESET_COLORS):
            chip = ChipButton(hx, size=20)
            chip.setCheckable(True)
            chip.setChecked(hx == value)
            set_tip(chip, f"#{hx}")
            chip.clicked.connect(lambda _=False, h=hx: self._choose(h, close=True))
            grid.addWidget(chip, i // 8, i % 8)
        lay.addLayout(grid)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.hex = QLineEdit("#" + value)
        self.hex.setMaxLength(7)
        self.hex.setFixedWidth(90)
        self.hex.setFont(theme.mono_font(12))
        set_tip(self.hex, "Hex color", "Type a color like #ff8800 and press Enter.")
        self.hex.returnPressed.connect(self._from_hex)
        row.addWidget(self.hex)
        more = button("Custom…", size="sm", tip="Custom color", tip_body="Open the full color picker.")
        more.clicked.connect(self._dialog)
        row.addWidget(more, 1)
        lay.addLayout(row)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(qc("border_strong"), 1))
        p.setBrush(qc("surface"))
        p.drawRoundedRect(r, 6, 6)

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
        pos.setY(pos.y() + 4)
        self.move(pos)
        self.show()


class ChipButton(QAbstractButton):
    """A small square color chip; checked chips get an outline."""

    def __init__(self, hx, size=18, parent=None):
        super().__init__(parent)
        self.hx = hx
        self.setFixedSize(size, size)
        self.setCursor(Qt.PointingHandCursor)

    def set_color(self, hx):
        self.hx = hx
        self.update()

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if self.isChecked():
            p.setPen(QPen(qc("fg"), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r, 4, 4)
            _paint_chip(p, r.adjusted(2.5, 2.5, -2.5, -2.5), self.hx, QColor(0, 0, 0, 60))
            return
        _paint_chip(p, r.adjusted(1, 1, -1, -1), self.hx, qc("muted") if self.underMouse() else qc("border"))


class ColorSwatch(QPushButton):
    """Chip with its hex value (or just the chip when compact); opens the
    ColorPopover. Emits colorChanged(hex)."""

    colorChanged = Signal(str)

    def __init__(self, value, compact=False, parent=None):
        super().__init__(parent)
        self._v = value
        self.compact = compact
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(26)
        if compact:
            self.setFixedWidth(26)
            self.setStyleSheet("background: transparent; border: none;")
        self.clicked.connect(self._open)

    def sizeHint(self):
        if self.compact:
            return QSize(26, 26)
        text_w = QFontMetrics(theme.mono_font(12)).horizontalAdvance("#" + self._v)
        return QSize(6 + 14 + 8 + text_w + 10, 26)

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
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            r = QRectF(self.rect()).adjusted(2.5, 2.5, -2.5, -2.5)
            hot = self.underMouse() or self.isDown() or self.hasFocus()
            _paint_chip(p, r, self._v, qc("fg") if hot else qc("border_strong"))
            return
        super().paintEvent(ev)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        h = self.height()
        chip = QRectF(6.5, (h - 14) / 2 + 0.5, 13, 13)
        _paint_chip(p, chip, self._v, qc("border_strong"))
        p.setFont(theme.mono_font(12))
        p.setPen(qc("fg"))
        p.drawText(QRectF(chip.right() + 8, 0, self.width(), h), Qt.AlignVCenter, "#" + self._v)

    def enterEvent(self, e):
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.update()
        super().leaveEvent(e)


# ------------------------------------------------------------------- status --
class Badge(QWidget):
    """A colored dot and a line of text, for device and runtime status.
    kind: success | warning | danger | muted | accent."""

    def __init__(self, text="", kind="muted", parent=None):
        super().__init__(parent)
        self._text, self._kind = text, kind
        self.setFixedHeight(22)

    def set(self, text, kind, pulse=False):
        self._text, self._kind = text, kind
        self.updateGeometry()
        self.update()

    def text(self):
        return self._text

    def sizeHint(self):
        return QSize(QFontMetrics(_font(12)).horizontalAdvance(self._text) + 16, 22)

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        dot = {"success": "success", "warning": "warning", "danger": "danger",
               "accent": "accent"}.get(self._kind, "subtle")
        p.setPen(Qt.NoPen)
        p.setBrush(qc(dot))
        p.drawEllipse(QPointF(4, self.height() / 2), 3, 3)
        p.setFont(_font(12))
        p.setPen(qc("muted"))
        p.drawText(QRectF(14, 0, self.width() - 14, self.height()), Qt.AlignVCenter, self._text)


# ------------------------------------------------------------------- banner --
class Banner(QFrame):
    """Inline notice with an icon, text, optional action buttons and a close X.
    kind: info | warning | danger."""

    dismissed = Signal()

    def __init__(self, kind, title, text, actions=(), parent=None):
        super().__init__(parent)
        self.kind = kind
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 9, 8, 9)
        lay.setSpacing(10)
        ic = {"info": "info", "warning": "alert", "danger": "alert"}[kind]
        self._color = {"info": "info", "warning": "warning", "danger": "danger"}[kind]
        lay.addWidget(icon_label(ic, self._color, 16), 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(1)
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
        close.clicked.connect(self._close)
        lay.addWidget(close, 0, Qt.AlignTop)

    def _close(self):
        self.hide()
        self.dismissed.emit()
        self.deleteLater()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(qc(self._color, 0.35), 1))
        p.setBrush(qc(self._color, 0.07))
        p.drawRoundedRect(r, 5, 5)


# -------------------------------------------------------------------- toast --
class Toast(QFrame):
    """A short notification near the bottom-right corner."""

    def __init__(self, host, text, kind, ms):
        super().__init__(host)
        self.kind = kind
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 9, 14, 9)
        lay.setSpacing(9)
        ic = {"success": "check", "danger": "alert", "warning": "alert"}.get(kind, "info")
        color = {"success": "success", "danger": "danger", "warning": "warning"}.get(kind, "muted")
        lay.addWidget(icon_label(ic, color, 16), 0, Qt.AlignTop)
        lbl = label(text, wrap=True)
        lbl.setMaximumWidth(340)
        lay.addWidget(lbl)
        self.opacity = QGraphicsOpacityEffect(self)
        self.opacity.setOpacity(0.0)
        self.setGraphicsEffect(self.opacity)
        self.fade = QPropertyAnimation(self.opacity, b"opacity", self)
        self.fade.setDuration(150)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(qc("border_strong"), 1))
        p.setBrush(qc("surface2"))
        p.drawRoundedRect(r, 6, 6)


class ToastHost(QWidget):
    """Transparent overlay that stacks toasts in the bottom-right corner of its
    parent and lets clicks through everywhere else."""

    def __init__(self, parent, bottom=16):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.toasts = []
        self.bottom = bottom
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
        y = self.height() - self.bottom
        for t in reversed(self.toasts):
            t.adjustSize()
            y -= t.height()
            t.move(self.width() - t.width() - 16, y)
            y -= 8


# ------------------------------------------------------------------ sections --
class Card(QFrame):
    """Bordered panel with an optional title row, used in dialogs."""

    def __init__(self, title=None, icon=None, collapsible=False, collapsed=False, parent=None):
        super().__init__(parent)
        self.setProperty("role", "card")
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(16, 14, 16, 16)
        self.outer.setSpacing(12)
        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(14)
        self.collapsible = False
        if title:
            self.title = label(title, "h2")
            self.outer.addWidget(self.title)
        self.outer.addWidget(self.body)


class Section(QWidget):
    """An inspector section: a hairline, a small heading and the rows. Folding
    sections collapse when the heading is clicked."""

    toggled = Signal(bool)

    def __init__(self, title, collapsible=False, collapsed=False, parent=None):
        super().__init__(parent)
        self.collapsible = collapsible
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(separator())
        self.head = QWidget()
        self.head.setFixedHeight(34)
        hl = QHBoxLayout(self.head)
        hl.setContentsMargins(14, 0, 10, 0)
        hl.setSpacing(4)
        self.title = label(title, "section")
        hl.addWidget(self.title)
        hl.addStretch(1)
        self.chev = None
        if collapsible:
            self.head.setCursor(Qt.PointingHandCursor)
            self.chev = icon_label("chevron-right" if collapsed else "chevron-down", "subtle", 14)
            hl.addWidget(self.chev)
            set_tip(self.head, f"Show or hide {title.lower()} settings")
        outer.addWidget(self.head)
        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(14, 0, 14, 14)
        self.body_layout.setSpacing(12)
        outer.addWidget(self.body)
        self.body.setVisible(not (collapsible and collapsed))

    def toggle(self):
        open_ = not self.body.isVisible()
        self.body.setVisible(open_)
        self.chev.setPixmap(icons.pixmap("chevron-down" if open_ else "chevron-right", tok("subtle"), 14))
        self.toggled.emit(open_)

    def mousePressEvent(self, e):
        if self.collapsible and e.position().y() < self.head.geometry().bottom():
            self.toggle()
        super().mousePressEvent(e)


# ------------------------------------------------------------- live toggle --
class LiveToggle(QAbstractButton):
    """The "Live" button: when on, the physical board mirrors the preview.
    A dot shows the state; the button reads as pressed while live."""

    def __init__(self, text="Live", parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self._text = text

    def sizeHint(self):
        return QSize(QFontMetrics(_font(13, QFont.Medium)).horizontalAdvance(self._text) + 34, 26)

    def minimumSizeHint(self):
        return self.sizeHint()

    def set_text(self, text):
        if text != self._text:
            self._text = text
            self.updateGeometry()
            self.update()

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on = self.isChecked()
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        r.setHeight(26)
        r.moveTop((self.height() - 26) / 2 + 0.5)
        hot = self.underMouse()
        if self.hasFocus():
            edge = qc("ring")
        elif on:
            edge = qc("success", 0.55)
        else:
            edge = qc("border_strong") if hot else qc("border")
        p.setPen(QPen(edge, 1))
        p.setBrush(qc("success", 0.12) if on else (qc("surface2") if hot else qc("surface")))
        p.drawRoundedRect(r, 5, 5)
        p.setPen(Qt.NoPen if on else QPen(qc("subtle"), 1.2))
        p.setBrush(qc("success") if on else Qt.NoBrush)
        p.drawEllipse(QPointF(r.left() + 14, r.center().y()), 3.5, 3.5)
        p.setFont(_font(13, QFont.Medium))
        p.setPen(qc("fg"))
        p.drawText(r.adjusted(25, 0, 0, 0), Qt.AlignVCenter, self._text)


# ----------------------------------------------------------- command button --
class CommandButton(QAbstractButton):
    """Looks like a search field; opens the command palette."""

    def __init__(self, text="Search", shortcut="Ctrl K", parent=None):
        super().__init__(parent)
        self._text, self._shortcut = text, shortcut
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(26)
        self.setMinimumWidth(160)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def sizeHint(self):
        return QSize(280, 26)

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
        p.setBrush(qc("canvas"))
        p.drawRoundedRect(r, 5, 5)
        p.drawPixmap(8, int(r.center().y() - 7), icons.pixmap("search", tok("subtle"), 14))
        f = _font(13)
        mono = theme.mono_font(11)
        kw = QFontMetrics(mono).horizontalAdvance(self._shortcut) + 10
        p.setFont(f)
        p.setPen(qc("subtle"))
        text = QFontMetrics(f).elidedText(self._text, Qt.ElideRight, int(r.width() - 40 - kw))
        p.drawText(QRectF(28, r.top(), r.width() - 36 - kw, r.height()), Qt.AlignVCenter, text)
        chip = QRectF(r.right() - kw - 4, r.center().y() - 8, kw, 16)
        p.setPen(QPen(qc("border_strong"), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(chip, 3, 3)
        p.setFont(mono)
        p.setPen(qc("muted"))
        p.drawText(chip, Qt.AlignCenter, self._shortcut)
