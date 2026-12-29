# DshanPi A1 的 XNU 启动实验

后续的 [整板热重启实验](RESTART.md)使用原系统和一次性启动脚本自动运行虚拟机。下文保留最初的手动测试环境和结果。

两条路径都在同一块 8 GiB RK3576 板上运行。原生路径的最远位置是首次 HVC。板上 QEMU 路径能输出 Darwin 27.2.0 的内核日志。未挂载 macOS 系统盘，未见 loginwindow 或桌面。没有往板上安装系统，也没有配置自动启动。

后续使用独立的 PCIe 设备树与板上 QEMU 11.1.4，已分别挂载空白 HFS+ 根卷与 APFS 恢复盘。[存储实验](STORAGE.md) 记录了磁盘生成方式、扇区读回和根设备选择。[外设与恢复盘](DEVICES.md) 记录了根卷限制和输入验证。本文保留先前 QEMU 7.2.22 的无盘启动和显示对照。

## 输入和边界

本包只提供实验源码、自编程序、依赖清单和执行日志，不含 Apple 固件、系统盘、证书或密钥。输入预期是本地已有的 26B131 VMA2 文件，实验限定一个固定版本。请先确认使用授权，参见 [Apple macOS 27 许可协议第 2.J 条](https://www.apple.com/legal/sla/docs/macOS27.pdf#page=5)。标准协议对非 Apple 品牌硬件有限制。技术实验不能证明可授权部署。

| 文件 | 字节数 | SHA-256 |
|---|---:|---|
| KernelCache.raw | 81,674,240 | `b9dd1cdf46a499b43fbd2a304ee0da2a2311bfbde5f7bc7bd1cf1e3b9c4b8142` |
| DeviceTree.raw | 61,212 | `c37e061292b2f9c21f5f30c735f0fa5702dd3dd8cd1606b3189e4dce50946903` |

使用本地解包的内核原文件。实验固件生成适合不同硬件模型的设备树和启动参数。未修改内核代码。板上 Linux 的版本是 6.1.75。串口使用 COM8、1500000、8N1。USB 经单独的 ADB 连接交叉确认了板型和串口写入的 tmpfs 标记。

## 证据和结果的含义

1. [xnu.log](xnu.log) 保存了三次原生入口实验。EL2 输出标记为 A1。每次共 31 页，含启动参数 1 页、设备树 9 页和内核 21 页。首个取指异常地址为 0x65ED0480，x0 为 0x68040000。XNU 写入两个页表基址，最终 ELR_EL2 为 0x65ED4354，x0 为 0xC1000000。返回 0x77 表示监控器遇到未实现的调用并退出。此时 SCTLR_EL1.M 仍为 0。最后读回了三页执行代码、参数及设备树的 CRC 和两组页表项。
2. 原生程序退出后恢复 U-Boot 并 reset。Buildroot 中将只读 cpuid.elf 依次绑定 CPU 0 到 7，获得 Linux 对 EL0 暴露的特性集合。MIDR 分别对应 A53 和 A72，ISAR1 和 ISAR2 的可见值都为 0。Linux 可屏蔽特性，这项测量不等同于逐核 EL2 直读。
3. [virt.log](virt.log) 是板上 QEMU 串口节选。VIRT 前缀来自测试固件。Darwin 版本、页管理和 IOKit 日志来自客体。检查脚本独立核对两条路径，未把返回 U-Boot、超时或某一行日志解释为系统启动完成。

### 启动故障定位

| 观察 | 处理与复核 |
|---|---|
| XNU 早期要求 256 字节随机种子，最初收到的有效长度为 0 | 固件在客体内存里逐次取新熵。此后能打印版本号并完成 VM bootstrap |
| 无视频尺寸时，长时间停留在 0xFFFFFE000A7F8828 | 填写完整 Boot_Video 后内核继续执行，进一步报出 NVRAM 配置错误。尚不能由此认定显示驱动工作 |
| NVRAM 容量为零。填入 bank 后又遇到 V3 handler 创建失败 | 参照 IONVRAMV3Handler 补齐非原始控制器的 nvram-raw 属性，使用空的 V3 变量存储。随后打印 swap 线程及驱动初始化日志 |
| 固件收到 PSCI 版本查询，随后遇到 ICC_SGI1R_EL1 写入异常 | 依据虚拟机 DTB 中的 PSCI SMC 接口转发限定的电源管理调用，交由 EL1 使用本虚拟机独占的 GICv3。内核识别 PSCI 1.1，原先的寄存器停止点未再出现 |

已知告警包括缺少启动崩溃日志区域、部分虚拟平台服务和清单信息缺失、SimpleVirtio 设备标识不符。未接入系统盘，未验证完整平台安全服务、图形输出、输入、登录与本机持久启动。日志中的 MAC Framework 是强制访问控制框架，不能据此判定以太网或桌面可用。

## 原生路径

另见 [EL2 启动页表实测](WALK.md)。单独构建的 walk.bin 在相同停止位置检查页表与读写权限，保持 0x77 返回码。

仅适用于本次固件和低地址内存视图。先按 [README](README.md) 进入 U-Boot，逐项检查 base、sysmem_dump、bidram_dump、CPU 和 GIC。需要额外确认整个半开区间 [0x62F04000, 0xA2F04000) 均为可用内存，实验会清零这 1 GiB。监控器、页表、缓存同步和置换区仍按 README 的动态实验布局。不可同时加载其他测试程序。

主机在源码目录中执行以下命令，使用已构建或随包附带的二进制。

```sh
python3 -B pager.py inputs
python3 -B ram.py build/cache.bin --address 0x50010000
python3 -B ram.py build/boot.bin --address 0x50c00000
```

按 README 的流程逐行发送加载命令、比对 CRC，首次执行前完成置换区访问并运行 go 50010000。等其返回 0，保持 U-Boot 提示符空闲。启动页服务时由主机程序发送 go 50c00000。直接串口的例子需要 pyserial 和空闲串口，不能和 MCP 同时占用同一个口。

```sh
python3 -B pager.py inputs --port COM8
```

实测用的是 MCP 会话，通过 pager.serve 对接同一协议。read 只给出新到达的 ASCII 字符，去除 CR。send 按原样发送，检查已发字节数。record 追加串口记录。收到 @A1P 加 16 位地址后只接受白名单内 4 KiB 对齐页。返回 8192 个大写十六进制字符及 8 个 CRC32 字符，不附换行。调用按 4096、4096、8 字节分包。接收失败不会盲目重发。每轮最多 512 页，等待单帧最多 3 秒，监控器使用 CNTHP 定时器和 PPI 26 回收无响应的客体。这是早期调试程序，不支持整机持续运行。

返回后可用 `md.l 50c18100 80` 读取本次 BootLog。最后在 U-Boot 执行 reset，核实 Linux 根分区和控制台。若固件完全无响应，使用板载 RESET。不要把内核入口、virt.bin 或 cpuid.elf 当作 U-Boot 独立程序。

## QEMU 路径

在普通 64 位 Linux 的 A1 上，用 QEMU 7.2.22 ARM64 进程运行单核 virt 虚拟机。TCG 软件执行比芯片直接执行慢，当前未做性能承诺。该配置没有磁盘、网络或真实外设直通。虚拟 CPU 提供 16 KiB 页和 LSE，PL011 为 0x09000000，GICv3 的分发器、重分发器和 ITS 分别为 0x08000000、0x080A0000 和 0x08080000。虚拟计时器为 62.5 MHz。

启动固件使用模拟 CPU 提供的指针认证指令和每次启动独立生成的上下文，在内存里填充设备树的 256 字节随机种子。只支持单核早期上下文，不包含完整的进程切换服务。固件将支持范围内的 PSCI 请求交给 QEMU 提供的 SMC 服务。NVRAM 是一个不持久化的空 V3 存储区，单个 128 KiB bank。480×800 32 位帧缓冲在客体物理地址 0x51000000。

实测 Ubuntu SDK 在独立工作目录构建。下列命令从 a1-port 目录执行。runtime.py 可用 `--cache 目录` 指定本地已缓存的 ARM64 deb 文件。默认从 Debian 下载固定版本并逐个核对 SHA-256。如果对应版本已从镜像移除，需要相同版本的本地包。此运行目录针对 A1 现有 glibc 2.38、GLib、pixman 等库，不能直接用于任意 Linux 板卡。

```sh
make -B all
python3 -B pager.py inputs
python3 -B runtime.py stage/run
python3 -B virt_tree.py inputs stage/guest
cp inputs/KernelCache.raw build/virt.bin stage/guest/
cp guest.sha run-virt.sh stage/
(cd stage && sha256sum -c guest.sha)
```

将 stage 中的内容传到已核实的 A1 的私有 tmpfs 目录，保留相对路径，避免放在 eMMC。实测传输约 120 MiB。先确认可用内存大于 2 GiB。guest.sha 固定了本次固件和参数的版本。编译器变化可能改变输出，发生不匹配时先确认差异，不要执行来源不明的镜像。

```sh
# 在板上该临时目录内
sh run-virt.sh
```

脚本校验输入，启动 1792 MiB 的虚拟机，其中给客体内核声明了 1 GiB。90 秒到时关闭本次测试进程。退出状态 124 代表主机限时结束。板上 Buildroot 仍可工作，重启会丢弃 tmpfs。临时目录包含本地系统材料，请勿分享。

## 实时显示到 DSI-1

第三次板端验证同时运行了 panel.elf。该 Wayland 客户端只读映射 QEMU 虚拟内存文件中偏移 0x11000000 的 1,536,000 字节，按 XRGB8888 复制到双缓冲，在检测到可见像素后才打开 Weston 全屏窗口。它不接管 DRM、不转发触摸，不会将整块客体内存提交给合成器。临时内存文件位于私有 tmpfs 目录中，测试完毕删除。屏幕输出依赖 Linux 和 Weston，不能据此认定 XNU 已有 Rockchip 原生显示驱动。

本次使用原板 /usr/lib/libwayland-client.so.0.22.0 作为交叉链接库，在 SDK 构建目录内命名为 libwayland-client.so.0。主机上的 wayland-scanner 为 1.20.0，需有 Wayland 开发头及 wayland-protocols。库的 SHA-256 为 `07cf7025b7af81e9ba54bb21093e7d62e97551f7eb1e697b15d2c045c0d84631`。若使用包内预编译程序，不需要提取该库。相关许可证见 LICENSE.wayland。

```sh
# 在 SDK 上重新构建可选显示程序
make build/panel.elf
cp build/panel.elf stage/

# 传到板上的私有目录后执行。要求当前只有一个连接的 480×800 输出。
chmod 700 panel.elf
sh run-virt.sh --panel
```

内核绘制的黑底进度条在第 715–720 行。现场读取的帧 CRC32 为 `f21f21a6`，与提交给 Weston 的一帧相符。另一次独立运行读到的 `47f006ad` 也出现在实时提交序列中。DRM 显示 DSI-1 处于 480×800p60，wp_presentation 返回 505 次已呈现、0 次丢弃、505 次目标匹配。这个计数包括内容重复的帧。它证明了合成器的显示反馈，不能当成 505 个不同进度状态。下面是解码后的客体原始帧，没有叠加文字。没有使用相机拍摄实体屏。

![客体启动进度条](XNU-480x800.png)

## 对照资料

- [XNU 启动汇编](https://github.com/apple-oss-distributions/xnu/blob/main/osfmk/arm64/start.s)、[启动参数](https://github.com/apple-oss-distributions/xnu/blob/main/pexpert/pexpert/arm64/boot.h)、[平台显示初始化](https://github.com/apple-oss-distributions/xnu/blob/main/pexpert/arm/pe_init.c)。
- [XNU 虚拟化调用定义](https://github.com/apple-oss-distributions/xnu/blob/f6217f891ac0bb64f3d375211650a4c1ff8ca1ea/osfmk/arm64/hv_hvc.h)、[平台上下文标识](https://github.com/apple-oss-distributions/xnu/blob/main/osfmk/arm/machine_routines_apple.c)、[IONVRAM](https://github.com/apple-oss-distributions/xnu/blob/main/iokit/Kernel/IONVRAM.cpp) 和 [V3 格式](https://github.com/apple-oss-distributions/xnu/blob/main/iokit/Kernel/IONVRAMV3Handler.cpp)。公开版本用于核对接口，未假定它与实测版本逐行对应。
- [QEMU Arm CPU 特性](https://www.qemu.org/docs/master/system/arm/cpu-features.html)、[Debian 发行版密钥](https://ftp-master.debian.org/keys.html)。arm64.lock 源自 Debian bookworm 12.15 的 arm64 包索引，已核对 Debian 12 发行密钥签名和索引 SHA-256。包内不分发 QEMU 二进制。
