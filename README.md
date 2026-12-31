# Rockintosh

**[21G115 安装清单与系统卷对照](a1-port/CANONICAL.md)**　按 inode 去重并扣除根目录后，清单中的 502,068 个对象与 ASR 恢复卷的计数相符。板上确认 mtree 能输出 XML 字典。直接向封印工具传入清单的两轮均被拒绝，虚拟盘零写入。完整系统尚未通过根卷认证。

**[Apple 原生卷检查和 System 封印试运行](a1-port/RELEASE.md)**　Base System 的两个文件和卷自身检查通过，带票据的校验工具拒绝 csys 类型。完整系统卷试算约 12 小时，进度 100%，计算值仍与 21G115 发行包中的期望根摘要不一致。原盘和原有六卷覆盖层摘要未变。

**[Monterey 客体内的键鼠、网卡和声音](a1-port/REGISTRY.md)**　四次启动均在 IOKit 中找到键鼠、USB 和网卡的活动分支。网卡没有数据链路层注册标志。三次带声卡的启动中有两次取样时匹配成功，均未观察到 IOAudioEngine。当前从恢复 RAM 盘进入单用户终端，完整系统仍未通过根卷认证。

**[保留原盘的六卷读写与启动对照](a1-port/LAYOUT.md)**　在已恢复的 21G115 原盘上叠加私有覆盖层，追加 Data、Preboot、Recovery、VM。六卷与容器通过检查，第二次客体启动从只读 Data 读回标记。System 与 Data 仍未配对，直接启动仍因根卷认证失败停止。

**[System、Data 角色和卷组实测](a1-port/GROUPS.md)**　21G115 的 newfs_apfs 用小写 s、d 可创建 System 和 Data，两个卷仍未配对。对已恢复的 eMMC 系统盘做只读检查，Apple 的 apfs_checkseal 确认没有封印。恢复客体运行系统盘 diskutil 时被 AMFI 拒绝。

**[板载 eMMC 恢复、独立读回与根卷启动](a1-port/SHADOW.md)**　板上的 21G115 恢复客体已把 Macintosh HD 恢复到 eMMC 上的私有虚拟盘。断开安装源后可读回版本和六个程序的大小。以该卷直接启动时，XNU 选中 disk1s2，因根卷认证失败而停止，未进入桌面。

**[从原始 IPSW 挂载系统卷并测试恢复](a1-port/INSTALL.md)**　板上 21G115 恢复终端可直接打开安装包内的压缩 DMG，读出系统版本。以已挂载的系统卷为源时，asr 通过两项验证并尝试创建目标卷，随后在复制阶段遇到只读错误。两次恢复均未完成，临时盘已清理，尚无可启动桌面。

**[实机挂载 Monterey 系统卷与 Base System](a1-port/MOUNT.md)**　板上的 macOS 12.6 恢复终端通过虚拟 USB 只读挂载两张发行盘，读到了 Finder、loginwindow 和 WindowServer 的文件信息。另在空白内存盘建成 Preboot、Recovery、VM 三个辅助卷，均通过检查。系统盘两条命令在 chroot 中被拒，尚未完成已认证的系统卷组启动。

**[AArch64 恢复环境和 APFS 持久化](a1-port/A64.md)**　macOS 12.6 恢复工具已在板载 eMMC 的文件虚拟盘中创建、挂载和检查 APFS。重新启动独立客体后，只读挂载并验证了全部 35,839 字节。单用户串口已运行 Bash 和 uname。仍通过板上的 Buildroot 和 QEMU TCG 实现。

百问网 DshanPi A1（RK3576，8 GiB）已连续两次从板载 eMMC 热重启进入 macOS 12.6 恢复用户态。两次均由 Buildroot 启动 QEMU TCG，实测 launchd 启动 restored_external。第三次重启回到原系统。**完整系统盘未通过根卷认证，尚无 macOS 桌面或可刷写系统镜像。**

| 路径 | 实机进度 |
|---|---|
| [APFS 跨客体读写与串口](a1-port/A64.md) | eMMC 虚拟盘写入侧 91 次写操作，读取侧 78 次读操作、零写入，整盘摘要不变。单用户串口 57 字节全部被客体读取 |
| [恢复盘命令与 USB 存储](a1-port/RECOVERY-TOOLS.md) | uname 返回 Darwin 21.6.0 arm64。ls 列出 md0 和虚拟 USB 盘 disk0，空盘对照组 7 次读取、零写入。单用户串口尚未验证命令执行 |
| [Monterey 外设联合测试](a1-port/MONTEREY-IO.md) | 未接声卡的一轮，VirtIO 键盘和鼠标各完成 18 条记录。声卡、USB 控制器和网卡共存时仍有输入缺失，未验证桌面或实际音频播放 |
| [本机恢复启动与回退](a1-port/MONTEREY-LOCAL.md) | 同一批启动文件，两次热重启，分别呈现 26 帧和 22 帧恢复日志。虚拟 USB 键盘和指针只开启控制端点 |
| [恢复用户态与板载屏](a1-port/MONTEREY.md#补充实测) | 第三次运行在 EL0 出现后接入 DSI-1，25 帧全部呈现。该轮 5,585 次用户态 SVC。另测 BaseSystem，根快照认证失败 |
| [Monterey 用户态与系统卷](a1-port/MONTEREY.md) | 1 GiB 和 2 GiB 客体分别观测到 11,815 和 12,634 次用户态 SVC。2 GiB 组通过临时盘创建检查点并开始执行 enable_usb。完整系统卷四次被选中，均未通过认证 |
| [USB 以太网与键鼠并发](a1-port/ECM.md) | 只接虚拟 USB 网卡时，XNU 经板载 eth0 完成两轮各 320 次 IPv4 回显。其中一轮在收发期间分发 5 个合成键鼠动作。磁盘启动仍未实现网卡收发 |
| [XNU 有线双向收发](a1-port/ARP.md) | Windows 经千兆直连、受限 UDP 封装和 VirtIO，与 XNU 的 en0 完成两轮共 640 次 IPv4 回显。网络根卷报错 45，未与 APFS 启动同时跑通 |
| [板载开机菜单](a1-port/CYCLE.md) | 一次准备，两次热重启后自行加载 XNU，合计呈现 156 帧、分发 10 个合成输入。第三次正常启动原 Buildroot |
| [A53 原生页表](a1-port/WALK.md) | 首次 HVC 停止后，EL2 转换并核对 XNU 实际建立的两组页表。每轮检查 507,904 个页位置，三轮无差异。未恢复 XNU 执行 |
| [虚拟 USB 热插拔](a1-port/HOTPLUG.md) | 诊断模式下支持挂载后接入及重接，20 次合成动作进入 XNU 分发。普通启动未见两台设备打开 |
| APFS 启动卷选择 | 按卷 UUID 匹配，同一恢复卷在单盘时为 disk1s1，双盘时为 disk2s1。已验证 32 GiB 稀疏盘、4 KiB 扇区与 31 GiB 处的分区 |
| RGA 与 HDMI 输入预览 | RGA 处理两轮 XNU 启动画面，板载屏确认呈现 153 帧。另测 720p 和 1080p NV12 测试图，HDMI 输入未接线 |
| 4 GiB 显示和输入 | 单核下已验证 eMMC、DSI 双画幅和合成键鼠。四核 4 GiB 启动至 APFS 挂载，USB 输入就绪超时 |
| 高地址内存与磁盘 | XNU 识别 4 GiB。另一次把全部 1 GiB 主内存移到 4 GiB 地址以上，经高地址 VirtIO 队列完成 65 次读取，成功挂载恢复卷 |
| DSI 启动菜单 | 通过程序模拟板载键选择自检，两轮 XNU 均挂载 APFS，共呈现 156 帧，10 个合成事件进入内核分发。真人按键待测 |
| Wi-Fi 与蓝牙 | Buildroot 两种加载顺序都通过。四次双频被动扫描期间，蓝牙控制器完成 24 次本机查询。未验证联网、配对或客体访问 |
| 跨线程启动等待 | 根卷线程唤醒平台线程，后者恢复并等待 IOAESAccelerator。两次 APFS 启动都未观察到服务返回或根目录生效 |
| 音频输出 | Linux 客体两次通过虚拟 USB 声卡向 ES8388 转发静音 PCM，硬件指针持续前进。XNU 已配置虚拟声卡，未观察到音频流 |
| 启动依赖与用户页 | 恢复盘中能找到 launchd 等四个程序的静态必需文件。板端 QEMU 两次完成八个地址空间的 16 KiB 页权限和重访测试，EL0 运行的是自编程序 |
| 根卷初始化 | 三种存储路径都在准备匹配 IOPlatformExpert 后进入 AppleARMPE 平台方法。随后观察到同一把锁上的不同唤醒与等待事件，未见根目录生效 |
| 网卡与输入联测 | 同一台虚拟机挂载 APFS，完成 5 次 USB 键鼠分发并呈现 80 帧。隔离网络的两种配置均完成 9 帧接收队列写入，未见发送或协议栈收包 |
| APFS 和 USB 键鼠 | 单用户诊断下等到两台 HID 设备打开，5 个合成动作全部进入 XNU 事件分发。eMMC 竖屏、横屏各复现 5 次，共呈现 156 帧。未见 EL0 |
| 启动线程 | APFS 恢复盘、空白 HFS+ 卷和 md0 内存盘均进入 IOLockSleep。此后分别观测约 72、72、116 秒，未观察到匹配的唤醒或调用返回 |
| 虚拟盘写入 | 自编客体在 eMMC 临时文件中写入并刷新 8 KiB，新进程读回通过。另测 XNU 的 APFS 和 HFS+，只读、可写四次启动均未产生写请求 |
| 多核 | 按指令计时后，两核与四核 XNU 配置各完成 65 次读盘和 APFS 挂载。副核有执行记录但未确认中断。仍以单核运行为基线 |
| 整板热重启 | 两次独立重启后，原 Buildroot 各自自动运行两轮 QEMU。四次均挂载 eMMC 上的 APFS 恢复卷，DSI 累计呈现 300 帧。未进入 EL0 |
| 显示加速 | Linux 端 Mali-G52 以 OpenGL ES 3.2 呈现 XNU 启动画面。480×800、1280×720 在 DSI-1 上验证，未实现客体 Metal |
| BSD 根目录 | 三种路径各测两次。六次均观察到根设备节点，未观测到根目录节点生效。三次复测均执行到 I/O 属性初始化调用之后 |
| 板端连续启动 | Buildroot 运行期间，板端从 eMMC 临时目录连续启动两次虚拟机。均挂载 APFS 恢复卷，DSI-1 分别呈现 73 帧与 72 帧。未验证冷启动 |
| 物理网口收发 | Windows 直连 eth0，Linux 客体在两种中断配置下共完成 640 次回显。XNU 两次各交付 3 帧到接收队列，未观测到上层收包或发包 |
| U-Boot + 自编 EL2 程序 | 在 Cortex-A53 上验证异常、中断、页表和自编 Mach-O。XNU 原生路径停在首次指针认证请求 |
| Buildroot + QEMU TCG | 板上单核模拟，Darwin 27.2.0 启动至 IOKit。480×800 与 1280×720 启动帧分别经 Weston 在 DSI-1 呈现 |
| 存储 | 板上 QEMU 11.1.4 挂载 HFS+ 空卷、md0s1 内存盘和 GPT 上的 disk1s1 APFS 恢复卷。只读文件放到板载 eMMC 后已重复挂载，缺少完整系统卷 |
| 时钟与用户态 | XNU 已读取 PL031 并取得 IORTC 服务。新增设备试验触发硬件身份保护退出，未观察到用户态执行 |
| USB 输入 | 三组共 15 次合成事件进入 XNU 的 IOHIDEventService 分发函数。板上触控芯片无应答，临时驱动可阻止异常中断，真人输入待测 |
| 磁盘启动时的网络 | 标准 VirtIO 与 VMApple 磁盘都能挂载。网卡发布后可填入 9 帧，第 10 帧因缓冲区不足暂停，未观察到 BSD 注册和上层收包 |
| APFS 联测 | 同一台虚拟机挂载根卷，VirtIO 键盘和指针送达 5 次 HID 报告，Weston 在 DSI-1 呈现 39 帧。尚无用户会话 |
| 早期 USB 音频与双网卡 | HFS+ 磁盘启动时 USB 网卡两轮完成 2,151 和 3,442 次状态通知，无以太网帧。声卡流接口仍关闭 |
| Linux 有线网络与蓝牙 | eth0 千兆全双工直连 Windows，两轮回显共 8/8。板载蓝牙临时驱动两次通过本地 HCI 查询，原驱动仍超时 |
| Linux 图形、音频与 HDMI | Mali-G52 三项 GLES 验证通过，ES8388 静音播放指针推进。RK628 输入端 EDID 校验通过，两次识别无信号回退。HDMI 输入和输出均未接线 |
| 板上 Wi-Fi | 临时构建的 MT7921E 驱动在原 Buildroot 下完成两次双频被动扫描。客体联网尚未验证 |

## 从源码开始

* [硬件测试、源码构建与恢复](a1-port/README.md)
* [按 APFS 卷 UUID 选盘、双盘启动与板载屏菜单](a1-port/SELECT.md)
* [RGA 缩放、色彩转换与 HDMI-IN 预览](a1-port/RASTER.md)
* [4 GiB 板载屏菜单与四核对照](a1-port/QUAD.md)
* [双核、四核 XNU 的启动计时与 APFS 挂载](a1-port/TIMING.md)
* [XNU 内存容量与 64 位磁盘队列地址](a1-port/HIGHMEM.md)
* [板载屏启动菜单与双画幅自检](a1-port/MENU.md)
* [板载 Wi-Fi 与蓝牙同时运行](a1-port/COMBO.md)
* [根卷与平台等待实测](a1-port/WAIT.md)
* [虚拟 USB 声卡与 ES8388 播放](a1-port/SOUND.md)
* [恢复盘启动依赖与 16 KiB 用户页实测](a1-port/PAGES.md)
* [根卷初始化期间的 AppleARMPE 平台调用与事件对照](a1-port/ORIGIN.md)
* [APFS 恢复卷上的 USB 键鼠、显示与 eMMC 复测](a1-port/PANEL.md)
* [同一台虚拟机上的键鼠分发、网络队列与暂停前后抓包](a1-port/PANEL-RX.md)
* [根卷挂载后的线程、等待与唤醒实测](a1-port/SCHED.md)
* [XNU 根盘权限对照与独立 eMMC 写入实测](a1-port/DISK.md)
* [根设备、BSD 根目录与首次用户进程检查](a1-port/ROOT.md)
* [板端连续启动、DSI 画面和键鼠](a1-port/LOCAL.md)
* [分核计数校准、四核定时器和 XNU 副核等待实测](a1-port/CORES.md)
* [PSCI 副核启动、GICv3 中断和双核 XNU 对照](a1-port/SMP.md)
* [整板热重启、一次性启动脚本和恢复方法](a1-port/RESTART.md)
* [Mali-G52 显示加速与逐帧像素检查](a1-port/GPU.md)
* [从物理以太网到 VirtIO 接收队列](a1-port/WIRE.md)
* [板载以太网双向收发、Linux 客体和中断对照](a1-port/LOOP.md)
* [XNU 启动、输入要求和显示实测](a1-port/BOOT.md)
* [USB 存储与 HFS+ 根卷测试](a1-port/STORAGE.md)
* [GPT、APFS、eMMC 读盘和 VirtIO 网卡收包](a1-port/VOLUME.md)
* [APFS 启动、网卡缓冲区和板载屏幕键鼠联测](a1-port/NETWORK.md)
* [恢复盘、虚拟键盘与指针、无线网卡测试](a1-port/DEVICES.md)
* [启动画面与指针联测、有线、蓝牙、音频和 GPU](a1-port/SCREEN.md)
* [恢复盘文件清单与 EL0 运行证据](a1-port/USERSPACE.md)
* [实时时钟、启动服务与模拟器构建](a1-port/CLOCK.md)
* [USB 声卡、键鼠、存储与两种网卡联测](a1-port/IO.md)
* [触控中断修复、窗口输入与 XNU HID 事件](a1-port/INPUT.md)

在仓库根目录执行以下命令即可离线核验实验记录，无需连接开发板。

```sh
cd a1-port
python3 -B verify.py
python3 -B test_storage.py
python3 -B test_devices.py
python3 -B test_screen.py
python3 -B test_clock.py
python3 -B test_io.py
python3 -B test_hidpath.py
python3 -B test_volume.py
python3 -B test_network.py
```

仓库只提供源码、依赖清单、实验记录和校验工具。文档中提及的预编译文件需要自行构建。请勿提交私有系统材料、固件、密钥或原始设备转储。实验使用者需自行确认授权范围，参见 [Apple macOS 许可协议](https://www.apple.com/legal/sla/)。技术验证不代表具备部署许可。
