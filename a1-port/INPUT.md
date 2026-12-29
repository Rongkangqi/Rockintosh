# DshanPi A1 触控中断与键鼠事件

**结论**　这块板上，触控芯片地址在实测时没有应答。原厂驱动仍注册触摸设备，产生约 12 万次中断每秒。修复版在无应答时不注册输入或中断。单独的虚拟键鼠通路已经到达 XNU 的 HID 事件分发函数。尚未确认真人触摸、物理键鼠、屏幕实际可见性、图形应用接收或 macOS 登录。所有镜像和临时驱动都在内存中运行，未改写 eMMC。

## 触控为什么显示可用

实机 Linux 6.1.75，设备树声明 I²C4 的 0x38、触摸中断 GPIO4_C6 低电平触发、复位 GPIO4_C7，坐标范围 480×800。原配置中看到 fts_ts、Weston 触摸能力、DSI-1 启用和 LCD 供电启用。触摸中断线读数为低。两秒内触摸中断增加约 24 万次，I²C4 中断增量为零。仅凭设备树和输入节点无法确认触控组件已经接通。

对照百问网 SDK 中的 `arch/arm64/boot/dts/rockchip/rk3576-100ask-480-800-mipi.dtsi` 和 `drivers/input/touchscreen/focaltech_touch/focaltech_core.c`，原驱动在识别控制器前创建输入设备，即使识别失败也能继续注册中断。连续读失败超过五次后，后续回调直接返回错误，线程仍把中断标为已处理。这个路径与观测结果吻合，未直接读取内核内部变量。

[实测摘要](input.log)中的四轮都有同样的先后次序。脚本只在原厂内核、触摸中断频率异常且整个采样期总线没有产生中断时解除该驱动绑定。两次读取寄存器 0xA3 均返回 ENXIO，不强制占用已绑定地址，不扫描其他器件。SDK 的 RK3X I²C 驱动会将未应答报告为 ENXIO。可参考 [Linux I²C 错误说明](https://docs.kernel.org/i2c/fault-codes.html)。检测结果无法区分未安装、排线、供电、复位或面板型号差异。

| 轮次 | 原驱动每秒中断 | 临时驱动 | 恢复后每秒中断 |
|---|---:|---|---:|
| 仅检查驱动 | 119,237 | 无触摸 IRQ | 119,340 |
| 绝对指针 | 118,587 | 无触摸 IRQ | 118,537 |
| 相对鼠标 | 119,796 | 无触摸 IRQ | 117,540 |
| 窗口联测 | 119,922 | 无触摸 IRQ | 119,037 |

临时模块在 SDK 驱动副本中复位并重试，检测状态为 −6，未创建输入节点或注册 IRQ。Weston 不再公告触摸能力。两秒观察期内 DSI 仍启用，I²C4 中断增量为零。**四轮均卸载模块并恢复原驱动，异常中断也随之回来。** 修复尚未固化，未对整机进行冷启动测试。

[修复生成器](fix_fts.py)核对五个 SDK 文件的哈希。新驱动要求完整 I²C 传输，限定本板的总线和设备地址，只识别指定 SDK 芯片表中的 ID。它不尝试进入芯片引导模式。找不到匹配的芯片时，在注册 input 和 IRQ 前退出。若实际面板使用另一款兼容芯片，仍需在有响应时核实型号。运行时错误由带 [IRQF_ONESHOT](https://www.kernel.org/doc/html/latest/core-api/genericirq.html) 的中断线程退避处理。前五次每次等待 20 毫秒，第六次释放接触并改为每次 250 毫秒，收到有效数据后清零。成功识别、短传输和故障恢复分支仅通过[主机模拟](simulate_fts.py)，当前板子只实测了无应答分支。

## 输入是否到达客体

三轮均在板载 Buildroot 上启动发行版 ARM64 QEMU 11.1.4，使用只读空白 HFS+、PL031 和单核 TCG。没有网络、恢复卷、物理磁盘或真实输入直通。两路 HID 驱动打开后才开始固定序列。每轮有 Shift 按下、释放，以及指针按下、移动、释放。仅对合成事件开启跟踪。

| 路径 | 键盘报告 | 指针报告 | 到达 IOHIDEventService::dispatchEvent |
|---|---:|---:|---:|
| USB tablet | 2 × 8 字节 | 3 × 6 字节 | 5 / 5 |
| USB mouse | 2 × 8 字节 | 3 × 4 字节 | 5 / 5 |
| DSI 全屏窗口回调与 USB tablet | 2 × 8 字节 | 3 × 6 字节 | 5 / 5 |

[跟踪器](hid_trace.c)在本地按指定内核公开导出的 20 个 HID 函数入口注册回调，仅输出静态标签和毫秒数。它不读取客体参数、寄存器或内存，也不修改客体。脚本同时记录虚拟机端生成的固定合成输入、USB 槽位和完成事件。核验将每步与实际端口、端点、报告长度、驱动入口、事件创建和分发顺序对应。USB 键盘空闲时也有周期性报告，因此不能只统计 USB 传输或 interrupt 回调。观察期内恰好发生相应类型的五次分发，未见额外分发。按顺序和类型关联，并未跟随具体事件对象跨层传递。参考 [Apple IOHIDEventDriver](https://github.com/apple-oss-distributions/IOHIDFamily/blob/main/IOHIDFamily/IOHIDEventDriver.cpp) 的中断处理注册。内核函数入口不能证明 WindowServer 或应用收到了事件。

窗口联测在 480×800 的 DSI-1 收到 60 次呈现确认，丢弃 0 次。程序直接调用本窗口的键鼠回调，覆盖未聚焦、重复按键、按住 Shift 后失焦、拖动中离开以及重复释放。没有模拟 Linux 键盘或向其他应用注入输入。真实输入的 `focus` 模式须显式启动，仅接收 [Wayland](https://wayland.freedesktop.org/docs/html/apa.html) 发给本窗口的事件。它将常用物理键位置映射成 QEMU 键码，将鼠标位置、左键与单点触摸转为绝对指针。失焦时释放按键，离开时释放鼠标。未实现滚轮、右键、完整多点和输入法。该模式关闭输入跟踪和客体观察插件，不保存实际按键、触点坐标或剪贴板。

## 编译和复核

只检查已有记录执行 `python3 -B verify.py` 和 `python3 -B test_hidpath.py`。使用者需自行核实系统素材与授权范围，见 [BOOT.md](BOOT.md)。测试环境、USB 运行库和空盘按 [DEVICES.md](DEVICES.md) 和 [SCREEN.md](SCREEN.md) 准备。不同轮次使用独立的临时目录。以下命令在 a1-port 下执行，使用新目录名。

```sh
# Ubuntu SDK 主机，a1-live.config.gz 取自板上 /proc/config.gz
bash build-fts.sh a1-live.config.gz fts-build
make build/screen.elf build/focus.elf build/rtc.bin
# 仅合成客体实验需要私有标签和 QEMU 插件头，见 CLOCK.md
python3 -B hid_map.py inputs/KernelCache.raw build/hid_labels.h
make build/hid.so
mkdir -m 700 "$stage/touch"
cp fts-build/fts/a1fts.ko build/hid.so "$stage/touch/"
cp probe-fts.sh run-hidpath.sh run-screen.sh screen.sha build/screen.elf build/focus.elf "$stage/"
```

[构建脚本](build-fts.sh)使用 AArch64 GCC 10.3.1，在两个新目录独立构建，a1fts.ko 的 SHA-256 均为 `f7c51fad13a0db6d6776bbc0329c3bc9205d5956182a424bea6432f6a982220f`。只编译目标驱动时 modpost 提示缺少 vmlinux.o 和符号信息，未强制加载，原内核正常接受临时模块。builtin 目录包含供原 SDK 对照的修复版驱动文件，其内建目标已编译，未构建或刷写整机系统镜像。

按 [CLOCK.md](CLOCK.md) 生成 rtc 目录，复制 rtc.sha、io-clock.sha 和 build/rtc.bin 到对应位置。无需 model、启动观察器或恢复盘。将 stage 放进已核实的板上私有 tmpfs，逐条执行。A1_UTC 为工作机当时的 UTC，格式为 `YYYY-MM-DDTHH:MM:SS`。同时只运行一个试验。

```sh
sh probe-fts.sh count
# 仅在相同故障下，短暂解除绑定、核对芯片应答、试用驱动，退出时恢复
sh probe-fts.sh trial
# 三次独立运行，分别设置 A1_POINTER 为 tablet、mouse、window
A1_POINTER=tablet A1_UTC="$utc" sh probe-fts.sh guest
# 其余板子可不改变驱动绑定，直接使用合成或手动模式
A1_POINTER=mouse A1_UTC="$utc" sh run-hidpath.sh
A1_UTC="$utc" sh run-screen.sh scripted DSI-1
A1_UTC="$utc" sh run-screen.sh focus DSI-1
```

正常的触控连接上无需执行 trial 或 guest。脚本若发现中断条件不符或芯片有应答，会拒绝该无应答实验。自动退出会回收进程并清除共享内存，手动模式上限 215 秒。原驱动重新绑定后 input 编号可能改变，按设备名识别。遇到意外断电或强制终止时正常重启会恢复原厂启动状态。仅在核对是同一块板且未运行测试时，若仍有临时模块可执行 `rmmod a1fts`。若 4-0038 仍未绑定驱动，执行 `printf %s 4-0038 >/sys/bus/i2c/drivers/fts_ts/bind`。

本次复查使用私有目录中的 fts-guard.log、fts-tablet.log、fts-mouse.log、fts-window.log 和 hid-tablet、hid-mouse、hid-window 三个运行目录。三个客体目录分别来自两份 hidpath.* 目录及一份 screen.* 目录。用 `python3 -B check_hidpath.py --reduce "$records" --output fresh.log` 校验并导出摘要。不同的硬件响应或输入行为需独立评估。原始记录、生成标签、内核模块、QEMU 插件及系统素材不随本项目分发。
