"""Left sidebar: a logo lit by the live frame, search, the grouped effect list
(collapsible, with a selection pill that slides between rows), saved presets
and a "Now playing" dock for whatever is driving the keyboard."""
import math
import time

from PySide6.QtCore import (QEasingCurve, QPointF, QRectF, QSize, Qt, QTimer, QVariantAnimation,
                            Signal)
from PySide6.QtGui import QColor, QConicalGradient, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractButton, QHBoxLayout, QLineEdit, QMenu, QScrollArea,
                               QVBoxLayout, QWidget)

from gui import catalog, icons, theme
from gui.widgets.controls import _refresh_icon, button, icon_label, label, qc
from gui.widgets.tooltip import set_tip


def paint_bars(p, rect, color, phase, count=3):
    """A tiny bouncing equalizer: the sign that something is playing."""
    w = rect.width() / (count * 1.8 - 0.8)
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    for i in range(count):
        k = 0.5 + 0.5 * math.sin(phase * (2.1 + i * 0.9) + i * 1.7)
        h = rect.height() * (0.3 + 0.7 * k)
        x = rect.left() + i * w * 1.8
        p.drawRoundedRect(QRectF(x, rect.bottom() - h, w, h), w / 2, w / 2)


class NavItem(QAbstractButton):
    """One sidebar row: icon, label, and a bouncing equalizer when it is what
    the keyboard is showing right now (live or in the background). The
    selection pill itself is painted by the list, so it can slide."""

    def __init__(self, key, text, icon, parent=None):
        super().__init__(parent)
        self.key, self._text, self._icon = key, text, icon
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(34)
        self.active_dot = False
        self.phase = 0.0
        self._kbd_focus = False

    def focusInEvent(self, e):
        # ring only for keyboard navigation, not after clicks or programmatic focus
        self._kbd_focus = e.reason() in (Qt.TabFocusReason, Qt.BacktabFocusReason)
        super().focusInEvent(e)

    def focusOutEvent(self, e):
        self._kbd_focus = False
        super().focusOutEvent(e)

    def sizeHint(self):
        return QSize(200, 34)

    def set_text(self, text):
        self._text = text
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0, 1, 0, -1)
        sel = self.isChecked()
        if not sel and self.underMouse():
            p.setPen(Qt.NoPen)
            p.setBrush(qc("surface2"))
            p.drawRoundedRect(r, 8, 8)
        if self.hasFocus() and self._kbd_focus:
            p.setPen(qc("ring"))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)
        t = theme.tokens()
        pm = icons.pixmap(self._icon, t["accent"] if sel else t["muted"], 16)
        p.drawPixmap(13, int(r.center().y() - 8), pm)
        f = self.font()
        f.setPixelSize(13)
        f.setWeight(f.Weight.DemiBold if sel else f.Weight.Medium)
        p.setFont(f)
        p.setPen(qc("fg") if sel or self.underMouse() else qc("muted"))
        right = 30 if self.active_dot else 10
        text = QFontMetrics(f).elidedText(self._text, Qt.ElideRight, int(r.width() - 40 - right))
        p.drawText(QRectF(40, r.top(), r.width() - 40 - right, r.height()), Qt.AlignVCenter, text)
        if self.active_dot:
            c = r.center()
            paint_bars(p, QRectF(r.right() - 22, c.y() - 6, 11, 12), qc("success"), self.phase)

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()


class GroupHeader(QAbstractButton):
    """Section title that folds its group away, with a count of its effects."""

    def __init__(self, text, count, parent=None):
        super().__init__(parent)
        self._text, self.count = text.upper(), count
        self.setCheckable(True)
        self.setChecked(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(36)
        self._turn = 1.0
        self._anim = QVariantAnimation(self, duration=180, easingCurve=QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._set_turn)
        self.toggled.connect(self._animate)

    def _set_turn(self, v):
        self._turn = v
        self.update()

    def _animate(self, open_):
        self._anim.stop()
        self._anim.setStartValue(self._turn)
        self._anim.setEndValue(1.0 if open_ else 0.0)
        self._anim.start()

    def set_open(self, open_):
        self.blockSignals(True)
        self.setChecked(open_)
        self.blockSignals(False)
        self._turn = 1.0 if open_ else 0.0
        self.update()

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        f = self.font()
        f.setPixelSize(11)
        f.setWeight(f.Weight.DemiBold)
        f.setLetterSpacing(f.SpacingType.AbsoluteSpacing, 0.7)
        p.setFont(f)
        hot = self.underMouse()
        p.setPen(qc("muted") if hot else qc("subtle"))
        text_r = QRectF(12, r.top() + 10, r.width() - 60, r.height() - 12)
        p.drawText(text_r, Qt.AlignVCenter, self._text)
        tw = QFontMetrics(f).horizontalAdvance(self._text)
        chip = QRectF(12 + tw + 8, text_r.center().y() - 8, 22, 16)
        p.setPen(Qt.NoPen)
        p.setBrush(qc("surface2"))
        p.drawRoundedRect(chip, 8, 8)
        f.setPixelSize(10)
        f.setLetterSpacing(f.SpacingType.AbsoluteSpacing, 0)
        p.setFont(f)
        p.setPen(qc("subtle"))
        p.drawText(chip, Qt.AlignCenter, str(self.count))
        if hot or self._turn < 1.0:
            c = QPointF(r.right() - 16, text_r.center().y())
            p.save()
            p.translate(c)
            p.rotate(-90 * (1 - self._turn))
            p.drawPixmap(-6, -6, icons.pixmap("chevron-down", theme.tokens()["muted"], 12))
            p.restore()


class SidebarList(QWidget):
    """The scrolling list body. It paints the selection pill under its rows so
    the pill can glide from one row to the next."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("SidebarList")
        self.selected = None
        self._pill = None
        self._anim = QVariantAnimation(self, duration=260, easingCurve=QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._set_pill)

    def _set_pill(self, r):
        self._pill = r
        self.update()

    def _target(self):
        it = self.selected
        if it is None or not it.isVisible():
            return None
        return QRectF(it.geometry()).adjusted(0, 1, 0, -1)

    def select(self, item):
        start = self._pill if self._anim.state() == QVariantAnimation.Running else self._target()
        self.selected = item
        end = self._target()
        self._anim.stop()
        if start is not None and end is not None and start != end and self.isVisible():
            self._anim.setStartValue(start)
            self._anim.setEndValue(end)
            self._anim.start()
        self.update()

    def paintEvent(self, _ev):
        r = self._pill if self._anim.state() == QVariantAnimation.Running else self._target()
        if r is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(qc("border"), 1))
        p.setBrush(qc("surface3"))
        p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)
        p.setPen(Qt.NoPen)
        p.setBrush(qc("accent"))
        p.drawRoundedRect(QRectF(r.left() + 1, r.top() + 9, 3, r.height() - 18), 1.5, 1.5)


class LiveLogo(QWidget):
    """The app mark: a tiny keyboard whose six keys glow with the live frame."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(34, 34)
        self.zones = []

    def set_zones(self, zones):
        self.zones = zones
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(qc("accent", 0.6), 1))
        p.setBrush(qc("accent"))
        p.drawRoundedRect(r, 9, 9)
        lit = [c for c in self.zones if max(c) > 30]
        keys = QRectF(r.left() + 6, r.top() + 9, r.width() - 12, r.height() - 18)
        kw, kh = (keys.width() - 4) / 3, (keys.height() - 2) / 2
        dark = QColor(theme.tokens()["accent_fg"])
        for i in range(6):
            col, row = i % 3, i // 3
            kr = QRectF(keys.left() + col * (kw + 2), keys.top() + row * (kh + 2), kw, kh)
            if lit and i < len(self.zones):
                c = QColor(*self.zones[i])
                if max(self.zones[i]) <= 30:
                    c = QColor(dark)
                    c.setAlpha(150)
            else:
                c = QColor(dark)
            p.setBrush(c)
            p.setPen(QPen(QColor(0, 0, 0, 60), 0.8) if lit else Qt.NoPen)
            p.drawRoundedRect(kr, 1.6, 1.6)


class NowPlaying(QWidget):
    """Dock card for whatever drives the keyboard right now, with its stop
    button. A light runs around its border while it is showing."""

    actionClicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(70)
        self._phase = 0.0
        self._kind = "background"
        self._spin = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=4200,
                                       loopCount=-1)
        self._spin.valueChanged.connect(self._tick)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(52, 10, 10, 10)
        lay.setSpacing(8)
        col = QVBoxLayout()
        col.setSpacing(1)
        self.eyebrow = label("", "eyebrow")
        col.addWidget(self.eyebrow)
        self.name = label("")
        self.name.setStyleSheet("font-weight: 600;")
        col.addWidget(self.name)
        self.sub = label("", "small")
        col.addWidget(self.sub)
        lay.addLayout(col, 1)
        self.action = button(icon="stop", variant="danger", size="icon", tip="Stop lighting",
                             tip_body="Stop the effect that is running in the background.")
        self.action.setFixedSize(32, 32)
        self.action.clicked.connect(self.actionClicked)
        lay.addWidget(self.action, 0, Qt.AlignVCenter)
        self.hide()

    def _tick(self, v):
        self._phase = v
        self.update()

    def show_state(self, kind, eyebrow, name, sub, action_icon, action_variant, tip_title, tip_body):
        self._kind = kind
        self.eyebrow.setText(eyebrow)
        self.name.setText(QFontMetrics(self.name.font()).elidedText(name, Qt.ElideRight, 140))
        self.sub.setText(sub)
        self.action.setProperty("icon_name", action_icon)
        self.action.setProperty("variant", action_variant)
        _refresh_icon(self.action)
        self.action.style().unpolish(self.action)
        self.action.style().polish(self.action)
        set_tip(self.action, tip_title, tip_body)
        if not self.isVisible():
            self.show()
        if self._spin.state() != QVariantAnimation.Running:
            self._spin.start()

    def clear(self):
        self._spin.stop()
        self.hide()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        tone = "success" if self._kind == "live" else "accent"
        ring = QConicalGradient(r.center(), -360 * self._phase)
        ring.setColorAt(0.0, qc(tone, 0.95))
        ring.setColorAt(0.18, qc("accent2", 0.35))
        ring.setColorAt(0.5, qc("border"))
        ring.setColorAt(0.82, qc("accent2", 0.35))
        ring.setColorAt(1.0, qc(tone, 0.95))
        path = QPainterPath()
        path.addRoundedRect(r, 12, 12)
        p.setPen(QPen(ring, 1.5))
        p.setBrush(qc("surface"))
        p.drawPath(path)
        glow = qc(tone, 0.07)
        p.setPen(Qt.NoPen)
        p.setBrush(glow)
        p.drawPath(path)
        tile = QRectF(r.left() + 10, r.center().y() - 16, 32, 32)
        p.setBrush(qc(tone, 0.16))
        p.drawRoundedRect(tile, 9, 9)
        paint_bars(p, tile.adjusted(9, 9, -9, -9), qc(tone), time.monotonic() * 3.2, 4)


class Sidebar(QWidget):
    modeSelected = Signal(str)
    presetSelected = Signal(str)
    presetAction = Signal(str, str)   # action, preset id
    settingsRequested = Signal()
    shortcutsRequested = Signal()
    groupsChanged = Signal(list)      # ids of folded groups

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setFixedWidth(264)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 14, 12, 12)
        outer.setSpacing(10)

        brand = QHBoxLayout()
        brand.setSpacing(11)
        self.logo = LiveLogo()
        set_tip(self.logo, "Keyboard Studio", "The little keyboard shows the colors of the "
                "preview as it plays.")
        brand.addWidget(self.logo)
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(label("Keyboard Studio", "brand"))
        col.addWidget(label("RGB lighting", "small"))
        brand.addLayout(col)
        brand.addStretch(1)
        outer.addLayout(brand)

        sw = QWidget()
        sl = QHBoxLayout(sw)
        sl.setContentsMargins(0, 4, 0, 0)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter effects")
        self.search.setProperty("role", "search")
        self.search.setClearButtonEnabled(True)
        set_tip(self.search, "Filter effects (Ctrl+F)", "Filter the list by name or description.")
        self.search.textChanged.connect(self._filter)
        sl.addWidget(self.search)
        self.search_icon = icon_label("search", "subtle", 15)
        self.search_icon.setParent(self.search)
        self.search_icon.move(10, 9)
        outer.addWidget(sw)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.body = body = SidebarList()
        self.list = QVBoxLayout(body)
        self.list.setContentsMargins(0, 0, 4, 0)
        self.list.setSpacing(1)
        self.items = {}
        self.headers = {}
        self.folded = set()
        for gid, gname in catalog.GROUPS:
            modes = [m for m in catalog.MODES if m.group == gid]
            h = GroupHeader(gname, len(modes))
            set_tip(h, gname, "Click to fold or unfold this group.")
            h.toggled.connect(lambda open_, g=gid: self._fold(g, not open_))
            self.headers[gid] = h
            self.list.addWidget(h)
            for m in modes:
                it = NavItem(m.id, m.label, m.icon)
                set_tip(it, m.label, m.description)
                it.clicked.connect(lambda _=False, mid=m.id: self.modeSelected.emit(mid))
                self.items[m.id] = it
                self.list.addWidget(it)
        self.preset_header = GroupHeader("Saved presets", 0)
        self.preset_header.toggled.connect(lambda open_: self._fold("presets", not open_))
        self.list.addWidget(self.preset_header)
        self.preset_box = QVBoxLayout()
        self.preset_box.setSpacing(1)
        self.list.addLayout(self.preset_box)
        self.preset_empty = label("Save your favorite settings with “Save preset”.", "small", wrap=True)
        self.preset_empty.setContentsMargins(12, 0, 10, 0)
        self.list.addWidget(self.preset_empty)
        self.preset_items = {}
        self.list.addStretch(1)
        self.scroll.setWidget(body)
        outer.addWidget(self.scroll, 1)

        self.now_playing = NowPlaying()
        outer.addWidget(self.now_playing)

        foot = QHBoxLayout()
        foot.setSpacing(4)
        self.settings_btn = button("Settings", icon="sliders", variant="ghost",
                                   tip="Settings (Ctrl+,)",
                                   tip_body="Theme, startup and background behavior.")
        self.settings_btn.setStyleSheet("text-align: left; padding-left: 10px;")
        self.settings_btn.clicked.connect(self.settingsRequested.emit)
        foot.addWidget(self.settings_btn, 1)
        self.help_btn = button(icon="help", variant="ghost", size="icon",
                               tip="Keyboard shortcuts (?)",
                               tip_body="Every shortcut on one sheet.")
        self.help_btn.clicked.connect(self.shortcutsRequested.emit)
        foot.addWidget(self.help_btn)
        outer.addLayout(foot)

        self._eq_timer = QTimer(self, interval=50, timeout=self._bounce)

    # -- state ---------------------------------------------------------------
    def _all_items(self):
        return {**self.items, **self.preset_items}

    def select(self, key):
        chosen = None
        for k, it in self._all_items().items():
            it.setChecked(k == key)
            if k == key:
                chosen = it
        self.body.select(chosen)

    def mark_active(self, keys):
        for k, it in self._all_items().items():
            on = k in keys
            if it.active_dot != on:
                it.active_dot = on
                it.update()
        if keys:
            self._eq_timer.start()
        else:
            self._eq_timer.stop()

    def _bounce(self):
        now = time.monotonic() * 3.2
        for it in self._all_items().values():
            if it.active_dot:
                it.phase = now
                it.update()

    def set_folded(self, groups):
        self.folded = set(groups)
        for gid, h in self.headers.items():
            h.set_open(gid not in self.folded)
        self.preset_header.set_open("presets" not in self.folded)
        self._filter(self.search.text())

    def _fold(self, gid, folded):
        if folded:
            self.folded.add(gid)
        else:
            self.folded.discard(gid)
        self._filter(self.search.text())
        self.groupsChanged.emit(sorted(self.folded))

    def set_presets(self, presets):
        for it in self.preset_items.values():
            it.deleteLater()
        self.preset_items = {}
        for pr in presets:
            mode = catalog.BY_ID.get(pr["mode"])
            if mode is None:
                continue
            key = "preset:" + pr["id"]
            it = NavItem(key, pr["name"], "star")
            set_tip(it, pr["name"], f"Saved preset of {mode.label}. Right-click for more options.")
            it.clicked.connect(lambda _=False, pid=pr["id"]: self.presetSelected.emit(pid))
            it.setContextMenuPolicy(Qt.CustomContextMenu)
            it.customContextMenuRequested.connect(
                lambda pos, w=it, pid=pr["id"]: self._preset_menu(w, pid, pos))
            self.preset_items[key] = it
            self.preset_box.addWidget(it)
        self.preset_header.count = len(self.preset_items)
        self.preset_header.update()
        self._filter(self.search.text())

    def _preset_menu(self, w, pid, pos):
        t = theme.tokens()
        m = QMenu(self)
        for action, text, ic in (("apply", "Apply", "play"), ("background", "Run in background", "rocket"),
                                 ("export", "Export toggle script…", "download"),
                                 (None, None, None),
                                 ("rename", "Rename…", "pencil"), ("duplicate", "Duplicate", "copy"),
                                 (None, None, None), ("delete", "Delete", "trash")):
            if action is None:
                m.addSeparator()
                continue
            a = m.addAction(icons.icon(ic, t["danger"] if action == "delete" else t["fg"]), text)
            a.triggered.connect(lambda _=False, act=action: self.presetAction.emit(act, pid))
        m.exec(w.mapToGlobal(pos))

    def _filter(self, text):
        q = text.strip().lower()
        for gid, _ in catalog.GROUPS:
            any_vis = False
            for m in catalog.MODES:
                if m.group != gid:
                    continue
                match = not q or q in m.label.lower() or q in m.description.lower()
                self.items[m.id].setVisible(match and (bool(q) or gid not in self.folded))
                any_vis |= match
            self.headers[gid].setVisible(any_vis)
        pvis = False
        for it in self.preset_items.values():
            match = not q or q in it._text.lower()
            it.setVisible(match and (bool(q) or "presets" not in self.folded))
            pvis |= match
        self.preset_header.setVisible(pvis or not q)
        self.preset_empty.setVisible(not self.preset_items and not q and "presets" not in self.folded)
        QTimer.singleShot(0, self.body.update)

    def keyPressEvent(self, e):
        items = self._all_items()
        keys = [k for k, it in items.items() if it.isVisible()]
        cur = next((k for k in keys if items[k].isChecked()), None)
        if e.key() in (Qt.Key_Down, Qt.Key_Up) and keys:
            i = keys.index(cur) if cur in keys else -1
            i = min(len(keys) - 1, i + 1) if e.key() == Qt.Key_Down else max(0, i - 1)
            k = keys[i]
            if k.startswith("preset:"):
                self.presetSelected.emit(k[7:])
            else:
                self.modeSelected.emit(k)
            items[k].setFocus()
        else:
            super().keyPressEvent(e)
