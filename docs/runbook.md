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
scripts/gba-autostart.sh          在板端管理 KDE 登录后的全屏菜单。
scripts/gba-launcher.sh           在当前终端手动运行手柄菜单。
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
- Linux 装有 Python 3.10 或以上版本时还会运行 `rk3566-gba-launcher`，通过模拟输入检查菜单与组合键。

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

手柄选游戏、组合键返回菜单请使用第 6 节的 Launcher。单独测试一个 ROM 时，可以通过掌机模式脚本直接启动游戏。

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
export RK3566_GBA_EXIT_HOLD="1.5"
export RK3566_GBA_STOP_TIMEOUT="8"
export RK3566_GBA_MONITOR_DURATION="1800"
export RK3566_GBA_MONITOR_INTERVAL="10"
```

加载后可以简化启动命令：

```bash
bash ~/rk3566_gba/scripts/gba-handheld.sh start
```

## 6. Launcher 启动器

### 开机即用

当前板子的 GDM 会自动登录 `radxa`。KDE X11 启动后，用户服务 `rk3566-gba-launcher.service` 在 HDMI 输出上打开 800×480 的全屏图形菜单。即使 SSH 断开或电脑关机，菜单仍可使用。手柄晚插或拔下重插时，启动器会在后台重试。

Windows 端运行 `python tools\radxa_dev_gui.py`，在「掌机菜单 · LVDS / HDMI」区域操作。已安装并且在运行时，直接用手柄即可。

新版菜单与游戏共用 `scripts/gba_display.py` 选择 X11 输出。单接 LVDS 时无需等待 HDMI。两屏同时启用时优先将 LVDS 设为主屏，内屏关闭且 HDMI 已启用时沿用 HDMI。脚本不会安装驱动或写入设备树。5 寸屏目前处于[转接板验证准备阶段](../hardware/lcd1_to_hot050/README.md)，手工同步时要同时更新 `gba_display.py`、`gba-autostart.sh` 和 `launch-gba.sh`。

| 按钮 | 作用 |
| --- | --- |
| 安装并开启自启动 | 同步菜单脚本和图片，启用用户服务并打开菜单。已运行的菜单不会重启。 |
| 更新并重启菜单 | 同步同一套文件并开启自启动，检查依赖后重新打开菜单。如果 mGBA 正在运行，保留游戏会话，回到菜单后再点一次即可。 |
| 打开掌机菜单 | 手动退出后在本机屏幕上重新打开。重复点击不会再开一份。 |
| 查看自启动状态 | 查看开机设置、运行状态和当前手柄设备。正常运行时应为 `UnitFileState=enabled` 和 `ActiveState=active`。 |
| 关闭下次自启动 | 取消后续桌面登录时的自动启动，当前游戏不受影响。 |

同步仅包含启动器所需文件，保留板端游戏、存档和个人配置。图形界面依赖 PyQt5、python3-xlib 和中文字体。在当前 Debian KDE 镜像上，如果缺少这些依赖，安装和更新会尝试从配置好的 APT 源下载到当前用户目录，默认在 `~/.local/share/rk3566-gba/runtime` 及 `~/.local/share/fonts/rk3566-gba` 下。首次获取依赖需要可用的软件源。也可以通过开发助手「板端安装 GBA 工具」安装系统包。

### 从 SSH 管理板端菜单

已经同步脚本时，可在 SSH 终端按需选用下列命令。安装只写入当前用户的 systemd 配置目录，不修改 GDM 自动登录、sudoers 或设备权限。

```bash
# 安装并开启
bash ~/rk3566_gba/scripts/gba-autostart.sh install
# 已同步新版时更新并重新打开菜单
bash ~/rk3566_gba/scripts/gba-autostart.sh update
# 查看状态
bash ~/rk3566_gba/scripts/gba-autostart.sh status
# 先在游戏内存档、退出到菜单，再从 SSH 恢复本次登录的 KDE 桌面
bash ~/rk3566_gba/scripts/gba-autostart.sh desktop
# 从桌面回到掌机
bash ~/rk3566_gba/scripts/gba-autostart.sh start
# 仅取消下次自启动
bash ~/rk3566_gba/scripts/gba-autostart.sh disable
```

掌机模式保留 KDE X11 会话和窗口管理器。安装脚本在当前用户的 `plasma-plasmashell.service.d` 和 `plasma-krunner.service.d` 下创建 `60-rk3566-gba.conf`，启用掌机自启动时暂停桌面外壳和搜索框。执行 `desktop` 后，运行目录中的 `rk3566-gba-desktop` 标记允许恢复桌面。执行 `start` 或重启后清除标记。关闭下次自启动后再次登录将进入普通桌面。

菜单进程异常退出会自动重启。若持续启动失败，从 SSH 执行上述 `desktop` 命令，再用 `journalctl --user -u rk3566-gba-launcher.service -n 30 --no-pager` 排查。更换镜像后需确认自动登录、X11 和 `xdg-desktop-autostart.target` 可用。

### 封面与分类

默认在 `/home/radxa/roms/gba` 下扫描两层目录。比如 `game.gba` 优先匹配同目录的 `game.png`、`game.jpg`、`game.jpeg`，其次匹配该目录下 `covers/` 中的同名图片。支持全大写扩展名。建议用正方形封面，其他比例会保留完整图片。缺失或损坏时使用自动配色的像素卡带。替换图片后按 Select 刷新。

最近游玩显示最近正常返回的 20 款游戏。收藏与游玩记录按 ROM 相对路径区分，和背景、动画设置一起保存在 `${XDG_STATE_HOME:-~/.local/state}/rk3566-gba/menu.json`。只在游戏库中显示实际扫描到的游戏。仅有一款时封面居中，左右不重复展示。

### 在当前终端手动调试

1. 同步源码，确认板端 `scripts/` 下同时有 `gba-launcher.sh`、`gba_launcher.py`、`gba-handheld.sh` 和 `gamepad-keyboard-bridge.py`。
2. 如果之前单独启动过游戏或手柄映射，先保存进度并退出。用 `gba-handheld.sh start` 启动的会话可以用 `bash ~/rk3566_gba/scripts/gba-handheld.sh stop` 停止。手动启动的映射在原终端按 Ctrl+C 停止。
3. 连接手柄，在 HDMI 桌面上打开终端，建议最大化。用桌面用户运行下面的命令。若从 SSH 启动，选游戏的菜单会显示在 SSH 终端，游戏仍在 HDMI 上。

```bash
bash ~/rk3566_gba/scripts/gba-launcher.sh
```

默认扫描 `/home/radxa/roms/gba` 下两层目录。菜单顶部显示 `Gamepad: /dev/input/eventX` 后即可用手柄操作。已有菜单运行时请先正常退出，避免争用手柄。

### 图形菜单的 Xbox 手柄操作

| 场景 | 按键 | 作用 |
| --- | --- | --- |
| 菜单 | 十字键或左摇杆左右 | 切换游戏，长按连续浏览，首尾循环 |
| 菜单 | LB / RB | 切换游戏库、最近游玩、收藏 |
| 菜单 | X | 收藏或取消收藏 |
| 菜单 | Y | 系统设置，上下选择，A 确认，B 返回 |
| 菜单 | A 或 Start | 启动当前选中项 |
| 菜单 | Select | 刷新游戏列表 |
| 菜单 | B | 从设置或其他分类返回，在游戏库中无操作 |
| 游戏 | 单按 Start 或 Select | 保留原游戏功能 |
| 游戏 | 长按 Xbox 中央键，或同时按住 Start + Select | 默认 1.5 秒，进度条走满后返回原选中项，提前松开取消 |

Xbox 的 Start 对应菜单键（☰），Select 对应视图键（两个重叠方框）。退出前先在游戏里存档并等写入完成。组合键不会自动保存。先按下的按键有 120 毫秒等待时间，若两键相隔太久，游戏可能先收到第一个键。

### 一次验证两项功能

1. 按 Y 再按 A 进入封面演示。左右切换三张原创封面，确认缩放与背景渐变，按 B 返回。演示不会启动游戏或加入最近游玩。实际游戏库里用 X 收藏，按 LB 查看收藏，RB 回到游戏库。
2. 选第二个游戏，按 A 启动。验证方向键、A/B 和单独按 Start、Select 的效果。
3. 两键一起按住约半秒再全部松开，应留在游戏内。再一起按住约两秒，应只退出一次，选中项仍是第二个游戏。
4. 松开两键，选另一个游戏，用 Start 启动，再用组合键返回。确认没有重复启动、卡键或再次要求输入密码。
5. 单独长按 Xbox 键验证备用退出。菜单内连按 B 应停留在游戏库。检查游戏启动和退出期间屏幕始终显示掌机内容。

### 可选参数与恢复

下面的命令分别用于指定 ROM 目录、调整长按时间、手动指定手柄、调换 A/B 和只用键盘。

```bash
bash ~/rk3566_gba/scripts/gba-launcher.sh --rom-dir /home/radxa/roms/gba
bash ~/rk3566_gba/scripts/gba-launcher.sh --exit-hold 2
bash ~/rk3566_gba/scripts/gba-launcher.sh --event /dev/input/event3
bash ~/rk3566_gba/scripts/gba-launcher.sh --swap-ab
bash ~/rk3566_gba/scripts/gba-launcher.sh --no-gamepad
```

手动运行的终端版沿用上下移动、左右翻页、Y 或 RB 查看状态。键盘命令需要按 Enter。菜单中输入编号启动，`r` 刷新，`s` 查看状态，`q` 退出。游戏中可在启动器终端输入 `x` 结束本次游戏。图形版在桌面运行 `gba-launcher.sh --gui`，可用方向键、Enter、Esc、Q/E、X、Y、R 调试。

手柄断连或游戏启动时未找到手柄，启动器会自动重试。如果一直等待手柄，按第 8 节排查。若游戏立即退出，查看 `/tmp/rk3566-gba-mgba.log`。

Launcher 常驻一个手柄映射进程，用 `launch-gba.sh --keep-existing` 启动 mGBA。图形菜单优先请求本次游戏窗口正常关闭。若 1 秒内仍未响应，再发 SIGTERM，默认等待 8 秒后才会强制结束。独立的 `gba-handheld.sh start` 继续用于单个游戏的调试。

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

如需单独验证按键事件，先退出游戏和菜单以释放手柄，再查看设备。

```bash
bash ~/rk3566_gba/scripts/gba-handheld.sh --list-gamepads
evtest /dev/input/eventX
```

把 `eventX` 换成自动识别出来的实际路径。按手柄按钮时，`evtest` 应该打印 `EV_KEY` 或 `EV_ABS` 事件。

当前已知情况：

- 板端内核缺少 `joydev` 模块。
- `/dev/input/js0` 不存在属于已知现象。
- 图形菜单接收 evdev 手柄事件，游戏按键只投递给本次 mGBA 的全屏窗口。菜单还轮询同一手柄的按键状态，检查长按退出。独立调试脚本和终端版继续使用 XTEST 或 uinput。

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

### 全屏游戏出现鼠标指针

通过菜单或 `launch-gba.sh` 启动的全屏游戏获得焦点后，`gba_cursor.py` 会通过 X11 XFIXES 隐藏光标。切出游戏、离开全屏或退出时恢复。用 `--windowed` 启动时保留鼠标。若指针一直可见，检查板端脚本是否同步，并查看 `$XDG_RUNTIME_DIR/rk3566-gba-cursor.log` 中的隐藏、恢复记录或错误提示。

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

下一轮上板重点验证手柄操作和长时间游戏体验。

- 按第 6 节实测菜单、组合键返回和切换游戏。
- 复测断连重插和存档恢复。
- 复测自动登录、开机进入菜单和延迟插入手柄。
- 继续观察散热、底噪和长期运行稳定性。
