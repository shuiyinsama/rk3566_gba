# RK3566 GBA Runbook

这份 runbook 是项目的日常操作手册，目的不是解释所有原理，而是让你在 Windows 开发机和 Radxa CM3 板子之间，可以稳定完成“同步源码、启动游戏、验证手柄/音频、记录稳定性、停止恢复”这些固定动作。

当前默认环境：

- Windows 仓库路径：`D:\1workandstudy\03_rk3566_gba\rk3566_gba`
- WSL 仓库路径：`/mnt/d/1workandstudy/03_rk3566_gba/rk3566_gba`
- 板端仓库路径：`/home/radxa/rk3566_gba`
- 板端用户和地址：`radxa@192.168.8.43`
- 默认测试 ROM：`/home/radxa/roms/gba/pokemon-green.gba`
- 第一阶段屏幕：4.3 寸 HDMI，目标模式 `800x480`

## 1. 入口在哪里

常用入口按用途分成四类：

```text
README.md                         项目总入口，适合先看项目结构和当前路线。
docs/runbook.md                   当前这份日常操作手册。
docs/gba-validation.md            GBA 实测流程和验证结果记录。
docs/development-log.md           开发日志，记录已经完成的阶段性变化。
```

实际运行入口：

```text
scripts/gba-launcher.sh            终端启动器：扫描 ROM、选择游戏、退出后回菜单。
scripts/gba-handheld.sh           一键掌机模式入口：手柄映射 + mGBA 启停。
scripts/gba-session.sh            mGBA 会话管理：start/status/stop/restart。
scripts/monitor-gba.sh            板端稳定性监控。
scripts/audio-check.sh            板端音频检查。
tools/radxa_dev_gui.py            Windows 侧开发助手窗口。
tools/monitor_gba_from_pc.py      Windows 侧远程稳定性监控。
```

配置入口：

```text
config/rk3566-gba.env.example     环境变量模板。
config/*.local                    本地个人配置，默认不提交。
```

## 2. 每次开工先做什么

在 Windows 开发机打开 PowerShell，进入仓库：

```powershell
cd D:\1workandstudy\03_rk3566_gba\rk3566_gba
```

如果要用按钮操作，启动开发助手：

```powershell
python tools\radxa_dev_gui.py
```

如果只想手动确认 WSL 构建是否正常，在 WSL 里运行：

```bash
cd /mnt/d/1workandstudy/03_rk3566_gba/rk3566_gba
cmake --preset debug
cmake --build --preset debug
ctest --preset debug
```

预期结果：

- CMake 配置成功。
- `rk3566-gba` 构建成功。
- `rk3566-gba-help`、`rk3566-gba-check`、`rk3566-gba-probe` 测试通过。

## 3. 同步源码到板子

推荐用 Windows 开发助手按钮同步。开发助手会优先用 `rsync`，如果板端没有 `rsync`，会自动用 `tar` 兜底同步。

同步后，板端应该能看到：

```bash
ls ~/rk3566_gba
```

预期至少包含：

```text
src  docs  scripts  config  assets  logs  build  CMakeLists.txt  README.md
```

注意：

- `build/` 是构建产物目录，不把具体构建结果提交到 Git。
- `logs/` 是日志目录，不把具体运行日志提交到 Git。
- `assets/roms/` 不提交商业 ROM。

## 4. 板端启动游戏

最推荐使用一键掌机模式，因为它会自动处理手柄 event 编号变化：

```bash
bash ~/rk3566_gba/scripts/gba-handheld.sh start /home/radxa/roms/gba/pokemon-green.gba
```

查看状态：

```bash
bash ~/rk3566_gba/scripts/gba-handheld.sh status
```

停止游戏和手柄映射：

```bash
bash ~/rk3566_gba/scripts/gba-handheld.sh stop
```

重启游戏：

```bash
bash ~/rk3566_gba/scripts/gba-handheld.sh restart /home/radxa/roms/gba/pokemon-green.gba
```

如果只想管理 mGBA，不启动手柄映射，用会话脚本：

```bash
bash ~/rk3566_gba/scripts/gba-session.sh start /home/radxa/roms/gba/pokemon-green.gba
bash ~/rk3566_gba/scripts/gba-session.sh status
bash ~/rk3566_gba/scripts/gba-session.sh stop
bash ~/rk3566_gba/scripts/gba-session.sh restart /home/radxa/roms/gba/pokemon-green.gba
```

## 5. 配置本地参数

如果不想每次都输入 ROM 路径，可以复制配置模板：

```bash
cd ~/rk3566_gba
cp config/rk3566-gba.env.example config/rk3566-gba.env.local
```

编辑 `config/rk3566-gba.env.local` 后加载：

```bash
source ~/rk3566_gba/config/rk3566-gba.env.local
```

常用配置：

```bash
export RK3566_GBA_ROM="/home/radxa/roms/gba/pokemon-green.gba"
export RK3566_GBA_ROM_DIR="/home/radxa/roms/gba"
export RK3566_GBA_LAUNCHER_SCAN_DEPTH="2"
export RK3566_GBA_GAMEPAD_EVENT="auto"
export RK3566_GBA_STOP_TIMEOUT="8"
export RK3566_GBA_MONITOR_DURATION="1800"
export RK3566_GBA_MONITOR_INTERVAL="10"
```

加载后可以简化启动命令：

```bash
bash ~/rk3566_gba/scripts/gba-handheld.sh start
```

## 6. Launcher 启动器

如果 ROM 已经放在 `/home/radxa/roms/gba`，可以直接启动终端 launcher：

```bash
bash ~/rk3566_gba/scripts/gba-launcher.sh
```

如果 ROM 在其它目录：

```bash
bash ~/rk3566_gba/scripts/gba-launcher.sh --rom-dir /home/radxa/roms/gba
```

launcher 菜单按键：

```text
数字  启动对应 ROM
r     重新扫描 ROM 列表
s     查看当前 mGBA 和手柄映射状态
x     停止当前游戏和手柄映射
q     退出 launcher
```

实现方式：

- `gba-launcher.sh` 只负责扫描 ROM 和显示菜单。
- 选择游戏后，它调用 `gba-handheld.sh start <rom>`。
- `gba-handheld.sh` 继续负责自动识别手柄、启动手柄映射、切换显示和启动 mGBA。
- mGBA 退出后，launcher 会清理手柄映射并回到菜单。

这个版本还是 v0.1，属于终端菜单。它的目标是先验证“开机后选游戏、进游戏、退回菜单”的流程，不追求漂亮 UI。

## 7. 稳定性监控

推荐从 Windows 电脑上启动监控，这样你可以在电脑终端看到实时记录。

启动游戏并记录 30 分钟：

```powershell
python tools\monitor_gba_from_pc.py --launch --rom /home/radxa/roms/gba/pokemon-green.gba --duration 1800 --interval 10
```

如果游戏已经在板子上运行，只记录状态：

```powershell
python tools\monitor_gba_from_pc.py --duration 1800 --interval 10
```

板端直接记录：

```bash
bash ~/rk3566_gba/scripts/monitor-gba.sh --duration 1800 --interval 10
```

记录时重点看：

- mGBA 进程是否一直存在。
- HDMI 是否保持 `800x480`。
- 温度是否稳定，没有持续失控上升。
- 游戏画面和声音是否连续。
- 手柄输入是否持续可用。

当前已经验证过一轮 30 分钟稳定性：

- 采样 175 次。
- 温度范围约 `71.1 C` 到 `73.9 C`。
- 15 分钟约 `71.7 C`。
- 30 分钟结束约 `71.7 C`。
- mGBA 未崩溃，HDMI 保持 `800x480`。

## 8. 手柄验证

先插入手柄，再查看脚本自动识别到哪个事件设备：

```bash
bash ~/rk3566_gba/scripts/gba-handheld.sh --list-gamepads
```

预期能看到类似：

```text
== auto selected ==
/dev/input/event3

== /dev/input/by-id/*event-joystick ==
/dev/input/by-id/xxx-event-joystick -> /dev/input/event3
```

这里的 `event3` 可能下次开机变成 `event9`，这是正常的。脚本优先使用 `/dev/input/by-id/*event-joystick`，这个路径更稳定，会自动指向新的 event。

如果游戏里手柄不能控制，按顺序检查：

```bash
bash ~/rk3566_gba/scripts/gba-handheld.sh --list-gamepads
cat /tmp/rk3566-gba/gamepad-bridge.log
sudo evtest /dev/input/eventX
```

把 `eventX` 换成自动识别出来的实际路径。按手柄按钮时，`evtest` 应该打印 `EV_KEY` 或 `EV_ABS` 事件。

当前已知情况：

- 板端内核缺少 `joydev` 模块。
- `/dev/input/js0` 不存在属于已知现象。
- 当前路线不是依赖 joystick 层，而是使用 `evdev -> uinput 虚拟键盘 -> mGBA 默认键盘映射`。

## 9. 音频验证

列出声卡：

```bash
cat /proc/asound/cards
aplay -l
aplay -L | sed -n '1,80p'
```

使用脚本检查：

```bash
bash ~/rk3566_gba/scripts/audio-check.sh
```

播放测试音：

```bash
bash ~/rk3566_gba/scripts/audio-check.sh --play
```

如果默认设备没有声音，再指定设备，例如：

```bash
bash ~/rk3566_gba/scripts/audio-check.sh --play --device plughw:0,0
bash ~/rk3566_gba/scripts/audio-check.sh --play --device plughw:1,0
```

当前已验证：

- `rockchip-hdmi` 可识别。
- `rockchip-rk817` 可识别。
- `speaker-test -D default` 有声音。
- HDMI 屏和板载音频都能出声。
- GBA 游戏声音连续，无明显爆音。
- 底噪偏大，先记录，暂不阻塞第一阶段。

## 10. 显示验证

查看当前显示状态：

```bash
bash ~/rk3566_gba/scripts/gba-session.sh status
```

如果需要手动查看 X11 显示模式：

```bash
DISPLAY=:0 XAUTHORITY=/run/user/1000/gdm/Xauthority xrandr --current
```

正常目标：

- HDMI 已连接。
- 当前模式为 `800x480`。
- 游戏窗口能正常显示。

如果 `DISPLAY=:1` 报 `Can't open display :1`，先不要纠结，说明当前图形会话很可能在 `:0`。项目脚本会优先自动处理常见显示环境。

## 11. 常见故障处理

### mGBA 提示 failed to open game file

检查 ROM 路径是否存在：

```bash
file /home/radxa/roms/gba/pokemon-green.gba
ls -l /home/radxa/roms/gba/pokemon-green.gba
```

如果路径不存在，先把 ROM 放到正确位置，或者启动时传入实际路径。

### 游戏画面特别小

先使用项目脚本启动，不要直接双击或手动打开 mGBA：

```bash
bash ~/rk3566_gba/scripts/gba-handheld.sh start /home/radxa/roms/gba/pokemon-green.gba
```

如果还是不合适，再进入 mGBA 的 Audio/Video 设置里检查缩放。GBA 原始分辨率是 `240x160`，在 `800x480` 屏上需要整数倍或合适比例缩放。

### stop 后看起来还有残留

运行：

```bash
bash ~/rk3566_gba/scripts/gba-handheld.sh status
ps -ef | grep -E 'mgba|gamepad-keyboard-bridge' | grep -v grep
```

正常情况下，`stop` 后 mGBA 应该退出，手柄桥也应该停止。

### 手柄灯不亮

这通常不是 mGBA 配置问题，而是 USB 供电、线缆、手柄模式或内核识别问题。先检查：

```bash
lsusb
dmesg | tail -80
bash ~/rk3566_gba/scripts/gba-handheld.sh --list-gamepads
```

如果 `lsusb` 都看不到手柄，先换线、换 USB 口或重新上电。

## 12. 验证结果写到哪里

临时日志：

```text
logs/                              Windows/PC 侧临时日志目录。
~/rk3566_gba/logs/                 板端稳定性监控日志目录。
/tmp/rk3566-gba-mgba.log           mGBA 运行日志。
/tmp/rk3566-gba/gamepad-bridge.log 手柄映射日志。
```

长期记录：

```text
docs/gba-validation.md             写实测结果、通过/未通过、温度、音频、手柄结论。
docs/development-log.md            写项目结构、脚本、工具和阶段性开发变化。
```

不要提交：

- 商业 ROM。
- 大量运行日志。
- CMake 构建产物。
- 个人本地配置。

## 13. 当前阶段结论

截至目前，第一阶段 GBA 路线已经打通：

- HDMI 800x480 可用。
- mGBA 能运行 GBA 游戏。
- 30 分钟稳定性记录通过。
- 默认音频可用，HDMI 和板载音频都能出声。
- 手柄不走 `joydev`，改走 evdev 自动识别和用户层键盘映射。

下一阶段重点不再是“能不能跑起来”，而是把体验做成更接近掌机：

- 固化一键启动和停止。
- 提高手柄映射可靠性。
- 整理开机自动进入游戏的方案。
- 继续观察散热、底噪和长期运行稳定性。
