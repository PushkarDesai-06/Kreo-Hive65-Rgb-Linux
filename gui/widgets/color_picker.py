"""The color picker popover that opens from every color swatch.

A saturation/brightness field and a hue strip, a before/after chip, exact
Hex and R G B fields, the preset swatches and the colors used recently. It
previews live while you drag (throttled, so the engine and the theme are
not flooded), Esc puts the original color back, and clicking outside keeps
the new one."""
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIntValidator, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from gui.widgets.controls import PRESET_COLORS, ChipButton, label, qc, separator
from gui.widgets.tooltip import set_tip

FIELD_W, FIELD_H = 236, 150
RECENT_MAX = 8
PREVIEW_MS = 33
RECENT = []   # hex strings, most recent first, for this session


def _hex(c):
    return c.name()[1:]


def _remember(hx):
    if hx in RECENT:
        RECENT.remove(hx)
    RECENT.insert(0, hx)
    del RECENT[RECENT_MAX:]


def _handle(p, center, fill):
    p.setPen(QPen(QColor(0, 0, 0, 120), 1))
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(center, 7.5, 7.5)
    p.setPen(QPen(QColor(255, 255, 255), 2))
    p.setBrush(fill)
    p.drawEllipse(center, 6, 6)


class SatValField(QWidget):
    """Saturation left to right, brightness bottom to top, for one hue."""

    changed = Signal(float, float)   # saturation, value

    def __init__(self, parent=None):
        super().__init__(parent)
        self.hue, self.sat, self.val = 0.0, 1.0, 1.0
        self.setFixedSize(FIELD_W, FIELD_H)
        self.setCursor(Qt.CrossCursor)
        self.setFocusPolicy(Qt.StrongFocus)

    def set_hsv(self, h, s, v):
        self.hue, self.sat, self.val = h, s, v
        self.update()

    def _inner(self):
        return QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)

    def _pick(self, pos):
        r = self._inner()
        self.sat = min(1.0, max(0.0, (pos.x() - r.left()) / r.width()))
        self.val = min(1.0, max(0.0, 1 - (pos.y() - r.top()) / r.height()))
        self.update()
        self.changed.emit(self.sat, self.val)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._pick(e.position())

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            self._pick(e.position())

    def keyPressEvent(self, e):
        step = 0.1 if e.modifiers() & Qt.ShiftModifier else 0.01
        ds = {Qt.Key_Left: -step, Qt.Key_Right: step}.get(e.key(), 0.0)
        dv = {Qt.Key_Down: -step, Qt.Key_Up: step}.get(e.key(), 0.0)
        if not ds and not dv:
            super().keyPressEvent(e)
            return
        self.sat = min(1.0, max(0.0, self.sat + ds))
        self.val = min(1.0, max(0.0, self.val + dv))
        self.update()
        self.changed.emit(self.sat, self.val)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self._inner()
        shape = QPainterPath()
        shape.addRoundedRect(r, 4, 4)
        p.setClipPath(shape)
        p.fillRect(r, QColor.fromHsvF(self.hue, 1.0, 1.0))
        white = QLinearGradient(r.topLeft(), r.topRight())
        white.setColorAt(0, QColor(255, 255, 255))
        white.setColorAt(1, QColor(255, 255, 255, 0))
        p.fillRect(r, white)
        black = QLinearGradient(r.topLeft(), r.bottomLeft())
        black.setColorAt(0, QColor(0, 0, 0, 0))
        black.setColorAt(1, QColor(0, 0, 0))
        p.fillRect(r, black)
        p.setClipping(False)
        p.setPen(QPen(qc("ring") if self.hasFocus() else qc("border_strong"), 1))
        p.setBrush(Qt.NoBrush)
        p.drawPath(shape)
        center = QPointF(r.left() + r.width() * self.sat, r.top() + r.height() * (1 - self.val))
        _handle(p, center, QColor.fromHsvF(self.hue, self.sat, self.val))


class HueStrip(QWidget):
    changed = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.hue = 0.0
        self.setFixedHeight(16)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)

    def sizeHint(self):
        return QSize(200, 16)

    def set_hue(self, h):
        self.hue = h
        self.update()

    def _track(self):
        return QRectF(self.rect()).adjusted(7, 3.5, -7, -3.5)

    def _pick(self, x):
        tr = self._track()
        self.hue = min(1.0, max(0.0, (x - tr.left()) / tr.width()))
        self.update()
        self.changed.emit(self.hue)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._pick(e.position().x())

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            self._pick(e.position().x())

    def keyPressEvent(self, e):
        step = 10 / 360 if e.modifiers() & Qt.ShiftModifier else 1 / 360
        d = {Qt.Key_Left: -step, Qt.Key_Right: step, Qt.Key_Down: -step, Qt.Key_Up: step}.get(e.key())
        if d is None:
            super().keyPressEvent(e)
            return
        self.hue = min(1.0, max(0.0, self.hue + d))
        self.update()
        self.changed.emit(self.hue)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        tr = self._track()
        g = QLinearGradient(tr.topLeft(), tr.topRight())
        for i in range(7):
            g.setColorAt(i / 6, QColor.fromHsvF(min(i / 6, 0.9999), 1.0, 1.0))
        p.setPen(QPen(qc("ring") if self.hasFocus() else qc("border_strong"), 1))
        p.setBrush(g)
        p.drawRoundedRect(tr, tr.height() / 2, tr.height() / 2)
        c = QPointF(tr.left() + tr.width() * self.hue, tr.center().y())
        _handle(p, c, QColor.fromHsvF(min(self.hue, 0.9999), 1.0, 1.0))


class BeforeAfter(QWidget):
    """The original color on the left, the new one on the right; click the
    left half to go back to the original."""

    revert = Signal()

    def __init__(self, before, parent=None):
        super().__init__(parent)
        self.before, self.after = QColor(before), QColor(before)
        self.setFixedSize(40, 24)
        self.setCursor(Qt.PointingHandCursor)
        set_tip(self, "Before and after", "Left: the color you started with (click it to go "
                "back). Right: the new color.")

    def set_after(self, c):
        self.after = QColor(c)
        self.update()

    def mousePressEvent(self, e):
        if e.position().x() < self.width() / 2:
            self.revert.emit()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        shape = QPainterPath()
        shape.addRoundedRect(r, 4, 4)
        p.setClipPath(shape)
        p.fillRect(QRectF(r.left(), r.top(), r.width() / 2, r.height()), self.before)
        p.fillRect(QRectF(r.center().x(), r.top(), r.width() / 2, r.height()), self.after)
        p.setClipping(False)
        p.setPen(QPen(qc("border_strong"), 1))
        p.setBrush(Qt.NoBrush)
        p.drawPath(shape)


class ColorPopover(QFrame):
    """The picker. Emits picked(hex) while you edit; the last emission is the
    chosen color."""

    picked = Signal(str)

    def __init__(self, anchor, value):
        super().__init__(anchor.window(), Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.start = value
        self.value = value
        self._sent = value
        start = QColor("#" + value)
        h, s, v = start.hsvHueF(), start.hsvSaturationF(), start.valueF()
        self.hue = max(0.0, h)
        self._throttle = QTimer(self, singleShot=True, interval=PREVIEW_MS, timeout=self._emit)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(10)
        self.setFixedWidth(FIELD_W + 20)
        self.field = SatValField()
        self.field.set_hsv(self.hue, s, v)
        set_tip(self.field, "Saturation and brightness", "Drag to pick. Arrow keys nudge it, "
                "Shift for bigger steps.")
        lay.addWidget(self.field)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.compare = BeforeAfter(start)
        row.addWidget(self.compare)
        self.hue_strip = HueStrip()
        self.hue_strip.set_hue(self.hue)
        set_tip(self.hue_strip, "Hue", "Drag along the rainbow. Arrow keys nudge it.")
        row.addWidget(self.hue_strip, 1)
        lay.addLayout(row)

        fields = QGridLayout()
        fields.setHorizontalSpacing(4)
        fields.setVerticalSpacing(2)
        self.hex = QLineEdit()
        self.hex.setMaxLength(7)
        set_tip(self.hex, "Hex", "Type a color like #ff8800 or ff8800 and press Enter.")
        self.hex.editingFinished.connect(self._from_hex)
        fields.addWidget(self.hex, 0, 0)
        fields.addWidget(self._caption("Hex"), 1, 0)
        self.rgb = []
        for i, name in enumerate("RGB"):
            e = QLineEdit()
            e.setValidator(QIntValidator(0, 255, e))
            e.setFixedWidth(40)
            e.setStyleSheet("padding: 0 2px;")
            e.setAlignment(Qt.AlignCenter)
            set_tip(e, {"R": "Red", "G": "Green", "B": "Blue"}[name], "0 to 255.")
            e.editingFinished.connect(self._from_rgb)
            fields.addWidget(e, 0, i + 1)
            fields.addWidget(self._caption(name), 1, i + 1)
            self.rgb.append(e)
        fields.setColumnStretch(0, 1)
        lay.addLayout(fields)

        lay.addWidget(separator())
        lay.addLayout(self._chips(PRESET_COLORS))
        if RECENT:
            lay.addWidget(label("Recent", "small"))
            lay.addLayout(self._chips(RECENT))

        self.field.changed.connect(self._from_field)
        self.hue_strip.changed.connect(self._from_hue)
        self.compare.revert.connect(lambda: self._set(self.start, sync_hsv=True))
        self._show_values(start)

    def _caption(self, text):
        c = label(text, "small")
        c.setAlignment(Qt.AlignCenter)
        return c

    def _chips(self, colors):
        grid = QGridLayout()
        grid.setSpacing(4)
        grid.setContentsMargins(0, 0, 0, 0)
        self._chip_rows = getattr(self, "_chip_rows", [])
        for i, hx in enumerate(colors):
            chip = ChipButton(hx, size=26)
            chip.setCheckable(True)
            chip.setChecked(hx == self.value)
            set_tip(chip, f"#{hx}")
            chip.clicked.connect(lambda _=False, h=hx: self._choose_chip(h))
            grid.addWidget(chip, i // 8, i % 8)
            self._chip_rows.append(chip)
        grid.setColumnStretch(8, 1)
        return grid

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(qc("border_strong"), 1))
        p.setBrush(qc("surface"))
        p.drawRoundedRect(r, 8, 8)

    # -- edits ------------------------------------------------------------------
    def _from_field(self, s, v):
        self._set(_hex(QColor.fromHsvF(self.hue, s, v)))

    def _from_hue(self, h):
        self.hue = h
        self.field.set_hsv(h, self.field.sat, self.field.val)
        self._set(_hex(QColor.fromHsvF(min(h, 0.9999), self.field.sat, self.field.val)))

    def _from_hex(self):
        s = self.hex.text().strip().lstrip("#").lower()
        if len(s) == 3:
            s = "".join(ch * 2 for ch in s)
        if len(s) == 6 and all(ch in "0123456789abcdef" for ch in s):
            self._set(s, sync_hsv=True)
        else:
            self._show_values(QColor("#" + self.value))

    def _from_rgb(self):
        try:
            r, g, b = (max(0, min(255, int(e.text() or 0))) for e in self.rgb)
        except ValueError:
            self._show_values(QColor("#" + self.value))
            return
        self._set("%02x%02x%02x" % (r, g, b), sync_hsv=True)

    def _choose_chip(self, hx):
        self._set(hx, sync_hsv=True)
        self.close()

    def _set(self, hx, sync_hsv=False):
        self.value = hx
        c = QColor("#" + hx)
        if sync_hsv:
            if c.hsvHueF() >= 0:
                self.hue = c.hsvHueF()
            self.hue_strip.set_hue(self.hue)
            self.field.set_hsv(self.hue, c.hsvSaturationF(), c.valueF())
        self._show_values(c)
        if not self._throttle.isActive():
            self._throttle.start()

    def _show_values(self, c):
        self.compare.set_after(c)
        if not self.hex.hasFocus():
            self.hex.setText("#" + _hex(c))
        for e, v in zip(self.rgb, (c.red(), c.green(), c.blue())):
            if not e.hasFocus():
                e.setText(str(v))
        for chip in getattr(self, "_chip_rows", []):
            chip.setChecked(chip.hx == _hex(c))

    def _emit(self):
        if self.value != self._sent:
            self._sent = self.value
            self.picked.emit(self.value)

    # -- closing ------------------------------------------------------------------
    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self._throttle.stop()
            if self._sent != self.start:
                self.picked.emit(self.start)
            self._sent = self.start
            self.value = self.start
            self.close()
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.close()
        else:
            super().keyPressEvent(e)

    def closeEvent(self, e):
        self._throttle.stop()
        self._emit()
        if self.value != self.start:
            _remember(self.value)
        super().closeEvent(e)

    def popup_below(self, anchor):
        self.adjustSize()
        screen = anchor.screen().availableGeometry()
        below = anchor.mapToGlobal(anchor.rect().bottomLeft())
        x = min(max(screen.left() + 4, below.x()), screen.right() - self.width() - 4)
        y = below.y() + 4
        if y + self.height() > screen.bottom() - 4:
            y = anchor.mapToGlobal(anchor.rect().topLeft()).y() - self.height() - 4
        self.move(x, max(screen.top() + 4, y))
        self.show()
        self.field.setFocus()
