"""离屏运行真实图形菜单，无需 X11、ROM 或实体手柄。"""

import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PyQt5.QtWidgets import QApplication
from PyQt5.QtTest import QTest
from gba_library import ART
from gba_menu import FADE, NEUTRAL, Menu, artwork, card_positions


class MenuTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication(["menu-test"])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        state = patch.dict(os.environ, XDG_STATE_HOME=tmp.name)
        state.start()
        self.addCleanup(state.stop)
        roms = [self.root / name for name in ("第一款.gba", "second.gbc", "third.zip")]
        for rom, art in zip(roms, ("skyvale", "dusk-drive", "moon-keep")):
            rom.touch()
            shutil.copy(ART / (art + ".png"), rom.with_suffix(".png"))
        self.session = SimpleNamespace(
            args=SimpleNamespace(rom_dir=self.root, swap_ab=False, no_gamepad=True, exit_hold=1.5),
            roms=roms, pad=None, game=None, running=True, retry_at=None, message="",
            refresh=Mock(), connect=Mock(), play=Mock(), return_to_menu=Mock(),
            exit_pressed=Mock(return_value=False),
        )
        self.menu = Menu(self.session)
        self.addCleanup(self.menu.deleteLater)
        self.addCleanup(self.menu.poll.stop)
        self.addCleanup(self.menu.animation.stop)
        self.menu.resize(800, 480)
        self.menu.show()
        self.lib = self.menu.library

    def test_scroll_color_and_settings(self):
        menu = self.menu
        menu.started -= FADE
        first = menu.grab().toImage()
        menu.action(">")
        self.assertEqual(menu.shift, 1)
        self.assertTrue(menu.animation.isActive())
        halfway = menu.background(menu.started + FADE/2)
        self.assertNotIn(halfway, [menu.old, menu.target])
        menu.started -= FADE
        menu.frame()
        self.assertFalse(menu.animation.isActive())
        second = menu.grab().toImage()
        self.assertNotEqual(first.pixel(8, 8), second.pixel(8, 8))
        self.assertNotEqual(first.pixel(400, 208), second.pixel(400, 208))
        for key in ("s", "d", "a", "d", "a", "b", "<"):
            menu.action(key)
        self.assertFalse(self.lib.motion or self.lib.colors)
        self.assertFalse(menu.animation.isActive())
        self.assertEqual(menu.target, NEUTRAL)
        self.assertEqual(menu.shift, 0)

    def test_game_return_preserves_selection_and_recent(self):
        menu = self.menu
        menu.action(">")
        menu.action("f")
        self.session.play.side_effect = lambda: setattr(self.session, "game", Mock())
        self.session.return_to_menu.side_effect = lambda: setattr(self.session, "game", None)
        menu.action("a")
        self.assertTrue(menu.isVisible())
        self.assertEqual(menu.playing, self.session.roms[1])
        self.assertEqual(self.session.index, 1)
        menu.action(">")
        menu.action("x")
        self.session.return_to_menu.assert_called_once()
        self.assertTrue(menu.isVisible())
        self.assertIsNone(menu.playing)
        self.assertEqual(self.lib.index, 1)
        for _ in range(2):
            menu.action("]")
            self.assertEqual(self.lib.items, [self.session.roms[1]])
        menu.action("f")
        self.assertIsNone(self.lib.selected)
        self.assertFalse(menu.grab().isNull())

    def test_refresh_missing_cover_and_demo_do_not_launch(self):
        menu = self.menu
        self.session.roms = self.session.roms[:1]
        self.session.roms[0].with_suffix(".png").write_bytes(b"bad")
        menu.action("r")
        image = artwork(self.lib.selected)[0]
        self.assertFalse(image.isNull())
        self.assertEqual(len(self.lib.items), 1)
        menu.action("s")
        menu.action("a")
        self.assertTrue(self.lib.demo)
        for key in (">", "a", "f", "]", "b"):
            menu.action(key)
        self.assertFalse(self.lib.demo)
        self.session.play.assert_not_called()
        self.assertFalse(self.lib.recent or self.lib.favorites)
        self.assertEqual(self.lib.selected, self.session.roms[0])

    def test_card_layout(self):
        for n in (1, 2, 3, 100):
            for index in (0, n - 1):
                cards = card_positions(n, index, 0)
                self.assertEqual(len(set(i for i, _ in cards)), min(3, n))
                self.assertEqual(cards[-1], (index, 0))
        self.assertIn((0, -.5), card_positions(3, 1, .5))
        self.assertIn((1, .5), card_positions(3, 1, .5))

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux gamepad pipe")
    def test_qt_pipe_and_fullscreen_backdrop_survive_game(self):
        def wait_playing(expected):
            deadline = time.monotonic() + 2
            while bool(self.menu.playing) != expected and time.monotonic() < deadline:
                QTest.qWait(10)
            self.assertEqual(bool(self.menu.playing), expected)
            self.assertTrue(self.menu.isVisible())

        read_fd, write_fd = os.pipe()
        with os.fdopen(read_fd, "rb") as stream, os.fdopen(write_fd, "wb", buffering=0) as pad:
            self.session.pad = SimpleNamespace(stdout=stream)
            self.menu.connect_pad()
            game = Mock()
            game.poll.return_value = None
            self.session.play.side_effect = lambda: setattr(self.session, "game", game)
            self.session.return_to_menu.side_effect = lambda: setattr(self.session, "game", None)
            try:
                pad.write(b">fa")
                wait_playing(True)
                self.assertTrue(self.lib.favorite())
                pad.write(b"x")
                wait_playing(False)
                self.assertEqual(self.lib.selected, self.session.roms[1])
            finally:
                self.menu.release_notifier()

    def test_back_cannot_exit_and_short_hold_can_be_cancelled(self):
        self.menu.action("]")
        self.menu.action("b")
        self.assertEqual(self.lib.tab, 0)
        self.menu.action("b")
        self.assertEqual(self.menu.overlay, "")
        self.assertFalse(self.menu.close())
        self.session.game = Mock()
        self.session.pad = Mock()
        self.menu.action("h")
        self.menu.check_hold()
        self.assertTrue(self.menu.progress.isVisible())
        self.menu.action("c")
        self.assertFalse(self.menu.progress.isVisible())
        self.session.return_to_menu.assert_not_called()
        self.menu.playing = self.lib.selected
        self.session.exit_pressed.return_value = True
        self.session.return_to_menu.side_effect = lambda: setattr(self.session, "game", None)
        self.menu.check_hold()
        self.menu.physical_hold -= 1.6
        self.assertTrue(self.menu.check_hold())
        self.session.return_to_menu.assert_called_once()


if __name__ == "__main__":
    unittest.main()
