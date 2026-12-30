#!/usr/bin/env bash
set -euo pipefail

# 保留原有入口和本地配置。菜单与 mGBA 以当前用户运行。
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOCAL_ENV="$SCRIPT_DIR/../config/rk3566-gba.env.local"
if [[ -f "$LOCAL_ENV" ]]; then
  set -a
  # shellcheck disable=SC1090
  source "$LOCAL_ENV"
  set +a
fi

if [[ " $* " == *" --gui "* ]]; then
  runtime="${XDG_DATA_HOME:-$HOME/.local/share}/rk3566-gba/runtime"
  export PYTHONPATH="${PYTHONPATH:+$PYTHONPATH:}$runtime/usr/lib/python3/dist-packages"
fi

exec python3 "$SCRIPT_DIR/gba_launcher.py" "$@"
