"""Command palette and shortcuts sheet: overlays that dim the window and float
a panel near the top.

The palette searches every effect, preset, action, theme and keyboard model
with a forgiving fuzzy match (letters in order, bonus for word starts and
runs), so "eqb" finds Equalizer Bars and "bg" finds Run in background."""
from dataclasses import dataclass, field

from PySide6.QtCore import QEasingCurve, QEvent, QPointF, QRectF, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from gui import icons, theme
from gui.widgets.controls import label, qc, tok

ROW_H, HEAD_H, MAX_ROWS = 44, 30, 9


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

    def __init__(self, parent, width=640):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.panel_width = width
        self._k = 0.0
        self._anim = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=200,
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
        top = int(min(110, self.height() * 0.12) - 12 * (1 - self._k))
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
        c.setAlphaF(0.62 * self._k)
        p.fillRect(self.rect(), c)

    def _paint_panel(self, _ev):
        p = QPainter(self.panel)
        p.setRenderHint(QPainter.Antialiasing)
        p.setOpacity(self._k)
        r = QRectF(self.panel.rect()).adjusted(8, 8, -8, -8)
        for i in range(8, 0, -2):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 10))
            p.drawRoundedRect(r.adjusted(-i, -i + 4, i, i + 4), 16 + i, 16 + i)
        path = QPainterPath()
        path.addRoundedRect(r, 16, 16)
        p.setPen(QPen(qc("border_strong"), 1))
        p.setBrush(qc("surface"))
        p.drawPath(path)
        p.setPen(QPen(qc("accent", 0.5), 1))
        p.drawLine(QPointF(r.left() + 40, r.top() + 0.5), QPointF(r.right() - 40, r.top() + 0.5))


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
        return QSize(560, min(sum(hs), ROW_H * MAX_ROWS) if hs else ROW_H * 2)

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
                hf.setLetterSpacing(hf.SpacingType.AbsoluteSpacing, 0.8)
                p.setFont(hf)
                p.setPen(qc("subtle"))
                p.drawText(r.adjusted(14, 6, 0, 0), Qt.AlignVCenter, item.upper())
                continue
            sel = i == self.current
            if sel:
                p.setPen(Qt.NoPen)
                p.setBrush(qc("surface3"))
                p.drawRoundedRect(r.adjusted(4, 2, -4, -2), 10, 10)
                p.setBrush(qc("accent"))
                p.drawRoundedRect(QRectF(r.left() + 4, r.top() + 12, 3, r.height() - 24), 1.5, 1.5)
            tile = QRectF(r.left() + 16, r.center().y() - 14, 28, 28)
            if item.swatch:
                b, a = item.swatch
                p.setPen(QPen(qc("border_strong"), 1))
                p.setBrush(QColor(b))
                p.drawRoundedRect(tile, 8, 8)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(a))
                p.drawEllipse(tile.center(), 6, 6)
            else:
                p.setPen(QPen(qc("accent", 0.35) if sel else qc("border"), 1))
                p.setBrush(qc("accent", 0.14) if sel else qc("surface2"))
                p.drawRoundedRect(tile, 8, 8)
                p.drawPixmap(int(tile.center().x() - 8), int(tile.center().y() - 8),
                             icons.pixmap(item.icon, t["accent"] if sel else t["muted"], 16))
            right = r.right() - 16
            if item.shortcut:
                mono = theme.mono_font(11)
                p.setFont(mono)
                fm = QFontMetrics(mono)
                for part in reversed(item.shortcut.split("+")):
                    w = fm.horizontalAdvance(part) + 12
                    chip = QRectF(right - w, r.center().y() - 10, w, 20)
                    p.setPen(QPen(qc("border_strong"), 1))
                    p.setBrush(qc("surface2"))
                    p.drawRoundedRect(chip, 5, 5)
                    p.setPen(qc("muted"))
                    p.drawText(chip, Qt.AlignCenter, part)
                    right -= w + 4
                right -= 8
            f = QFont(base)
            f.setPixelSize(13)
            f.setWeight(f.Weight.DemiBold if sel else f.Weight.Medium)
            p.setFont(f)
            p.setPen(qc("fg"))
            text_x = tile.right() + 12
            title_w = QFontMetrics(f).horizontalAdvance(item.title)
            avail = right - text_x
            p.drawText(QRectF(text_x, r.top(), avail, r.height()), Qt.AlignVCenter,
                       QFontMetrics(f).elidedText(item.title, Qt.ElideRight, int(avail)))
            if item.subtitle and title_w + 40 < avail:
                f.setPixelSize(12)
                f.setWeight(f.Weight.Normal)
                p.setFont(f)
                p.setPen(qc("subtle"))
                sx = text_x + title_w + 10
                p.drawText(QRectF(sx, r.top(), avail - title_w - 10, r.height()), Qt.AlignVCenter,
                           QFontMetrics(f).elidedText(item.subtitle, Qt.ElideRight,
                                                      int(avail - title_w - 10)))


class CommandPalette(Overlay):
    def __init__(self, parent, commands, placeholder="Search effects, presets and actions…"):
        super().__init__(parent)
        self.commands = commands
        lay = QVBoxLayout(self.panel)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(10)
        row = QHBoxLayout()
        row.setSpacing(10)
        ic = label("")
        ic.setPixmap(icons.pixmap("search", tok("accent"), 18))
        row.addWidget(ic)
        self.input = QLineEdit()
        self.input.setPlaceholderText(placeholder)
        self.input.setStyleSheet("QLineEdit { border: none; background: transparent; font-size: 16px;"
                                 " min-height: 34px; padding: 0; }")
        row.addWidget(self.input, 1)
        row.addWidget(label("esc", "kbd"), 0, Qt.AlignVCenter)
        lay.addLayout(row)
        sep = QWidget()
        sep.setFixedHeight(1)
        sep.setStyleSheet(f"background: {tok('border')};")
        lay.addWidget(sep)
        self.list = ResultList()
        lay.addWidget(self.list)
        foot = QHBoxLayout()
        foot.setSpacing(6)
        for keys, what in (("↑↓", "move"), ("↵", "run"), ("esc", "close")):
            foot.addWidget(label(keys, "kbd"), 0, Qt.AlignVCenter)
            foot.addWidget(label(what, "small"))
            foot.addSpacing(8)
        foot.addStretch(1)
        self.count = label("", "small")
        foot.addWidget(self.count)
        lay.addLayout(foot)

        self.input.textChanged.connect(self._refresh)
        self.input.installEventFilter(self)
        self.list.activated.connect(self._run)
        self._refresh("")

    def open(self):
        super().open()
        self.input.setFocus()

    def _refresh(self, text):
        found = rank(self.commands, text)
        self.list.set_commands(found, grouped=not text.strip())
        n = len(found)
        self.count.setText(f"{n} result{'s' if n != 1 else ''}")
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
    ("Ctrl+F", "Filter effects"),
    ("Ctrl+,", "Settings"),
    ("F11", "Focus mode"),
    ("Esc", "Leave focus mode"),
    ("↑ ↓", "Next or previous effect"),
    ("Ctrl+/", "This sheet"),
)


class ShortcutSheet(Overlay):
    def __init__(self, parent):
        super().__init__(parent, width=560)
        self.setFocusPolicy(Qt.StrongFocus)
        lay = QVBoxLayout(self.panel)
        lay.setContentsMargins(28, 24, 28, 24)
        lay.setSpacing(16)
        lay.addWidget(label("KEYBOARD SHORTCUTS", "eyebrow"))
        lay.addWidget(label("Work faster", "title"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(10)
        for i, (keys, what) in enumerate(SHORTCUTS):
            cell = QHBoxLayout()
            cell.setSpacing(4)
            for part in keys.split("+"):
                cell.addWidget(label(part, "kbd"), 0, Qt.AlignVCenter)
            cell.addStretch(1)
            holder = QWidget()
            holder.setLayout(cell)
            holder.setFixedWidth(96)
            r, c = i // 2, (i % 2) * 2
            grid.addWidget(holder, r, c)
            grid.addWidget(label(what, "muted"), r, c + 1)
        lay.addLayout(grid)
        lay.addWidget(label("Typing effects take plain key presses in this window, so the "
                            "shortcuts all use Ctrl or a function key.", "small", wrap=True))

    def open(self):
        super().open()
        self.setFocus()
