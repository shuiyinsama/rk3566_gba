"""图形菜单的分类、选中项和本机偏好。存档与菜单数据分开。"""

from __future__ import annotations

import json
import os
from contextlib import suppress
from pathlib import Path
from tempfile import NamedTemporaryFile


ART = Path(__file__).resolve().parents[1] / "assets/menu"
DEMO = {ART / "skyvale.png": "风之浮岛", ART / "dusk-drive.png": "落日狂飙",
        ART / "moon-keep.png": "月影之塔"}
TABS = ("游戏库", "最近游玩", "收藏")


class Library:
    def __init__(self, root: Path, state: Path | None = None):
        self.root = root
        base = Path(os.getenv("XDG_STATE_HOME") or Path.home() / ".local/state")
        self.state = state or base / "rk3566-gba/menu.json"
        self.tab = 0
        self.demo = False
        self.positions = [0] * len(TABS)
        self.games: list[Path] = []
        self.items: list[Path] = []
        self.index = 0
        self.error = ""
        self.favorites: set[str] = set()
        self.recent: list[str] = []
        self.colors = self.motion = True
        try:
            data = json.loads(self.state.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(data, dict):
            return
        self.colors = data.get("colors") is not False
        self.motion = data.get("motion") is not False
        if data.get("root") != str(root):
            return
        for key in ("favorites", "recent"):
            values = data.get(key)
            if isinstance(values, list):
                unique = dict.fromkeys(v for v in values if isinstance(v, str))
                if key == "favorites":
                    self.favorites = set(unique)
                else:
                    self.recent = list(unique)[:20]

    def save(self) -> None:
        data = dict(root=str(self.root), favorites=sorted(self.favorites), recent=self.recent,
                    motion=self.motion, colors=self.colors)
        tmp = None
        try:
            self.state.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile("w", dir=self.state.parent, delete=False) as out:
                tmp = Path(out.name)
                json.dump(data, out)
            tmp.replace(self.state)
            self.error = ""
        except OSError:
            self.error = "菜单偏好写入失败"
            if tmp:
                with suppress(OSError):
                    tmp.unlink(missing_ok=True)

    @property
    def selected(self) -> Path | None:
        return self.items[self.index] if self.items else None

    def key(self, rom: Path) -> str:
        return str(rom.relative_to(self.root))

    def favorite(self) -> bool:
        return not self.demo and bool(self.selected) and self.key(self.selected) in self.favorites

    def rebuild(self, games: list[Path] | None = None) -> None:
        selected = self.selected
        if games is not None:
            self.games = games
        if self.demo:
            self.items = list(DEMO)
        elif self.tab == 0:
            self.items = self.games
        elif self.tab == 1:
            available = {self.key(p): p for p in self.games}
            self.items = [available[name] for name in self.recent if name in available]
        else:
            self.items = [p for p in self.games if self.key(p) in self.favorites]
        if selected in self.items:
            self.index = self.items.index(selected)
        else:
            self.index = min(self.index, max(0, len(self.items) - 1))

    def switch(self, direction: int = 0, *, demo: bool = False) -> None:
        if not self.demo:
            self.positions[self.tab] = self.index
        self.tab = (self.tab + direction) % len(TABS)
        self.items = []
        self.demo = demo
        self.index = 1 if demo else self.positions[self.tab]
        self.rebuild()

    def move(self, step: int) -> None:
        if self.items:
            self.index = (self.index + step) % len(self.items)

    def toggle_favorite(self) -> None:
        if self.demo or not self.selected:
            return
        self.favorites.symmetric_difference_update([self.key(self.selected)])
        self.rebuild()
        self.save()

    def played(self, rom: Path) -> None:
        name = self.key(rom)
        self.recent = [name] + [p for p in self.recent if p != name][:19]
        self.rebuild()
        self.save()


def covers(rom: Path):
    if rom in DEMO:
        yield rom
        return
    for directory in (rom.parent, rom.parent / "covers"):
        for suffix in (".png", ".jpg", ".jpeg", ".PNG", ".JPG", ".JPEG"):
            file = directory / (rom.stem + suffix)
            if file.is_file():
                yield file
