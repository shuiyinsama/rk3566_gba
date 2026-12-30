#!/usr/bin/env python3
"""Radxa CM3 启动器。图形菜单和终端菜单共用手柄、模拟器及会话锁。"""

from __future__ import annotations

import argparse
import fcntl
import os
import select
import shutil
import signal
import subprocess
import sys
import time
import unicodedata
from pathlib import Path


SCRIPTS = Path(__file__).resolve().parent
HANDHELD = SCRIPTS / "gba-handheld.sh"
BRIDGE = SCRIPTS / "gamepad-keyboard-bridge.py"
LAUNCH = SCRIPTS / "launch-gba.sh"
GAME_LOG = Path("/tmp/rk3566-gba-mgba.log")
EXTENSIONS = {".gba", ".gb", ".gbc", ".zip"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="gba-launcher.sh", description="RK3566 GBA Launcher v0.5",
        epilog="D-pad / stick: move or page | A / Start: play | Select: refresh | B: back / quit. "
               "Hold Start + Select in a game to return. Keyboard: number, r, s, x, q + Enter.",
    )
    parser.add_argument("--gui", action="store_true", help="Fullscreen cover shelf (PyQt5)")
    parser.add_argument("--rom-dir", default=os.getenv("RK3566_GBA_ROM_DIR", "/home/radxa/roms/gba"))
    parser.add_argument("--depth", type=int, default=os.getenv("RK3566_GBA_LAUNCHER_SCAN_DEPTH", "2"))
    parser.add_argument("--event", default=os.getenv("RK3566_GBA_GAMEPAD_EVENT", "auto"))
    parser.add_argument("--no-gamepad", action="store_true", help="Keyboard only, no hotplug detection")
    parser.add_argument("--swap-ab", action="store_true", help="Swap A/B in menu and game")
    parser.add_argument("--exit-hold", type=float, metavar="SEC",
                        default=os.getenv("RK3566_GBA_EXIT_HOLD", "1.5"),
                        help="Start + Select hold time in seconds (0.5 to 10, default 1.5)")
    parser.add_argument("--timeout", type=int, default=os.getenv("RK3566_GBA_STOP_TIMEOUT", "8"),
                        help="Seconds to wait for mGBA to stop")
    args = parser.parse_args()
    if not args.rom_dir or args.depth < 1 or args.timeout < 1 or not 0.5 <= args.exit_hold <= 10:
        parser.error("Check --rom-dir, --depth >= 1, --timeout >= 1 and --exit-hold (0.5 to 10)")
    args.rom_dir = Path(args.rom_dir).expanduser().absolute()
    return args


def scan_roms(root: Path, depth: int) -> list[Path]:
    roms = []
    for directory, folders, names in os.walk(root):
        folder = Path(directory)
        if len(folder.relative_to(root).parts) + 1 >= depth:
            folders.clear()
        for name in names:
            path = folder / name
            if path.suffix.lower() in EXTENSIONS and path.is_file() and not path.is_symlink():
                roms.append(path)
    return sorted(roms, key=lambda path: str(path).casefold())


def fit_title(path: Path) -> str:
    """限制小屏上的文件名宽度，保证高亮行和按键提示同屏可见。"""
    width = shutil.get_terminal_size().columns - 9
    title = ""
    for char in str(path):
        width -= 2 if unicodedata.east_asian_width(char) in ("F", "W") else 1
        if width < 0:
            return title + "~"
        title += char if char.isprintable() else " "
    return title


class Launcher:
    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.roms: list[Path] = []
        self.index = 0
        self.confirm_quit = False
        self.showing_status = False
        self.pad: subprocess.Popen | None = None
        self.pad_state = None
        self.retry_at: float | None = None
        self.game: subprocess.Popen | None = None
        self.pad_label = "Keyboard only"
        self.message = ""
        self.running = True

    def connect(self) -> None:
        if self.args.no_gamepad or self.pad:
            return
        self.retry_at = None
        env = dict(os.environ, RK3566_GBA_GAMEPAD_EVENT=self.args.event)
        result = subprocess.run(["bash", HANDHELD, "--resolve-gamepad"], env=env,
                                text=True, capture_output=True)
        event = result.stdout.strip()
        if result.returncode or not event or not Path(event).exists():
            self.pad_label = result.stderr.strip() or "Waiting for gamepad..."
            self.retry_at = time.monotonic() + 2
            return
        if not os.access(event, os.R_OK):
            # 开机和热插拔时，桌面可能尚未给当前用户分配手柄访问权限。
            self.pad_label = f"Waiting for access to {event}..."
            self.retry_at = time.monotonic() + 2
            return

        command = ["python3", str(BRIDGE), "--launcher", str(self.args.exit_hold), "--event", event, "--grab"]
        if self.args.gui:
            command.append("--shelf")
        if self.args.swap_ab:
            command.append("--swap-ab")
        try:
            self.pad = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)
            ready, _, _ = select.select([self.pad.stdout], [], [], 5)
            if not ready or self.pad.stdout.read(1) != b"!":
                self.disconnect(retry=True)
                return
            self.pad_label = f"Gamepad: {event}"
            if self.args.gui:
                # 即使桥接管道错过了一个按下事件，也能从内核确认退出组合。
                try:
                    self.pad_state = open(event, "rb", buffering=0)
                except OSError:
                    pass
            if self.game:
                self.mode(b"G")
        except OSError as exc:
            self.disconnect(retry=True)
            self.pad_label = f"Gamepad unavailable: {exc}"

    def disconnect(self, *, retry: bool = False) -> None:
        if self.pad_state:
            self.pad_state.close()
            self.pad_state = None
        if self.pad:
            # 关闭管道让映射进程主动释放所有键和设备。
            self.pad.stdin.close()
            self.pad.stdout.close()
            try:
                self.pad.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.pad.terminate()
                self.pad.wait(timeout=2)
            self.pad = None
        self.retry_at = time.monotonic() + 1 if retry else None
        self.pad_label = "Gamepad offline. Retrying..." if retry else "Keyboard only"

    def exit_pressed(self) -> bool:
        if not self.pad_state:
            return False
        try:
            # EVIOCGKEY(64)，只检查当前手柄的 View、Menu 和 Xbox 键。
            state = fcntl.ioctl(self.pad_state, 0x80404518, bytes(64))
        except OSError:
            return False
        buttons = int.from_bytes(state, "little")
        view, menu, guide = 1 << 0x13A, 1 << 0x13B, 1 << 0x13C
        return bool(buttons & guide or (buttons & view and buttons & menu))

    def mode(self, code: bytes) -> None:
        if self.pad:
            try:
                self.pad.stdin.write(code)
            except BrokenPipeError:
                self.disconnect(retry=True)

    def refresh(self) -> None:
        selected = self.roms[self.index] if self.roms else None
        self.roms = scan_roms(self.args.rom_dir, self.args.depth)
        self.index = self.roms.index(selected) if selected in self.roms else 0

    @staticmethod
    def page_size() -> int:
        return max(1, shutil.get_terminal_size().lines - 8)

    def draw(self) -> None:
        if sys.stdout.isatty():
            print("\033[2J\033[H", end="")
        print(f"RK3566 GBA Launcher v0.5    {self.pad_label}")
        if self.game:
            print(f"Playing: {fit_title(self.roms[self.index].relative_to(self.args.rom_dir))}")
            print(f"Hold Start + Select {self.args.exit_hold:g}s to return  |  keyboard: x + Enter")
        elif self.showing_status:
            print(self.message)
            print("Press a menu button to return.", flush=True)
            return
        else:
            count = len(self.roms)
            print(f"{self.args.rom_dir}  [{self.index + 1 if count else 0}/{count}]")
            page = self.page_size()
            start = self.index // page * page
            for i in range(start, min(start + page, count)):
                title = fit_title(self.roms[i].relative_to(self.args.rom_dir))
                row = f"{'>' if i == self.index else ' '} {i + 1:3}. {title}"
                print(f"\033[7m{row}\033[0m" if i == self.index and sys.stdout.isatty() else row)
            if not count:
                print("No ROM files found (.gba .gb .gbc .zip).")
            a, b = ("B", "A") if self.args.swap_ab else ("A", "B")
            if self.confirm_quit:
                print(f"Quit launcher?   [{a}] Yes   [{b}] Cancel")
            else:
                print(f"Up/Down: move  Left/Right: page  {a}/Start: play  {b}: quit")
                print("Select: refresh  Y/RB: status")
            print("Keyboard: number + Enter  [r] refresh  [s] status  [q] quit")
        print(self.message, flush=True)

    def play(self) -> None:
        if not self.roms:
            return
        rom = self.roms[self.index]
        if not rom.is_file():
            self.message = "ROM no longer available."
            self.refresh()
            return
        # 前台脚本最终 exec mgba-qt，因此 Popen 持有的就是本次游戏的 PID。
        # 不按进程名批量停止，也不再经由 handheld start 开第二份手柄映射。
        try:
            with GAME_LOG.open("w") as log:
                self.game = subprocess.Popen(["bash", LAUNCH, "--keep-existing", rom],
                                             stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
        except OSError as exc:
            self.message = f"Launch failed: {exc}"
            return
        self.mode(b"G")

    def return_to_menu(self) -> None:
        game = self.game
        if game is None:
            return
        if game.poll() is None:
            game.terminate()
            try:
                game.wait(timeout=self.args.timeout)
            except subprocess.TimeoutExpired:
                game.kill()
                game.wait()
                self.message = "mGBA did not respond and was killed."
        elif game.returncode:
            self.message = f"mGBA exited ({game.returncode}). See {GAME_LOG}"
        self.game = None
        self.mode(b"M")
        self.refresh()

    def action(self, key: str) -> None:
        self.message = ""
        if self.game:
            if key == "x":
                self.return_to_menu()
            elif key == "r" and not self.pad:
                self.connect()
            return
        if key == "q":
            self.running = False
        elif self.showing_status:
            self.showing_status = False
        elif self.confirm_quit:
            self.confirm_quit = False
            if key == "a":
                self.running = False
        elif key == "b":
            self.confirm_quit = True
        elif key in ("u", "d", "<", ">") and self.roms:
            if key in ("u", "d"):
                self.index = (self.index + (1 if key == "d" else -1)) % len(self.roms)
            else:
                step = self.page_size() * (1 if key == ">" else -1)
                self.index = min(len(self.roms) - 1, max(0, self.index + step))
        elif key == "r":
            self.refresh()
            self.connect()
        elif key == "a":
            self.play()
        elif key.isdecimal() and len(key) < 10 and 1 <= int(key) <= len(self.roms):
            self.index = int(key) - 1
            self.play()
        elif key == "s":
            self.showing_status = True
            session = subprocess.run(["bash", SCRIPTS / "gba-session.sh", "status"],
                                     text=True, stdout=subprocess.PIPE)
            self.message = session.stdout.rstrip()
        elif key == "x":
            self.message = "No launcher game running."
        else:
            self.message = "Invalid selection."

    def run(self) -> None:
        self.refresh()
        self.connect()
        self.draw()
        keyboard = True
        while self.running and (keyboard or self.pad or self.game or self.retry_at is not None):
            readers = [sys.stdin] if keyboard else []
            if self.pad:
                readers.append(self.pad.stdout)
            timeout = 0.2 if self.game else None
            if self.retry_at is not None:
                timeout = min(timeout or 2, max(0, self.retry_at - time.monotonic()))
            ready, _, _ = select.select(readers, [], [], timeout)
            if self.pad and self.pad.stdout in ready:
                action = self.pad.stdout.read(1)
                if action:
                    self.action(action.decode("ascii"))
                else:
                    self.disconnect(retry=True)
            if sys.stdin in ready:
                line = sys.stdin.readline()
                keyboard = bool(line)
                key = line.strip().lower()
                if key or self.showing_status:
                    self.action(key)
            if self.game and self.game.poll() is not None:
                self.return_to_menu()
            elif self.retry_at is not None and time.monotonic() >= self.retry_at:
                # 热插拔可能改变 event 编号。
                previous = self.pad_label
                self.connect()
                if not ready and self.pad_label == previous:
                    continue
            elif not ready:
                continue
            if self.running:
                self.draw()


def main() -> None:
    launcher = Launcher(parse_args())
    # KDE 开机恢复和手动启动可能同时发生，只让一个菜单接管手柄。
    runtime = Path(os.getenv("XDG_RUNTIME_DIR") or Path.home() / ".cache")
    runtime.mkdir(exist_ok=True)
    lock = (runtime / "rk3566-gba-launcher.lock").open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("GBA Launcher is already running.", file=sys.stderr)
        lock.close()
        return

    def stop(_signum, _frame):
        if launcher.args.gui:
            launcher.running = False
            return
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGHUP, stop)
    try:
        if launcher.args.gui:
            from gba_menu import run_menu
            run_menu(launcher)
        else:
            launcher.run()
    except KeyboardInterrupt:
        pass
    finally:
        launcher.disconnect()
        if launcher.game:
            launcher.return_to_menu()
        lock.close()
    print("Leaving launcher.")


if __name__ == "__main__":
    main()
