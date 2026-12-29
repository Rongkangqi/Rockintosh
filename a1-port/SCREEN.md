# DshanPi A1 的启动画面、触摸转发与外设

本轮使用原板上的 Buildroot 6.1.75。XNU 运行在板上 ARM64 QEMU 11.1.4 的单核 TCG 虚拟机里。蓝牙、以太网、图形与音频测试均在 Linux 下进行，虚拟机没有接入这些物理设备。用户空间的独立检查见 [启动阶段](USERSPACE.md)。

后续[触控和键鼠检查](INPUT.md)发现原驱动即使未识别到触控芯片也会创建输入设备。这里的 seat_touch=1 仅表示 Weston 公告了触摸能力。新的 focus 构建可转发专属窗口的键盘、指针和单点触摸，独立的 scripted 构建模式实测了失焦释放和 XNU 内核事件分发。

## 启动帧与 USB 指针

| 实验 | 实机证据 | 边界 |
|---|---|---|
| [竖屏](screen.log) | 480×800 原尺寸呈现。75 次提交全部匹配 DSI-1 | 同一次启动中完成了虚拟按下、拖动和松开 |
| [横屏](wide.log) | 1280×720 等比缩放至 480×270，上下各留 265 像素。75 次提交全部匹配 DSI-1 | 无 HDMI 线，尚未接收或发送 HDMI 信号 |
| [恢复盘](screen-md0.log) | 480×800，88 次提交全部匹配，XNU 挂载 md0s1 | 只读显示，禁用输入。275 秒观察结束后超时退出 |

这些数字是图像变化后的提交次数，不能用作帧率。程序每 100 毫秒检查一次客体帧缓冲，只读映射 RAM 文件偏移 0x11000000 的显示区域。使用 Weston 的具名输出和展示反馈，仅在目标输出匹配时开启输入。实际传输到 Weston 的是两个独立的 XRGB8888 缓冲区。输出移除或改变尺寸时退出。没有读取其他窗口、截取键盘或独占触摸设备。

模拟手势仅在独立空白 HFS+ 测试盘上进行。首次使用等价的板端命令，横屏复测使用 [run-screen.sh](run-screen.sh)。两个 HID 接口打开后，程序用私有 Unix 套接字发送绝对坐标及左键状态。核验时根据端口 3 的实际槽位确认三次 EP1 IN 传输，每次 6 字节。两次分配的槽位分别是 2 和 3。QMP 确认本身不足以证明 USB 传输成功。手势调用与实触共用的映射和发送函数，没有模拟 Linux 触摸设备。实体触点、图形应用事件和可见光标仍待验证。

### 复现

1. 先按 [STORAGE.md](STORAGE.md) 和 [DEVICES.md](DEVICES.md) 生成新的 stage。新版 storage.py 同时生成 wide.args。只有 view 模式需要准备恢复盘。输入授权和版本要求见 [BOOT.md](BOOT.md)。
2. 准备 BOOT.md 说明的链接库、头文件、wayland-scanner 和 xdg-output-unstable-v1.xml。编译并复制下列文件。许可证见 [LICENSE.wayland](LICENSE.wayland)。

```sh
make build/screen.elf
cp build/screen.elf screen.sha run-screen.sh devices.sha "$stage/"
(cd "$stage" && sha256sum -c screen.sha)
```

3. 将 stage 传到同一块板上权限为 0700 的新 tmpfs 目录。保持原 Weston 运行并预留至少 2.5 GiB 空闲 tmpfs 和充足物理内存。下面的命令逐条运行，每次使用新目录。probe 正常完成时退出 0，view 和 touch 到时退出 124。试验结束后程序停止自己启动的虚拟机并清除共享内存文件和控制套接字。异常断电后临时文件不会保留。

```sh
sh run-screen.sh probe DSI-1 portrait
sh run-screen.sh probe DSI-1 wide
sh run-screen.sh view DSI-1
```

4. 复制对应的 screen.* 试验目录回工作机，不上传原始日志。离线执行以下命令。

```sh
python3 -B check_screen.py PORTRAIT_DIR
python3 -B check_screen.py WIDE_DIR --shape wide
python3 -B check_screen.py VIEW_DIR --mode view
```

需要验证实体触摸时，在本机执行 `sh run-screen.sh touch DSI-1`。等 panel.log 中出现 `tablet ready` 后在该窗口内拖动。程序只转发一个触点，忽略从黑边开始的手势。退出前松开虚拟按键。该模式关闭输入事件追踪，只留下手势数与确认数。无人触摸也会在 215 秒后停止，确认数为零不能算通过。

HDMI 显示器接入并被 Weston 枚举后可试 `sh run-screen.sh probe HDMI-A-1 wide` 和 `python3 -B check_screen.py DIR --output HDMI-A-1 --shape wide`。本次未接线，启动器返回 3，没有悄悄回退到 DSI。HDMI 输入端 RK628 的 power_present 为 0 时，驱动可能仍返回 640×480。参考 SDK 的 drivers/media/i2c 下 RK628 CSI 驱动中 default_timing 的选择条件。脚本不把回退尺寸视为锁定证据，也不采集外部视频。还需信号源、接收帧和音频同步测试。

## HDMI 输入的无信号检查

后续新增[基于 RGA 的预览](RASTER.md)，在 DSI-1 上实测两种 NV12 测试图以及无信号时禁止启动采集的行为。有线输入尚未验证。

[板端程序](hdmi-input.c)针对本机的 v4l-subdev2 与 video0，运行前核对 RK628 和 RKCIF 的名称。它使用 V4L2 的 [VIDIOC_TRY_FMT](https://www.kernel.org/doc/html/latest/userspace-api/media/v4l/vidioc-g-fmt.html) 试探 NV12 格式，并比较前后的活动格式。不设置 EDID、不设置采集格式、不开始视频流。设备名或编号有变动时退出。

[两次实测](hdmi-input.log)中，接收端在没有 5V 时返回了两个校验通过的 EDID 块。首个详细时序为 1920×1080、148.5 MHz，CTA 扩展有 7 个视频描述和 1 个音频描述，含 VIC 4 和 VIC 16。这里只读取接收芯片向信号源声明的能力。SDK 的 rk628_csi_g_edid 在读期间临时切换 EDID 访问通道，程序在检测到输入端有 5V 时跳过读取。

两次时序查询都返回 640×480、25.175 MHz，间隔 300 ms 的两次电源检查却均为 0。720p 与 1080p 的 NV12 请求均被调整为 64×64，每行 64 字节、每帧缓冲区 6144 字节。单凭时序稳定或接口枚举成功不能判定有视频。HDMI-OUT 当时为 disconnected，DSI-1 维持 enabled。

在 SDK 中运行 `make build/hdmi-input.elf`，将自编程序放入板上私有临时目录，赋予执行权限后执行 `./hdmi-input.elf`，记录输出和退出码。返回 2 表示设备或检查异常，3 表示两个候选模式均未就绪。仅当连续两次有 5V、时序一致且为逐行扫描、尺寸和 NV12 缓冲区符合要求时才返回 0。返回 0 表示可以继续验证采集。实测只有未接线分支，尚未验证实际帧、热插拔、音频、HDMI 输出或客体驱动。

## 以太网直连

[首次](ethernet.log)和[复测](ethernet2.log)均在 eth0 协商到 1000 Mb/s 全双工后进行。Windows 有线口向 A1 发送 4 个各带 1200 字节载荷的 ICMP 回显请求，每轮收到 4 个回复。ARP 邻居与经 USB 读取的板载网口地址一致。板端每轮收、发计数都增加 5，错误增量为零。eth1 无载波。未验证千兆吞吐、DHCP、网关或客体联网。

测试前 Windows 有线网卡须已处于单个 169.254/16 地址的直连状态，A1 的 eth0 没有 IPv4 地址或路由。以 PowerShell 7 从已核实的 ADB 连接调用 [Test-A1Ethernet.ps1](Test-A1Ethernet.ps1)。通过 Get-NetAdapter -Physical 和 adb devices -l 确认参数。复现时将下面的变量替换为本机值。

```powershell
.\Test-A1Ethernet.ps1 -Adb $AdbPath -TransportId $A1Transport -InterfaceIndex $WiredIndex -AdbPort $Port
```

脚本先检查直连网卡的 ARP 响应，再执行重复地址检测。仅临时添加 eth0 的一个链路本地地址，不设默认路由、DNS 或永久配置。Windows 存在同前缀虚拟网卡时需明确绑定物理网卡的源地址，已在脚本中处理。finally 删除本次地址，异常中断时地址在 45 秒内到期。脚本核实 IPv4 地址及路由数均恢复为零。Wi-Fi 的双频扫描结果见 [DEVICES.md](DEVICES.md)。

## 蓝牙

板载 USB 04ca:3802 连接在 1-1.3。原始内核有 btusb，但 CONFIG_BT_HCIBTUSB_MTK 未启用，hci0 初始化报告 HCI Reset 超时。SDK drivers/bluetooth/btusb.c 已有这个 VID/PID 的 MediaTek 条目。实验在一次性源码副本中编译 a1btusb.ko，将标准驱动的匹配范围收窄到这个 VID/PID 的接口 0，保持 SDK 对固件下载和设备初始化的处理。没有替换系统内核或原始驱动。

[首次](bt-first.log)和[复测](bt.log)均由控制器成功应答 Read Local Version Information 和 LE Read Local Supported Features，状态字节均为零。初始化分别约为 3.80 秒和 0.14 秒。首次 TX 总量 552140 字节，复测 3404 字节，不能把复测算作第二次冷启动。没有扫描、配对或音频传输。控制器报告 Enhanced Setup Synchronous Connection 支持不完整。原驱动恢复后 HCI Reset 仍超时，不能宣称永久修好。

* 采用与 [Wi-Fi 构建](DEVICES.md) 相同的运行内核配置、SDK、编译器和 Ubuntu 的 linux-firmware。执行 `bash build-bt.sh a1-live.config.gz bt-build`。两个不同的构建路径得到相同模块摘要。SDK 缺少 vmlinux.o，单独构建有未解析符号警告。板上内核正常加载并解析符号，未强制加载。不同内核或配置不可直接套用。
* 复制 bt-build/bt 到已核实的板上私有 tmpfs，进入该目录，运行 `sh run-bt.sh >bt.log 2>&1`。仅限这块没有现用蓝牙会话、没有已保存设备文件、Wi-Fi 模块已卸载且固件搜索路径为空的实测板。加载内核模块有稳定性风险。
* 脚本先加载新模块，再临时切换蓝牙接口驱动，恢复固件路径，读两个本地属性并卸载。核对原驱动、DOWN 状态与内核 tainted=0。断电后原 Buildroot 启动配置不变。不得提交固件、模块或设备身份信息。

## 声音与图形

在板上运行 `sh probe-board.sh` 只看链路与接口。`sh probe-board.sh silence` 在声卡空闲时向 hw:0,0 送 4 秒全零样本，不调音量、不录音。[ALSA 日志](pcm.log)显示 48 kHz、双声道、S16_LE，播放硬件指针从 48984 推进到 98064。未验证扬声器或耳机的实际声音。

`sh probe-board.sh graphics` 运行 glmark2-es2-wayland 的离屏验证。[GPU 日志](gpu.log)记录 ARM Mali-G52 和 OpenGL ES 3.2，顶点缓冲、线性纹理和 Phong 着色三项均成功。未验证 macOS 图形驱动、Metal 或图形加速直通。

执行 `python3 -B check_platform.py` 可复核仓库证据。单独传入 bluetooth、ethernet、pcm 或 graphics 和相应日志路径可检查新实验。
