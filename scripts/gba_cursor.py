#!/usr/bin/env python3
"""只在指定的 mGBA 进程拥有前台全屏窗口时隐藏 X11 光标。"""

import ctypes as ct
import os
import select
import sys


class GameCursor:
    def __init__(self):
        self.x = ct.CDLL("libX11.so.6")
        self.fixes = ct.CDLL("libXfixes.so.3")
        display, xid = ct.c_void_p, ct.c_ulong
        self.x.XOpenDisplay.argtypes = [ct.c_char_p]
        self.x.XOpenDisplay.restype = display
        self.x.XCloseDisplay.argtypes = [display]
        self.x.XDefaultRootWindow.argtypes = [display]
        self.x.XDefaultRootWindow.restype = xid
        self.x.XInternAtom.argtypes = [display, ct.c_char_p, ct.c_int]
        self.x.XInternAtom.restype = xid
        self.x.XGetWindowProperty.argtypes = [
            display, xid, xid, ct.c_long, ct.c_long, ct.c_int, xid, ct.POINTER(xid),
            ct.POINTER(ct.c_int), ct.POINTER(xid), ct.POINTER(xid), ct.POINTER(ct.c_void_p),
        ]
        self.x.XFree.argtypes = [ct.c_void_p]
        self.x.XSync.argtypes = [display, ct.c_int]
        self.fixes.XFixesQueryVersion.argtypes = [display, ct.POINTER(ct.c_int), ct.POINTER(ct.c_int)]
        for fn in (self.fixes.XFixesHideCursor, self.fixes.XFixesShowCursor):
            fn.argtypes = [display, xid]
            fn.restype = None
        self.hidden = False

    def values(self, window: int, atom: int) -> tuple[int, ...]:
        actual, count, remaining = ct.c_ulong(), ct.c_ulong(), ct.c_ulong()
        bits, data = ct.c_int(), ct.c_void_p()
        status = self.x.XGetWindowProperty(
            self.display, window, atom, 0, 64, 0, 0, ct.byref(actual), ct.byref(bits),
            ct.byref(count), ct.byref(remaining), ct.byref(data),
        )
        try:
            if status or bits.value != 32 or not data:
                return ()
            # Xlib 将格式为 32 位的属性按本机 long 数组返回，包括 arm64。
            return tuple(ct.cast(data, ct.POINTER(ct.c_ulong))[:count.value])
        finally:
            if data:
                self.x.XFree(data)

    def in_game(self, pid: int) -> bool:
        active = self.values(self.root, self.active)
        if not active or not active[0]:
            return False
        window = active[0]
        return (self.values(window, self.owner) == (pid,)
                and self.fullscreen in self.values(window, self.state))

    def hide(self, hidden: bool) -> None:
        if hidden == self.hidden:
            return
        fn = self.fixes.XFixesHideCursor if hidden else self.fixes.XFixesShowCursor
        fn(self.display, self.root)
        self.x.XSync(self.display, 0)
        self.hidden = hidden
        print("cursor hidden" if hidden else "cursor restored", flush=True)

    def watch(self, pid: int, pidfd: int) -> None:
        self.display = self.x.XOpenDisplay(None)
        if not self.display:
            raise OSError("No X11 display")
        try:
            major, minor = ct.c_int(), ct.c_int()
            if not self.fixes.XFixesQueryVersion(self.display, major, minor) or major.value < 4:
                raise OSError("XFIXES 4 required")
            self.root = self.x.XDefaultRootWindow(self.display)
            self.active = self.x.XInternAtom(self.display, b"_NET_ACTIVE_WINDOW", 0)
            self.owner = self.x.XInternAtom(self.display, b"_NET_WM_PID", 0)
            self.state = self.x.XInternAtom(self.display, b"_NET_WM_STATE", 0)
            self.fullscreen = self.x.XInternAtom(self.display, b"_NET_WM_STATE_FULLSCREEN", 0)
            # pidfd 在进程退出时立即可读，不会跟随被重复分配的 PID。
            while not select.select([pidfd], [], [], 0.2)[0]:
                self.hide(self.in_game(pid))
        finally:
            self.hide(False)
            self.x.XCloseDisplay(self.display)


if __name__ == "__main__":
    pid = int(sys.argv[1])
    try:
        fd = os.pidfd_open(pid)
        try:
            GameCursor().watch(pid, fd)
        finally:
            os.close(fd)
    except (OSError, AttributeError) as exc:
        print(f"Cursor helper unavailable: {exc}", file=sys.stderr)
