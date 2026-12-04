"""Left sidebar: a filter field, the grouped effect list (folding groups) and
saved presets, with settings and help at the bottom."""
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (QAbstractButton, QHBoxLayout, QLineEdit, QMenu, QScrollArea,
                               QVBoxLayout, QWidget)

from gui import catalog, icons, theme
from gui.widgets.controls import button, icon_label, label, qc
from gui.widgets.tooltip import set_tip

ROW_H = 28


class NavItem(QAbstractButton):
    """One sidebar row: icon and label. A small dot on the right marks what the
    keyboard is showing right now (live or in the background)."""

    def __init__(self, key, text, icon, parent=None):
        super().__init__(parent)
        self.key, self._text, self._icon = key, text, icon
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(ROW_H)
        self.active_dot = False
        self._kbd_focus = False

    def focusInEvent(self, e):
        # ring only for keyboard navigation, not after clicks or programmatic focus
        self._kbd_focus = e.reason() in (Qt.TabFocusReason, Qt.BacktabFocusReason)
        super().focusInEvent(e)

    def focusOutEvent(self, e):
        self._kbd_focus = False
        super().focusOutEvent(e)

    def sizeHint(self):
        return QSize(200, ROW_H)

    def set_text(self, text):
        self._text = text
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0, 1, 0, -1)
        sel = self.isChecked()
        hot = self.underMouse()
        if sel or hot:
            p.setPen(Qt.NoPen)
            p.setBrush(qc("accent_soft") if sel else qc("surface2"))
            p.drawRoundedRect(r, 4, 4)
        if self.hasFocus() and self._kbd_focus:
            p.setPen(QPen(qc("ring"), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 4, 4)
        t = theme.tokens()
        p.drawPixmap(10, int(r.center().y() - 8), icons.pixmap(self._icon, t["fg"] if sel else t["muted"], 16))
        f = theme.app_font(13)
        p.setFont(f)
        p.setPen(qc("fg") if sel or hot else qc("muted"))
        right = 22 if self.active_dot else 8
        text = QFontMetrics(f).elidedText(self._text, Qt.ElideRight, int(r.width() - 34 - right))
        p.drawText(QRectF(34, r.top(), r.width() - 34 - right, r.height()), Qt.AlignVCenter, text)
        if self.active_dot:
            p.setPen(Qt.NoPen)
            p.setBrush(qc("success"))
            p.drawEllipse(QPointF(r.right() - 12, r.center().y()), 3, 3)

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()


class GroupHeader(QAbstractButton):
    """Group title with a disclosure chevron; folds its group away."""

    def __init__(self, text, count=0, parent=None):
        super().__init__(parent)
        self._text, self.count = text, count
        self.setCheckable(True)
        self.setChecked(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(30)

    def set_open(self, open_):
        self.blockSignals(True)
        self.setChecked(open_)
        self.blockSignals(False)
        self.update()

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        r = QRectF(self.rect()).adjusted(0, 6, 0, 0)
        hot = self.underMouse()
        tone = "muted" if hot else "subtle"
        p.drawPixmap(4, int(r.center().y() - 6),
                     icons.pixmap("chevron-down" if self.isChecked() else "chevron-right",
                                  theme.tokens()[tone], 12))
        f = theme.app_font(11)
        f.setWeight(f.Weight.DemiBold)
        p.setFont(f)
        p.setPen(qc(tone))
        p.drawText(r.adjusted(20, 0, 0, 0), Qt.AlignVCenter, self._text)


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
        self.setFixedWidth(232)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 10, 0, 6)
        outer.setSpacing(6)

        sw = QWidget()
        sl = QHBoxLayout(sw)
        sl.setContentsMargins(10, 0, 10, 0)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter effects")
        self.search.setProperty("role", "search")
        self.search.setClearButtonEnabled(True)
        set_tip(self.search, "Filter effects (Ctrl+F)", "Filter the list by name or description.")
        self.search.textChanged.connect(self._filter)
        sl.addWidget(self.search)
        self.search_icon = icon_label("search", "subtle", 14)
        self.search_icon.setParent(self.search)
        self.search_icon.move(8, 6)
        outer.addWidget(sw)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.body = body = QWidget()
        body.setObjectName("SidebarList")
        self.list = QVBoxLayout(body)
        self.list.setContentsMargins(6, 0, 6, 8)
        self.list.setSpacing(0)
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
        self.preset_header = GroupHeader("Saved presets")
        self.preset_header.toggled.connect(lambda open_: self._fold("presets", not open_))
        self.list.addWidget(self.preset_header)
        self.preset_box = QVBoxLayout()
        self.preset_box.setSpacing(0)
        self.list.addLayout(self.preset_box)
        self.preset_empty = label("None yet. Use Save preset in the inspector.", "small", wrap=True)
        self.preset_empty.setContentsMargins(20, 2, 8, 0)
        self.list.addWidget(self.preset_empty)
        self.preset_items = {}
        self.list.addStretch(1)
        self.scroll.setWidget(body)
        outer.addWidget(self.scroll, 1)

        foot = QHBoxLayout()
        foot.setContentsMargins(6, 0, 6, 0)
        foot.setSpacing(2)
        self.settings_btn = button("Settings", icon="sliders", variant="ghost",
                                   tip="Settings (Ctrl+,)",
                                   tip_body="Theme, startup and background behavior.")
        self.settings_btn.setStyleSheet("text-align: left; padding-left: 8px;")
        self.settings_btn.clicked.connect(self.settingsRequested.emit)
        foot.addWidget(self.settings_btn, 1)
        self.help_btn = button(icon="help", variant="ghost", size="icon",
                               tip="Keyboard shortcuts (Ctrl+/)",
                               tip_body="Every shortcut on one sheet.")
        self.help_btn.clicked.connect(self.shortcutsRequested.emit)
        foot.addWidget(self.help_btn)
        outer.addLayout(foot)

    # -- state ---------------------------------------------------------------
    def _all_items(self):
        return {**self.items, **self.preset_items}

    def select(self, key):
        for k, it in self._all_items().items():
            it.setChecked(k == key)

    def mark_active(self, keys):
        for k, it in self._all_items().items():
            on = k in keys
            if it.active_dot != on:
                it.active_dot = on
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
        current = next((k for k, it in self.preset_items.items() if it.isChecked()), None)
        for it in self.preset_items.values():
            it.deleteLater()
        self.preset_items = {}
        for pr in presets:
            mode = catalog.BY_ID.get(pr["mode"])
            if mode is None:
                continue
            key = "preset:" + pr["id"]
            it = NavItem(key, pr["name"], "star")
            it.setChecked(key == current)
            set_tip(it, pr["name"], f"Saved preset of {mode.label}. Right-click for more options.")
            it.clicked.connect(lambda _=False, pid=pr["id"]: self.presetSelected.emit(pid))
            it.setContextMenuPolicy(Qt.CustomContextMenu)
            it.customContextMenuRequested.connect(
                lambda pos, w=it, pid=pr["id"]: self._preset_menu(w, pid, pos))
            self.preset_items[key] = it
            self.preset_box.addWidget(it)
        self.preset_header.count = len(self.preset_items)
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
