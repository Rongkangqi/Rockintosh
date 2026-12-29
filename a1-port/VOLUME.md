# 在 A1 上从 GPT 分区挂载 APFS 恢复卷

后续[多盘与卷标识测试](SELECT.md)将同一 APFS 卷放到 32 GiB 稀疏盘的 31 GiB 位置。XNU 可以在没有预填 BSD 盘号的情况下按 IOMedia 的 UUID 属性匹配并挂载。

后续的[接收队列和交互检查](NETWORK.md)扩大测试量后发现第 10 帧因可用缓冲区不足暂停。下文三帧接收结论限于设备队列。

**已验证**　板上的 Buildroot 6.1.75 启动独立的 QEMU 11.1.4 AArch64 单核 TCG 进程。原始 26B131 VMA2 内核能用 USB 大容量存储访问 GPT 分区，并挂载 APFS 恢复卷。将同一份只读文件放到板载 eMMC 后，两次启动均复现。另外验证了虚拟 xHCI 的 MSI-X 中断。调整 PCI 能力链的顺序后，标准 VirtIO 和 VMApple 磁盘都能挂载，网卡能接收板内隔离测试帧。

**边界**　没有重启整板，启动固件、内核和设备树仍从 tmpfs 加载。RK3576 的物理存储控制器由 Linux 驱动，客体使用虚拟 USB。没有 USB 实体盘直通、原生 eMMC 驱动或冷启动证据。每个完整窗口为 180 秒，EL1 返回 EL0、EL0 到 EL1、用户态 SVC 均为 0。恢复卷只有 356 MiB，角色为 0，未提供完整的 System、Data 和桌面组件。参见[用户空间检查](USERSPACE.md)和[硬件身份服务限制](CLOCK.md)。

## 读盘证据

[生成器](volume.py)在固定摘要的明文 APFS 容器前后各留 1 MiB。保护 MBR 占 LBA 0，主 GPT 头和表从 LBA 1、2 开始，备用头位于末扇区，主备分区表各有 128 个 128 字节的表项。生成时校验两份头和表的 CRC32、边界与分区类型。两种逻辑扇区的 APFS 起点都是字节偏移 1,048,576，镜像总长 375,390,208 字节。APFS 内容按原样拼接。

[实测摘要](volume.log)的 `root` 依次计数下列四个串口标志。复核原始文件时要求每个只出现一次且顺序一致。设备树的 chosen/memory-map 中没有 RAMDisk，命令行为 `-v serial=3 rd=disk1s1`。卷名中的 ramdisk 来自镜像本身。

```text
disk0s1 device_handle block size 4096 block count 91136
BSD root: disk1s1
disk1s1 Volume ramdisk role 0x0 is not a System or Data volume
disk1s1 mount-complete volume ramdisk
```

| 运行标识 | 宿主文件 | 扇区字节 | 读取命令 | 返回字节 | 结果 |
|---|---|---:|---:|---:|---|
| usb512 | tmpfs | 512 | 66 | 261120 | 已挂载 |
| usb4096 | tmpfs | 4096 | 65 | 290816 | 已挂载 |
| emmc1、emmc2 | /userdata 下的同一个新文件 | 512 | 各 66 | 各 261120 | 均已挂载 |
| usb-frame、xhci-frame、net-frame | tmpfs | 512 | 各 66 | 各 261120 | 均已挂载 |

读取量包含重复读。512 字节组从 LBA 0、1、2 依次读取 1、1、32 个扇区，之后读到 APFS 的 LBA 2048。4096 字节组对应 1、1、4 个扇区和 LBA 256。各个 512 字节 USB 组的完整请求序列摘要相同，逐条检查读完成长度。所有组均以只读方式打开，跟踪未见客体磁盘写请求，镜像前后 SHA-256 一致。

### eMMC 上的文件

[双轮脚本](run-emmc.sh)只在固定板型、内核、MMC 类型、179:8 和 /userdata 的 ext4 挂载关系都匹配时创建临时目录。占用约 358 MiB，测试前要求可用空间超过 2 GiB。目录权限 0700，文件 0400，写完单个文件后同步。两轮都在执行期间将 QEMU 的进程可执行文件、文件描述符、设备和 inode、挂载 ID 与指定文件对应。`readonly=on,cache=none` 对应的 fdinfo 为八进制 02600000，按 Linux arm64 定义包含 O_DIRECT，访问模式为 O_RDONLY。两轮都在前置哈希之后、后置哈希之前读取分区统计。

| 窗口 | 分区读请求增量 | 分区读扇区增量 | 分区写请求增量 | 分区写扇区增量 |
|---|---:|---:|---:|---:|
| emmc1 | 67 | 511 | 6 | 72 |
| emmc2 | 67 | 511 | 0 | 0 |

分区计数覆盖宿主的所有访问，单位为 512 字节。两轮各比客体 SCSI 数据多 1 个扇区。第一轮还观察到宿主分区写入，未确定来源。创建、同步和删除临时文件本身也会写 eMMC。脚本报告 `cleanup=verified`，事后复查匹配的临时目录为 0。没有向 QEMU 传递任何宿主分区或块设备。

## PCI 中断与 VirtIO

设备树原来的 PCI 节点以索引 2 指向 GIC 的第三个寄存器区。标准 virt 基线移除了索引，使用 INTx。新实验只在 `msi=gicv2m` 时恢复索引，将第三段改为总线偏移 0x20000、长度 0x1000，物理基址 0x08020000。生成器会在撤销这两处改动后逐字节比较设备树，另用 167212 字节长度构建 msi.bin。参考 [QEMU virt](https://github.com/qemu/qemu/blob/master/hw/arm/virt.c) 和 [GICv2m](https://github.com/qemu/qemu/blob/master/hw/intc/arm_gicv2m.c)。实际构建输入固定为 11.1.4。

[上游 RFC v8 09/10](https://www.mail-archive.com/qemu-devel%40nongnu.org/msg1226690.html)说明了 Apple 虚拟平台使用的 MSI_TYPER 有效位。[prepare_msi.py](prepare_msi.py)在核对原版文件摘要后给 QEMU 的 GICv2m 模型增加默认关闭的 `x-apple-frame` 属性。只改变中断帧类型寄存器的位 31，SPI 起点和数量不变。未改 XNU、系统卷或认证材料。

| 组别 | 实测行为 |
|---|---|
| apple、stock | 旧基线对 VMApple 根盘和标准非过渡型 VirtIO 盘均写入 PCI BAR，未发出读请求 |
| apple-msi、stock-msi、usb-msi | 标准 GICv2m，37 至 38 秒触发 AppleVirtualPlatformPCIEMSIController 的类型寄存器断言，QEMU 退出码为 0，按失败记录 |
| apple-ref | 与 apple-frame 使用同一新二进制，关闭兼容位。读取 0x08020008 得到 0x00500040，38 秒复现同一断言 |
| apple-frame、stock-frame | 打开兼容位，读值 0x80500040，PCI BAR 分配完成，180 秒内两种盘仍无读请求 |
| usb-frame | 开启兼容位，xHCI 使用 INTx 并完成挂载。没有对 GICv2m 发送寄存器的写入 |
| xhci-frame | xHCI 开启 MSI-X，PCI 控制字 0x800e，向 0x08020040 写入 0x50 共 372 次，完成挂载 |
| net-frame | 挂载 USB 盘，同时枚举 VirtIO 网卡。隔离的虚拟集线器只有这一个端点，抓包只有 24 字节头，没有以太网帧 |

这里的 372 次是发送寄存器的写入数。未单独计数 XNU 中断处理函数的执行次数。网卡测试没有接入物理以太网或 Wi-Fi，既有 USB 网卡实验见 [IO.md](IO.md)。初次计数器试运行和缺少网卡启动 ROM 的预检未纳入统计。最终网卡命令用 `romfile=` 关闭无关的 PXE 启动项。

## 纠正 PCI 能力列表顺序之后

`--inputs` 只检查固定内核的预链接 IOKit 匹配表。存在 AppleVirtIOPCITransport、AppleVirtIOUtilPCITransport、AppleVirtIOBlock、AppleVirtIOStorageDevice 和 AppleVirtIONetwork 条目。加入配置读跟踪后，PCI 总线 00:02.0 上的三个型号都出现大量重复读取，现代 VirtIO 公共、通知、中断和设备寄存器读写为 0。同一跟踪中能观测到 xHCI 工作寄存器读取。

[Reims 的 QEMU 记录](https://github.com/steelbrain/reims-vgpu/blob/master/docs/qemu.md)指出 macOS 27 对 VirtIO 的 PCI 能力顺序敏感。QEMU 在[加入常规能力时](https://github.com/qemu/qemu/blob/master/hw/pci/pci.c)把新节点置于表头。网卡关闭升序选项时，偏移 0x34 指向 0x98，那里指向 0x84，接下来是 0x70 和 0x60。仅偏移 0x84 对应的 32 位读就出现 125118 次。

[本项目实现](prepare_order.py)给指定版本的 VirtIO PCI 设备增加 `x-a1-order`。创建设备后、交给客体前检查常规能力链非循环且地址有效，然后按现有偏移升序重连。只写表头和 next 字段，保持各项偏移、内容、BAR 和扩展能力不变。默认关闭。以下均有相同的 GICv2m 兼容属性。

| 标识 | 设备 | 配置读取 | VirtIO 寄存器读 / 写 | 队列通知 | 实测结论 |
|---|---|---:|---:|---:|---|
| net-observe | 标准网卡 | 2199324 | 0 / 0 | 0 | 仅枚举 |
| stock-observe | 标准块设备 | 2359558 | 0 / 0 | 0 | 无读盘 |
| apple-observe | VMApple 根盘 | 2374963 | 0 / 0 | 0 | 无读盘 |
| net-reverse | 新程序，升序关闭 | 2439706 | 0 / 0 | 0 | 同一程序的关闭对照 |
| net-order | 新程序，升序开启 | 275 | 37 / 49 | 3 | DRIVER_OK，未主动发帧 |
| stock-order | 标准块设备，升序 | 275 | 77 / 29 | 67 | 挂载 disk1s1 |
| apple-order | VMApple 根盘，升序 | 277 | 82 / 33 | 66 | 挂载 disk1s1 |

两种块设备各完成 65 次读，合计各 257024 字节，每项读完成返回 0，无写请求。标准盘另有一个不计入读次数的请求完成。两种盘的读取序列摘要相同。开关控制组证明网卡的行为随顺序改变。两个存储组和原组使用不同的可执行文件。单个设备的状态依次出现 1、3、11、15，15 包含 DRIVER_OK。参考 [VirtIO 设备状态与网络头部规范](https://docs.oasis-open.org/virtio/virtio/v1.2/virtio-v1.2.html)。

### 隔离的网卡接收与联合运行

[测试对端](frame_peer.c)只连接临时目录内的 AF_UNIX 流套接字，向虚拟网卡发送三帧固定内容，EtherType 为 0x88b5。虚拟 MAC 均为实验指定值。没有桥接、IP 配置、外部流量或真实网卡抓包。`net-peer` 用 USB 根盘独立验证。抓包共 368 字节，校验了文件头、每条记录长度和所有合成帧内容。逐次出现接收缓冲取出、填入和提交，填入长度等于原帧长度加 12。没有客体主动发包或上层协议栈消费这些帧的证据。

| 客体侧配置 | 测试帧字节 | 填入接收队列的字节 | 根卷 |
|---|---|---|---|
| net-peer | 60、94、142 | 72、106、154 | USB 上的 disk1s1 |
| pair1、pair2 | 每轮 60、94、142 | 每轮 72、106、154 | VMApple 上的 disk1s1 |

联测把网卡放在 00:02.0，VMApple 根盘放在 00:03.0，仍接入键盘和指针，不接虚拟 USB 存储。每轮从 GPT 开始读取 65 次，两个设备合计有 69 次队列通知。配置读计数只针对网卡所在槽位，VirtIO 寄存器读写为两设备合计。两次都是新进程，各自重建临时磁盘。现阶段只验证到虚拟接收队列，物理以太网、Wi-Fi 的 macOS 联网和桌面继续保留为待验证项。

## 复核与重跑

不需要 Apple 文件即可在 a1-port 目录复核公开的摘要和反例。

```sh
python3 -B verify.py
python3 -B test_volume.py
```

[校验器](check_volume.py)对本次已发布的观察值做回归检查，包括失败对照。若后续驱动开始收发、用户态启动或计数变化，需要重新分析新证据。摘要中的原始文件 SHA-256 用于本地复核，公开数据不能独立认证实机来源。仓库不含 Apple 文件、串口原文、抓包、软件包、第三方模拟器或账号数据。

实机运行需要单独核对使用授权。[Apple macOS 27 标准许可第 2.J 条](https://www.apple.com/legal/sla/docs/macOS27.pdf#page=5)限制在非 Apple 品牌计算机上安装、使用或运行。以下说明用于复现有授权的实验，完整系统不能从仓库构建。先按 [STORAGE.md](STORAGE.md)、[DEVICES.md](DEVICES.md) 和 [CLOCK.md](CLOCK.md) 准备私有的 `$stage`，其中有 usb-run、guest、storage、recovery 和 rtc 及对应清单。rtc 下只需要 rtc.sha 与 io-clock.sha 引用的文件。本实验没有加载额外的系统总线设备或身份服务。

```sh
make -s build/rtc.bin build/msi.bin build/frame-peer.elf
python3 -B volume.py "$stage/recovery/restore.img" "$stage/volume" --tree inputs/DeviceTree.raw
cp peer.sha "$stage/"
cp build/frame-peer.elf build/msi.bin "$stage/volume/"
cp volume.sha msi.sha run-volume.sh run-emmc.sh "$stage/"
(cd "$stage" && sha256sum -c volume.sha && sha256sum -c msi.sha)
```

USB 基线和 eMMC 测试使用 usb-run 下的发行版。若还需检查 PCI 控制器，可在 Ubuntu SDK 下从 [model-build.lock](model-build.lock) 固定的本地依赖、QEMU 发布签名和公钥构建两个不同配置，依赖目录 `$deps` 的相对路径见 [CLOCK.md](CLOCK.md)。

```sh
sh build-emulator.sh --block "$deps" block-build
sh build-emulator.sh --frame "$deps" frame-build
cp block-build/a1-qemu block-build/build.sha "$stage/volume/"
cp frame-build/frame-qemu frame-build/frame.sha "$stage/volume/"
sh build-order.sh frame-build
cp frame-build/order-qemu frame-build/order.sha "$stage/volume/"
mkdir -m 700 "$stage/volume/stable"
cp frame-build/order-qemu frame-build/order.sha "$stage/volume/stable/"
(cd "$stage" && sha256sum -c volume/build.sha && sha256sum -c volume/frame.sha)
python3 -B verify.py --build build --inputs inputs
```

[增量构建](build-order.sh)要求一个尚未修改的 --frame 构建目录并保留原程序。实测发现构建目录会写入运行库路径和调试字符串，即使目录相同，Python 集合迭代顺序也会影响 QEMU 生成的指令解码源码。已给新构建固定 PYTHONHASHSEED=0。在相同路径下两次重新生成解码表、编译和链接，产物逐字节相同。实验中单设备对照保留早期程序，pair1 和 pair2 使用后期固定生成顺序的版本。新的现场测试可以在两个位置放置同一份新编程序。脚本在现场核对本地生成的摘要，公开记录检查器固定了历史二进制的摘要和对应统计，换路径重编时应单独留存新的摘要与结果。

最后一行用于已备齐全套 build 的环境。可选的 inputs/restore.img 将额外验证整盘摘要。把 `$stage` 的内容放入板上已核实的私有 tmpfs 工作目录，逐次运行。在工作机上用 `date -u +%Y-%m-%dT%H:%M:%S` 获取 UTC，向板端传入变量 `utc`，避免以未校准的板载时钟作为实验基准。准备用于普通文件实验的 tmpfs 空间至少每个进程 490000 KiB，并预留客体内存。

```sh
sh run-volume.sh usb 512 disk1s1 "$utc"
sh run-volume.sh usb 4096 disk1s1 "$utc"
sh run-volume.sh xhci-frame 512 disk1s1 "$utc"
sh run-volume.sh net-frame 512 disk1s1 "$utc"
A1_PCI_OBSERVE=1 sh run-volume.sh net-frame 512 disk1s1 "$utc"
A1_CAP_ORDER=off sh run-volume.sh net-frame 512 disk1s1 "$utc"
A1_CAP_ORDER=on sh run-volume.sh net-frame 512 disk1s1 "$utc"
A1_CAP_ORDER=on sh run-volume.sh stock-frame 512 disk1s1 "$utc"
A1_CAP_ORDER=on sh run-volume.sh apple-frame 512 disk1s1 "$utc"
A1_CAP_ORDER=on A1_PEER=1 sh run-volume.sh net-frame 512 disk1s1 "$utc"
A1_CAP_ORDER=on A1_PEER=1 A1_PAIR=1 sh run-volume.sh net-frame 512 disk1s1 "$utc"
```

末行执行两次用于联合验证。表中的 observe 组对应 A1_PCI_OBSERVE=1，可换用 apple-frame 或 stock-frame。普通组和失败对照直接传入模式名。标准 MSI 断言组属于预期失败，脚本会返回非零。若明确允许在 /userdata 创建约 358 MiB 的文件，再单独运行 `sh run-emmc.sh "$utc"`。它自行生成并清理磁盘，连续启动两个进程。所有模式均有时限，观察到 124 代表超时结束，仍要核对串口与访问统计。

进程退出、临时盘已清理后，按 [volume.log](volume.log) 的顶层名称把各次输出目录分别复制到私有的 `$evidence/vol-名称`。例如 `vol-emmc1`、`vol-emmc2`，以及 `vol-net-observe`。通过 `python3 -B check_volume.py --collect "$evidence"` 重新生成白名单字段。原始材料只保存在本地。

## 恢复与限制

没有写 U-Boot 环境、引导块或分区表。脚本正常退出时仅删除自身生成的磁盘和临时目录。若在 eMMC 测试中断电，先恢复正常 Buildroot，确认没有遗留的测试进程。只检查 /userdata 顶层以 .a1-volume. 开头的本次临时目录。核对目录权限、文件名、大小、链接数和本次 512 字节镜像的摘要后，再按实际完整路径移除该单个 gpt.img，并用 rmdir 删除空目录。不要使用通配符清理。tmpfs 中的实验工作目录会在重启时消失。分区统计字段见 [Linux I/O 统计](https://www.kernel.org/doc/html/latest/admin-guide/iostats.html)。
