# CM3 LCD1 → 鑫洪泰 5 寸 LVDS · A1

[打开 KiCad 9 工程](hot050-a1.kicad_pro) · [PCB](hot050-a1.kicad_pcb) · [原理图](hot050-a1.kicad_sch) · [物料表](bom.csv) · [逐针通断表](cable-map.csv) · [排线核样单](cable-check.md)

**状态为已布线、待核样。** 适用 Radxa CM3 IO Board V1.36 和无触摸 TFT-H050A7SVISTKN40。保留 HDMI 启动配置。A1 由 J3 外接两路电源和三路控制信号，接入 LCD1 后还需要控制器、设备树和上电顺序配合。未投板、未插屏、未测阻抗或点亮。

![转接板元件面，屏在上，底板在下](preview.png)

图中 J1、J2 使用项目自绘的闭合态简化外形模型。插座高度、锁扣打开行程和排线弯折请按厂图及实物复核，外壳设计不要直接套用渲染图。

## 装配方向

参照上图，板上字朝正。A1 原理图和 PCB 使用插座厂商的焊盘号，A0 的 J1 和 J2 数字表示远端脚号。**禁止直接套用 A0 的引脚数字。**

| 接口 | 板上料号与位置 | 方向与接法 |
|---|---|---|
| J1 | [Hirose FH35C-31S-0.3SHW(99)](https://www.hirose.com/en/product/p/CL0580-2923-7-99)，下边缘 | 底板和转接板元件面朝上，插口相对，排线平放。左侧 J1.31 对应 LCD1.1，右侧三角标记是 J1.1 |
| J2 | [Omron XF2M-4015-1A](https://omronfs.omron.com/en_US/ecb/products/pdf/en-xf2m.pdf)，上边缘 | 屏在上、显示面朝上，屏尾向下平直插入。左侧 TFT 1 对 J2.40，右侧 J2.1 对屏 40。按屏尾编号确认方向 |
| J3 | [JST B8B-PH-K-S，配 PHR-8](https://order.jst-mfg.com/InternetShop/app/pdf_show.php?kbn=1&key=ePH.pdf)，左下角 | PH 系列 2.00 mm 直立座。从元件面左至右为 5V、GND、3V3、GND、RESX、DISP、BL_CTRL、GND。线束须按接触件端号复核 |

J1 仅引入 LVDS 和八个地脚。底板自带背光、电源和分压复位信号在转接板端悬空。J2 为双面接触，反插仍可能导通。屏尾 1、2 接高压背光正极，5、6 接逻辑电源。**每次插拔都先断电并确认输出已放电。**

| LVDS 信号 | 底板 LCD1 | J1 焊盘 | J2 焊盘 | 屏尾 | 板内 P / N 铜线长（mm） |
|---|---|---|---|---|---|
| CLK + / − | 17 / 18 | 15 / 14 | 25 / 26 | 16 / 15 | 31.537 / 31.537 |
| D0 + / − | 20 / 21 | 12 / 11 | 9 / 10 | 32 / 31 | 30.999 / 30.999 |
| D1 + / − | 14 / 15 | 18 / 17 | 13 / 14 | 28 / 27 | 31.289 / 31.289 |
| D2 + / − | 11 / 12 | 21 / 20 | 17 / 18 | 24 / 23 | 31.368 / 31.368 |
| D3 + / − | 23 / 24 | 9 / 8 | 21 / 22 | 20 / 19 | 32.283 / 32.283 |

## 版图与打样前检查

- 52 × 38 mm，四角 Ø2.7 mm 非金属化安装孔，孔心距各边 3 mm。元件均在正面。四层从上到下为信号与电源、GND、GND、信号与电源。两层内层均已填铜。
- 按 1.6 mm 总厚、外铜 35 µm、内铜 18 µm、外层参考地距离 0.10 mm 预设。LVDS 主干线宽 0.15 mm、对内边距 0.19 mm，转弯、扇出和调长处局部变化。每根 LVDS 线两次换层，过孔 0.45/0.20 mm。线长仅统计 PCB 平面铜线，未计过孔、模组、排线与底板。按板厂实际叠层复算并确认 100 Ω 差分阻抗，必要时调线并重新检查。
- PCB 最小间距规则 0.13 mm，最小孔径 0.20 mm。J1 两排交错，封装按厂图单独绘制铜皮及钢网开口。确认板厂孔环、孔到铜、阻焊及盖油能力。确认贴装厂能处理 0.3 mm FPC 座及厂图推荐的 0.10 mm 钢网。
- 复核 [TPS61165DBVR](https://www.ti.com/lit/ds/symlink/tps61165.pdf) 的 DBV 引脚、[L1 SWPA4020S100MT](https://jlcpcb.com/partdetail/Sunlord-SWPA4020S100MT/C82398) 的峰值和温升裕量、C4 直流偏压下的有效容量及 D1 极性。R8 暂装 10 Ω，按 200 mV 参考值估算背光总电流约 20 mA，实测前保持 BL_CTRL 低。
- 六个测试点按 TP1 至 TP6 排列为 LED+、LED−、GND、3V3、RST、DISP。LED− 是采样回路，不能当作示波器接地端。用匹配的假负载测升压输出、限流和关断，再断电接屏。控制脚用 3.3 V 逻辑，先核对控制器电平和复位默认状态。按 [电源顺序与点屏步骤](../README.md#linux-适配与上电验收) 验收。
- 目前设备树仅有[时序候选参数](../panel-timing.dtsi)，仍须确认厂家的消隐定义、像素采样边沿和关机保持视频要求，分配 GPIO 并复核 TX0 路由。

## 离线复查

本版在 KiCad 9.0.7 中通过 ERC、DRC 和 PCB 对原理图的一致性检查，未连接项为零。符号采用无源脚，ERC 无法判断电源方向、接错电压或反插。脚本独立读取保存后的板文件，核对 A0 接线、底板 PADS 网络、A1 座子反序、物料表、测试点、地层和差分长度。两类检查均无法验证手上的实物。

在仓库根目录的 PowerShell 中执行以下命令。将 KiCad 的 bin 目录加入 PATH，或将 kicad-cli 改为本机的完整路径。

```powershell
$board = 'hardware/lcd1_to_hot050/a1/hot050-a1'
kicad-cli sch erc --exit-code-violations -o build/a1-erc.rpt "$board.kicad_sch"
kicad-cli pcb drc --schematic-parity --exit-code-violations -o build/a1-drc.rpt "$board.kicad_pcb"
python -m pip install --target build/lvds-verify kiutils==1.4.8
$env:PYTHONPATH = (Resolve-Path build/lvds-verify).Path
python hardware/lcd1_to_hot050/a1/verify_a1.py
```
