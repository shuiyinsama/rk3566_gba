"""800×480 手柄菜单。仅图形入口加载 Qt，终端调试无需图形依赖。"""

from __future__ import annotations

import math
import os
import subprocess
import time
import zlib
from functools import lru_cache
from pathlib import Path

from PyQt5.QtCore import QPointF, QRect, QRectF, QSocketNotifier, Qt, QTimer
from PyQt5.QtGui import (QColor, QFont, QFontMetrics, QImage, QImageReader, QPainter,
                         QPainterPath, QPen, QPolygonF, QRadialGradient)
from PyQt5.QtWidgets import QApplication, QWidget

from gba_library import ART, DEMO, TABS, Library, covers
from gba_display import HandheldDisplay, PRESS


INK = QColor("#18273c")
SUB = QColor("#516780")
ACCENT = QColor("#007666")
WHITE = QColor("#ffffff")
NEUTRAL = QColor("#e5eff9")
FPS_MS = 16
SLIDE = 0.215
FADE = 0.42


def mix(a: QColor, b: QColor, t: float) -> QColor:
    return QColor(*(round(x + (y - x) * t) for x, y in zip(a.getRgb()[:3], b.getRgb()[:3])))


def tint(image: QImage) -> QColor:
    # 按色相聚合，降低灰色、黑边与白色标题对背景色的影响。
    sample = image.scaled(24, 24, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    buckets = [0.0] * 24
    for y in range(sample.height()):
        for x in range(sample.width()):
            c = sample.pixelColor(x, y)
            if c.alpha() > 128 and c.saturation() > 35:
                buckets[c.hue() // 15] += c.saturationF() * c.valueF() ** 2
    if not any(buckets):
        return NEUTRAL
    best = max(range(24), key=lambda i: buckets[i] + .45 * (buckets[i-1] + buckets[(i+1) % 24]))
    return QColor.fromHsv(15 * best + 7, 48, 250)


@lru_cache(maxsize=14)
def artwork(rom: Path) -> tuple[QImage, QColor]:
    for path in covers(rom):
        reader = QImageReader(str(path))
        size = reader.size()
        if not size.isValid() or size.width() * size.height() > 24_000_000:
            continue
        reader.setAutoTransform(True)
        if max(size.width(), size.height()) > 480:
            reader.setScaledSize(size.scaled(480, 480, Qt.KeepAspectRatio))
        img = reader.read()
        if not img.isNull():
            return img, tint(img)

    # 无封面时用文件名稳定地选择卡带颜色，同目录新增图片后按 Select 即可替换。
    img = QImage(str(ART / "cartridge.png")).convertToFormat(QImage.Format_Indexed8)
    offset = zlib.crc32(os.fsencode(rom.stem)) % 360
    for i, value in enumerate(img.colorTable()):
        c = QColor(value)
        if c.hue() >= 0:
            img.setColor(i, QColor.fromHsv((c.hue() + offset) % 360, c.saturation(), c.value()).rgb())
    return img, tint(img)


def card_positions(count: int, index: int, shift: float):
    """按离中心的距离从远到近绘制。两款游戏时只显示一张相邻封面。"""
    if count <= 2:
        cards = [(i, i - index + shift) for i in range(count)]
    else:
        cards = [((index + i) % count, i + shift) for i in range(-2, 3) if abs(i + shift) < 2]
    return sorted(cards, key=lambda item: -abs(item[1]))


def box(p, x, y, w, h, color, radius=0):
    if radius:
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawRoundedRect(QRectF(x, y, w, h), radius, radius)
    else:
        p.fillRect(QRectF(x, y, w, h), color)


def text(p, label, x, y, w, h, size, color=INK, weight=QFont.DemiBold, align=Qt.AlignCenter):
    font = QFont()
    font.setPixelSize(size)
    font.setWeight(weight)
    p.setFont(font)
    p.setPen(color)
    line = QFontMetrics(font).elidedText(label, Qt.ElideMiddle, w)
    p.drawText(QRect(x, y, w, h), align | Qt.TextSingleLine, line)


def landscape(p, base):
    grad = QRadialGradient(400, 208, 416)
    grad.setColorAt(0, mix(base, WHITE, .85))
    grad.setColorAt(1, base)
    p.fillRect(0, 0, 800, 480, grad)
    for layer, height in enumerate((318, 355)):
        color = mix(base, SUB, .20 + layer * .08)
        for x in range(0, 800, 10):
            d = min(x, 790 - x)
            y = height + 8 * round((d * .31 + 10 * math.sin(x * .055) +
                                    7 * math.cos(x * .09 + layer)) / 8)
            if y < 419:
                box(p, x, y, 10, 419-y, color)
    star = mix(base, SUB, .3)
    for x, y in ((64, 102), (704, 94), (225, 343), (557, 114)):
        box(p, x-5, y, 13, 3, star)
        box(p, x, y-5, 3, 13, star)
    for x, y in ((152, 84), (198, 107), (21, 153), (110, 317), (585, 97),
                 (776, 137), (747, 309), (538, 330), (187, 305), (31, 292), (602, 318)):
        box(p, x, y, 4, 4, star)


class ExitProgress(QWidget):
    """无焦点提示层，松手即可取消。"""

    def __init__(self, parent):
        super().__init__(parent, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint |
                         Qt.X11BypassWindowManagerHint | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setCursor(Qt.BlankCursor)
        self.resize(300, 48)
        self.progress = 0.

    def display(self, fraction):
        self.progress = min(1., fraction)
        if not self.isVisible():
            area = self.parentWidget().geometry()
            self.move(area.center().x() - 150, area.top() + 14)
            self.show()
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        box(p, 0, 0, 300, 48, INK)
        text(p, "继续按住返回游戏库", 0, 0, 300, 41, 18, WHITE)
        box(p, 0, 42, round(300*self.progress), 6, QColor("#6df4cf"))
        p.end()


class Menu(QWidget):
    def __init__(self, launcher):
        super().__init__()
        self.setWindowTitle("RK3566 GBA")
        self.setCursor(Qt.BlankCursor)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.launcher = launcher
        self.display = HandheldDisplay() if QApplication.platformName() == "xcb" else None
        self.progress = ExitProgress(self)
        self.hold_started = None
        self.physical_hold = None
        self.library = Library(launcher.args.rom_dir)
        self.primary, self.back = ("B", "A") if launcher.args.swap_ab else ("A", "B")
        self.overlay = ""
        self.setting = 0
        self.playing = None
        self.notice = ""
        self.shift = 0
        self.started = 0
        self.old = self.target = NEUTRAL
        self.clock = time.strftime("%H:%M")
        self.notifier = None
        self.animation = QTimer(self)
        self.animation.setTimerType(Qt.PreciseTimer)
        self.animation.timeout.connect(self.frame)
        self.poll = QTimer(self)
        self.poll.timeout.connect(self.check_session)
        self.toast = QTimer(self)
        self.toast.setSingleShot(True)
        self.toast.timeout.connect(self.update)
        self.refresh()
        self.connect_pad()
        self.poll.start(100)

    def connect_pad(self):
        self.launcher.connect()
        if self.launcher.pad:
            fd = self.launcher.pad.stdout.fileno()
            self.notifier = QSocketNotifier(fd, QSocketNotifier.Read, self)
            self.notifier.activated.connect(self.read_pad)
        self.update()

    def release_notifier(self):
        if self.notifier:
            self.notifier.setEnabled(False)
            self.notifier.deleteLater()
            self.notifier = None

    def read_pad(self, fd):
        data = os.read(fd, 1)
        if data:
            if data[0] >= PRESS:
                if self.display and self.launcher.game:
                    self.display.send(data[0], self.launcher.game.pid)
            else:
                self.action(data.decode("ascii"))
        else:
            self.cancel_hold()
            if self.display:
                self.display.release()
            self.release_notifier()
            self.launcher.disconnect(retry=True)
            self.update()

    def check_session(self):
        app = self.launcher
        if not app.running:
            QApplication.quit()
            return
        if not app.pad and app.retry_at is not None and time.monotonic() >= app.retry_at:
            self.release_notifier()
            self.connect_pad()
        if app.game:
            if app.game.poll() is not None:
                self.finish_game()
            elif self.check_hold():
                return
        if self.display:
            self.display.sync(int(self.winId()), app.game.pid if app.game else None)
        minute = time.strftime("%H:%M")
        if minute != self.clock:
            self.clock = minute
            self.update()

    def cancel_hold(self):
        self.hold_started = self.physical_hold = None
        self.progress.hide()

    def check_hold(self):
        now = time.monotonic()
        if self.launcher.pad and self.launcher.exit_pressed():
            if self.physical_hold is None:
                self.physical_hold = now
            if now - self.physical_hold >= self.launcher.args.exit_hold:
                self.finish_game()
                return True
        else:
            self.physical_hold = None
        since = self.hold_started or self.physical_hold
        if since is None:
            self.progress.hide()
        else:
            self.progress.display((now - since) / self.launcher.args.exit_hold)
        return False

    def message(self, line):
        self.notice = line
        self.toast.start(2200)
        self.update()

    def refresh(self):
        self.launcher.refresh()
        self.library.rebuild(self.launcher.roms)
        artwork.cache_clear()
        self.transition()

    def launch(self):
        app, lib = self.launcher, self.library
        if not lib.selected or lib.demo:
            return
        app.index = app.roms.index(lib.selected)
        app.message = ""
        app.play()
        if not app.game:
            self.refresh()
            self.message("启动失败，请检查游戏文件")
            return
        self.playing = lib.selected
        self.animation.stop()
        # 窗口始终铺在 mGBA 下方，游戏创建和销毁窗口时不会露出桌面。
        self.repaint()

    def finish_game(self):
        app = self.launcher
        self.cancel_hold()
        if self.display:
            self.display.release()
            if app.game.poll() is None and self.display.request_close(app.game.pid):
                try:
                    app.game.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    pass  # 仍未响应，交给现有的单进程退出流程。
        app.return_to_menu()
        self.library.rebuild(app.roms)
        if not app.message:
            self.library.played(self.playing)
        self.playing = None
        if self.display:
            self.display.sync(int(self.winId()), None)
        self.raise_()
        self.activateWindow()
        self.transition()
        if app.message:
            self.message("模拟器异常退出，请检查游戏文件")
        elif self.library.error:
            self.message(self.library.error)

    def action(self, key):
        lib = self.library
        if self.launcher.game:
            if key == "x":
                self.finish_game()
            elif key == "h":
                self.hold_started = time.monotonic()
            elif key == "c":
                self.cancel_hold()
            return
        self.toast.stop()
        if self.overlay == "settings":
            if key in ("b", "s"):
                self.overlay = ""
            elif key in ("u", "d"):
                self.setting = (self.setting + (1 if key == "d" else -1)) % 4
            elif key == "a":
                if self.setting == 0:
                    self.overlay = ""
                    lib.switch(demo=True)
                elif self.setting == 3:
                    self.overlay = ""
                    self.refresh()
                    self.message(f"已扫描到 {len(lib.games)} 款游戏")
                else:
                    if self.setting == 1:
                        lib.colors = not lib.colors
                    else:
                        lib.motion = not lib.motion
                    lib.save()
                self.transition()
        elif key in ("<", ">") and len(lib.items) > 1:
            direction = 1 if key == ">" else -1
            old_index = lib.index
            lib.move(direction)
            self.transition(lib.index - old_index if len(lib.items) == 2 else direction)
        elif lib.demo:
            if key in ("b", "s"):
                lib.switch()
                self.transition()
        elif key in ("[", "]"):
            lib.switch(1 if key == "]" else -1)
            self.transition()
        elif key == "a":
            self.launch()
        elif key == "f":
            lib.toggle_favorite()
            self.transition()
        elif key == "s":
            self.setting = 0
            self.overlay = "settings"
        elif key == "b":
            if lib.tab:
                lib.switch(-lib.tab)
                self.transition()
        elif key == "r":
            self.refresh()
            self.message(f"已扫描到 {len(lib.games)} 款游戏")
        if lib.error:
            self.message(lib.error)
        self.update()

    def keyPressEvent(self, event):
        if self.launcher.game:
            return
        key = {Qt.Key_Left: "<", Qt.Key_Right: ">", Qt.Key_Up: "u", Qt.Key_Down: "d",
               Qt.Key_Return: "a", Qt.Key_Enter: "a", Qt.Key_Escape: "b", Qt.Key_R: "r",
               Qt.Key_Q: "[", Qt.Key_E: "]", Qt.Key_X: "f", Qt.Key_Y: "s"}.get(event.key())
        if key and (not event.isAutoRepeat() or key in ("<", ">", "u", "d")):
            self.action(key)

    def closeEvent(self, event):
        # 普通关窗不离开掌机，允许会话管理器正常关机或重启。
        if QApplication.instance().isSavingSession():
            event.accept()
        else:
            event.ignore()

    def background(self, now):
        t = min(1., (now - self.started) / FADE)
        return mix(self.old, self.target, t*t*(3-2*t))

    def transition(self, shift=0):
        lib = self.library
        now = time.monotonic()
        self.old = self.background(now)
        self.target = artwork(lib.selected)[1] if lib.colors and lib.selected else NEUTRAL
        self.shift = shift
        if lib.motion and (shift or self.old != self.target):
            self.started = now
            self.animation.start(FPS_MS)
        else:
            self.started = 0
            self.old = self.target
            self.shift = 0
            self.animation.stop()
        self.update()

    def frame(self):
        if time.monotonic() - self.started >= FADE:
            self.animation.stop()
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        try:
            p.setRenderHint(QPainter.Antialiasing)
            p.scale(self.width() / 800, self.height() / 480)
            if self.playing:
                box(p, 0, 0, 800, 480, INK)
                text(p, self.playing.stem, 40, 189, 720, 52, 30, WHITE, QFont.Bold)
                text(p, "正在启动…", 40, 249, 720, 34, 19, QColor("#b9cce4"))
                return
            now = time.monotonic()
            base = self.background(now)
            landscape(p, base)
            self.header(p, base)
            if self.library.items:
                shift = self.shift * max(0, 1 - (now - self.started) / SLIDE) ** 3
                self.draw_games(p, shift)
            else:
                self.empty(p)
            self.footer(p, base)
            if self.overlay:
                self.dialog(p)
            if self.toast.isActive():
                box(p, 188, 357, 424, 48, INK, 12)
                text(p, self.notice, 194, 357, 412, 48, 19, WHITE)
        finally:
            p.end()

    def header(self, p, base):
        lib = self.library
        box(p, 32, 65, 736, 1, mix(base, SUB, .22))
        logo = ACCENT if self.launcher.pad else SUB
        for x, y, w, h in ((34, 25, 38, 16), (38, 21, 9, 6), (59, 21, 9, 6),
                           (32, 30, 11, 15), (63, 30, 11, 15)):
            box(p, x, y, w, h, logo, 2)
        for x, y, w, h in ((41, 28, 3, 10), (38, 32, 9, 3), (59, 34, 4, 4), (65, 28, 4, 4)):
            box(p, x, y, w, h, base)
        tabs = ("封面演示",) if lib.demo else TABS
        x = 107
        for i, title in enumerate(tabs):
            active = lib.demo or i == lib.tab
            w = len(title)*20 + 6
            text(p, title, x, 0, w, 66, 19, ACCENT if active else SUB, QFont.Bold)
            if active:
                box(p, x, 62, w, 4, ACCENT, 2)
            x += w + 32
        if not self.launcher.pad:
            text(p, "键盘模式" if self.launcher.args.no_gamepad else "等待手柄", 536, 0, 148, 66, 16, SUB)
        text(p, self.clock, 690, 0, 78, 66, 20, INK, QFont.Bold, Qt.AlignRight | Qt.AlignVCenter)

    def draw_games(self, p, shift):
        lib = self.library
        n = len(lib.items)
        if n > 1:
            for x, mirror in ((32, 1), (764, -1)):
                for i in range(5):
                    box(p, x + mirror * 5 * abs(2-i), 195 + i * 5, 5, 5, SUB)
        for index, offset in card_positions(n, lib.index, shift):
            focus = max(0., 1 - abs(offset))
            width = round(178 + focus * 58)
            x = round(400 + offset * 246 - width / 2)
            y = round(208 - width / 2)
            if x + width <= 0 or x >= 800:
                continue
            image = artwork(lib.items[index])[0]
            bounds = QRectF(x, y, width, width)
            p.save()
            p.setOpacity(min(1., (2 - abs(offset)) * 2))
            for spread in (3, 6, 10, 15):
                box(p, x-spread, y+8-spread, width+2*spread, width+2*spread,
                    QColor(18, 39, 68, 12), 9+spread)
            if focus > .15:
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor(0, 153, 134, round(255 * focus)), 4))
                p.drawRoundedRect(bounds.adjusted(-6, -6, 6, 6), 14, 14)
            clip = QPainterPath()
            clip.addRoundedRect(bounds, 8, 8)
            p.setClipPath(clip)
            p.fillRect(bounds, INK)
            size = image.size().scaled(width, width, Qt.KeepAspectRatio)
            target = QRect(0, 0, size.width(), size.height())
            target.moveCenter(bounds.toRect().center())
            p.setRenderHint(QPainter.SmoothPixmapTransform, image.width() > width)
            p.drawImage(target, image)
            p.fillRect(bounds, QColor(15, 30, 58, round(52 * (1-focus))))
            p.restore()
        rom = lib.selected
        title = DEMO[rom] if lib.demo else rom.stem
        title = "".join(ch if ch.isprintable() else " " for ch in title)
        text(p, title, 69, 342, 662, 49, 31, INK, QFont.Bold)
        if lib.favorite():
            cx = 400 + min(662, p.fontMetrics().horizontalAdvance(title)) / 2 + 24
            star = QPolygonF()
            for i in range(10):
                angle = i * math.pi / 5
                radius = 13 if i % 2 == 0 else 6.4
                star.append(QPointF(cx + radius*math.sin(angle), 366 - radius*math.cos(angle)))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#b66b00"))
            p.drawPolygon(star)
        if 1 < n <= 9:
            x = 400 - (21 + (n-1)*15)/2
            for i in range(n):
                width = 21 if i == lib.index else 7
                box(p, x, 397, width, 7, ACCENT if width == 21 else QColor("#a7bad0"), 3.5)
                x += width + 8
        elif n > 9:
            text(p, f"{lib.index+1} / {n}", 225, 389, 350, 26, 16, SUB)

    def empty(self, p):
        title, hint = (("还没有游戏", "放入游戏文件后按 Select 刷新"),
                       ("还没有游玩记录", "在游戏库里启动一款游戏"),
                       ("还没有收藏", "在游戏库里按 X 收藏游戏"))[self.library.tab]
        text(p, title, 0, 188, 800, 52, 30, INK, QFont.Bold)
        text(p, hint, 0, 243, 800, 35, 19, SUB)

    def footer(self, p, base):
        lib = self.library
        bar = mix(base, WHITE, .64)
        box(p, 0, 419, 800, 61, bar)
        box(p, 0, 419, 800, 1, mix(base, SUB, .22))
        if lib.demo:
            text(p, "←  →   切换封面", 28, 419, 160, 61, 17, SUB)
            actions = [(self.back, "返回")]
        else:
            for x, label in ((32, "LB"), (70, "RB")):
                p.setPen(QPen(SUB, 1.6))
                p.setBrush(Qt.NoBrush)
                p.drawRoundedRect(QRectF(x, 440, 32, 20), 5, 5)
                text(p, label, x, 439, 32, 21, 13, SUB, QFont.Bold)
            text(p, "切换分类", 111, 419, 76, 61, 17, SUB)
            actions = [("Y", "设置")]
            if lib.selected:
                actions += [("X", "取消收藏" if lib.favorite() else "收藏"), (self.primary, "启动游戏")]
        right = 769
        for key, label in reversed(actions):
            width = len(label) * 18 + 4
            text(p, label, right-width, 419, width, 61, 17)
            x = right-width-32
            box(p, x, 437, 26, 26, ACCENT if key == self.primary else INK, 13)
            text(p, key, x, 437, 26, 26, 16, WHITE, QFont.Bold)
            right = x-32

    def dialog(self, p):
        lib = self.library
        box(p, 0, 0, 800, 480, QColor(12, 28, 47, 120))
        box(p, 171, 52, 458, 376, WHITE, 19)
        text(p, "系统设置", 171, 64, 458, 54, 26, INK, QFont.Bold)
        for i, (label, value) in enumerate((("封面演示", "进入"), ("背景跟随封面", "开" if lib.colors else "关"),
                                             ("切换动画", "开" if lib.motion else "关"),
                                             ("刷新游戏库", f"{len(lib.games)} 款"))):
            y = 127 + 53*i
            active = self.setting == i
            if active:
                box(p, 198, y, 404, 48, ACCENT, 10)
            text(p, label, 218, y, 225, 48, 20, WHITE if active else INK,
                 align=Qt.AlignVCenter | Qt.AlignLeft)
            text(p, value, 465, y, 115, 48, 18, WHITE if active else SUB,
                 align=Qt.AlignVCenter | Qt.AlignRight)
        text(p, f"长按 Start + Select 或 Xbox 键 {self.launcher.args.exit_hold:g} 秒返回游戏库",
             180, 343, 440, 33, 16, SUB)
        text(p, f"↑ ↓  选择      {self.primary}  确认      {self.back}  返回", 180, 377, 440, 36, 17)


def run_menu(launcher):
    app = QApplication(["rk3566-gba"])
    app.setQuitOnLastWindowClosed(False)
    menu = Menu(launcher)
    menu.showFullScreen()
    app.exec_()
    menu.release_notifier()
    if menu.display:
        menu.display.close()
