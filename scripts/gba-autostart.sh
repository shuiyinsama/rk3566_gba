#!/usr/bin/env bash
set -euo pipefail

# 用 radxa 用户的 KDE 图形会话启动程序，SSH 断开不影响本机窗口。
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
UNIT=rk3566-gba-launcher.service
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
UNIT_FILE="$UNIT_DIR/$UNIT"
MARKER="# Managed by rk3566_gba/scripts/gba-autostart.sh"
export PATH="$PATH:/usr/games"
RUNTIME="${XDG_DATA_HOME:-$HOME/.local/share}/rk3566-gba/runtime"
MENU_PATH="${PYTHONPATH:+$PYTHONPATH:}$RUNTIME/usr/lib/python3/dist-packages"
DESKTOP="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/rk3566-gba-desktop"
SHELL_UNITS=(plasma-plasmashell.service plasma-krunner.service)

has_qt() {
  PYTHONPATH="$MENU_PATH" python3 -c 'from PyQt5.QtWidgets import QApplication' 2>/dev/null
}

prepare_menu() {
  # KDE 镜像通常已有 Qt 运行库。只在安装/更新时按需从本机 APT 源取用户级依赖。
  local packages=() work package
  if ! has_qt; then
    packages+=(python3-pyqt5 python3-pyqt5.sip)
  fi
  if ! PYTHONPATH="$MENU_PATH" python3 -c 'from Xlib import display' 2>/dev/null; then
    packages+=(python3-xlib python3-six)
  fi
  if command -v fc-list >/dev/null && [[ -z "$(fc-list :lang=zh family)" ]]; then
    packages+=(fonts-wqy-microhei)
  fi
  if (( ${#packages[@]} )); then
    mkdir -p "$RUNTIME"
    (
      work="$(mktemp -d)"
      trap 'rm -f -- "$work"/*.deb; rmdir -- "$work"' EXIT
      cd "$work"
      apt-get download "${packages[@]}"
      for package in ./*.deb; do
        dpkg-deb -x "$package" "$RUNTIME"
      done
    )
    if [[ -f "$RUNTIME/usr/share/fonts/truetype/wqy/wqy-microhei.ttc" ]]; then
      install -Dm644 "$RUNTIME/usr/share/fonts/truetype/wqy/wqy-microhei.ttc" \
        "${XDG_DATA_HOME:-$HOME/.local/share}/fonts/rk3566-gba/wqy-microhei.ttc"
    fi
  fi
  # 切换正在运行的版本前先离屏检查模块、字体和图像插件。
  QT_QPA_PLATFORM=offscreen PYTHONPATH="$SCRIPT_DIR:$MENU_PATH" python3 -B -c '
from gba_menu import QApplication, QImage, ART
from Xlib import display
from PyQt5.QtGui import QFontMetrics
app = QApplication(["menu-check"])
if not QFontMetrics(app.font()).inFont("游"):
    raise SystemExit("Missing Chinese fonts. Install fonts-wqy-microhei.")
if QImage(str(ART / "cartridge.png")).isNull():
    raise SystemExit("Cannot read menu artwork.")
'
}

configure_shell() {
  # 仅对当前用户生效。关闭自启或本次登录明确要求桌面时，Plasma 可正常启动。
  local name file
  for name in "${SHELL_UNITS[@]}"; do
    file="$UNIT_DIR/$name.d/60-rk3566-gba.conf"
    if [[ -L "$file" ]] || { [[ -e "$file" ]] && ! grep -Fqx "$MARKER" "$file"; }; then
      echo "Existing service override left intact: $file" >&2
      return 1
    fi
    mkdir -p "$UNIT_DIR/$name.d"
    cat >"$file" <<EOF
$MARKER
[Unit]
ConditionPathExists=|!%E/systemd/user/xdg-desktop-autostart.target.wants/$UNIT
ConditionPathExists=|%t/rk3566-gba-desktop
EOF
  done
}

desktop() {
  if pgrep -u "$(id -u)" -x mgba-qt >/dev/null; then
    echo "请先保存游戏并长按 Xbox 或 Start + Select 返回游戏库。" >&2
    return 1
  fi
  touch "$DESKTOP"
  systemctl --user stop "$UNIT"
  systemctl --user start plasma-plasmashell.service
  echo "当前会话已切回桌面。下次开机仍按自启动设置运行。"
}

show_status() {
  systemctl --user show "$UNIT" -p UnitFileState -p ActiveState -p SubState -p MainPID
  local event
  event="$(bash "$SCRIPT_DIR/gba-handheld.sh" --resolve-gamepad || true)"
  if [[ -n "$event" && -r "$event" ]]; then
    echo "Gamepad: $event (readable)"
  else
    echo "Waiting for a gamepad on the local desktop."
  fi
}

install_unit() {
  local tool file tmp
  for tool in systemctl python3 xrandr mgba-qt; do
    command -v "$tool" >/dev/null || { echo "Missing: $tool" >&2; return 1; }
  done
  for file in gba-launcher.sh gba_launcher.py gba_library.py gba_menu.py gba_display.py gba_cursor.py \
              gamepad-keyboard-bridge.py gba-handheld.sh launch-gba.sh gba-session.sh \
              ../assets/menu/{cartridge,skyvale,dusk-drive,moon-keep}.png; do
    [[ -r "$SCRIPT_DIR/$file" ]] || { echo "Missing: $file" >&2; return 1; }
  done
  # ExecStart 的路径可以带空格，但不能包含 systemd 的转义字符。
  if [[ "$SCRIPT_DIR" =~ [[:cntrl:]] || "$SCRIPT_DIR" == *[\"\\%]* ]]; then
    echo "Unsupported path for systemd: $SCRIPT_DIR" >&2
    return 1
  fi
  if [[ -L "$UNIT_FILE" ]] || { [[ -e "$UNIT_FILE" ]] && ! grep -Fqx "$MARKER" "$UNIT_FILE"; }; then
    echo "Existing user service left intact: $UNIT_FILE" >&2
    return 1
  fi
  prepare_menu
  configure_shell
  mkdir -p "$UNIT_DIR"
  tmp="$(mktemp "$UNIT_DIR/.$UNIT.XXXXXX")"
  cat >"$tmp" <<EOF
$MARKER
[Unit]
Description=RK3566 GBA Launcher
PartOf=graphical-session.target
After=graphical-session.target plasma-restoresession.service
ConditionPathExists=!%t/rk3566-gba-desktop
StartLimitIntervalSec=0

[Service]
Type=exec
ExecStart=:/usr/bin/bash "$SCRIPT_DIR/gba-autostart.sh" run
NoNewPrivileges=yes
Restart=always
RestartSec=1

[Install]
WantedBy=xdg-desktop-autostart.target
EOF
  chmod 644 "$tmp"
  mv -f -- "$tmp" "$UNIT_FILE"
  systemctl --user daemon-reload
  systemctl --user enable "$UNIT"
  echo "Enabled for the next KDE desktop login."
}

start_menu() {
  if ! systemctl --user is-active --quiet graphical-session.target; then
    echo "Waiting for the local desktop login."
    return 1
  fi
  rm -f -- "$DESKTOP"
  # start 对已经运行的服务无影响，重复安装不会中断游戏。
  systemctl --user start "$UNIT"
  sleep 1
  show_status
  systemctl --user is-active --quiet "$UNIT" || {
    journalctl --user -u "$UNIT" -n 10 --no-pager >&2
    return 1
  }
}

run_menu() {
  # LVDS 单屏无需等待 HDMI。模式切换失败也尽量在现有分辨率显示菜单。
  python3 "$SCRIPT_DIR/gba_display.py" --wait || echo "Using current display mode." >&2
  systemctl --user --no-block stop "${SHELL_UNITS[@]}"
  exec /usr/bin/bash "$SCRIPT_DIR/gba-launcher.sh" --gui
}

case "${1:-status}" in
  update)
    install_unit
    if pgrep -u "$(id -u)" -x mgba-qt >/dev/null; then
      echo "游戏正在运行，保留当前会话。返回菜单后再次更新即可。"
    elif systemctl --user is-active --quiet graphical-session.target; then
      rm -f -- "$DESKTOP"
      systemctl --user restart "$UNIT"
      start_menu
    fi
    ;;
  install)
    install_unit
    if systemctl --user is-active --quiet graphical-session.target; then
      start_menu
    fi
    ;;
  start) start_menu ;;
  desktop) desktop ;;
  status) show_status ;;
  disable)
    systemctl --user disable "$UNIT"
    echo "Autostart disabled. Running games and the current menu are unchanged."
    ;;
  run) run_menu ;;
  *) echo "Usage: gba-autostart.sh [install|update|start|desktop|status|disable]" >&2; exit 2 ;;
esac
