"""The inspector body for the selected effect, built from its param schema:
sliders, switches, segmented choices, color pickers and device selects,
grouped into sections. Emits the full value dict on every change so the
preview updates live."""
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QDoubleValidator, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QComboBox, QGridLayout, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from color import COLORFUL_PALETTE
from gui import legends, sources, theme
from gui.widgets.controls import (PRESET_COLORS, ChipButton, ColorSwatch, Section, Segmented,
                                  Slider, Switch, button, label, qc)
from gui.widgets.tooltip import set_tip

GROUPS = ("Appearance", "Motion", "Audio", "Typing", "Capture", "Advanced")
CHIPS_PER_ROW = 8

PALETTE_HEX = ["%02x%02x%02x" % c for c in COLORFUL_PALETTE]
EXTRA_HEX = ["22c55e", "ec4899", "f97316", "ffffff"]  # offered when adding a color
MIN_COLORS, MAX_COLORS = 2, 6


def _fmt(prm, v):
    if v is None:
        return ""
    if prm.kind == "int":
        return str(int(v))
    d = prm.decimals if prm.decimals is not None else 2
    return f"{v:.{d}f}"


class GradientBar(QWidget):
    """A strip showing how a list of colors blends, so a palette reads at a glance."""

    def __init__(self, colors, parent=None):
        super().__init__(parent)
        self.colors = colors
        self.setFixedHeight(10)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        g = QLinearGradient(r.left(), 0, r.right(), 0)
        n = max(1, len(self.colors) - 1)
        for i, hx in enumerate(self.colors):
            g.setColorAt(i / n, QColor("#" + hx))
        p.setPen(QPen(qc("border_strong"), 1))
        p.setBrush(g)
        p.drawRoundedRect(r, 2, 2)


class ParamPanel(QWidget):
    changed = Signal(dict)
    fillRequested = Signal(object)   # key names to paint; None = every unpainted key
    undoRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.mode = None
        self.values = {}
        self.board_keys = frozenset()
        self._cards = []
        self._adv_open = False
        self._labels = {}
        self._resets = {}
        self._bars = {}
        self.stack = QVBoxLayout(self)
        self.stack.setContentsMargins(0, 0, 0, 0)
        self.stack.setSpacing(0)
        self.stack.setAlignment(Qt.AlignTop)

    # -- public -------------------------------------------------------------
    def set_mode(self, mode, values):
        self.mode = mode
        self.values = dict(values)
        self._rebuild()

    def set_values(self, values):
        self.values = dict(values)
        self._rebuild()

    def set_board(self, names):
        """The keys the current keyboard has, for the quick fill buttons."""
        self.board_keys = frozenset(names)
        if self.mode is not None:
            self._rebuild()

    def sync_keys(self, keys):
        """Follow keys painted on the preview, without rebuilding the panel."""
        self.values["keys"] = keys
        self._mark_modified("keys", keys)

    # -- building -------------------------------------------------------------
    def _deps(self):
        return {d for p in self.mode.spec.params for d in p.show_if}

    def _rebuild(self):
        for c in self._cards:
            if c.collapsible:
                self._adv_open = c.body.isVisible()
            c.setParent(None)
            c.deleteLater()
        self._cards = []
        self._labels = {}
        self._resets = {}
        self._bars = {}
        params = self.mode.user_params(self.values)
        if not params:
            sec = Section("Settings")
            sec.body_layout.addWidget(label("This effect has nothing to adjust.", "muted", wrap=True))
            self._cards.append(sec)
        for gname in GROUPS:
            group = [p for p in params if p.group == gname]
            if not group:
                continue
            adv = gname == "Advanced"
            sec = Section(gname, collapsible=adv, collapsed=adv and not self._adv_open)
            for prm in group:
                sec.body_layout.addWidget(self._row(prm))
            self._cards.append(sec)
        for sec in self._cards:
            self.stack.addWidget(sec)

    def _hint(self, prm):
        if prm.flags:
            return f"Command line: {prm.flags[0]}"
        return None

    def _row(self, prm):
        w = QWidget()
        v = self.values.get(prm.name)
        modified = v != prm.default
        set_tip(w, prm.label, prm.tooltip, self._hint(prm))
        if prm.kind in ("float", "int"):
            return self._slider_row(w, prm, v, modified)
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(4)
        head.addWidget(self._label(prm, modified))
        head.addWidget(self._reset_btn(prm, modified))
        head.addStretch(1)
        lay.addLayout(head)
        if prm.kind == "bool":
            sw = Switch()
            sw.setChecked(bool(v))
            set_tip(sw, prm.label, prm.tooltip, self._hint(prm))
            sw.toggled.connect(lambda on, n=prm.name: self._set(n, on))
            head.addWidget(sw)
        elif prm.kind == "color":
            sw = ColorSwatch(v or prm.default)
            set_tip(sw, prm.label, prm.tooltip, self._hint(prm))
            sw.colorChanged.connect(lambda hx, n=prm.name: self._set(n, hx))
            head.addWidget(sw)
            lay.addLayout(self._quick_colors(prm, sw, v or prm.default))
        elif prm.kind == "colors":
            lay.addLayout(self._colors(prm, v))
            bar = self._bars[prm.name] = GradientBar(self._color_list(prm, v))
            lay.addWidget(bar)
        elif prm.kind == "keys":
            lay.addLayout(self._key_tools(prm))
        elif prm.kind == "choice":
            items = list(zip(prm.choices, prm.labels or [str(c) for c in prm.choices]))
            if len(items) <= 4:
                seg = Segmented(items, v)
                set_tip(seg, prm.label, prm.tooltip, self._hint(prm))
                seg.valueChanged.connect(lambda val, n=prm.name: self._set(n, val))
                lay.addWidget(seg)
            else:
                lay.addWidget(self._combo(prm, items, v))
        elif prm.kind == "text":
            items = [(None, prm.auto_label)]
            if prm.source:
                items += sources.choices(prm.source)
            if v is not None and v not in [i[0] for i in items]:
                items.append((v, v))
            lay.addWidget(self._combo(prm, items, v))
        return w

    def _style_label(self, lbl, modified):
        lbl.setStyleSheet(f"color: {theme.tokens()['fg' if modified else 'muted']};")

    def _label(self, prm, modified):
        lbl = label(prm.label)
        self._style_label(lbl, modified)
        set_tip(lbl, prm.label, prm.tooltip, self._hint(prm))
        self._labels[prm.name] = (lbl, prm)
        return lbl

    def _reset_btn(self, prm, modified):
        b = button(icon="reset", variant="ghost", size="icon", tip=f"Reset {prm.label.lower()}",
                   tip_body="Put this setting back to its default.")
        b.setFixedSize(20, 20)
        b.setIconSize(b.iconSize() * 0.75)
        b.setVisible(modified)
        b.clicked.connect(lambda _=False, n=prm.name, d=prm.default: self._set(n, d, rebuild=True))
        self._resets[prm.name] = b
        return b

    def _combo(self, prm, items, v):
        cb = QComboBox()
        cb.setCursor(Qt.PointingHandCursor)
        for val, text in items:
            cb.addItem(text, val)
        idx = next((i for i, (val, _t) in enumerate(items) if val == v), 0)
        cb.setCurrentIndex(idx)
        set_tip(cb, prm.label, prm.tooltip, self._hint(prm))
        cb.currentIndexChanged.connect(lambda i, n=prm.name, c=cb: self._set(n, c.itemData(i)))
        return cb

    def _slider_row(self, w, prm, v, modified):
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        head = QHBoxLayout()
        head.setSpacing(4)
        head.addWidget(self._label(prm, modified))
        head.addWidget(self._reset_btn(prm, modified))
        head.addStretch(1)
        edit = QLineEdit(_fmt(prm, v))
        edit.setProperty("role", "value")
        edit.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        edit.setFixedWidth(58)
        edit.setValidator(QDoubleValidator(prm.min, prm.max, prm.decimals or 0))
        set_tip(edit, prm.label, "Type an exact value and press Enter.", self._hint(prm))
        head.addWidget(edit)
        if prm.unit:
            head.addWidget(label(prm.unit, "small"))
        lay.addLayout(head)
        step = prm.step or (1 if prm.kind == "int" else (prm.max - prm.min) / 100)
        sl = Slider(prm.min, prm.max, step, v if v is not None else prm.min, default=prm.default)
        set_tip(sl, prm.label, prm.tooltip + " Double-click to reset.", self._hint(prm))
        lay.addWidget(sl)

        def from_slider(val, n=prm.name):
            val = int(round(val)) if prm.kind == "int" else val
            edit.setText(_fmt(prm, val))
            self._set(n, val)

        def from_edit(n=prm.name):
            try:
                val = float(edit.text())
            except ValueError:
                edit.setText(_fmt(prm, self.values.get(n)))
                return
            val = max(prm.min, min(prm.max, val))
            val = int(round(val)) if prm.kind == "int" else val
            sl.setValue(val)
            edit.setText(_fmt(prm, val))
            self._set(n, val)

        def reset(n=prm.name):
            sl.setValue(prm.default)
            edit.setText(_fmt(prm, prm.default))
            self._set(n, prm.default)

        sl.valueChanged.connect(from_slider)
        sl.resetRequested.connect(reset)
        edit.editingFinished.connect(from_edit)
        return w

    def _quick_colors(self, prm, swatch, current):
        """One-click chips under a single color, for the common picks."""
        row = QGridLayout()
        row.setSpacing(4)
        chips = []
        for i, hx in enumerate(PRESET_COLORS):
            chip = ChipButton(hx, size=18)
            chip.setCheckable(True)
            chip.setChecked(hx == (current or "").lower())
            set_tip(chip, f"#{hx}", f"Use this for {prm.label.lower()}.")
            chips.append(chip)

            def pick(_=False, h=hx, n=prm.name):
                swatch.setValue(h)
                for c in chips:
                    c.setChecked(c.hx == h)
                self._set(n, h)
            chip.clicked.connect(pick)
            row.addWidget(chip, i // CHIPS_PER_ROW, i % CHIPS_PER_ROW)
        swatch.colorChanged.connect(lambda h: [c.setChecked(c.hx == h) for c in chips])
        row.setColumnStretch(CHIPS_PER_ROW, 1)
        return row

    def _key_tools(self, prm):
        grid = QGridLayout()
        grid.setSpacing(4)
        tools = []
        for text, names in legends.KEY_GROUPS:
            names = [n for n in names if n in self.board_keys]
            if names:
                tools.append((text, f"Paint these keys: {text}.",
                              lambda _=False, ns=names: self.fillRequested.emit(ns)))
        tools += [
            ("Unpainted", "Paint every key that has no color yet, as a background.",
             lambda: self.fillRequested.emit(None)),
            ("Undo", "Take back the last stroke or fill (Ctrl+Z).", self.undoRequested.emit),
            ("Clear all", "Remove the color from every key. Undo brings it back.",
             lambda: self._set(prm.name, None)),
        ]
        for i, (text, body, fn) in enumerate(tools):
            b = button(text, size="sm", tip=text, tip_body=body)
            b.clicked.connect(fn)
            grid.addWidget(b, i // 3, i % 3)
        return grid

    def _color_list(self, prm, v):
        if prm.count_from:
            n = int(self.values.get(prm.count_from, 3))
            return ((v.split(",") if v else []) + PALETTE_HEX)[:n]
        return v.split(",") if v else list(PALETTE_HEX)

    def _colors(self, prm, v):
        """Swatch row for a color list. With count_from (flux) the count follows
        another param; otherwise (gradient palettes) colors can be added and removed."""
        row = QHBoxLayout()
        row.setSpacing(2)
        row.setContentsMargins(-3, 0, 0, 0)
        cur = self._color_list(prm, v)
        for i, hx in enumerate(cur):
            sw = ColorSwatch(hx, compact=True)
            set_tip(sw, f"{prm.label}: color {i + 1}", prm.tooltip, self._hint(prm))

            def picked(new, i=i, cur=cur, name=prm.name):
                cur[i] = new
                bar = self._bars.get(name)
                if bar is not None:
                    bar.colors = list(cur)
                    bar.update()
                self._set(name, ",".join(cur))
            sw.colorChanged.connect(picked)
            row.addWidget(sw)
        if not prm.count_from:
            if len(cur) > MIN_COLORS:
                rm = button(icon="minus", variant="ghost", size="icon", tip="Remove a color",
                            tip_body="Drop the last color from the gradient.")
                rm.setFixedSize(26, 26)
                rm.clicked.connect(lambda _=False, cur=cur, name=prm.name: self._set(
                    name, ",".join(cur[:-1]), rebuild=True))
                row.addWidget(rm)
            if len(cur) < MAX_COLORS:
                add = button(icon="plus", variant="ghost", size="icon", tip="Add a color",
                             tip_body="Add another color to the gradient. Click it to pick "
                                      "the shade.")
                add.setFixedSize(26, 26)
                nxt = next((c for c in PALETTE_HEX + EXTRA_HEX if c not in cur), "ffffff")
                add.clicked.connect(lambda _=False, cur=cur, name=prm.name, c=nxt: self._set(
                    name, ",".join(cur + [c]), rebuild=True))
                row.addWidget(add)
        row.addStretch(1)
        return row

    # -- changes --------------------------------------------------------------
    def _set(self, name, value, rebuild=False):
        if self.values.get(name) == value and not rebuild:
            return
        self.values[name] = value
        if name == "colors":  # flux: the swatch row follows the color count
            if self.values.get("hex"):
                parts = self.values["hex"].split(",")
                self.values["hex"] = ",".join((parts + PALETTE_HEX)[:int(value)])
            rebuild = True
        self.changed.emit(dict(self.values))
        if rebuild or name in self._deps():
            self._rebuild()
        else:
            self._mark_modified(name, value)

    def _mark_modified(self, name, value):
        if name in self._labels:
            lbl, prm = self._labels[name]
            self._style_label(lbl, value != prm.default)
            if name in self._resets:
                self._resets[name].setVisible(value != prm.default)
