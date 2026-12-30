"""统一菜单和游戏的 X11 输出选择，按键只投递给本次游戏窗口。"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time


def display_command(query, mode):
    """选择已启用的内屏，保留调试时用户主动关闭 LVDS 的设置。"""
    outputs = []
    for line in query.splitlines():
        fields = line.split()
        if len(fields) < 2 or fields[1] != "connected":
            continue
        active = any(re.fullmatch(r"\d+x\d+[+-]\d+[+-]\d+", s) for s in fields[2:])
        outputs.append((fields[0], active, "primary" in fields[2:]))
    if not outputs:
        return None

    # 不依赖枚举顺序。若尚未点亮任何屏幕，也能启用唯一的内屏。
    name, _, primary = max(outputs, key=lambda o: (
        o[1], o[0].startswith("LVDS"), o[2], o[0].startswith("HDMI")
    ))
    args = ["xrandr", "--output", name, "--mode", mode]
    if len(outputs) > 1 and name.startswith("LVDS") and not primary:
        args.append("--primary")
    return args


def set_display_mode(mode, attempts=1):
    for attempt in range(attempts):
        if attempt:
            time.sleep(1)
        query = subprocess.run(["xrandr", "--query"], capture_output=True, text=True)
        command = display_command(query.stdout, mode) if query.returncode == 0 else None
        if command:
            print(f"Output: {command[2]}  Mode: {mode}", flush=True)
            return subprocess.run(command).returncode
    print("No connected X11 display found.", file=sys.stderr)
    return 1


# 桥接管道中普通菜单动作使用 ASCII。游戏键占用高位，按下与松开共用一个编号。
KEYS = ("x", "z", "a", "s", "Up", "Down", "Left", "Right", "Return", "BackSpace")
PRESS = 0x80
RELEASE = 0xc0


class PipeKeys:
    def __init__(self, symbols):
        self.codes = {key: KEYS.index(name.decode()) for key, name in symbols.items()
                      if name.decode() in KEYS}

    def send_key(self, key, pressed):
        if key in self.codes:
            os.write(1, bytes([(PRESS if pressed else RELEASE) | self.codes[key]]))


class HandheldDisplay:
    def __init__(self):
        from Xlib import X, XK, display, error, protocol

        self.d = display.Display()
        self.root = self.d.screen().root
        self.X, self.event, self.bad_window = X, protocol.event, error.BadWindow
        self.codes = [self.d.keysym_to_keycode(XK.string_to_keysym(name)) for name in KEYS]
        self.active = self.d.intern_atom("_NET_ACTIVE_WINDOW")
        self.owner = self.d.intern_atom("_NET_WM_PID")
        self.clients = self.d.intern_atom("_NET_CLIENT_LIST_STACKING")
        self.state = self.d.intern_atom("_NET_WM_STATE")
        self.full = self.d.intern_atom("_NET_WM_STATE_FULLSCREEN")
        self.game = None
        self.down = set()

    def values(self, window, atom):
        try:
            prop = window.get_full_property(atom, self.X.AnyPropertyType)
        except self.bad_window:
            return ()
        return tuple(prop.value) if prop and prop.format == 32 else ()

    def focus(self, xid):
        if self.values(self.root, self.active) == (xid,):
            return
        event = self.event.ClientMessage(window=xid, client_type=self.active, data=(32, [2, 0, 0, 0, 0]))
        self.root.send_event(event, event_mask=self.X.SubstructureRedirectMask | self.X.SubstructureNotifyMask)
        self.d.flush()

    def sync(self, menu_id, pid):
        if pid is None:
            self.game = None
            self.down.clear()
            self.focus(menu_id)
            return
        if self.game and self.values(self.game, self.owner) == (pid,) and self.full in self.values(self.game, self.state):
            self.focus(self.game.id)
            return
        self.release()
        self.game = None
        for xid in reversed(self.values(self.root, self.clients)):
            window = self.d.create_resource_object("window", xid)
            if self.values(window, self.owner) == (pid,) and self.full in self.values(window, self.state):
                self.game = window
                self.focus(xid)
                break

    def send(self, code, pid):
        index = code & 0x3f
        if not self.game or index >= len(self.codes) or self.values(self.game, self.owner) != (pid,):
            return
        pressed = code < RELEASE
        if pressed:
            if self.values(self.root, self.active) != (self.game.id,):
                self.focus(self.game.id)
                return
            self.down.add(index)
        elif index in self.down:
            self.down.remove(index)
        else:
            return
        self.emit(index, pressed)

    def emit(self, index, pressed):
        kind = self.event.KeyPress if pressed else self.event.KeyRelease
        key = kind(time=self.X.CurrentTime, root=self.root, window=self.game, child=self.X.NONE,
                   root_x=0, root_y=0, event_x=0, event_y=0, state=0,
                   detail=self.codes[index], same_screen=1)
        # 不传播给父窗口，也不通过 XTEST 向当前桌面投递。
        self.game.send_event(key, propagate=False, onerror=lambda *_: True)
        self.d.flush()

    def release(self):
        if self.game:
            for index in self.down:
                self.emit(index, False)
        self.down.clear()

    def request_close(self, pid):
        if not self.game or self.values(self.game, self.owner) != (pid,):
            return False
        close = self.d.intern_atom("WM_DELETE_WINDOW")
        protocols = self.d.intern_atom("WM_PROTOCOLS")
        if close not in self.values(self.game, protocols):
            return False
        event = self.event.ClientMessage(window=self.game, client_type=protocols,
                                         data=(32, [close, self.X.CurrentTime, 0, 0, 0]))
        self.game.send_event(event, onerror=lambda *_: True)
        self.d.flush()
        return True

    def close(self):
        self.release()
        self.d.close()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", default="800x480")
    parser.add_argument("--wait", action="store_true", help="Wait for X11 during login")
    args = parser.parse_args()
    sys.exit(set_display_mode(args.mode, 15 if args.wait else 1))
