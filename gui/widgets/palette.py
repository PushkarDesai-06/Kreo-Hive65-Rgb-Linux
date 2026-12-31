"""Command palette and shortcuts sheet: overlays that dim the window slightly
and float a panel near the top.

The palette searches every effect, preset, action, theme and keyboard model
with a forgiving fuzzy match (letters in order, bonus for word starts and
runs), so "eqb" finds Equalizer Bars and "bg" finds Run in background."""
from dataclasses import dataclass, field

from PySide6.QtCore import QEasingCurve, QEvent, QRectF, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from gui import icons, theme
from gui.widgets.controls import label, qc, tok

ROW_H, HEAD_H, MAX_ROWS = 30, 26, 12


@dataclass
class Command:
    title: str
    group: str
    run: object
    icon: str = "zap"
    subtitle: str = ""
    shortcut: str = ""
    keywords: str = ""
    swatch: tuple = field(default=())   # (base, accent) draws a theme chip instead of an icon


def fuzzy(query, text):
    """Score how well query matches text as an in-order subsequence, or None."""
    q, t = query.lower(), text.lower()
    if not q:
        return 0
    if q in t:
        return 200 - t.index(q) + (60 if t.startswith(q) else 0)
    score, ti, run, prev = 0, 0, 0, -2
    for ch in q:
        ti = t.find(ch, ti)
        if ti < 0:
            return None
        run = run + 1 if ti == prev + 1 else 0
        score += 8 + run * 6 + (12 if ti == 0 or t[ti - 1] in " -/:·" else 0)
        prev = ti
        ti += 1
    return score - len(t) * 0.2


def rank(commands, query):
    query = query.strip()
    if not query:
        return list(commands)
    scored = []
    for i, c in enumerate(commands):
        best = fuzzy(query, c.title)
        for extra, weight in ((c.keywords, 0.7), (c.subtitle, 0.5), (c.group, 0.4)):
            s = fuzzy(query, extra) if extra else None
            if s is not None:
                best = max(best if best is not None else -1e9, s * weight)
        if best is not None:
            scored.append((-best, i, c))
    return [c for _s, _i, c in sorted(scored, key=lambda x: (x[0], x[1]))]


class Overlay(QWidget):
    """Dims its parent and hosts a floating panel; click outside or Esc closes."""

    closed = Signal()

    def __init__(self, parent, width=580):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.panel_width = width
        self._k = 0.0
        self._anim = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=90,
                                       easingCurve=QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._step)
        self.panel = QWidget(self)
        self.panel.paintEvent = self._paint_panel
        parent.installEventFilter(self)
        self.setGeometry(parent.rect())

    def open(self):
        self._place()
        self.show()
        self.raise_()
        self._anim.start()

    def _step(self, k):
        self._k = k
        self._place()
        self.update()

    def _place(self):
        self.panel.adjustSize()
        w = min(self.panel_width, self.width() - 40)
        h = self.panel.sizeHint().height()
        top = int(min(96, self.height() * 0.1))
        self.panel.setGeometry((self.width() - w) // 2, top, w, h)

    def eventFilter(self, obj, ev):
        if obj is self.parent() and ev.type() == QEvent.Resize:
            self.setGeometry(obj.rect())
            self._place()
        return False

    def mousePressEvent(self, e):
        if not self.panel.geometry().contains(e.position().toPoint()):
            self.dismiss()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.dismiss()
        else:
            super().keyPressEvent(e)

    def dismiss(self):
        self.parent().removeEventFilter(self)
        self.closed.emit()
        self.close()

    def paintEvent(self, _ev):
        p = QPainter(self)
        c = QColor(tok("bg"))
        c.setAlphaF(0.45 * self._k)
        p.fillRect(self.rect(), c)

    def _paint_panel(self, _ev):
        p = QPainter(self.panel)
        p.setRenderHint(QPainter.Antialiasing)
        p.setOpacity(self._k)
        r = QRectF(self.panel.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(qc("border_strong"), 1))
        p.setBrush(qc("surface"))
        p.drawRoundedRect(r, 8, 8)


class ResultList(QWidget):
    """Rows of commands under group headings, with a scrolling window."""

    activated = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.rows = []      # ("head", text) | ("cmd", Command)
        self.current = -1
        self.offset = 0

    def set_commands(self, commands, grouped):
        self.rows = []
        last = None
        for c in commands:
            if grouped and c.group != last:
                self.rows.append(("head", c.group))
                last = c.group
            self.rows.append(("cmd", c))
        self.offset = 0
        self.current = next((i for i, r in enumerate(self.rows) if r[0] == "cmd"), -1)
        self.updateGeometry()
        self.update()

    def _heights(self):
        return [HEAD_H if kind == "head" else ROW_H for kind, _ in self.rows]

    def sizeHint(self):
        hs = self._heights()
        return QSize(540, min(sum(hs), ROW_H * MAX_ROWS) if hs else ROW_H * 2)

    def _tops(self):
        y, out = 0, []
        for h in self._heights():
            out.append(y)
            y += h
        return out

    def move(self, step):
        cmds = [i for i, r in enumerate(self.rows) if r[0] == "cmd"]
        if not cmds:
            return
        pos = cmds.index(self.current) if self.current in cmds else 0
        self.current = cmds[max(0, min(len(cmds) - 1, pos + step))]
        self._ensure_visible()
        self.update()

    def _ensure_visible(self):
        tops, hs = self._tops(), self._heights()
        top, h = tops[self.current], hs[self.current]
        if self.current > 0 and self.rows[self.current - 1][0] == "head":
            top -= HEAD_H
        if top < self.offset:
            self.offset = top
        elif top + h + (HEAD_H if top != tops[self.current] else 0) > self.offset + self.height():
            self.offset = tops[self.current] + h - self.height()

    def _index_at(self, y):
        y += self.offset
        for i, (t, h) in enumerate(zip(self._tops(), self._heights())):
            if t <= y < t + h:
                return i
        return -1

    def wheelEvent(self, e):
        total = sum(self._heights())
        self.offset = max(0, min(total - self.height(), self.offset - e.angleDelta().y() // 2))
        self.update()

    def mouseMoveEvent(self, e):
        i = self._index_at(e.position().y())
        if i >= 0 and self.rows[i][0] == "cmd" and i != self.current:
            self.current = i
            self.update()

    def mousePressEvent(self, e):
        i = self._index_at(e.position().y())
        if i >= 0 and self.rows[i][0] == "cmd":
            self.activated.emit(self.rows[i][1])

    def current_command(self):
        if 0 <= self.current < len(self.rows) and self.rows[self.current][0] == "cmd":
            return self.rows[self.current][1]
        return None

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        t = theme.tokens()
        if not self.rows:
            p.setPen(qc("muted"))
            p.drawText(self.rect(), Qt.AlignCenter, "Nothing matches. Try fewer letters.")
            return
        base = self.font()
        for i, ((kind, item), top, h) in enumerate(zip(self.rows, self._tops(), self._heights())):
            y = top - self.offset
            if y + h < 0 or y > self.height():
                continue
            r = QRectF(0, y, self.width(), h)
            if kind == "head":
                hf = QFont(base)
                hf.setPixelSize(11)
                hf.setWeight(hf.Weight.DemiBold)
                p.setFont(hf)
                p.setPen(qc("subtle"))
                p.drawText(r.adjusted(12, 4, 0, 0), Qt.AlignVCenter, item)
                continue
            sel = i == self.current
            if sel:
                p.setPen(Qt.NoPen)
                p.setBrush(qc("accent_soft"))
                p.drawRoundedRect(r.adjusted(4, 1, -4, -1), 4, 4)
            icon_c = QRectF(r.left() + 12, r.center().y() - 8, 16, 16)
            if item.swatch:
                b, a = item.swatch
                p.setPen(QPen(qc("border_strong"), 1))
                p.setBrush(QColor(b))
                p.drawRoundedRect(icon_c.adjusted(0.5, 0.5, -0.5, -0.5), 3, 3)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(a))
                p.drawRect(icon_c.adjusted(5, 5, -5, -5))
            else:
                p.drawPixmap(int(icon_c.left()), int(icon_c.top()),
                             icons.pixmap(item.icon, t["fg"] if sel else t["muted"], 16))
            right = r.right() - 14
            if item.shortcut:
                mono = theme.mono_font(11)
                p.setFont(mono)
                w = QFontMetrics(mono).horizontalAdvance(item.shortcut)
                p.setPen(qc("subtle"))
                p.drawText(QRectF(right - w, r.top(), w, r.height()), Qt.AlignVCenter, item.shortcut)
                right -= w + 14
            f = QFont(base)
            f.setPixelSize(13)
            p.setFont(f)
            p.setPen(qc("fg"))
            text_x = icon_c.right() + 10
            title_w = QFontMetrics(f).horizontalAdvance(item.title)
            avail = right - text_x
            p.drawText(QRectF(text_x, r.top(), avail, r.height()), Qt.AlignVCenter,
                       QFontMetrics(f).elidedText(item.title, Qt.ElideRight, int(avail)))
            if item.subtitle and title_w + 40 < avail:
                f.setPixelSize(12)
                p.setFont(f)
                p.setPen(qc("subtle"))
                sx = text_x + title_w + 8
                p.drawText(QRectF(sx, r.top(), avail - title_w - 8, r.height()), Qt.AlignVCenter,
                           QFontMetrics(f).elidedText(item.subtitle, Qt.ElideRight,
                                                      int(avail - title_w - 8)))


class CommandPalette(Overlay):
    def __init__(self, parent, commands, placeholder="Search effects, presets and actions"):
        super().__init__(parent)
        self.commands = commands
        lay = QVBoxLayout(self.panel)
        lay.setContentsMargins(0, 0, 0, 6)
        lay.setSpacing(0)
        row = QHBoxLayout()
        row.setContentsMargins(14, 0, 14, 0)
        row.setSpacing(8)
        ic = label("")
        ic.setPixmap(icons.pixmap("search", tok("subtle"), 16))
        row.addWidget(ic)
        self.input = QLineEdit()
        self.input.setPlaceholderText(placeholder)
        self.input.setStyleSheet("QLineEdit { border: none; background: transparent; font-size: 14px;"
                                 " min-height: 42px; padding: 0; }")
        row.addWidget(self.input, 1)
        lay.addLayout(row)
        sep = QWidget()
        sep.setFixedHeight(1)
        sep.setStyleSheet(f"background: {tok('border')};")
        lay.addWidget(sep)
        lay.addSpacing(4)
        self.list = ResultList()
        lay.addWidget(self.list)

        self.input.textChanged.connect(self._refresh)
        self.input.installEventFilter(self)
        self.list.activated.connect(self._run)
        self._refresh("")

    def open(self):
        super().open()
        self.input.setFocus()

    def _refresh(self, text):
        self.list.set_commands(rank(self.commands, text), grouped=not text.strip())
        self._place()

    def _run(self, cmd):
        self.dismiss()
        cmd.run()

    def eventFilter(self, obj, ev):
        if obj is self.input and ev.type() == QEvent.KeyPress:
            k = ev.key()
            if k in (Qt.Key_Down, Qt.Key_Tab):
                self.list.move(1)
                return True
            if k in (Qt.Key_Up, Qt.Key_Backtab):
                self.list.move(-1)
                return True
            if k == Qt.Key_PageDown:
                self.list.move(6)
                return True
            if k == Qt.Key_PageUp:
                self.list.move(-6)
                return True
            if k in (Qt.Key_Return, Qt.Key_Enter):
                cmd = self.list.current_command()
                if cmd is not None:
                    self._run(cmd)
                return True
            if k == Qt.Key_Escape:
                self.dismiss()
                return True
        return super().eventFilter(obj, ev)


SHORTCUTS = (
    ("Ctrl+K", "Command palette"),
    ("Ctrl+L", "Live on keyboard"),
    ("Ctrl+B", "Run in background"),
    ("Ctrl+S", "Save as preset"),
    ("Ctrl+Z", "Undo painting keys"),
    ("Ctrl+F", "Filter effects"),
    ("Ctrl+,", "Settings"),
    ("F11", "Focus mode"),
    ("Esc", "Leave focus mode"),
    ("↑ ↓", "Next or previous effect"),
    ("Ctrl+/", "This sheet"),
)


class ShortcutSheet(Overlay):
    def __init__(self, parent):
        super().__init__(parent, width=440)
        self.setFocusPolicy(Qt.StrongFocus)
        lay = QVBoxLayout(self.panel)
        lay.setContentsMargins(18, 14, 18, 16)
        lay.setSpacing(10)
        lay.addWidget(label("Keyboard shortcuts", "title"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(7)
        for i, (keys, what) in enumerate(SHORTCUTS):
            grid.addWidget(label(what), i, 0)
            k = label(keys, "value")
            k.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            grid.addWidget(k, i, 1)
        grid.setColumnStretch(0, 1)
        lay.addLayout(grid)
        lay.addWidget(label("Typing effects take plain key presses in this window, so "
                            "shortcuts use Ctrl or a function key.", "small", wrap=True))

    def open(self):
        super().open()
        self.setFocus()
