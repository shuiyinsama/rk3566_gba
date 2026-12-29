#!/usr/bin/env bash
set -euo pipefail

# 用 radxa 用户的 KDE 图形会话启动程序，SSH 断开不影响 HDMI 窗口。
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
UNIT=rk3566-gba-launcher.service
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
UNIT_FILE="$UNIT_DIR/$UNIT"
MARKER="# Managed by rk3566_gba/scripts/gba-autostart.sh"
export PATH="$PATH:/usr/games"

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
  for tool in systemctl konsole python3 xrandr mgba-qt; do
    command -v "$tool" >/dev/null || { echo "Missing: $tool" >&2; return 1; }
  done
  for file in gba-launcher.sh gba_launcher.py gamepad-keyboard-bridge.py gba-handheld.sh launch-gba.sh gba-session.sh; do
    [[ -r "$SCRIPT_DIR/$file" ]] || { echo "Missing: $file" >&2; return 1; }
  done
  if [[ ! -w /dev/uinput ]]; then
    python3 -c 'import ctypes; ctypes.CDLL("libX11.so.6"); ctypes.CDLL("libXtst.so.6")'
  fi
  # ExecStart 的路径可以带空格，但不能包含 systemd 的转义字符。
  if [[ "$SCRIPT_DIR" =~ [[:cntrl:]] || "$SCRIPT_DIR" == *[\"\\%]* ]]; then
    echo "Unsupported path for systemd: $SCRIPT_DIR" >&2
    return 1
  fi
  if [[ -L "$UNIT_FILE" ]] || { [[ -e "$UNIT_FILE" ]] && ! grep -Fqx "$MARKER" "$UNIT_FILE"; }; then
    echo "Existing user service left intact: $UNIT_FILE" >&2
    return 1
  fi
  mkdir -p "$UNIT_DIR"
  tmp="$(mktemp "$UNIT_DIR/.$UNIT.XXXXXX")"
  cat >"$tmp" <<EOF
$MARKER
[Unit]
Description=RK3566 GBA Launcher on HDMI
PartOf=graphical-session.target
After=graphical-session.target plasma-restoresession.service

[Service]
Type=exec
ExecStart=:/usr/bin/bash "$SCRIPT_DIR/gba-autostart.sh" run
NoNewPrivileges=yes
Restart=no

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
  # 登录初期等待 HDMI 就绪。模式切换失败也尽量在现有分辨率显示菜单。
  local output
  for ((attempt=0; attempt<15; attempt++)); do
    output="$(xrandr --query 2>/dev/null | awk '/^HDMI[^ ]* connected/ {print $1; exit}' || true)"
    if [[ -n "$output" ]]; then
      xrandr --output "$output" --mode 800x480 || echo "Using current display mode." >&2
      break
    fi
    sleep 1
  done
  exec konsole --separate --fullscreen --hide-menubar --hide-tabbar --notransparency \
    -e /usr/bin/bash "$SCRIPT_DIR/gba-launcher.sh"
}

case "${1:-status}" in
  install)
    install_unit
    if systemctl --user is-active --quiet graphical-session.target; then
      start_menu
    fi
    ;;
  start) start_menu ;;
  status) show_status ;;
  disable)
    systemctl --user disable "$UNIT"
    echo "Autostart disabled. Running games and the current menu are unchanged."
    ;;
  run) run_menu ;;
  *) echo "Usage: gba-autostart.sh [install|start|status|disable]" >&2; exit 2 ;;
esac
