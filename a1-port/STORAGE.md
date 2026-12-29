# DshanPi A1 上的 XNU 根卷测试

后续的 [GPT、APFS 和 eMMC 文件测试](VOLUME.md)使用不同的磁盘、启动参数和设备组合。

本页记录最初的 HFS+ 和 FAT16 存储对照。后续独立测试已挂载 APFS 恢复盘并完成虚拟 HID 输入传输，详见 [恢复盘与外设记录](DEVICES.md)。

**实测结果**　未修改的 26B131 内核在板上 Buildroot 的 QEMU 11.1.4 单核 TCG 环境中，两次选定 `disk0s1` 并挂载只读 HFS+ 空卷 `A1EMPTY`。每次启动一个新进程，复用同一个测试盘。没有重启整板，也没有将测试盘写到 eMMC。未提供 launchd、系统库或桌面，不能把挂载成功当成 macOS 已启动。

| 实验 | 观察 | 记录 |
|---|---|---|
| GPT + FAT16，默认参数 | 11 次 READ(10)，共 38,400 字节。访问保护性 MBR、GPT 表头及分区项，随后等待 Apple_HFS。未观察到读取 FAT16 文件 | [对照记录](storage.log) |
| GPT + HFS+，默认参数 | 仍在等待内容类型 Apple_HFS，未看到挂载消息 | 默认匹配结果仅作观察 |
| GPT + HFS+，指定 rd=disk0s1 | 两次均完成 20 次 READ(10)，每次 65,024 字节，其中包括 LBA 2050 的卷头及卷内其他块 | [首次记录](hfs-first.log) 和 [脚本复测](hfs.log) |

两个 HFS+ 进程均先尝试 APFS，返回错误 2，随后 HFS 驱动报告挂载成功。没有验证 APFS 系统卷。USB 磁盘报告过一次 MODE_SENSE_10 失败，之后的读取均有成功的命令完成记录。三个虚拟 USB 端口均分配了地址，两个 HID 接口报告延迟匹配。尚未验证键盘、鼠标或板载触摸事件。没有将板上的实体 USB、以太网卡或无线网卡直通给来宾。

## 硬件模型

本实验复用 [启动实验](BOOT.md) 的 CPU 入口、串口、GICv3 和客体内存布局。独立的 `pci.bin` 校验 166,976 字节的设备树。PCIe 配置空间从 0x3f000000 开始，长 16 MiB。PCI 内存窗从 0x10000000 开始，长 0x2eff0000。第一条 INTx 对应 GIC INTID 35，槽位 1 的 xHCI 使用 36。QEMU 设备挂在虚拟桥上，这些地址不能用于操作 RK3576 的物理 PCIe。

QEMU 7.2.22 下的 VirtIO 块设备已分配 BAR，测试窗口内未见有效读请求。USB 路径在该版本可以读 GPT，但命令完成慢。11.1.4 使用 `conditional-intr-mapping=on` 配合 INTx。固件与客体要求 62.5 MHz 通用计时器，CPU 选用 QARMA5 指针认证。此实验不向客体提供 SME。7.2.22 的无盘启动和显示环境仍可单独运行。

参考 [QEMU virt 平台](https://github.com/qemu/qemu/blob/v7.2.0/hw/arm/virt.c)、[VMApple 平台的 xHCI 配置](https://github.com/qemu/qemu/blob/master/hw/vmapple/vmapple.c) 和 [Apple IOGUIDPartitionScheme](https://github.com/apple-oss-distributions/IOStorageFamily/blob/main/IOGUIDPartitionScheme.cpp)。实测使用 QEMU 的 virt 机器。

## 隔离网络对照

另一次运行在同一 HFS+ 配置上增加 virtio-net-pci，保留 USB 存储和虚拟输入。XNU 枚举了 1 个桥和 3 个设备。网卡的 BAR4 被分配到 0x10000000，中断号为 37。HFS+ 仍可挂载，VirtIO 状态一直为零，未记录队列通知。[网络对照记录](net-probe.log) 只支持 PCI 枚举结论。未接入板上 eth0、eth1 或 Wi-Fi。

复现该对照时在独立的启动脚本副本中将 `-nic none` 换为下列两项，保留 `restrict=on`。如需采集通知，将 `virtio_queue_notify` 加到单独的事件清单副本中并将 `-trace` 指向副本。正式存储复测保持原始清单。

```sh
-netdev user,id=n0,restrict=on \
-device virtio-net-pci,netdev=n0,bus=pcie.0,addr=2,disable-legacy=on,vectors=0,romfile=,mac=52:54:00:35:76:01
```

## 构建

在 Ubuntu SDK 上进入 a1-port。使用 [BOOT.md](BOOT.md) 中列出的本地输入，确认使用授权。空盘方案要求 Ubuntu 的 mkfs.hfsplus 和 fsck.hfsplus，实测为 hfsprogs 540.1.linux3-5build3。空盘可用普通文件生成，无需 root、loop 设备或挂载操作。

```sh
set -eu
umask 077
make build/pci.bin
tmp=$(mktemp -d "$PWD/usb-test.XXXXXX")
stage=$tmp/stage
mkdir -p "$stage/guest"
python3 -B runtime.py --usb "$stage/usb-run"
cp inputs/KernelCache.raw "$stage/guest/"
cp storage.sha run-storage.sh "$stage/"
truncate -s 31457280 "$tmp/blank.hfs"
mkfs.hfsplus -v A1EMPTY "$tmp/blank.hfs"
fsck.hfsplus -fn "$tmp/blank.hfs"
python3 -B storage.py inputs "$stage/storage" --empty-hfs "$tmp/blank.hfs"
cp build/pci.bin "$stage/storage/"
(cd "$stage" && sha256sum -c storage.sha && cd storage && sha256sum -c empty.sha)
printf '%s\n' "$stage"
```

若需要 FAT16 对照盘，另执行以下命令。该盘包含一个标记文件 A1PROBE.TXT。

```sh
python3 -B storage.py inputs "$tmp/control"
cp "$tmp/control/probe.img" "$tmp/control/probe.sha" "$stage/storage/"
```

`usb-arm64.lock` 固定来自 Debian bookworm、trixie 和 trixie-backports 的 ARM64 软件包。实验前核对过签名发行索引以及软件包摘要。QEMU 使用 trixie-backports 的 11.1.4，运行时依赖原板已有的 glibc 和其他库。没有向板上安装软件包。如果镜像已移除固定版本，可以给 runtime.py 添加 `--cache` 指向保存有同名 deb 的目录。脚本会检查摘要。HFS+ 格式化工具写入时间戳和卷标识符，因此新生成的空盘摘要可能不同。日志中保留的是现场两次复用的同一份镜像摘要。

## 在板上运行与核验

把 stage 内的文件和目录按原有结构复制到已确认板型的私有 tmpfs 临时目录。确保有至少 2 GiB 可用内存。请勿把 Apple 输入、运行目录或原始串口日志提交到仓库。

```sh
sh run-storage.sh --empty-hfs
# 若准备了 FAT16 对照盘，可以在上一次运行结束后执行
sh run-storage.sh
```

脚本检查运行目录和输入摘要，创建独立的 trial 目录。HFS+ 限时 230 秒，FAT16 限时 180 秒。返回 124 表示超时退出，是否正确挂载需另外核查。将对应的 trial 目录复制回工作机，在源码目录中执行检查。第二条命令可在没有现场文件时核验仓库内的筛选记录。

```sh
python3 -B check_storage.py --hfs 路径/到/HFS试验目录
python3 -B verify.py
```

验证器按 SCSI 命令标签匹配读扇区、长度和 USB 返回码，拒绝写请求。只有同时观察到卷内读取、BSD 根设备选择和挂载消息，才通过 HFS+ 检查。两份日志分别保留客体串口和 QEMU 跟踪的内部顺序，不跨日志推断精确时间。首次是直接调用模拟器，补录了原有输入摘要。第二次由 run-storage.sh 采集。

**恢复**　模拟器限时结束后，原 Buildroot 可继续使用。只读磁盘为独立普通文件，脚本不写入分区或 U-Boot 环境。板上临时文件将在重启后消失。
