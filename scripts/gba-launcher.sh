#!/usr/bin/env bash
set -euo pipefail

# GBA 终端启动器 v0.1。
# 目的：提供一个最小可用的 launcher，扫描 ROM 目录、显示列表、启动游戏，并在游戏退出后回到菜单。
# 位置：这是用户层脚本，不修改桌面环境或 systemd；先用于手动验证，后续稳定后再接开机自启动。
# 用法：
#   bash ~/rk3566_gba/scripts/gba-launcher.sh
#   bash ~/rk3566_gba/scripts/gba-launcher.sh --rom-dir /home/radxa/roms/gba

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
LOCAL_ENV="$PROJECT_ROOT/config/rk3566-gba.env.local"
HANDHELD_SCRIPT="$SCRIPT_DIR/gba-handheld.sh"

# 如果存在本地配置，先加载它。
# 这样可以把 ROM 目录、手柄事件、停止超时等个人参数放在 config/*.local 中，不需要改脚本。
if [[ -f "$LOCAL_ENV" ]]; then
  # shellcheck disable=SC1090
  source "$LOCAL_ENV"
fi

ROM_DIR="${RK3566_GBA_ROM_DIR:-/home/radxa/roms/gba}"
SCAN_DEPTH="${RK3566_GBA_LAUNCHER_SCAN_DEPTH:-2}"
MGBA_PROCESS_NAME="${RK3566_GBA_PROCESS_NAME:-mgba-qt}"
AUTO_RETURN_DELAY="${RK3566_GBA_LAUNCHER_RETURN_DELAY:-1}"

declare -a ROMS=()

usage() {
  cat <<'EOF'
Usage:
  gba-launcher.sh [options]

Options:
  --rom-dir DIR       ROM directory, default: RK3566_GBA_ROM_DIR or /home/radxa/roms/gba
  --depth N           Scan depth, default: RK3566_GBA_LAUNCHER_SCAN_DEPTH or 2
  -h, --help          Show this help

Menu keys:
  number              Start the selected ROM through gba-handheld.sh
  r                   Refresh ROM list
  s                   Show handheld session status
  x                   Stop current game and gamepad bridge
  q                   Quit launcher

Examples:
  bash ~/rk3566_gba/scripts/gba-launcher.sh
  bash ~/rk3566_gba/scripts/gba-launcher.sh --rom-dir /home/radxa/roms/gba
EOF
}

# 解析命令行参数。
# 目前 launcher 只负责选择游戏；真正启动、停止和手柄映射交给 gba-handheld.sh。
while [[ $# -gt 0 ]]; do
  case "$1" in
    --rom-dir)
      ROM_DIR="${2:-}"
      shift 2
      ;;
    --depth)
      SCAN_DEPTH="${2:-}"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

if [[ -z "$ROM_DIR" ]]; then
  echo "--rom-dir must not be empty." >&2
  exit 2
fi

if ! [[ "$SCAN_DEPTH" =~ ^[0-9]+$ ]] || [[ "$SCAN_DEPTH" -lt 1 ]]; then
  echo "--depth must be a positive integer." >&2
  exit 2
fi

if [[ ! -f "$HANDHELD_SCRIPT" ]]; then
  echo "handheld script not found: $HANDHELD_SCRIPT" >&2
  exit 1
fi

pause() {
  # 菜单命令执行完后停一下，避免状态信息一闪而过。
  read -r -p "Press Enter to continue..." _
}

clear_screen() {
  # 只在交互终端里清屏；如果输出被重定向到日志，不插入控制字符。
  if [[ -t 1 ]]; then
    clear || true
  fi
}

scan_roms() {
  # 扫描 ROM 目录。
  # 使用 -print0 和 mapfile -d ''，确保文件名里有空格时也能正确处理。
  ROMS=()

  if [[ ! -d "$ROM_DIR" ]]; then
    return 0
  fi

  mapfile -d '' ROMS < <(
    find "$ROM_DIR" -maxdepth "$SCAN_DEPTH" -type f \
      \( -iname '*.gba' -o -iname '*.gb' -o -iname '*.gbc' -o -iname '*.zip' \) \
      -print0 | sort -z
  )
}

rom_title() {
  # 菜单里显示简短文件名；实际启动仍然使用完整路径。
  local path="$1"
  local name

  name="$(basename "$path")"
  echo "${name%.*}"
}

show_menu() {
  local index
  local rom

  clear_screen
  echo "RK3566 GBA Launcher v0.1"
  echo "ROM dir: $ROM_DIR"
  echo

  if [[ "${#ROMS[@]}" -eq 0 ]]; then
    echo "No ROM files found."
    echo "Supported extensions: .gba .gb .gbc .zip"
    echo
  else
    index=1
    for rom in "${ROMS[@]}"; do
      printf "%2d. %s\n" "$index" "$(rom_title "$rom")"
      index=$((index + 1))
    done
    echo
  fi

  echo "[number] start  [r] refresh  [s] status  [x] stop  [q] quit"
}

mgba_running() {
  pgrep -x "$MGBA_PROCESS_NAME" >/dev/null 2>&1
}

wait_for_game_exit() {
  # mGBA 由 gba-handheld.sh 后台启动。
  # launcher 在这里等待进程退出；用户关闭 mGBA 后，launcher 清理手柄映射并回到菜单。
  echo
  echo "mGBA is running."
  echo "Close mGBA from the board screen to return to this launcher."

  while mgba_running; do
    sleep 2
  done

  echo
  echo "mGBA exited. Cleaning up gamepad bridge..."
  bash "$HANDHELD_SCRIPT" stop >/dev/null 2>&1 || true

  if [[ "$AUTO_RETURN_DELAY" =~ ^[0-9]+$ ]] && [[ "$AUTO_RETURN_DELAY" -gt 0 ]]; then
    sleep "$AUTO_RETURN_DELAY"
  fi
}

start_rom() {
  # 先启动或重启掌机会话，再等待 mGBA 退出。
  # 这里不直接调用 mgba-qt，目的是复用已经验证过的显示、缩放、音频和手柄桥流程。
  local rom="$1"

  if [[ ! -f "$rom" ]]; then
    echo "ROM not found: $rom" >&2
    pause
    return 1
  fi

  echo "Starting ROM: $rom"
  if mgba_running; then
    bash "$HANDHELD_SCRIPT" restart "$rom"
  else
    bash "$HANDHELD_SCRIPT" start "$rom"
  fi

  wait_for_game_exit
}

show_status() {
  # 调用一键掌机脚本的 status，保持状态输出口径一致。
  bash "$HANDHELD_SCRIPT" status
  pause
}

stop_session() {
  # 手动停止当前游戏和手柄桥。
  # 这用于游戏卡住、测试结束或退出 launcher 前清理现场。
  bash "$HANDHELD_SCRIPT" stop
  pause
}

handle_choice() {
  local choice="$1"
  local index

  case "$choice" in
    r|R)
      scan_roms
      ;;
    s|S)
      show_status
      ;;
    x|X)
      stop_session
      ;;
    q|Q)
      echo "Leaving launcher."
      exit 0
      ;;
    '' )
      ;;
    * )
      if [[ "$choice" =~ ^[0-9]+$ ]]; then
        index=$((choice - 1))
        if [[ "$index" -ge 0 && "$index" -lt "${#ROMS[@]}" ]]; then
          start_rom "${ROMS[$index]}"
          scan_roms
        else
          echo "Invalid selection: $choice"
          pause
        fi
      else
        echo "Unknown menu key: $choice"
        pause
      fi
      ;;
  esac
}

scan_roms

while true; do
  show_menu
  read -r -p "> " CHOICE
  handle_choice "$CHOICE"
done
