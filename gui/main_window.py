"""Main window, laid out like a desktop editor: the effect browser on the
left, the keyboard preview in the middle and the inspector with the selected
effect's settings on the right. The header holds search, the keyboard model,
the Live toggle and Run in background; the status bar along the bottom shows
the connection and whatever is driving the keyboard, with a way to stop it."""
import os
import random
import time

from PySide6.QtCore import QEvent, QSize, QStandardPaths, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QMainWindow,
                               QMenu, QPlainTextEdit, QScrollArea, QSplitter, QVBoxLayout,
                               QWidget)

from device import PROFILES
from gui import catalog, hardware, icons, permissions, theme
from gui.background import slug
from gui.tray import mark
from gui.widgets.controls import (Badge, Banner, CommandButton, LiveToggle, ToastHost, button,
                                  label, refresh_icons, separator)
from gui.widgets.dialogs import (INPUT_CMD, ExportDialog, NameDialog, SettingsDialog,
                                 copy_text)
from gui.widgets.palette import Command, CommandPalette, Overlay, ShortcutSheet
from gui.widgets.param_panel import ParamPanel
from gui.widgets.sidebar import Sidebar
from gui.widgets.stage import Stage
from gui.widgets.tooltip import set_tip

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INSPECTOR_MIN, INSPECTOR_MAX = 280, 560


class MainWindow(QMainWindow):
    def __init__(self, studio, has_tray=False):
        super().__init__()
        self.studio = studio
        self.settings = studio.settings
        self.has_tray = has_tray
        self.quitting = False
        self.capture_keys = False
        self.banners = {}
        self.focus_mode = False
        self._overlay = None
        self._last_seq = -1
        self.setWindowTitle("Keyboard Studio")
        self.setMinimumSize(1080, 660)
        self.resize(1360, 860)

        central = QWidget()
        central.setObjectName("Central")
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.header = self._build_header()
        root.addWidget(self.header)
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self.sidebar = Sidebar()
        body.addWidget(self.sidebar)
        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(4)
        self.splitter.addWidget(self._build_content())
        self.inspector = self._build_inspector()
        self.splitter.addWidget(self.inspector)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 0)
        self.splitter.splitterMoved.connect(
            lambda *_: self.settings.__setitem__("inspector_width", self.inspector.width()))
        body.addWidget(self.splitter, 1)
        root.addLayout(body, 1)
        self.status_bar = self._build_status()
        root.addWidget(self.status_bar)
        self.setCentralWidget(central)
        self.toasts = ToastHost(central, bottom=self.status_bar.height() + 12)

        self._wire()
        self.keyboard.set_profile(studio.profile)
        self.panel.set_board(self.keyboard.order)
        self._refresh_profiles()
        self._on_device(studio.device_state())
        self._on_owner(studio.runner.owner)
        self.sidebar.set_presets(studio.presets())
        self.sidebar.set_folded(self.settings["collapsed_groups"])
        self.stage.apply_view(self.settings["stage"])
        width = max(INSPECTOR_MIN, min(INSPECTOR_MAX, self.settings["inspector_width"]))
        self.splitter.setSizes([self.width() - self.sidebar.width() - width, width])

        self.frame_timer = QTimer(self)
        self.frame_timer.setInterval(16)
        self.frame_timer.timeout.connect(self._poll_frame)
        self.frame_timer.start()
        QGuiApplication.instance().installEventFilter(self)
        geo = self.settings["window"]
        if geo:
            from PySide6.QtCore import QByteArray
            self.restoreGeometry(QByteArray.fromBase64(geo.encode()))

    # -- layout ---------------------------------------------------------------
    def _build_header(self):
        h = QWidget()
        h.setObjectName("Header")
        h.setAttribute(Qt.WA_StyledBackground)
        h.setFixedHeight(44)
        lay = QHBoxLayout(h)
        lay.setContentsMargins(12, 0, 10, 0)
        lay.setSpacing(8)

        brand = QWidget()
        brand.setFixedWidth(232 - 12)
        bl = QHBoxLayout(brand)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(8)
        logo = QLabel()
        logo.setPixmap(mark(18))
        bl.addWidget(logo)
        bl.addWidget(label("Keyboard Studio", "brand"))
        bl.addStretch(1)
        lay.addWidget(brand)

        self.command_btn = CommandButton("Search effects and actions")
        self.command_btn.setMaximumWidth(340)
        set_tip(self.command_btn, "Command palette (Ctrl+K)",
                "Jump to any effect or preset, or run an action, by typing a few letters.")
        lay.addWidget(self.command_btn, 1)
        lay.addStretch(1)

        kb = QLabel()
        kb.setPixmap(icons.pixmap("keyboard", theme.tokens()["muted"], 16))
        self._kb_icon = kb
        lay.addWidget(kb)
        self.profile_box = QComboBox()
        self.profile_box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.profile_box.setMinimumContentsLength(18)
        self.profile_box.setCursor(Qt.PointingHandCursor)
        set_tip(self.profile_box, "Keyboard model",
                "Which keyboard layout to preview and drive. Boards that share a USB id "
                "can't be told apart automatically, so pick yours once and it is remembered.")
        lay.addWidget(self.profile_box)
        lay.addSpacing(4)

        self.live_switch = LiveToggle()
        set_tip(self.live_switch, "Live (Ctrl+L)",
                "Mirror the preview on your physical keyboard in real time while you "
                "experiment. Turn it off to just preview on screen.")
        lay.addWidget(self.live_switch)
        self.run_btn = button("Run in background", icon="play", variant="primary")
        lay.addWidget(self.run_btn)
        self.more_btn = button(icon="more", variant="ghost", size="icon", tip="More actions",
                               tip_body="Copy the command, export a toggle script, settings.")
        self.more_btn.clicked.connect(self._more_menu)
        lay.addWidget(self.more_btn)
        self._compact = None
        h.resizeEvent = lambda e: self._fit_header(e.size().width())
        return h

    def _fit_header(self, width):
        """Narrow windows: an icon-only Run button so the header never overlaps."""
        compact = width < 1220
        if compact == self._compact:
            return
        self._compact = compact
        self.run_btn.setText("" if compact else "Run in background")
        self.profile_box.setMinimumContentsLength(12 if compact else 18)

    def _build_content(self):
        w = QWidget()
        w.setObjectName("Content")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.content_layout = lay

        self.banner_holder = QWidget()
        self.banner_box = QVBoxLayout(self.banner_holder)
        self.banner_box.setContentsMargins(10, 10, 10, 0)
        self.banner_box.setSpacing(6)
        self.banner_holder.hide()
        lay.addWidget(self.banner_holder)

        self.stage = Stage()
        self.keyboard = self.stage.keyboard
        self.caption = self.stage.caption
        lay.addWidget(self.stage, 1)
        return w

    def _build_inspector(self):
        w = QWidget()
        w.setObjectName("Inspector")
        w.setAttribute(Qt.WA_StyledBackground)
        w.setMinimumWidth(INSPECTOR_MIN)
        w.setMaximumWidth(INSPECTOR_MAX)
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        head = QWidget()
        hl = QVBoxLayout(head)
        hl.setContentsMargins(14, 12, 14, 12)
        hl.setSpacing(2)
        self.title = label("", "title")
        hl.addWidget(self.title)
        self.meta = label("", "small")
        hl.addWidget(self.meta)
        hl.addSpacing(4)
        self.desc = label("", "muted", wrap=True)
        hl.addWidget(self.desc)
        lay.addWidget(head)

        self.panel = ParamPanel()
        self.panel_scroll = scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.NoFrame)
        self.panel_holder = holder = QWidget()
        holder.setObjectName("InspectorBody")
        hl2 = QVBoxLayout(holder)
        hl2.setContentsMargins(0, 0, 0, 0)
        hl2.setSpacing(0)
        hl2.addWidget(self.panel)
        hl2.addWidget(separator())
        hl2.addStretch(1)
        scroll.setWidget(holder)
        lay.addWidget(scroll, 1)

        lay.addWidget(separator())
        foot = QWidget()
        foot.setFixedHeight(44)
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(10, 0, 10, 0)
        fl.setSpacing(6)
        self.reset_btn = button("Reset", size="sm", tip="Reset to defaults",
                                tip_body="Put every setting of this effect back to its default.")
        self.save_btn = button("Save preset…", size="sm", tip="Save as preset (Ctrl+S)",
                               tip_body="Save this effect with its current settings as a named "
                                        "preset in the sidebar.")
        self.copy_btn = button(icon="terminal", variant="ghost", size="icon", tip="Copy command",
                               tip_body="Copy the terminal command that runs exactly this effect.")
        fl.addWidget(self.reset_btn)
        fl.addWidget(self.save_btn)
        fl.addStretch(1)
        fl.addWidget(self.copy_btn)
        lay.addWidget(foot)
        return w

    def _build_status(self):
        w = QWidget()
        w.setObjectName("StatusBar")
        w.setAttribute(Qt.WA_StyledBackground)
        w.setFixedHeight(26)
        lay = QHBoxLayout(w)
        lay.setContentsMargins(10, 0, 4, 0)
        lay.setSpacing(12)
        self.conn = Badge("Not connected")
        lay.addWidget(self.conn)
        lay.addStretch(1)
        self.owner = Badge("")
        lay.addWidget(self.owner)
        self.stop_btn = button("Stop", size="xs", tip="Stop lighting")
        lay.addWidget(self.stop_btn)
        self.owner.hide()
        self.stop_btn.hide()
        return w

    # -- wiring ----------------------------------------------------------------
    def _wire(self):
        s = self.studio
        self.sidebar.modeSelected.connect(s.select_mode)
        self.sidebar.presetSelected.connect(s.apply_preset)
        self.sidebar.presetAction.connect(self._preset_action)
        self.sidebar.settingsRequested.connect(self.open_settings)
        self.sidebar.shortcutsRequested.connect(self.show_shortcuts)
        self.sidebar.groupsChanged.connect(lambda g: self.settings.__setitem__("collapsed_groups", g))
        self.stop_btn.clicked.connect(self._dock_action)
        for b in (self.stage.legends_btn, self.stage.glow_btn):
            b.toggled.connect(lambda _on: self.settings.__setitem__("stage", self.stage.view_prefs()))
        self.panel.changed.connect(s.set_values)
        self.panel.fillRequested.connect(
            lambda names: s.fill_unpainted() if names is None else s.paint_keys(names))
        self.panel.undoRequested.connect(s.undo_paint)
        self.keyboard.keyPressed.connect(s.inject_key)
        self.keyboard.strokeStarted.connect(s.begin_stroke)
        self.keyboard.strokeEnded.connect(s.end_stroke)
        self.keyboard.painted.connect(lambda name, erase: s.paint_keys([name], erase))
        self.keyboard.colorPicked.connect(self._pick_brush)
        self.stage.snapshotRequested.connect(self.snapshot)
        self.stage.focusRequested.connect(self.toggle_focus)
        self.stage.palette.copied.connect(lambda hx: self._copy(hx, f"Copied {hx}."))
        self.command_btn.clicked.connect(self.open_palette)
        self.live_switch.toggled.connect(self._live_toggled)
        self.run_btn.clicked.connect(lambda: s.run_in_background())
        self.reset_btn.clicked.connect(s.reset_values)
        self.save_btn.clicked.connect(self._save_preset)
        self.copy_btn.clicked.connect(self._copy_command)
        self.profile_box.activated.connect(
            lambda i: s.set_profile(self.profile_box.itemData(i)))

        s.modeChanged.connect(self._on_mode)
        s.valuesChanged.connect(self._on_values)
        s.profileChanged.connect(self._on_profile)
        s.deviceChanged.connect(self._on_device)
        s.sendChanged.connect(self._on_send)
        s.ownerChanged.connect(self._on_owner)
        s.engineEvent.connect(self._on_engine)
        s.presetsChanged.connect(self.sidebar.set_presets)
        s.toast.connect(self.toast)
        s.showRequested.connect(self.bring_to_front)
        theme.ThemeManager.get().changed.connect(self._on_theme)

        QShortcut(QKeySequence("Ctrl+L"), self, activated=self.live_switch.toggle)
        QShortcut(QKeySequence("Ctrl+B"), self, activated=lambda: s.run_in_background())
        QShortcut(QKeySequence("Ctrl+S"), self, activated=self._save_preset)
        QShortcut(QKeySequence("Ctrl+Z"), self, activated=s.undo_paint)
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self.sidebar.search.setFocus)
        QShortcut(QKeySequence("Ctrl+,"), self, activated=self.open_settings)
        QShortcut(QKeySequence("Ctrl+K"), self, activated=self.open_palette)
        QShortcut(QKeySequence("Ctrl+P"), self, activated=self.open_palette)
        QShortcut(QKeySequence("Ctrl+/"), self, activated=self.show_shortcuts)
        QShortcut(QKeySequence("F11"), self, activated=self.toggle_focus)
        self.esc_shortcut = QShortcut(QKeySequence("Escape"), self, activated=self.toggle_focus)
        self.esc_shortcut.setEnabled(False)
        set_tip(self.run_btn, "Run in background (Ctrl+B)",
                "Keep this effect on your keyboard after you close the app. It runs as a "
                "small background process with no window.")

    def toast(self, text, kind="info"):
        self.toasts.show_toast(text, kind)

    # -- state updates -----------------------------------------------------------
    def _set_meta(self, mode, preset_id):
        group = dict(catalog.GROUPS)[mode.group]
        p = self.settings.preset(preset_id) if preset_id else None
        self.meta.setText(f"{group} · Preset “{p['name']}”" if p else group)

    def _on_mode(self, mode, values, preset_id):
        self._set_meta(mode, preset_id)
        self.title.setText(mode.label)
        self.desc.setText(mode.description)
        self.panel.set_mode(mode, values)
        self.keyboard.set_paint_mode("keys" in values)
        self.sidebar.select("preset:" + preset_id if preset_id else mode.id)
        if self.studio.send:
            self._update_dock()
        for key in list(self.banners):
            if key in ("audio", "input", "error"):
                self._drop_banner(key)
        self.capture_keys = False
        self._update_caption()
        self._mark_active()

    def _pick_brush(self, name):
        hx = (self.studio.values.get("keys") or {}).get(name)
        if hx:
            self.studio.set_values({**self.studio.values, "brush": hx})
            self.panel.set_values(self.studio.values)

    def _on_values(self, values):
        if "keys" in values:
            self.panel.sync_keys(values["keys"])
        if self.studio.active_preset:
            self.studio.active_preset = None
            self._set_meta(self.studio.mode, None)
            self.sidebar.select(self.studio.mode.id)

    def _refresh_profiles(self):
        box = self.profile_box
        box.blockSignals(True)
        box.clear()
        detected = self.studio.detected_profiles()
        for p in hardware.usable_profiles():
            name = p.name.split(" (")[0]
            if p.experimental:
                name += " (experimental)"
            if p.id in detected:
                name += "  ✓"
            box.addItem(name, p.id)
        box.setCurrentIndex(max(0, box.findData(self.studio.profile.id)))
        box.blockSignals(False)

    def _on_profile(self, profile):
        self._refresh_profiles()
        self.keyboard.set_profile(profile)
        self.panel.set_board(self.keyboard.order)
        self._update_caption()

    def _on_device(self, st):
        state = st["state"]
        kind = {"connected": "success", "permission": "warning", "mismatch": "warning",
                "reconnecting": "warning"}.get(state, "muted")
        label_ = st["label"]
        if state == "connected" and st.get("dev"):
            label_ = f"Connected · {self.studio.profile.name.split(' (')[0]} · {os.path.basename(st['dev'])}"
        self.conn.set(label_, kind, pulse=state == "reconnecting")
        tips = {
            "connected": ("Keyboard connected", "Ready to light up. Turn on Live or run an "
                          "effect in the background."),
            "missing": ("Keyboard not connected", "Plug the keyboard in (wired mode). You can "
                        "still preview every effect on screen."),
            "permission": ("No permission", "The keyboard was found but the app can't write "
                           "to it. Install the udev rule (see the notice above)."),
            "mismatch": ("Different model connected", "The connected keyboard doesn't match "
                         "the selected model. Pick it in the keyboard menu."),
            "reconnecting": ("Reconnecting", "The keyboard reset itself. Reconnecting…"),
        }
        set_tip(self.conn, *tips.get(state, ("Keyboard", "")))
        self._refresh_profiles()
        if state == "permission":
            cmd = permissions.sudo_command()
            self._banner("device", "warning", "The keyboard is locked",
                         "Your keyboard was found but this app isn't allowed to write to it. "
                         "Install keyboard access once (asks for your password).",
                         [("Install access", self._install_rule,
                           "Install the udev rule now. Your desktop asks for your password."),
                          ("Copy command", lambda: self._copy(cmd),
                           "Copy the command to run it in a terminal yourself.")])
        elif state == "mismatch":
            dev = self.studio.device
            target = dev["profiles"][0] if dev else None
            name = PROFILES[target].name.split(" (")[0] if target else "it"
            self._banner("device", "info", "A different keyboard is connected",
                         f"The connected keyboard looks like a {name}. Switch the model to "
                         "light it up.",
                         [("Switch model", lambda: self.studio.set_profile(target),
                           "Use the connected keyboard's layout.")] if target else [])
        else:
            self._drop_banner("device")
        self._update_caption()

    def _on_send(self, on):
        self.live_switch.blockSignals(True)
        self.live_switch.setChecked(on)
        self.live_switch.blockSignals(False)
        self._update_caption()
        self._update_dock()
        self._mark_active()

    def _live_toggled(self, on):
        self.studio.set_send(on)

    def _on_owner(self, rec):
        self._update_dock()
        self._mark_active()

    def _update_dock(self):
        """The status bar's right side: what drives the keyboard, and Stop."""
        studio = self.studio
        rec = studio.runner.owner
        if rec is not None and rec.get("kind") in ("runner", "cli"):
            where = "In background" if rec.get("kind") == "runner" else "From terminal"
            name = studio.owner_label(rec) or "Lighting effect"
            self.owner.set(f"{where}: {name}", "accent")
            set_tip(self.owner, f"{where}: {name}", f"Process {rec.get('pid')}. It keeps running "
                    "after you close the window.")
            self.stop_btn.setText("Stop")
            set_tip(self.stop_btn, "Stop lighting", "Stop the effect that is running in the background.")
        elif studio.send:
            self.owner.set(f"Live: {studio.mode.label}", "success")
            set_tip(self.owner, "Live", "Your keyboard mirrors the preview.")
            self.stop_btn.setText("Turn off")
            set_tip(self.stop_btn, "Turn off Live (Ctrl+L)", "Stop mirroring the preview on your keyboard.")
        else:
            self.owner.hide()
            self.stop_btn.hide()
            return
        self.owner.show()
        self.stop_btn.show()

    def _dock_action(self):
        rec = self.studio.runner.owner
        if rec is not None and rec.get("kind") in ("runner", "cli"):
            self.studio.stop_background()
        else:
            self.studio.set_send(False)

    def _mark_active(self):
        keys = set()
        if self.studio.send:
            keys.add(self.studio.mode.id)
            if self.studio.active_preset:
                keys.add("preset:" + self.studio.active_preset)
        rec = self.studio.runner.owner
        if rec and rec.get("kind") in ("runner", "cli"):
            lbl = self.studio.owner_label(rec)
            keys |= {m.id for m in catalog.MODES if m.label == lbl}
        self.sidebar.mark_active(keys)

    def _update_caption(self):
        self.stage.heading.setText(self.studio.profile.name.split(" (")[0])
        if "keys" in self.studio.values:
            text = "Click or drag to paint · Right-click to erase · Ctrl+click to pick up a color"
        elif "keys" in self.studio.mode.needs:
            text = "Click keys or type to try it"
        else:
            text = "Hover a key to see its color"
        self.caption.setText(text)

    def _on_engine(self, ev):
        t = ev["type"]
        if t == "warning" and ev["kind"] == "audio":
            self._banner("audio", "warning", "Can't hear any audio",
                         f"{ev['msg']} The idle effect is shown instead.")
        elif t == "warning" and ev["kind"] == "input":
            self.capture_keys = True
            self._banner("input", "info", "Typing effects respond inside this window",
                         "Keyboard Studio can't see key presses in other apps yet, so type "
                         "here or click keys on the preview. To react everywhere, join the "
                         "input group and log back in.",
                         [("Copy command", lambda: self._copy(INPUT_CMD),
                           "Copy the command that adds you to the input group.")])
        elif t == "error":
            title = {"deps": "Something needed is missing", "screen": "Screen capture failed",
                     "audio": "Audio capture failed", "input": "Can't read the keyboard",
                     }.get(ev["kind"], "This effect hit a problem")
            self._banner("error", "danger", title, ev["msg"])
        elif t == "started":
            self.capture_keys = bool(ev.get("virtual_keys"))
            if not self.capture_keys:
                self._drop_banner("input")

    def _banner(self, key, kind, title, text, actions=()):
        self._drop_banner(key)
        b = Banner(kind, title, text, actions)
        b.dismissed.connect(lambda k=key: self._drop_banner(k))
        self.banners[key] = b
        self.banner_box.addWidget(b)
        self.banner_holder.setVisible(not self.focus_mode)

    def _drop_banner(self, key):
        b = self.banners.pop(key, None)
        if b is not None:
            b.setParent(None)
            b.deleteLater()
        self.banner_holder.setVisible(bool(self.banners) and not self.focus_mode)

    def _on_theme(self):
        refresh_icons(self)
        self._kb_icon.setPixmap(icons.pixmap("keyboard", theme.tokens()["muted"], 16))
        self.panel.set_values(self.studio.values)
        self._update_caption()
        self.update()

    def _poll_frame(self):
        seq, prof, colors, _bg = self.studio.engine.latest
        if seq != self._last_seq and prof is self.studio.profile:
            self._last_seq = seq
            self.stage.set_frame(colors)

    # -- actions ------------------------------------------------------------------
    def _copy(self, text, msg="Copied to clipboard."):
        copy_text(text)
        self.toast(msg, "success")

    def _copy_command(self):
        self._copy(self.studio.command(), "Command copied. Paste it in a terminal to run "
                   "this effect.")

    def _save_preset(self):
        dlg = NameDialog("Save preset", f"Give this {self.studio.mode.label} setup a name. "
                         "It appears under Saved presets in the sidebar.", parent=self)
        if dlg.exec():
            self.studio.save_preset(dlg.value())

    def _preset_action(self, action, pid):
        s = self.studio
        p, mode, values = s.preset_target(pid)
        if action == "apply":
            s.apply_preset(pid)
        elif action == "background":
            s.run_in_background(mode, values)
        elif action == "export":
            self.export_script(p["name"], mode, values)
        elif action == "rename":
            dlg = NameDialog("Rename preset", "Pick a new name.", p["name"], "Rename", self)
            if dlg.exec():
                s.rename_preset(pid, dlg.value())
        elif action == "duplicate":
            s.duplicate_preset(pid)
        elif action == "delete":
            s.delete_preset(pid)

    def _install_rule(self):
        if not hasattr(self, "_installer"):
            self._installer = permissions.RuleInstaller(self)
            self._installer.finished.connect(self._rule_done)
        self.toast("Waiting for your password…", "info")
        self._installer.start()

    def _rule_done(self, ok, msg):
        self.toast(msg, "success" if ok else "warning")
        if ok:
            self.studio.rescan()

    def snapshot(self):
        pm = self.stage.snapshot()
        QGuiApplication.clipboard().setPixmap(pm)
        pics = QStandardPaths.writableLocation(QStandardPaths.PicturesLocation) or os.path.expanduser("~")
        folder = os.path.join(pics, "Keyboard Studio")
        name = f"{slug(self.studio.mode.label)}-{time.strftime('%Y%m%d-%H%M%S')}.png"
        try:
            os.makedirs(folder, exist_ok=True)
            pm.save(os.path.join(folder, name))
            self.toast(f"Snapshot copied, and saved to {folder}.", "success")
        except OSError:
            self.toast("Snapshot copied to the clipboard.", "success")

    def toggle_focus(self):
        """Hide everything but the preview, for showing the board off."""
        self.focus_mode = not self.focus_mode
        on = self.focus_mode
        self.esc_shortcut.setEnabled(on)
        for w in (self.sidebar, self.header, self.inspector, self.status_bar):
            w.setVisible(not on)
        self.banner_holder.setVisible(bool(self.banners) and not on)
        self.stage.focus_btn.setProperty("icon_name", "minimize" if on else "maximize")
        refresh_icons(self.stage)
        set_tip(self.stage.focus_btn, "Leave focus mode (Esc)" if on else "Focus mode (F11)",
                "Bring back the sidebar and settings." if on else
                "Hide everything but the keyboard. Press F11 or Esc to come back.")

    def _toggle_overlay(self, kind, make):
        """One overlay at a time: the same shortcut again closes it, another
        shortcut swaps it for its own overlay."""
        current = self._overlay
        if current is not None:
            current.dismiss()
            if current.kind == kind:
                return None
        overlay = make()
        overlay.kind = kind
        overlay.closed.connect(lambda o=overlay: self._overlay_closed(o))
        self._overlay = overlay
        overlay.open()
        return overlay

    def _overlay_closed(self, overlay):
        if self._overlay is overlay:
            self._overlay = None

    def show_shortcuts(self):
        self._toggle_overlay("shortcuts", lambda: ShortcutSheet(self.centralWidget()))

    def open_palette(self):
        palette = self._toggle_overlay(
            "palette", lambda: CommandPalette(self.centralWidget(), self._commands()))
        if palette is not None:
            self.palette = palette

    def _surprise(self):
        choices = [m for m in catalog.MODES if m.id not in (self.studio.mode.id, "screen", "keys", "off")]
        mode = random.choice(choices)
        self.studio.select_mode(mode.id)
        self.toast(f"Random effect: {mode.label}.", "info")

    def _commands(self):
        s, cmds = self.studio, []
        groups = dict(catalog.GROUPS)
        running = s.runner.owner is not None and s.runner.owner.get("kind") in ("runner", "cli")
        live = "Turn off Live" if s.send else "Go Live on keyboard"
        actions = [
            (live, "broadcast", "Ctrl+L", "mirror physical", self.live_switch.toggle),
            ("Run in background", "play", "Ctrl+B", "keep apply start", lambda: s.run_in_background()),
            ("Random effect", "sparkle", "", "surprise shuffle", self._surprise),
            ("Save as preset…", "bookmark", "Ctrl+S", "favorite", self._save_preset),
            ("Reset all settings", "reset", "", "defaults", s.reset_values),
            ("Copy terminal command", "terminal", "", "cli shell", self._copy_command),
            ("Export toggle script…", "download", "", "bash script", lambda: self.export_script()),
            ("Take a snapshot", "camera", "", "screenshot picture png", self.snapshot),
            ("Leave focus mode" if self.focus_mode else "Focus mode", "maximize", "F11",
             "fullscreen present", self.toggle_focus),
            ("Show key labels" if not self.stage.legends_btn.isChecked() else "Hide key labels",
             "type", "", "legends letters", self.stage.legends_btn.toggle),
            ("Turn light bleed on" if not self.stage.glow_btn.isChecked() else "Turn light bleed off",
             "sun", "", "glow ambient", self.stage.glow_btn.toggle),
            ("Settings", "sliders", "Ctrl+,", "preferences options", self.open_settings),
            ("Keyboard shortcuts", "help", "Ctrl+/", "keys hotkeys", self.show_shortcuts),
        ]
        if running:
            actions.insert(2, (f"Stop {s.owner_label(s.runner.owner) or 'background lighting'}",
                               "stop", "", "kill off", s.stop_background))
        for title, ic, sc, kw, fn in actions:
            cmds.append(Command(title, "Actions", fn, ic, shortcut=sc, keywords=kw))
        for m in catalog.MODES:
            cmds.append(Command(m.label, "Effects", lambda mid=m.id: s.select_mode(mid), m.icon,
                                subtitle=groups[m.group], keywords=m.description))
        for pr in s.presets():
            mode = catalog.BY_ID.get(pr["mode"])
            if mode is not None:
                cmds.append(Command(pr["name"], "Presets", lambda pid=pr["id"]: s.apply_preset(pid),
                                    "star", subtitle=mode.label))
        for pid, name, base, accent in theme.PRESETS:
            cmds.append(Command(f"Theme: {name}", "Themes",
                                lambda a=(pid, base, accent): self._set_theme(*a),
                                subtitle=f"{base} · {accent}", keywords="appearance color",
                                swatch=(base, accent)))
        for p in hardware.usable_profiles():
            cmds.append(Command(f"Keyboard: {p.name.split(' (')[0]}", "Keyboard",
                                lambda pid=p.id: s.set_profile(pid), "keyboard",
                                subtitle="current" if p.id == s.profile.id else "",
                                keywords="model layout profile"))
        return cmds

    def export_script(self, title=None, mode=None, values=None):
        title = title or self.studio.mode.label
        path, text = self.studio.script(title, mode, values)
        ExportDialog(title, path, text, self.toast, self).exec()

    def _more_menu(self):
        t = theme.tokens()
        m = QMenu(self)
        m.addAction(icons.icon("terminal", t["fg"]), "Copy command", self._copy_command)
        m.addAction(icons.icon("download", t["fg"]), "Export toggle script…", self.export_script)
        m.addSeparator()
        m.addAction(icons.icon("sliders", t["fg"]), "Settings", self.open_settings)
        manual = os.path.join(ROOT, "manual.md")
        if os.path.exists(manual):
            m.addAction(icons.icon("info", t["fg"]), "Open the manual",
                        lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(manual)))
        m.exec(self.more_btn.mapToGlobal(self.more_btn.rect().bottomLeft()))

    def open_settings(self):
        dlg = SettingsDialog(self.settings, ROOT, self.toast, self)
        dlg.themeChanged.connect(self._set_theme)
        dlg.exec()

    def _set_theme(self, preset, base, accent):
        self.settings["theme"] = {"preset": preset, "base": base, "accent": accent}
        theme.ThemeManager.get().apply(base, accent)

    def bring_to_front(self):
        self.show()
        self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        self.raise_()
        self.activateWindow()
        self.studio.set_window_visible(True)

    # -- typing fallback -----------------------------------------------------------
    def eventFilter(self, obj, ev):
        et = ev.type()
        if self.capture_keys and et in (QEvent.KeyPress, QEvent.KeyRelease) and self.isActiveWindow():
            focus = QGuiApplication.focusObject()
            if any(o.isVisible() for o in self.centralWidget().findChildren(Overlay)):
                return super().eventFilter(obj, ev)  # the palette or sheet has the keys
            if not isinstance(focus, (QLineEdit, QPlainTextEdit, QComboBox)):
                import reactive
                name = reactive.EVDEV_TO_NAME.get(ev.nativeScanCode() - 8)
                if name is not None and obj is self.windowHandle():
                    if not ev.isAutoRepeat():
                        self.studio.inject_key(name, et == QEvent.KeyPress)
                    return True
                if name is not None:
                    return False
        return super().eventFilter(obj, ev)

    # -- window lifecycle ------------------------------------------------------------
    def showEvent(self, e):
        super().showEvent(e)
        self.studio.set_window_visible(True)
        item = self.sidebar.items.get(self.studio.mode.id)
        if item is not None and not self.sidebar.search.text():
            item.setFocus(Qt.OtherFocusReason)  # not the search box

    def hideEvent(self, e):
        super().hideEvent(e)
        self.studio.set_window_visible(False)

    def closeEvent(self, e):
        self.settings["window"] = bytes(self.saveGeometry().toBase64()).decode()
        if self.quitting:
            e.accept()
            return
        self.studio.handoff_on_close()
        if self.has_tray and self.settings["close_to_tray"]:
            e.ignore()
            self.hide()
            return
        e.accept()
        QGuiApplication.instance().quit()

    def sizeHint(self):
        return QSize(1360, 860)
