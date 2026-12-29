"""Linux / WSL 下模拟 evdev、虚拟键盘和游戏进程，无需外设或 sudo。"""

import importlib
import io
import os
from pathlib import Path
import select
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import gba_launcher as launcher
from gba_cursor import GameCursor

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


class AutostartTest(unittest.TestCase):
    def test_user_service_install_reinstall_and_disable(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for tool in ("systemctl", "konsole", "mgba-qt", "xrandr", "sleep"):
                path = root / tool
                path.write_text('#!/bin/bash\necho "$0 $*" >> "$XDG_CONFIG_HOME/calls"\n')
                path.chmod(0o755)
            env = dict(os.environ, XDG_CONFIG_HOME=temp, PATH=f"{temp}:/usr/bin:/bin")
            command = ["bash", launcher.SCRIPTS / "gba-autostart.sh"]
            service = root / "systemd/user/rk3566-gba-launcher.service"
            # 无真实 systemd、桌面、手柄或系统库时也可以检查生成的服务。
            python = root / "python3"
            python.write_text("#!/bin/bash\nexit 0\n")
            python.chmod(0o755)
            for action in ("install", "install", "disable"):
                subprocess.run([*command, action], env=env, check=True, capture_output=True)
            unit = service.read_text()
            self.assertIn("PartOf=graphical-session.target", unit)
            self.assertIn("WantedBy=xdg-desktop-autostart.target", unit)
            self.assertIn("NoNewPrivileges=yes", unit)
            self.assertIn(str(launcher.SCRIPTS / "gba-autostart.sh"), unit)
            calls = (root / "calls").read_text()
            self.assertEqual(calls.count("--user enable rk3566-gba-launcher.service"), 2)
            self.assertIn("--user disable rk3566-gba-launcher.service", calls)
            self.assertNotIn("restart", calls)
            self.assertNotIn("stop", calls)
            service.write_text("existing user service\n")
            result = subprocess.run([*command, "install"], env=env, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(service.read_text(), "existing user service\n")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--fake-bridge"]:
        fake_bridge(int(sys.argv[2]))
    else:
        unittest.main()
