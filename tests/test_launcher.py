"""Linux / WSL 下模拟 evdev、虚拟键盘和游戏进程，无需外设或 sudo。"""

import importlib
import io
import os
from pathlib import Path
import select
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import gba_launcher as launcher
from gba_cursor import GameCursor
from gba_display import HandheldDisplay, PipeKeys, PRESS, RELEASE, display_command, set_display_mode
from gba_library import ART, DEMO, Library, covers

pad = importlib.import_module("gamepad-keyboard-bridge")


class Keyboard:
    def __init__(self):
        self.events = []

    def send_key(self, key, pressed):
        self.events.append((key, pressed))


def fake_bridge(fd):
    # 仅替代硬件设备。使用真实的 select 循环、定时器和双向管道。
    bridge = pad.Bridge("test", pad.DEFAULT_BUTTON_MAP, False, False, 8000)
    keyboard = Keyboard()
    controls = pad.LauncherControls(keyboard, 0.5, lambda key: os.write(1, key))
    with os.fdopen(fd, "rb", buffering=0) as events:
        bridge._loop(events, keyboard, controls)


class ControlsTest(unittest.TestCase):
    def setUp(self):
        self.keyboard = Keyboard()
        self.actions = []
        self.bridge = pad.Bridge("test", pad.DEFAULT_BUTTON_MAP, False, False, 8000)
        self.controls = pad.LauncherControls(self.keyboard, 1.5, self.actions.append)
        timer = patch.object(pad.time, "monotonic", return_value=0)
        self.clock = timer.start()
        self.addCleanup(timer.stop)

    def button(self, button, value):
        self.bridge._handle_button(button, value, self.controls)

    def advance(self, seconds):
        self.clock.return_value += seconds
        self.controls.tick()

    def test_menu_dpad_stick_and_no_keyboard_leak(self):
        for code, value in [(pad.ABS_HAT0Y, 1), (pad.ABS_HAT0Y, 1), (pad.ABS_HAT0Y, 0),
                            (pad.ABS_Y, 0), (pad.ABS_Y, -20000), (pad.ABS_Y, -25000),
                            (pad.ABS_HAT0X, -1), (pad.ABS_HAT0X, 1)]:
            self.bridge._handle_axis(code, value, self.controls)
        for code in (pad.BTN_EAST, pad.BTN_SELECT, pad.BTN_NORTH, pad.BTN_SOUTH):
            self.button(code, 1)
            self.button(code, 2)
            self.button(code, 0)
        self.assertEqual(self.actions, [b"d", b"u", b"<", b">", b"b", b"r", b"s", b"a"])
        self.assertEqual(self.keyboard.events, [])

    def test_start_held_across_launch_and_individual_taps(self):
        self.button(pad.BTN_START, 1)
        self.controls.switch(b"G")
        self.button(pad.BTN_START, 0)
        self.button(pad.BTN_START, 1)
        self.button(pad.BTN_START, 0)
        self.advance(0.05)
        self.button(pad.BTN_SELECT, 1)
        self.advance(2)
        self.button(pad.BTN_SELECT, 0)
        self.assertEqual(self.actions, [b"a"])
        self.assertEqual(self.keyboard.events, [
            (pad.KEY_ENTER, True), (pad.KEY_ENTER, False),
            (pad.KEY_BACKSPACE, True), (pad.KEY_BACKSPACE, False),
        ])

    def test_shelf_buttons_and_hold_to_scroll_are_menu_only(self):
        self.controls.shelf = True
        for code in (0x133, 0x134, pad.BTN_TL, pad.BTN_TR):
            for value in (1, 2, 0):
                self.button(code, value)
        self.assertEqual(self.actions, [b"f", b"s", b"[", b"]"])
        self.assertEqual(self.keyboard.events, [])
        self.button(pad.BTN_DPAD_LEFT, 1)
        self.advance(.41)
        self.assertEqual(self.actions.count(b"<"), 1)
        self.advance(.02)
        self.advance(.15)
        self.button(pad.BTN_DPAD_LEFT, 0)
        self.advance(1)
        self.assertEqual(self.actions.count(b"<"), 3)
        self.bridge._handle_axis(pad.ABS_HAT0X, 1, self.controls)
        self.controls.switch(b"G")
        self.advance(1)
        self.assertEqual(self.actions.count(b">"), 1)
        for code in (pad.BTN_TL, pad.BTN_TR):
            self.button(code, 1)
            self.button(code, 0)
        self.assertEqual(self.keyboard.events, [
            (pad.KEY_A, True), (pad.KEY_A, False), (pad.KEY_S, True), (pad.KEY_S, False),
        ])

    def test_cancel_chord_then_hold_once_and_release_keys(self):
        self.controls.switch(b"G")
        self.button(pad.BTN_START, 1)
        self.button(pad.BTN_SELECT, 1)
        self.advance(1.49)
        self.button(pad.BTN_START, 0)
        self.advance(3)
        self.assertEqual(self.actions, [])
        self.assertEqual(self.keyboard.events, [])
        self.button(pad.BTN_SOUTH, 1)
        self.button(pad.BTN_START, 1)
        self.advance(1.51)
        self.advance(3)
        self.controls.switch(b"M")
        for code in (pad.BTN_SELECT, pad.BTN_START, pad.BTN_SOUTH):
            self.button(code, 2)
            self.button(code, 0)
        self.assertEqual(self.actions, [b"x"])
        self.assertEqual(self.keyboard.events, [(pad.KEY_X, True), (pad.KEY_X, False)])

    def test_late_second_button_releases_first(self):
        self.controls.switch(b"G")
        self.button(pad.BTN_SELECT, 1)
        self.advance(1)
        self.button(pad.BTN_START, 1)
        self.advance(1.5)
        self.assertEqual(self.actions, [b"x"])
        self.assertEqual(self.keyboard.events, [(pad.KEY_BACKSPACE, True), (pad.KEY_BACKSPACE, False)])

    def test_shelf_guide_and_chord_exit_without_escape_or_desktop_keys(self):
        self.controls.shelf = True
        for keys in ((pad.BTN_MODE,), (pad.BTN_START, pad.BTN_SELECT), (pad.BTN_SELECT, pad.BTN_START)):
            self.controls.switch(b"G")
            self.actions.clear()
            for key in keys:
                self.button(key, 1)
            self.advance(1.4)
            for key in keys:
                self.button(key, 0)
            self.assertEqual(self.actions, [b"h", b"c"])
            for key in keys:
                self.button(key, 1)
            self.advance(1.6)
            self.advance(2)
            self.assertEqual(self.actions, [b"h", b"c", b"h", b"x"])
            self.controls.switch(b"M")
            for key in keys:
                self.button(key, 0)
            self.assertEqual(self.keyboard.events, [])

    def test_game_keys_route_only_to_matching_window(self):
        pipe = PipeKeys(pad.X11Keyboard.SYMBOLS)
        with patch.object(os, "write") as out:
            pipe.send_key(pad.KEY_X, True)
            pipe.send_key(pad.KEY_X, False)
            pipe.send_key(pad.KEY_ESC, True)
            self.assertEqual([c.args[1] for c in out.call_args_list], [bytes([PRESS]), bytes([RELEASE])])
        display = HandheldDisplay.__new__(HandheldDisplay)
        display.game = Mock(id=42)
        display.codes = [53]
        display.root, display.owner, display.active = 1, 2, 3
        display.down = set()
        display.focus = Mock()
        display.emit = Mock()
        display.values = Mock(side_effect=[(91,), (92,), (7,), (92,), (42,), (92,)])
        display.send(PRESS, 92)
        display.send(PRESS, 92)
        display.emit.assert_not_called()
        display.focus.assert_called_once_with(42)
        display.send(PRESS, 92)
        display.send(RELEASE, 92)
        self.assertEqual([c.args for c in display.emit.call_args_list], [(0, True), (0, False)])

    def test_desktop_user_uses_xtest_without_uinput(self):
        with patch.object(os, "access", return_value=False), patch.object(pad.ct, "CDLL") as library, \
                patch.dict(os.environ, DISPLAY=":1"):
            x = library.return_value
            x.XKeysymToKeycode.return_value = 53
            with pad.open_keyboard({pad.KEY_X}) as keyboard:
                self.assertIsInstance(keyboard, pad.X11Keyboard)
                keyboard.send_key(pad.KEY_X, True)
                x.XTestFakeKeyEvent.assert_called_once_with(keyboard.display, 53, True, 0)
                x.XStringToKeysym.assert_called_once_with(b"x")
                keyboard.send_key(pad.KEY_X, False)
                x.XTestFakeKeyEvent.assert_called_with(keyboard.display, 53, False, 0)
            x.XCloseDisplay.assert_called_once()
        with patch.object(os, "access", return_value=True):
            self.assertIsInstance(pad.open_keyboard({pad.KEY_X}), pad.VirtualKeyboard)


class LauncherTest(unittest.TestCase):
    def test_kernel_button_snapshot_for_both_exit_shortcuts(self):
        self.app.pad_state = Mock()
        with patch.object(launcher.fcntl, "ioctl") as ioctl:
            for keys, expected in [([pad.BTN_START], False), ([pad.BTN_SELECT], False),
                                   ([pad.BTN_START, pad.BTN_SELECT], True), ([pad.BTN_MODE], True)]:
                ioctl.return_value = sum(1 << code for code in keys).to_bytes(64, "little")
                self.assertEqual(self.app.exit_pressed(), expected)
            ioctl.side_effect = OSError("unplugged")
            self.assertFalse(self.app.exit_pressed())

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "A.gba").touch()
        (self.root / "B with space.GBA").touch()
        with patch.object(sys, "argv", ["test", "--no-gamepad", "--rom-dir", temp.name]):
            self.app = launcher.Launcher(launcher.parse_args())
        launch = self.root / "fake-game.sh"
        launch.write_text('test "$1" = --keep-existing || exit 1\necho "$2"\nexec sleep 30\n')
        scripts = patch.multiple(launcher, LAUNCH=launch, GAME_LOG=self.root / "game.log")
        scripts.start()
        self.addCleanup(scripts.stop)
        self.addCleanup(self.app.return_to_menu)
        self.addCleanup(self.app.disconnect)
        self.app.refresh()

    def test_scan_refresh_page_and_confirm(self):
        nested = self.root / "folder"
        nested.mkdir()
        (nested / "test.gbc").touch()
        (nested / "test.sav").touch()
        self.assertEqual(len(launcher.scan_roms(self.root, 1)), 2)
        self.app.action("r")
        self.assertEqual(len(self.app.roms), 3)
        self.app.action("u")
        self.assertEqual(self.app.index, 2)
        self.app.action("<")
        self.assertEqual(self.app.index, 0)
        self.app.action(">")
        self.assertEqual(self.app.index, 2)
        with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "status")):
            self.app.action("s")
        self.assertTrue(self.app.showing_status)
        self.app.action("b")
        self.assertFalse(self.app.showing_status)
        self.assertFalse(self.app.confirm_quit)
        self.app.action("b")
        self.app.action("b")
        self.assertTrue(self.app.running)
        self.app.action("b")
        self.app.action("a")
        self.assertFalse(self.app.running)

    def test_keyboard_failure_and_natural_exit(self):
        self.app.action("9")
        self.assertIsNone(self.app.game)
        launcher.LAUNCH.write_text("exit 2\n")
        self.app.action("1")
        self.app.game.wait(timeout=2)
        self.app.return_to_menu()
        self.assertIn("exited (2)", self.app.message)
        launcher.LAUNCH.write_text("exit 0\n")
        self.app.action("2")
        self.app.game.wait(timeout=2)
        self.app.return_to_menu()
        self.assertEqual(self.app.index, 1)
        self.assertEqual(self.app.message, "")

    def test_disconnect_and_reconnect_during_game(self):
        self.app.args.no_gamepad = False
        self.app.play()
        game = self.app.game
        # 原来的手柄进程关闭管道。重新探测时返回新设备，检查它收到了游戏模式。
        self.app.pad = subprocess.Popen(["true"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        detect = self.root / "detect.sh"
        detect.write_text('echo "$0"\n')
        helper = self.root / "new-pad.py"
        helper.write_text(
            "import os\n"
            "os.write(1, b'!')\n"
            "assert os.read(0, 1) == b'G'\n"
            "os.write(1, b'x')\n"
            "assert os.read(0, 1) == b'M'\n"
            "os.write(1, b'ba')\n"
        )
        with patch.multiple(launcher, HANDHELD=detect, BRIDGE=helper), \
                patch.object(os, "access", side_effect=lambda path, mode: str(path) != "/dev/uinput"), \
                open(os.devnull) as no_keyboard, \
                patch.multiple(sys, stdin=no_keyboard, stdout=io.StringIO()):
            self.app.run()
        self.assertFalse(self.app.running)
        self.assertIsNone(self.app.game)
        self.assertIsNotNone(game.poll())

    def test_no_controller_or_permission_at_login_sets_retry_without_sudo(self):
        self.app.args.no_gamepad = False
        with patch.object(subprocess, "run") as detect, patch.object(subprocess, "Popen") as spawn, \
                patch.object(os, "access", return_value=False):
            for device in ("", str(self.root / "A.gba")):
                detect.return_value = subprocess.CompletedProcess([], 0, device, "")
                self.app.connect()
                self.assertIsNotNone(self.app.retry_at)
                self.assertIsNone(self.app.pad)
                self.assertIn("--resolve-gamepad", detect.call_args.args[0])
            self.assertEqual(detect.call_count, 2)
            spawn.assert_not_called()

    def test_empty_directory_and_missing_selection(self):
        self.app.roms[0].unlink()
        self.app.action("a")
        self.assertIsNone(self.app.game)
        self.assertEqual(len(self.app.roms), 1)
        self.app.roms[0].unlink()
        self.app.action("r")
        self.app.action("a")
        self.assertEqual(self.app.roms, [])
        self.assertIsNone(self.app.game)

    def test_evdev_to_game_and_back_twice(self):
        reader, writer = os.pipe()
        self.addCleanup(os.close, writer)
        self.app.pad = subprocess.Popen(
            [sys.executable, __file__, "--fake-bridge", str(reader)], pass_fds=(reader,),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0,
        )
        os.close(reader)

        def event(code, value):
            os.write(writer, struct.pack(pad.INPUT_EVENT_FORMAT, 0, 0, pad.EV_KEY, code, value))

        def receive():
            stream = self.app.pad.stdout
            self.assertTrue(select.select([stream], [], [], 3)[0], "bridge timed out")
            action = stream.read(1)
            self.assertTrue(action, "bridge closed unexpectedly")
            return action.decode("ascii")

        self.assertEqual(receive(), "!")
        event(pad.BTN_DPAD_DOWN, 1)
        event(pad.BTN_DPAD_DOWN, 0)
        self.app.action(receive())
        for _ in range(2):
            event(pad.BTN_SOUTH, 1)
            event(pad.BTN_SOUTH, 0)
            self.app.action(receive())
            game = self.app.game
            self.assertIsNotNone(game)
            event(pad.BTN_SELECT, 1)
            event(pad.BTN_START, 1)
            action = receive()  # 长按期间没有重复事件
            self.assertEqual(action, "x")
            self.assertIn("B with space.GBA", launcher.GAME_LOG.read_text())
            self.app.action(action)
            self.assertIsNotNone(game.poll())
            self.assertIsNone(self.app.game)
            self.assertEqual(self.app.index, 1)
            event(pad.BTN_START, 0)
            event(pad.BTN_SELECT, 0)
        helper = self.app.pad
        self.app.disconnect()
        self.assertEqual(helper.returncode, 0)


class LibraryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.state = self.root / "state/menu.json"
        self.games = [self.root / name for name in ("A.gba", "B.gba", "子目录/A.gba")]
        self.lib = Library(self.root, self.state)
        self.lib.rebuild(self.games)

    def test_navigation_empty_tabs_and_demo_restore(self):
        lib = self.lib
        lib.move(-1)
        self.assertEqual(lib.selected, self.games[-1])
        lib.switch(1)
        lib.move(1)
        self.assertIsNone(lib.selected)
        lib.switch(demo=True)
        self.assertEqual(lib.selected, ART / "dusk-drive.png")
        lib.move(1)
        lib.toggle_favorite()
        self.assertFalse(self.state.exists())
        lib.switch()
        self.assertIsNone(lib.selected)
        lib.switch(-1)
        self.assertEqual(lib.selected, self.games[-1])
        lib.rebuild([self.games[1]])
        lib.move(-1)
        self.assertEqual(lib.selected, self.games[1])

    def test_recent_and_favorites_use_relative_paths_across_restarts(self):
        lib = self.lib
        lib.move(-1)
        lib.toggle_favorite()
        lib.motion = lib.colors = False
        for i in (1, 0, 2, 1):
            lib.played(self.games[i])
        other = Library(self.root, self.state)
        self.assertFalse(other.motion or other.colors)
        other.rebuild(self.games)
        other.switch(1)
        self.assertEqual(other.items, [self.games[i] for i in (1, 2, 0)])
        other.rebuild(self.games[1:])
        self.assertEqual(other.items, self.games[1:])
        other.switch(1)
        self.assertEqual(other.items, [self.games[2]])
        other.toggle_favorite()
        self.assertIsNone(other.selected)
        self.assertFalse(Library(self.root, self.state).favorites)

    def test_cover_paths_and_invalid_state(self):
        self.state.parent.mkdir()
        self.state.write_text("invalid")
        self.assertTrue(Library(self.root, self.state).colors)
        cover_dir = self.root / "covers"
        cover_dir.mkdir()
        shutil.copy(ART / "skyvale.png", cover_dir / "A.PNG")
        self.assertEqual(list(covers(self.games[0])), [cover_dir / "A.PNG"])
        self.assertEqual(list(covers(self.games[2])), [])
        for path in DEMO:
            self.assertEqual(path.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")


class CursorTest(unittest.TestCase):
    def test_only_focused_fullscreen_game_hides_cursor(self):
        # 模拟桌面、窗口游戏、全屏、切出、切回、退出和没有活动窗口。
        cursor = GameCursor.__new__(GameCursor)
        cursor.fixes = Mock()
        cursor.x = Mock()
        cursor.hidden = False
        cursor.display = object()
        cursor.root, cursor.active, cursor.owner, cursor.state, cursor.fullscreen = range(1, 6)
        props = {(10, cursor.owner): (123,), (11, cursor.owner): (456,),
                 (11, cursor.state): (cursor.fullscreen,)}
        cursor.values = lambda window, atom: props.get((window, atom), ())

        for active, state, expected in (
            (11, (), False), (10, (), False), (10, (5,), True), (10, (5,), True),
            (11, (5,), False), (10, (5,), True), (10, (), False), (0, (), False),
        ):
            props[cursor.root, cursor.active] = (active,)
            props[10, cursor.state] = state
            cursor.hide(cursor.in_game(123))
            self.assertEqual(cursor.hidden, expected)
        self.assertEqual(cursor.fixes.XFixesHideCursor.call_count, 2)
        self.assertEqual(cursor.fixes.XFixesShowCursor.call_count, 2)


class DisplayOutputTest(unittest.TestCase):
    def test_connected_outputs(self):
        hdmi = "HDMI-1 connected primary 800x480+0+0 (normal)"
        panel = "LVDS-1 connected 800x480+800+0 (normal)"
        for query, name, primary in (
            ("HDMI-1 disconnected\n" + panel, "LVDS-1", False),
            ("LVDS-1 connected (normal)", "LVDS-1", False),
            (hdmi + "\nLVDS-1 disconnected", "HDMI-1", False),
            (hdmi + "\nLVDS-1 connected (normal)", "HDMI-1", False),
            (hdmi + "\n" + panel, "LVDS-1", True),
            (panel + "\n" + hdmi, "LVDS-1", True),
            ("DP-1 connected 1024x768+0+0\n" + hdmi, "HDMI-1", False),
        ):
            with self.subTest(query=query):
                args = ["xrandr", "--output", name, "--mode", "800x480"]
                self.assertEqual(display_command(query, "800x480"),
                                 args + (["--primary"] if primary else []))
        self.assertIsNone(display_command("LVDS-1 disconnected", "800x480"))

    @patch("gba_display.time.sleep")
    @patch("gba_display.subprocess.run")
    def test_login_waits_for_x11_only(self, run, sleep):
        panel = Mock(returncode=0, stdout="LVDS-1 connected primary 800x480+0+0")
        run.side_effect = [panel, Mock(returncode=0)]
        self.assertEqual(set_display_mode("800x480", 15), 0)
        sleep.assert_not_called()
        run.side_effect = [Mock(returncode=1), panel, Mock(returncode=2)]
        self.assertEqual(set_display_mode("640x480", 15), 2)
        sleep.assert_called_once_with(1)
        run.assert_called_with(["xrandr", "--output", "LVDS-1", "--mode", "640x480"])

    def test_game_launch_selects_display_before_starting_emulator(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            rom = root / "test game.gba"
            rom.touch()
            auth = root / "Xauthority"
            auth.touch()
            for name, body in {
                "xrandr": 'if [ "$1" = --query ]; then echo "$OUTPUTS"; else echo "$*"; exit "$RC"; fi',
                "mgba-qt": 'echo "game $*"',
            }.items():
                tool = root / name
                tool.write_text("#!/bin/bash\n" + body + "\n")
                tool.chmod(0o755)
            env = dict(os.environ, PATH=f"{temp}:/usr/bin:/bin", DISPLAY=":41", XAUTHORITY=str(auth))
            command = ["bash", launcher.SCRIPTS / "launch-gba.sh", "--windowed", "--keep-existing", rom]
            hdmi = "HDMI-1 connected primary 800x480+0+0"
            dual = hdmi + "\nLVDS-1 connected 800x480+800+0"
            for query, expected, rc in ((hdmi, "HDMI-1 --mode 800x480", 0),
                                        (dual, "LVDS-1 --mode 800x480 --primary", 0),
                                        (dual, "LVDS-1 --mode 800x480 --primary", 2)):
                with self.subTest(query=query, rc=rc):
                    result = subprocess.run(command, env=dict(env, OUTPUTS=query, RC=str(rc)),
                                            text=True, capture_output=True, timeout=10)
                    self.assertEqual(result.returncode, rc, result.stderr)
                    lines = result.stdout.splitlines()
                    output, game = "--output " + expected, f"game --scale 3 {rom}"
                    self.assertIn(output, lines)
                    if rc:
                        self.assertNotIn(game, lines)
                    else:
                        self.assertLess(lines.index(output), lines.index(game))


class AutostartTest(unittest.TestCase):
    def test_user_service_install_reinstall_and_disable(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for tool in ("systemctl", "konsole", "mgba-qt", "xrandr", "sleep"):
                path = root / tool
                path.write_text('#!/bin/bash\necho "$0 $*" >> "$XDG_CONFIG_HOME/calls"\n')
                path.chmod(0o755)
            env = dict(os.environ, XDG_CONFIG_HOME=temp, XDG_RUNTIME_DIR=temp, PATH=f"{temp}:/usr/bin:/bin")
            command = ["bash", launcher.SCRIPTS / "gba-autostart.sh"]
            service = root / "systemd/user/rk3566-gba-launcher.service"
            # 无真实 systemd、桌面、手柄或系统库时也可以检查生成的服务。
            python = root / "python3"
            python.write_text("#!/bin/bash\nexit 0\n")
            python.chmod(0o755)
            fonts = root / "fc-list"
            fonts.write_text("#!/bin/bash\necho 'test font'\n")
            fonts.chmod(0o755)
            for action in ("install", "install", "disable"):
                subprocess.run([*command, action], env=env, check=True, capture_output=True)
            unit = service.read_text()
            self.assertIn("PartOf=graphical-session.target", unit)
            self.assertIn("WantedBy=xdg-desktop-autostart.target", unit)
            self.assertIn("NoNewPrivileges=yes", unit)
            self.assertIn("Restart=always", unit)
            for name in ("plasma-plasmashell", "plasma-krunner"):
                override = service.parent / f"{name}.service.d/60-rk3566-gba.conf"
                self.assertIn("ConditionPathExists=|%t/rk3566-gba-desktop", override.read_text())
            self.assertIn(str(launcher.SCRIPTS / "gba-autostart.sh"), unit)
            calls = (root / "calls").read_text()
            self.assertEqual(calls.count("--user enable rk3566-gba-launcher.service"), 2)
            self.assertIn("--user disable rk3566-gba-launcher.service", calls)
            self.assertNotIn("restart", calls)
            self.assertNotIn("stop", calls)
            pgrep = root / "pgrep"
            pgrep.write_text('#!/bin/bash\nexit "$NO_GAME"\n')
            pgrep.chmod(0o755)
            for idle in ("0", "1"):
                subprocess.run([*command, "update"], env=dict(env, NO_GAME=idle), check=True, capture_output=True)
                calls = (root / "calls").read_text()
                self.assertEqual(calls.count("--user restart rk3566-gba-launcher.service"), int(idle))
            subprocess.run([*command, "desktop"], env=dict(env, NO_GAME="1"), check=True, capture_output=True)
            self.assertTrue((root / "rk3566-gba-desktop").exists())
            self.assertIn("--user start plasma-plasmashell.service", (root / "calls").read_text())
            subprocess.run([*command, "start"], env=env, check=True, capture_output=True)
            self.assertFalse((root / "rk3566-gba-desktop").exists())
            service.write_text("existing user service\n")
            result = subprocess.run([*command, "install"], env=env, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(service.read_text(), "existing user service\n")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--fake-bridge"]:
        fake_bridge(int(sys.argv[2]))
    else:
        unittest.main()
