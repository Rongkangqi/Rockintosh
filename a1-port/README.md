# DshanPi A1 · EL2 与 XNU 启动准备

**[21G115 安装清单与系统卷对照](CANONICAL.md)**　按 inode 去重并扣除根目录后，清单中的 502,068 个对象与 ASR 恢复卷的计数相符。板上确认 mtree 能输出 XML 字典。直接向封印工具传入清单的两轮均被拒绝，虚拟盘零写入。完整系统尚未通过根卷认证。

**[Apple 原生卷检查和 System 封印试运行](RELEASE.md)**　Base System 的两个文件和卷自身检查通过，带票据的校验工具拒绝 csys 类型。完整系统卷试算约 12 小时，进度 100%，计算值仍与 21G115 发行包中的期望根摘要不一致。原盘和原有六卷覆盖层摘要未变。

**[Monterey 客体内的键鼠、网卡和声音](REGISTRY.md)**　四次启动均在 IOKit 中找到键鼠、USB 和网卡的活动分支。网卡没有数据链路层注册标志。三次带声卡的启动中有两次取样时匹配成功，均未观察到 IOAudioEngine。当前从恢复 RAM 盘进入单用户终端，完整系统仍未通过根卷认证。

**[保留原盘的六卷读写与启动对照](LAYOUT.md)**　在已恢复的 21G115 原盘上叠加私有覆盖层，追加 Data、Preboot、Recovery、VM。六卷与容器通过检查，第二次客体启动从只读 Data 读回标记。System 与 Data 仍未配对，直接启动仍因根卷认证失败停止。

**[System、Data 角色和卷组实测](GROUPS.md)**　21G115 的 newfs_apfs 用小写 s、d 可创建 System 和 Data，两个卷仍未配对。对已恢复的 eMMC 系统盘做只读检查，Apple 的 apfs_checkseal 确认没有封印。恢复客体运行系统盘 diskutil 时被 AMFI 拒绝。

**[板载 eMMC 恢复、独立读回与根卷启动](SHADOW.md)**　板上的 21G115 恢复客体已把 Macintosh HD 恢复到 eMMC 上的私有虚拟盘。断开安装源后可读回版本和六个程序的大小。以该卷直接启动时，XNU 选中 disk1s2，因根卷认证失败而停止，未进入桌面。

**[从原始 IPSW 挂载系统卷并测试恢复](INSTALL.md)**　板上 21G115 恢复终端可直接打开安装包内的压缩 DMG，读出系统版本。以已挂载的系统卷为源时，asr 通过两项验证并尝试创建目标卷，随后在复制阶段遇到只读错误。两次恢复均未完成，临时盘已清理，尚无可启动桌面。

**[实机挂载 Monterey 系统卷与 Base System](MOUNT.md)**　板上的 macOS 12.6 恢复终端通过虚拟 USB 只读挂载两张发行盘，读到了 Finder、loginwindow 和 WindowServer 的文件信息。另在空白内存盘建成 Preboot、Recovery、VM 三个辅助卷，均通过检查。系统盘两条命令在 chroot 中被拒，尚未完成已认证的系统卷组启动。

**[恢复环境已验证 APFS 跨启动读写和串口命令](A64.md)**　新的 AArch64 机型在板载 eMMC 文件虚拟盘中创建并检查 APFS。第一个客体写入并卸载，第二个客体只读挂载，35,839 字节内容全部匹配。单用户 Bash 执行了两次算术运算和 uname。完整系统卷组与桌面仍未启动。下方记录保留旧机型的对照结果。

[恢复盘命令与虚拟 USB 存储](RECOVERY-TOOLS.md)　板端运行的 macOS 12.6 恢复环境已执行 uname 和 ls。返回 Darwin 21.6.0 arm64，确认虚拟 USB 盘为 disk0。单用户串口试验只观察到输入回显，尚未验证交互终端。

[恢复用户态与 VirtIO 设备](MONTEREY-IO.md)　六轮合成操作中，键盘、鼠标曾各完成 18 条队列记录。联合声卡的配置中仍有输入丢失。网卡握手、声卡控制请求、实际网络收发与声音播放分别记录。

**[从 eMMC 两次启动恢复用户态](MONTEREY-LOCAL.md)**　板上 Buildroot 通过 QEMU TCG 启动 21G115。两次均到达 launchd 和 restored_external，分别观察到 9,566 和 11,130 次来自 EL0 的系统调用。第三次回到原 Buildroot。完整系统盘和桌面尚未启动。

[恢复环境与板载屏联测](MONTEREY.md#补充实测)中，实机返回用户态后，480×800 DSI 屏呈现了 25 帧客体画面，零丢弃。该轮 launchd 成功启动恢复服务。

**[macOS 12.6 恢复用户态实测](MONTEREY.md)**　板端 QEMU TCG 在 1 GiB、2 GiB 两种配置下均运行到 launchd 启动 restored_external。2 GiB 组进入 enable_usb。完整 APFS 系统卷仍未通过根卷认证，尚无可交互桌面。下方 26B131 路径的观测结论仅适用于对应试验。

[USB ECM 与键鼠联测](ECM.md)移除 VirtIO 网卡后，通过虚拟 USB 网卡和板载 eth0 完成两次直连测试。每次 320 条回显均返回，其中一轮还在收发期间分发了 5 个合成键鼠动作。APFS 单用户组有键鼠分发，没有网卡数据传输。

[XNU 有线双向实测](ARP.md)在网络根设备模式下完成两轮共 640 次 IPv4 回显。Windows 通过受限 UDP 封装经板载 eth0 与虚拟 en0 通信。网络根卷挂载失败，APFS 启动对照仍未见 BSD 网卡注册。

[板载开机菜单](CYCLE.md)实测一次准备后连续两次整板热重启、从 eMMC 加载 XNU 并完成键鼠和显示自检。第三次恢复普通 Buildroot 启动。未验证断电冷启动或进入桌面。

[原生 EL2 页表检查](WALK.md)在首次 HVC 停止后使用 XNU 生成的真实启动页表。每轮在 A53 上核对 507,904 个 4 KiB 页位置，三轮无差异。检查后直接返回 U-Boot。

[虚拟 USB 键鼠热插拔](HOTPLUG.md)验证挂载后接入和重接。两组单用户诊断各完成 10 个合成动作的分发。普通启动组分配了地址，未见 HID 打开。

[按卷标识选择 APFS 启动盘](SELECT.md)可以在增加空白虚拟盘、根卷盘号变化后找到同一恢复卷。另验证了 32 GiB 稀疏盘、4 KiB 逻辑扇区和高偏移读取。没有进入 macOS 用户空间。

[RGA 显示与输入预览](RASTER.md)已用两次单核 4 GiB XNU 启动验证 153 帧板载屏呈现。720p 与 1080p NV12 测试图经过独立的色彩转换和缩放，真实 HDMI 输入尚未接线。

[4 GiB 屏幕与键鼠联测](QUAD.md)中，单核配置完成 eMMC 读盘、两种画幅显示和合成输入。四核配置能挂载 APFS，未等到 USB 输入就绪。

[双核和四核启动计时](TIMING.md)在每指令推进 4 ns 的单线程 TCG 设置下验证两种配置均能挂载恢复卷。副核反复等待事件，尚未确认过中断。

[内存容量与高地址磁盘队列](HIGHMEM.md)验证 XNU 识别 4 GiB 内存。独立的上移组把 1 GiB 主内存放到 4 GiB 地址以上，磁盘队列完成 65 次读取并挂载 APFS。三组均未进入 EL0。

[板载屏启动菜单](MENU.md)可选择 XNU、双画幅自检或返回原系统。实机通过程序模拟选择自检，两轮挂载 APFS，共呈现 156 帧，10 个合成事件进入 XNU 分发。真人操作和 macOS 桌面仍未验证。

[Wi-Fi 与蓝牙同时运行](COMBO.md)在原 Buildroot 上验证两种加载顺序。四次双频被动扫描期间，24 次蓝牙控制器本机查询均成功。

[根卷与平台等待](WAIT.md)把根卷线程发出的唤醒关联到 AppleVirtualPlatform 的服务等待。两组都在等 IOAESAccelerator，未见返回。音频组的两次文件查找来自另外的线程标记。

[虚拟 USB 声卡与 ES8388](SOUND.md)在板端 Linux 客体中两次转发静音 PCM 到物理声卡。XNU 在 APFS 恢复盘上配置了设备，未观察到音频流。

[恢复盘启动依赖与 16 KiB 用户页实测](PAGES.md)检查了四个程序的必需文件。两次板端 QEMU 对照均完成八个地址空间的交错重访。自编程序能进入 EL0，XNU 尚未进入用户态。

[平台调用与等待事件](ORIGIN.md)把三条存储路径的共同等待定位到 AppleARMPE。准备匹配 IOPlatformExpert 后，根卷初始化线程进入平台调用。此前的唤醒使用同一把锁，传递的事件不同。

[同一台虚拟机的网卡、键鼠和显示](PANEL-RX.md)分别核验了网卡队列和抓包文件。暂停虚拟机前后的记录需要分开看。

[APFS 和 USB 键鼠联测](PANEL.md)在单用户诊断模式下，等到两个 HID 打开记录后再发送动作，五次均进入 XNU 事件分发。eMMC 竖屏与横屏各复现五次。仍未见用户态运行，真人交互待测。

[启动线程等待实测](SCHED.md)在两种 APFS 路径和空白 HFS+ 卷上都观察到同一轮根设备查找与属性初始化的线程标记进入 IOLockSleep。三轮均未见匹配唤醒或调用返回，仍未确定负责唤醒的组件。

[早期有线对照](LOOP.md)记录两种 Linux 客体中断配置各 320 次回显。[XNU 磁盘启动复测](WIRE.md)收到 3 帧，30 秒后的队列快照仍为接收完成 3、发送完成 0。

[虚拟根盘权限与 eMMC 写入](DISK.md)记录四次 XNU 启动。放开虚拟盘写权限后仍未观察到写入或用户态执行。独立的自编程序在 eMMC 临时文件中完成 8 KiB 写入、刷新和跨进程读回。

[分核执行和定时器实测](CORES.md)校准了单线程 TCG 的插件计数。四核对照交付 64 次定时器 FIQ。双核 XNU 的副核进入内核高地址区，GIC 收到配置写入，随后观测到长时间 WFE，未见中断确认或读盘。

[多核启动与中断检查](SMP.md)加入 PSCI 副核入口。自编四核程序验证了六次核间中断。早期默认计时下的双核 XNU 在副核有执行记录，但两种调度模式都没能进入读盘阶段。本机自动启动仍使用已验证的单核配置。

[整板热重启验证](RESTART.md)在两次独立重启中均由原 Buildroot 自动运行两轮板载虚拟机。共四次从 eMMC 上的只读文件挂载 APFS 恢复卷，DSI 呈现 300 帧。启动项只生效一次。暂未观察到客体用户程序运行。

[板端 Mali-G52 显示](GPU.md)支持 XNU 启动画面的原尺寸呈现和宽屏等比缩放。Linux 上的 OpenGL ES 3.2 处理纹理更新与颜色转换。客体尚无 Metal 驱动。

[根卷挂载后的 BSD 启动检查](ROOT.md)覆盖 VMApple APFS、内存盘 APFS 和 USB HFS+，共六次实机运行。三种路径都看到了根设备节点，未观察到根目录节点生效。复测确认已执行到设置设备 I/O 属性的调用之后，尚未观察到首个用户进程执行。

[板端连续启动](LOCAL.md)在 Buildroot 已运行的情况下，从 eMMC 上的临时目录连续启动了两次独立的虚拟机，分别在 DSI-1 呈现 73 和 72 帧。另一次[有线直连测试](WIRE.md)将三帧指定测试载荷从物理 eth0 送入 VirtIO 接收队列。未进入用户态。

[启动与外设联测](NETWORK.md)在同一 APFS 运行中验证了 VirtIO HID 报告和 DSI-1 画面呈现。网卡第 10 帧因可用缓冲区不足暂停，未观测到 BSD 接口注册或用户态执行。

[GPT、APFS 与虚拟网卡](VOLUME.md)记录了两种逻辑扇区、eMMC 上的只读文件、两种 VirtIO 磁盘及 PCIe 中断测试。两次联合验证均读盘挂载并向网卡接收队列投递了 3 帧隔离测试数据。暂未见客体主动发包。

测试对象为百问网 DshanPi A1，RK3576，8 GiB LPDDR4X，串口 UART0，1500000 8N1。A53 原生路径停在首次指针认证请求。早期板上 QEMU 实验分别挂载了空的 HFS+ 测试卷和 Apple 的 APFS 恢复内存盘。此后 Monterey 恢复用户态已经启动，完整桌面仍未启动，没有可刷机镜像。详见 [XNU 启动与显示](BOOT.md)、[PCIe 与根卷](STORAGE.md)、[恢复盘与板载无线](DEVICES.md)、[屏幕与外设](SCREEN.md)、[恢复盘用户态检查](USERSPACE.md)。下文为独立的基础实验和离线结构检查。

新增[实时时钟、挂载后的服务观察和自编 QEMU](CLOCK.md)及[五个 USB 端口与双网卡联测](IO.md)。客体可以读取 PL031，早期双网卡组的 USB 网卡只收到状态通知。含额外设备的实验到达硬件身份保护条件并退出。

[触摸和键鼠追踪](INPUT.md)记录了板上触控芯片无应答、临时驱动与四轮恢复检查。三组共 15 次合成输入均进入 XNU 的 HID 事件分发函数。没有真人输入或图形应用证据。

## 实机结果

| 项目 | 观察值 |
|---|---|
| 入口 | U-Boot 2017.09-231221 的 go 命令，EL2h，引导核 Cortex-A53 |
| 页表 | 来宾 16 KiB 叶描述符，硬件 4 KiB 页，分别使用低地址恒等映射和高地址别名 |
| 换页 | EL1 写入只读页表引发 Stage 2 权限异常。ESR_EL2 为 0x93C1804F，FAR_EL2 为 0x5080E008 |
| 前后对照 | 四个子页开头分别从 A100、A101、A102、A103 变为 B200、B201、B202、B203 |
| 原子指令 | LDADDAL、CASAL 成功及失败、SWPAL、LDADDALB、CASPAL，共 6 次异常。最终双字值为 0x51、0x52 |
| 可重复性 | 同一次 U-Boot 会话连续运行 3 次，全部返回 0。前后两次 CPU 探针所读寄存器相同。尚未做三次独立冷启动 |

### 动态页表、中断和用户态

以下三个程序共用同一套单核内存管理代码。每种程序在第二次 U-Boot 会话中完整加载后，各连续运行三次。三个日志保留成功版本的 CRC、串口输出、内存报告及返回码。第一次调试时地址空间切换读到了旧值，修正 TCR_EL1.A1 和 8 位 ASID 的位置后复测通过。

| 镜像 | 每次运行的结果 | 记录 |
|---|---|---|
| vm.bin | 来宾在 0xFFFFFE0007004094 执行 HVC。动态注册、撤销、回收再挂接页表，故意触发 0x32000000 缺页并从 EL1 向量返回。128 轮切换和重映射，261 次页表写入，131 次 TLBI，3 个根页表，127 次复用 | [vm.log](vm.log) |
| irq.bin | 重跑 vm 测试，再通过受限的 DW UART 状态读取和发送写入输出 25 字节。每次为 CNTV 设置 24,000 个时钟周期，连续 16 次。GIC-400 的物理接口和虚拟接口均收到 INTID 27，退出后抽查寄存器恢复 | [irq.log](irq.log) |
| user.bin | 重跑 vm 测试，再由 EL2 装载自编程序的 16 KiB __TEXT，EL1 进入 EL0。入口 0x1000002A0。两次 SVC、三次权限异常、67 次 LSE 异常，最终数据为 0x135 和 0x246，退出值 0 | [user.log](user.log) |

在 vm 中，TCR_EL1.A1=0，ASID 1 和 2 分别写入 TTBR0_EL1[55:48]。用同一低虚拟地址读两块物理内存，在高虚拟地址先断开再重建映射并读齐每个 4 KiB 子页。来宾看到 TCR=0x27111B511，硬件实际使用 0x2B1113511。仅支持这次测试的 47 位地址配置和受限的页表操作。监控器继承 U-Boot 的 EL2 一级映射，启用稀疏二级映射，按来宾内存起点计算元数据偏移。影子页表池对来宾只读。该实验不提供通用隔离保证，勿运行不受信任的客体。

在 irq 中，EL2 处理物理定时器中断，屏蔽本次定时器并结束物理中断，再通过 GICH_LR0 注入。EL1 通过映射到 GICV 的 GICC 页面读 IAR、写 EOIR。未实现通用分发器、外部设备中断、串口接收或抢占调度。user 和 irq 是分开的配置，尚未验证 EL0 运行时的中断调度。

在 user 中，EL0 尝试读取内核页、写入代码页和从不可执行的数据页取指。对应 ESR_EL1 为 0x9200000F、0x9200004F、0x8200000F。由测试用 EL1 向量通知 EL2，后者按已知地址和权限处理。原子操作仅包括 64 次 LDADDAL、两次 CASAL、一次 CASPAL。仅处理本例输出及退出的寄存器约定，无 dyld、系统库、通用系统调用或应用兼容层。

## 构建和离线复核

在 Ubuntu SDK 服务器上，源码目录内执行以下命令。默认 SDK 路径为 `$HOME/100ask-rk3576_SDK`，也可设置 `CROSS_COMPILE` 指向工具链前缀。已用 GCC 10.3.1 和 Python 3.10 测试。

```sh
make
python3 -B verify.py --build build
```

默认 make 构建 probe、shadow、cache、vm、irq、boot、virt、pci、rtc、model、transitions 以及 Linux cpuid.elf。另行构建自编 Mach-O 和 user.bin 需要 LLVM 15 的 llvm-mc 和 ld64.lld。SDK 主机系统为 Ubuntu 22.04.5，已有 libLLVM15，实测解包的是来自 noble 软件源的 15.0.7 工具。下面的命令把工具解包到工程内。若已安装，可直接传入 `LLVM_BIN=/usr/lib/llvm-15/bin`。

```sh
mkdir -p hostllvm
(cd hostllvm && apt-get download llvm-15 lld-15 && for p in *.deb; do dpkg-deb -x "$p" .; done)
make -B all user
python3 -B verify.py --build build
```

仅检查历史日志可运行 `python3 -B verify.py`。加上 `--build build` 后会核对二进制的长度、CRC32，模拟串口加载命令并检查嵌入的 Mach-O。未构建 user 时会提示跳过对应二进制比对。重建工具版本不同可能改变机器码。CRC32 只用于传输核对。预编译版从 ZIP 解压后进入 a1-port，直接运行验证脚本即可。

## 实机复现与恢复

1. 正常关闭运行中的任务，从 Linux 执行同步和正常重启。串口出现 SPL 后发送 Ctrl+C，直到出现 U-Boot 提示符。该版本倒计时为 0。
2. 用 `bdinfo`、`sysmem_dump`、`bidram_dump`、`base` 核对内存及命令地址偏移。仅当偏移为 0，且 0x50000000 起的 1 KiB、0x50100000 起的 2 MiB 和 0x50800000 起的 2 MiB 均可用，才适合按本次测试地址复现。引导介质、固件版本不同可能影响布局。
3. 在主机上生成加载命令。脚本只打印命令，不访问串口。逐行发送，每行等待 U-Boot 提示符，比较实际和预期 CRC。最后的 Expected CRC32 是主机侧提示，不能当命令发送。

```sh
python3 -B ram.py build/probe.bin
python3 -B ram.py build/shadow.bin --address 0x50800000
```

4. 两个镜像都要用新地址窗口。在本次 U-Boot 上没有独立的 icache 和 dcache 命令。实测在装载后、首次执行前运行 `mw.l 50100000 0 80000` 和 `crc32 50100000 200000` 访问单独的缓存置换区。此步骤不能保证架构级缓存同步。修改代码后先重新启动再加载，避免在同一会话覆盖已执行的指令。正式加载器需要按平台要求同步数据和指令缓存。
5. 在串口执行下列命令。第一个程序会把寄存器值保存在镜像起点加 0x200 的位置，第二个程序的报告在起点加 0x3000。调试时先看每个返回值和输出再执行下一行。

```text
go 50000000
md.l 50000200 18
go 50800000
md.l 50803000 20
```

6. 成功时出现 `[A1] EL1 remap + 6 LSE traps OK`，返回码为 0。可用 `python3 -B ram.py --decode board.log` 查看首次探针结果。串口提示符下用 `reset` 恢复常规启动。若固件失去响应，可按板上 RESET，之后核查 Linux 的根文件系统和串口。

测试不需要 saveenv、写分区或改动启动器。现场曾在所有测试返回后，用 ext4ls 读取不存在的 /boot 目录导致 U-Boot 同步异常，复位后已恢复。该故障及复位后 Linux 关键日志一并保留在 board.log。避免在此版本上试探未知路径。

### 复现动态实验

在新的 U-Boot 会话核对上述条件，并确认下列半开区间全部属于可用 RAM。此布局只适用于实测 A1 固件。地址为十六进制。

| 区间 | 用途 |
|---|---|
| [50010000, 50011000)、[50100000, 50300000) | 缓存同步程序及首次启动前的置换区 |
| [50C00000, 50C19000) | 监控器、内嵌程序、零初始化数据及报告 |
| [51800000, 51C00000)、[54000000, 56000000) | 二级页表、元数据和影子页表池 |
| [63000000, 63200000)、[82000000, 82200000) | 测试程序、来宾页表和两组数据 |

先在主机生成 cache 和所选实验的写入命令。下例为 vm，另两个实验将 vm.bin 换成 irq.bin 或 user.bin。三个镜像占用相同地址，每次只加载一个。

```sh
python3 -B ram.py build/cache.bin --address 0x50010000
python3 -B ram.py build/vm.bin --address 0x50c00000
```

按前述方式逐行发送，CRC 与主机不一致时停止。首次运行前访问置换区。每次加载实验后，先运行 cache 以清理监控器代码区的数据缓存并使相应指令缓存失效。只在 cache 返回 0 后启动实验。调试时不要批量跳过返回值检查。

```text
mw.l 50100000 0 80000
crc32 50100000 200000
go 50010000
go 50c00000
md.l 50c18000 40
```

irq 和 user 改用 `md.l 50c18000 60` 获取附加报告。成功时返回码为 0，报告状态为 0x55。irq 临时启用本核 PPI 27，仅限已核对的空闲 GIC-400。若出现非零状态请保存报告并 reset。完整实验结束也使用 reset，确认原系统挂载和控制台，见 [restore.log](restore.log)。

## 离线启动结构

`handoff.py` 只接受本地已解包的 VMA2 Apple DeviceTree 和未修改的 ARM64 Mach-O fileset。需要 Python 3.9 或更新版本。以下示例的输出目录应尚不存在。

```sh
python3 -B handoff.py inputs/DeviceTree.raw inputs/KernelCache.raw build/plan
python3 -B verify.py --inputs inputs
```

26B131 实测原始 ADT 大小为 61,212 字节，内核文件为 81,674,240 字节。离线结果为 35,360 字节的实验 ADT 和 4 KiB 的 boot_args 缓冲。布局保留内核虚拟及物理地址的低 25 位关系，内核位于 0x63004000，计算出的入口为 0x65ED0480，ADT 在 0x68000000，启动参数在 0x68040000。首版客体范围为 [0x62F04000, 0xA2F04000)。

这个脚本只检查地址、映像结构、单核配置、GICv2 和 UART0 的资源翻译。实机合成测试页与预留内核空间重叠，不能与内核一起加载。不要把算出的内核入口直接交给 go。原生 XNU 路径使用 boot.bin，QEMU 使用不同的 virt.bin 和 virt_tree.py。

## 来源

- `appledt.py`、`lse_common.h` 原样取自 [Pumila 065b68e](https://github.com/msfbeast/pumila/tree/065b68ea81524a09131fbf8e00891b32ae54cc8c/malum-xlate)，保留 LICENSE.pumila。原子操作参考其 pi3/lse_el1.c 的解码方式。
- `a1mmu.c` 改自同一版本的 [shadow_mmu.c](https://github.com/msfbeast/pumila/blob/065b68ea81524a09131fbf8e00891b32ae54cc8c/malum-xlate/pi3/shadow_mmu.c)。ASID 参考 [Arm TTBR0_EL1](https://support.arm.com/documentation/ddi0601/2024-03/AArch64-Registers/TTBR0-EL1--Translation-Table-Base-Register-0--EL1-)。中断寄存器与 SDK 的 kernel/include/linux/irqchip/arm-gic.h 和 rk3576.dtsi 对照。
- 启动数据参考 [Project Malum 的 Rockchip 适配](https://github.com/Cam396/ProjectMalum/blob/88db789045abba4bb5368ee7a6abdad0e7e868c4/drivers/experimental/rk3588/boot/rk3588_boot_data.py)、[XNU boot.h](https://github.com/apple-oss-distributions/xnu/blob/main/pexpert/pexpert/arm64/boot.h) 和 [Arm 内存管理手册](https://developer.arm.com/-/media/Arm%20Developer%20Community/PDF/Learn%20the%20Architecture/LearnTheArchitecture-MemoryManagement-101811_0100_00_en.pdf)。
- 不包含 Apple 的内核、设备树或系统镜像。macOS 27 标准许可第 2.J 条限制在非 Apple 品牌电脑安装和运行，详见 [Apple 许可协议](https://www.apple.com/legal/sla/docs/macOS27.pdf#page=5)。
