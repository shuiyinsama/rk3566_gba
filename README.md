# rk3566_gba

RK3566 / Radxa CM3 掌机验证项目。GBA 已在 4.3 寸 HDMI 屏上运行。下一块内屏暂定为鑫洪泰 `TFT-H050A7SVISTKN40`，5 寸 800×480 无触摸 LVDS。[LCD1 转接板 A1 已完成布线和离线检查](hardware/lcd1_to_hot050/a1/README.md)。尚未打样或接屏实测，现有 HDMI 路径继续保留。

## 开机进入掌机菜单

当前 Radxa CM3 使用 Debian 12、KDE X11 和 GDM 自动登录。安装新版菜单后，开机在 HDMI 小屏上显示 800×480 横向封面游戏库。手柄可以在开机后接入，无需板端键盘、鼠标或 sudo 密码。

首次部署或重装菜单时，在 Windows 开发助手里点 **安装并开启自启动**。这个按钮会同步所需脚本、启用当前用户的服务并打开菜单。手动退出后可在电脑上点 **打开掌机菜单**。点 **关闭下次自启动** 会保留正在运行的游戏。

已有旧版菜单时，点 **更新并重启菜单**。左右选游戏，LB/RB 切分类，X 收藏，Y 打开设置，A 启动。先在游戏内保存进度，再长按 **Xbox 中央键** 或 **Start + Select** 1.5 秒，进度条走满后返回原来的位置。

掌机模式下 B 只在菜单内返回。需要桌面时，先回到游戏库，在 SSH 中执行 `bash ~/rk3566_gba/scripts/gba-autostart.sh desktop`。执行 `bash ~/rk3566_gba/scripts/gba-autostart.sh start` 可重新进入掌机模式。切回桌面不取消下次开机自启动。

封面用与游戏同名的 PNG 或 JPG，放在游戏旁边或同级的 `covers/` 下。没有图片时自动显示像素卡带。只有一个游戏也能按 **Y → A** 进入封面演示，左右切换查看背景渐变和缩放，按 B 返回。详见 [操作手册第 6 节](docs/runbook.md#6-launcher-启动器)。

## 构建

项目使用 CMake 管理。

Windows 开发机建议通过 WSL Ubuntu 构建，不需要 SSH 到 WSL。SSH 主要用于后续连接 Radxa CM3 板端做实际硬件验证。

```bash
cmake --preset debug
cmake --build --preset debug
ctest --preset debug
./build/debug/rk3566-gba --help
```

若之前在 Windows 原生路径下生成过 `build/debug`，切到 WSL 后可能遇到 CMake cache 路径不匹配。删除 `build/debug` 后重新运行 `cmake --preset debug` 即可。

## 项目目录

```text
src/      C++ 验证工具源码，例如平台探测和 GBA 环境检查。
docs/     阶段方案、验证记录、开发日志和硬件资料。
scripts/  板端运行脚本，例如启动、监控、音频、输入和一键掌机模式。
config/   配置模板和本地参数示例；个人配置使用 *.local，不提交。
assets/   项目素材、截图、图标和资源说明；不提交商业 ROM。
logs/     本机和板端临时日志；只提交 README，具体日志默认忽略。
build/    CMake 构建产物；只提交 README，具体产物默认忽略。
```

当前还保留两个辅助目录：

```text
hardware/ 硬件转接板、引脚表和 PCB 草案。
tools/    Windows/PC 侧开发辅助工具，例如 Tkinter 开发助手。
```

## 开发助手

Windows 上可以启动 Python 图形窗口，把 WSL 构建、同步源码、板端构建和板端验证做成按钮：

```powershell
python tools\radxa_dev_gui.py
```

首次连接板子时，先填写用户名和 IP，然后点“初始化 SSH 免密终端”，按提示输入一次板子密码。之后常用流程可以点“一键全流程”。

同步源码时优先使用板端 `rsync`。如果板端没有安装 `rsync`，开发助手会自动改用 `tar` 兜底同步；兜底同步可以继续推进验证，但不会删除板端已存在而本地已移除的旧文件。

进入 GBA 实测前，点“板端安装 GBA 工具”安装 `mgba-qt`、`retroarch` 和 `libretro-mgba`。这个步骤需要在弹出的终端里输入一次板子 sudo 密码。

第一阶段上板后先跑平台探测：

```bash
./build/debug/rk3566-gba probe
```

确认 HDMI、音频、输入和温度基线后，再进入 GBA 实测准备：

```bash
./build/debug/rk3566-gba gba-check
```

GBA 模拟器环境准备好后，可以用一键启动脚本切换 HDMI 分辨率并启动 mGBA：

```bash
bash ~/rk3566_gba/scripts/launch-gba.sh /home/radxa/roms/gba/pokemon-green.gba
```

开始 30 分钟稳定性记录时，可以直接在电脑上运行：

```powershell
python tools\monitor_gba_from_pc.py --launch --rom /home/radxa/roms/gba/pokemon-green.gba --duration 1800 --interval 10
```

这条命令会通过 WSL SSH 连接板子，先后台启动 mGBA，再把温度、CPU、内存、mGBA 进程和 HDMI 模式实时显示在电脑终端里；电脑端日志会写入 `logs/`，板端 CSV 和文本日志会写入 `~/rk3566_gba/logs/`。

如果模拟器已经在板子上运行，只想记录当前状态，可以去掉 `--launch`：

```powershell
python tools\monitor_gba_from_pc.py --duration 1800 --interval 10
```

如果 mGBA 无法直接识别 USB 手柄，但 `evtest` 能看到手柄事件，可以先用用户层映射脚本把手柄转换成 mGBA 默认键盘按键：

```bash
python3 ~/rk3566_gba/scripts/gamepad-keyboard-bridge.py --show-events
```

保持这个终端运行，再启动 mGBA。默认映射为方向键、`X`/`Z`、`Enter`、`Backspace`、`A`/`S`，对应 mGBA 常见默认键位。

音频验证可以先列出板端音频状态，再播放测试音：

```bash
bash ~/rk3566_gba/scripts/audio-check.sh
bash ~/rk3566_gba/scripts/audio-check.sh --play
```

如果默认设备没有声音，再根据 `aplay -l` 中的声卡编号尝试 `--device plughw:X,Y`。

退出和重启验证使用会话管理脚本：

```bash
bash ~/rk3566_gba/scripts/gba-session.sh status
bash ~/rk3566_gba/scripts/gba-session.sh stop
bash ~/rk3566_gba/scripts/gba-session.sh start /home/radxa/roms/gba/pokemon-green.gba
bash ~/rk3566_gba/scripts/gba-session.sh restart /home/radxa/roms/gba/pokemon-green.gba
```

一键掌机模式会把手柄映射和 mGBA 启动合在一起：

```bash
bash ~/rk3566_gba/scripts/gba-handheld.sh start /home/radxa/roms/gba/pokemon-green.gba
bash ~/rk3566_gba/scripts/gba-handheld.sh status
bash ~/rk3566_gba/scripts/gba-handheld.sh stop
```

如果需要通过 SSH 手动打开已安装的 HDMI 菜单，运行下面的命令。默认扫描 `/home/radxa/roms/gba`。

```bash
bash ~/rk3566_gba/scripts/gba-autostart.sh start
```

Launcher 自行管理手柄。调试独立的掌机脚本或手柄映射前，请先使用上面的 `desktop` 命令释放手柄。

手柄的 `/dev/input/eventX` 编号可能会变化，脚本会优先使用 `/dev/input/by-id/*event-joystick` 自动定位。需要排查时运行：

```bash
bash ~/rk3566_gba/scripts/gba-handheld.sh --list-gamepads
```

## 文档

- [Runbook 日常操作手册](docs/runbook.md)
- [RK3566 多模拟器掌机阶段方案](docs/hardware-selection.md)
- [阶段一 HDMI 验证清单](docs/phase1-hdmi-validation.md)
- [GBA 实测流程与记录](docs/gba-validation.md)
- [开发记录](docs/development-log.md)
- [Radxa CM3 IO Board DSI 接口分析](docs/cm3-io-dsi-analysis.md)
- [Waveshare 4inch DSI LCD 适配分析](docs/waveshare-4inch-dsi-lcd-analysis.md)
- [U90074 转 Waveshare 15-pin DSI 转接小板草案](hardware/u90074_to_waveshare_15pin_dsi/README.md)

## 当前路线

先用 IO Board 的 LCD1 验证 5 寸 LVDS 模组，测量拖影、亮度和功耗后再确定成品底板接口。[4.3 寸 LVDS 方案](docs/kd043wvfla096b-lvds.md)保留作备选。历史 DSI 转接板与这两块 LVDS 屏均不通用。

## 文档编码

本仓库 Markdown 文档使用 UTF-8。若在 PowerShell 或部分终端看到中文乱码，优先用 VS Code、Typora、Obsidian 或其它 UTF-8 Markdown 查看器打开。
