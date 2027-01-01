#!/usr/bin/env python3
"""Keyboard Studio smoke test (offscreen, no hardware): every mode previews,
live send streams frames to a fake board and releases it, presets round-trip,
the background runner starts/stops through devlock, the CLI's release message
turns live send off, and typing effects fall back to keys from the window.

Skipped when PySide6 isn't installed (the CLI itself doesn't need it)."""
import os
import sys
import tempfile
import textwrap
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

try:
    import PySide6  # noqa: F401
except ImportError:  # pragma: no cover
    PySide6 = None

TMP = tempfile.mkdtemp(prefix="kbdrgb-gui-")
for var, sub in (("KEYBOARDRGB_CONFIG_DIR", "cfg"), ("KEYBOARDRGB_RUNTIME_DIR", "rt"),
                 ("XDG_STATE_HOME", "state"), ("XDG_CACHE_HOME", "cache"),
                 ("XDG_CONFIG_HOME", "config")):
    os.environ[var] = os.path.join(TMP, sub)
os.environ["QT_QPA_PLATFORM"] = "offscreen"

FAKE_RUNNER = textwrap.dedent(f"""
    import os, signal, sys, time
    sys.path.insert(0, {ROOT!r})
    import devlock
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(0))
    lock = devlock.DeviceLock("runner", mode=sys.argv[3], argv=sys.argv[1:])
    lock.acquire(takeover=True)
    time.sleep(30)
""")


@unittest.skipIf(PySide6 is None, "PySide6 not installed")
class TestStudio(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import fcntl

        from PySide6.QtWidgets import QApplication

        cls.packets = []
        fcntl.ioctl = lambda fd, req, arg, mutate=True: cls.packets.append(bytes(arg)) or 0
        cls.app = QApplication.instance() or QApplication([])
        from gui import hardware, theme
        hardware.scan = lambda sysfs_root=None: [{
            "dev": "/dev/null", "usb": "258a:010c", "profiles": ["hive65", "aulaf75"],
            "writable": True}]
        theme.ThemeManager.get().apply("#09090b", "#f0ec57")
        from gui import runtime
        script = os.path.join(TMP, "fake_cli.py")
        with open(script, "w") as f:
            f.write(FAKE_RUNNER)
        cls._cli_patch = mock.patch.object(runtime, "cli_command",
                                           lambda: [sys.executable, script])
        cls._cli_patch.start()
        from gui.controller import Studio
        from gui.main_window import MainWindow
        from gui.settings import Settings
        cls.studio = Studio(Settings())
        cls.win = MainWindow(cls.studio)
        cls.studio.start_preview()
        cls.win.show()

    @classmethod
    def tearDownClass(cls):
        cls.win.quitting = True
        cls.studio.runner.stop()
        cls.studio.shutdown()
        cls.win.close()
        cls._cli_patch.stop()

    def pump(self, sec=0.2, until=None):
        end = time.monotonic() + sec
        while time.monotonic() < end:
            self.app.processEvents()
            if until and until():
                return True
            time.sleep(0.01)
        return bool(until and until())

    def test_every_mode_previews(self):
        from gui import catalog
        for mode in catalog.MODES:
            with self.subTest(mode=mode.id):
                before = self.studio.engine.latest[0]
                self.studio.select_mode(mode.id)
                self.assertEqual(self.win.title.text(), mode.label)
                if mode.id == "screen":
                    continue  # needs a real display to capture
                self.assertTrue(self.pump(2.0, lambda: self.studio.engine.latest[0] > before
                                          and self.studio.engine.latest[1] is self.studio.profile))
        self.studio.select_mode("flux")

    def test_live_values_and_reset(self):
        self.studio.select_mode("flux")
        self.studio.set_values({**self.studio.values, "speed": 2.5})
        self.pump(0.1)
        self.assertEqual(self.studio.engine._fx.o.speed, 2.5)
        self.studio.reset_values()
        self.assertEqual(self.studio.values["speed"], 1.0)

    def test_send_streams_and_releases(self):
        import devlock
        self.studio.select_mode("solid")
        self.packets.clear()
        self.assertTrue(self.studio.set_send(True))
        self.assertTrue(self.pump(2.0, lambda: len(self.packets) > 0))
        self.assertEqual(devlock.owner()["kind"], "gui")
        self.assertTrue(self.win.live_switch.isChecked())
        self.studio.set_send(False)
        self.assertIsNone(devlock.owner())
        self.assertFalse(self.win.live_switch.isChecked())

    def test_release_message_turns_send_off(self):
        import devlock
        from gui.single_instance import SingleInstance
        # kept on the class: Python must not destroy it while Qt still owns its sockets
        single = type(self)._single = SingleInstance(self.studio)
        single.handler = self.studio.handle_socket
        single.listen()
        try:
            self.assertTrue(self.studio.set_send(True))
            done = []
            t = threading.Thread(target=lambda: done.append(devlock.request_release(timeout=3)))
            t.start()
            self.assertTrue(self.pump(4.0, lambda: bool(done)))
            t.join()
            self.assertEqual(done, [True])
            self.assertFalse(self.studio.send)
        finally:
            single.close()

    def test_presets(self):
        self.studio.select_mode("gradient")
        self.studio.set_values({**self.studio.values, "start": "123456"})
        self.studio.save_preset("Ocean")
        pid = self.studio.presets()[-1]["id"]
        self.assertIn("preset:" + pid, self.win.sidebar.preset_items)
        self.studio.select_mode("rainbow")
        self.studio.apply_preset(pid)
        self.assertEqual(self.studio.mode.id, "gradient")
        self.assertEqual(self.studio.values["start"], "123456")
        self.studio.rename_preset(pid, "Deep ocean")
        self.assertEqual(self.studio.settings.preset(pid)["name"], "Deep ocean")
        self.studio.delete_preset(pid)
        self.assertIsNone(self.studio.settings.preset(pid))

    def test_painting_keys(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        kb, s = self.win.keyboard, self.studio
        s.select_mode("keys")
        s.reset_values()

        def at(name):
            u, case = kb._metrics()
            return kb._cap_rect(kb.caps[name], u, case).center().toPoint()

        def drag(a, b, btn=Qt.LeftButton):
            QTest.mousePress(kb, btn, Qt.NoModifier, at(a))
            QTest.mouseMove(kb, at(b))
            QTest.mouseRelease(kb, btn, Qt.NoModifier, at(b))
        s.set_values({**s.values, "brush": "00ff00"})
        drag("a", "f")  # one fast move still paints the keys in between
        self.assertEqual(s.values["keys"], dict.fromkeys("asdf", "00ff00"))
        self.win.panel._set("brush", "0000ff")  # the panel must not drop painted keys
        self.assertEqual(len(s.values["keys"]), 4)
        s.fill_unpainted()
        self.assertEqual(set(s.values["keys"]), set(kb.order) - s.profile.unlit)
        self.assertEqual((s.values["keys"]["a"], s.values["keys"]["q"]), ("00ff00", "0000ff"))
        s.undo_paint()
        drag("s", "s", Qt.RightButton)
        self.assertEqual(set(s.values["keys"]), set("adf"))
        QTest.mouseClick(kb, Qt.LeftButton, Qt.ControlModifier, at("a"))
        self.assertEqual(s.values["brush"], "00ff00")
        self.assertIn("key a 00ff00 d 00ff00 f 00ff00", s.command())
        s.undo_paint()
        s.undo_paint()  # the whole drag is one step
        self.assertIsNone(s.values["keys"])
        s.begin_stroke()  # undo with the button still down, then keep painting
        s.paint_keys(["a"])
        s.undo_paint()
        s.paint_keys(["s"])
        s.end_stroke()
        self.assertEqual(set(s.values["keys"]), {"s"})
        s.undo_paint()
        self.assertIsNone(s.values["keys"])

    def test_painted_keys_survive_presets_and_other_boards(self):
        s = self.studio
        s.select_mode("keys")
        s.set_values({"brush": "ff0000", "keys": {"home": "ff0000", "a": "ff0000"}})
        s.save_preset("Painted")
        pid = s.presets()[-1]["id"]
        s.paint_keys(["a"], erase=True)
        s.apply_preset(pid)
        self.assertEqual(s.values["keys"], {"home": "ff0000", "a": "ff0000"})
        try:
            s.set_profile("aulaf75")  # has no home key
            idx = [n for n, _c, _r in s.profile.keys_tuples].index("a")
            self.assertTrue(self.pump(2.0, lambda: s.engine.latest[1] is s.profile
                                      and s.engine.latest[2][idx] == (255, 0, 0)))
        finally:
            s.set_profile("hive65")
            s.delete_preset(pid)

    def test_running_command_maps_back_to_its_mode(self):
        from gui import catalog
        from gui.background import cli_argv, label_for_argv
        for mode_id, values in (("keys", {"keys": {"a": "ff0000"}}), ("off", {}),
                                ("solid", {"color": "ff0000"})):
            mode = catalog.BY_ID[mode_id]
            argv = cli_argv("hive65", mode.argv(mode.values(values)))
            self.assertEqual(label_for_argv(argv), mode.label)

    def test_background_runner(self):
        self.studio.select_mode("music-bars")
        self.studio.run_in_background()
        self.assertTrue(self.pump(5.0, lambda: self.studio.runner.running))
        self.assertEqual(self.studio.owner_label(self.studio.runner.owner), "Equalizer Bars")
        self.assertTrue(self.win.stop_btn.isVisible())
        self.assertEqual(self.studio.settings["last_applied"]["mode"], "music-bars")
        self.studio.stop_background()
        self.assertTrue(self.pump(5.0, lambda: self.studio.runner.owner is None))

    def test_command_and_script(self):
        self.studio.select_mode("music-bars")
        cmd = self.studio.command()
        self.assertIn("--profile hive65 audio --effect bars", cmd)
        path, text = self.studio.script("My Bars")
        self.assertTrue(path.endswith("keyboardrgb-my-bars.sh"))
        self.assertIn("audio --effect bars", text)

    def test_typing_falls_back_to_window_keys(self):
        self.studio.select_mode("typing-splash")
        self.studio.set_values({**self.studio.values, "input": "/nonexistent/event99"})
        self.assertTrue(self.pump(2.0, lambda: "input" in self.win.banners))
        self.assertTrue(self.win.capture_keys)
        self.win.keyboard.keyPressed.emit("f", True)
        idx = [n for n, _c, _r in self.studio.profile.keys_tuples].index("f")
        self.assertTrue(self.pump(2.0, lambda: self.studio.engine.latest[2][idx] != (0, 0, 0)))
        self.win.keyboard.keyPressed.emit("f", False)

    def test_clicking_the_preview_leaves_the_filter_box(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        kb, search = self.win.keyboard, self.win.sidebar.search
        self.win.activateWindow()
        search.setFocus()
        self.assertIs(self.win.focusWidget(), search)
        u, case = kb._metrics()
        QTest.mouseClick(kb, Qt.LeftButton, Qt.NoModifier,
                         kb._cap_rect(kb.caps["q"], u, case).center().toPoint())
        self.assertIs(self.win.focusWidget(), kb)

    def test_fuzzy_ranking(self):
        from gui.widgets.palette import Command, fuzzy, rank
        self.assertIsNone(fuzzy("xyz", "Equalizer Bars"))
        cmds = [Command(t, "g", None) for t in ("Bass Ripple", "Equalizer Bars", "Run in background")]
        self.assertEqual(rank(cmds, "eqb")[0].title, "Equalizer Bars")
        self.assertEqual(rank(cmds, "bg")[0].title, "Run in background")
        self.assertEqual(len(rank(cmds, "")), 3)

    def test_command_palette_runs_commands(self):
        self.studio.select_mode("flux")
        self.win.open_palette()
        pal = self.win.palette
        self.pump(0.3)
        self.assertTrue(pal.isVisible())
        pal.input.setText("eqb")
        self.assertEqual(pal.list.current_command().title, "Equalizer Bars")
        pal._run(pal.list.current_command())
        self.assertEqual(self.studio.mode.id, "music-bars")
        self.studio.select_mode("flux")

    def test_focus_mode_and_overlays(self):
        self.win.toggle_focus()
        self.assertFalse(self.win.sidebar.isVisible())
        self.assertFalse(self.win.panel_scroll.isVisible())
        self.win.toggle_focus()
        self.assertTrue(self.win.sidebar.isVisible())
        self.win.show_shortcuts()
        self.pump(0.1)
        self.assertFalse(self.win.stage.snapshot().isNull())

    def test_overlays_toggle_and_never_stack(self):
        from gui.widgets.palette import Overlay

        def open_overlays():
            self.pump(0.05)
            return [o for o in self.win.centralWidget().findChildren(Overlay) if o.isVisible()]
        for o in open_overlays():
            o.dismiss()
        for _ in range(5):
            self.win.show_shortcuts()
        self.assertEqual(len(open_overlays()), 1)
        self.win.show_shortcuts()
        self.assertEqual(len(open_overlays()), 0)
        self.win.show_shortcuts()
        self.win.open_palette()
        shown = open_overlays()
        self.assertEqual(len(shown), 1)
        self.assertIs(shown[0], self.win.palette)
        self.win.open_palette()
        self.assertEqual(open_overlays(), [])

    def test_color_picker(self):
        from PySide6.QtCore import QEvent, Qt
        from PySide6.QtGui import QKeyEvent

        from gui.widgets import color_picker
        from gui.widgets.controls import ColorSwatch
        sw = ColorSwatch("ff4242")
        got = []
        sw.colorChanged.connect(got.append)

        def open_picker():
            pop = color_picker.ColorPopover(sw, sw.value())
            pop.picked.connect(sw._picked)
            return pop
        pop = open_picker()
        pop.hex.setText("#00ff00")
        pop._from_hex()
        self.assertEqual([e.text() for e in pop.rgb], ["0", "255", "0"])
        pop.close()
        self.assertEqual(got, ["00ff00"])
        self.assertEqual(color_picker.RECENT[0], "00ff00")

        pop = open_picker()
        pop.field.changed.emit(0.5, 0.5)
        self.pump(0.1)
        self.assertEqual(len(got), 2)
        self.app.sendEvent(pop, QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier))
        self.assertEqual(got[-1], "00ff00")
        self.assertEqual(sw.value(), "00ff00")

        pop = open_picker()
        pop.close()
        self.assertEqual(len(got), 3)

    def test_status_bar_follows_live(self):
        self.studio.select_mode("solid")
        self.assertTrue(self.studio.set_send(True))
        self.assertTrue(self.win.owner.isVisible())
        self.assertEqual(self.win.owner.text(), "Live: Solid Color")
        self.win.stop_btn.click()
        self.assertFalse(self.studio.send)
        self.assertFalse(self.win.owner.isVisible())

    def test_profile_switch(self):
        self.studio.set_profile("aulaf75")
        self.assertEqual(self.win.keyboard.profile.id, "aulaf75")
        self.assertEqual(self.studio.settings["profile_for_usb"]["258a:010c"], "aulaf75")
        self.studio.set_profile("hive65")


if __name__ == "__main__":
    unittest.main()
