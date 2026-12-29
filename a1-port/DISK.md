# DshanPi A1 虚拟根盘权限与 eMMC 写入实测

**只放开虚拟盘的写权限，未让 XNU 进入用户态。** 板上独立运行的自编 AArch64 程序通过同一种 VMApple 虚拟磁盘向 eMMC 临时文件写入了 8 KiB，刷新后在新进程中完整读回。两组实验的客体软件和后端存储不同。

## XNU 的四次启动

在原 Buildroot 6.1.75 上运行板载 QEMU 11.1.4，单核 TCG、1792 MiB、无网络。内核为 26B131 VMA2 的 Darwin 27.2.0。每次启动前在 tmpfs 创建全新的独立副本，原文件不交给虚拟机写入。APFS 是 GPT 上的恢复卷，整盘 375,390,208 字节。HFS+ 为 32 MiB 测试盘，空卷用于对照。每种文件系统内部只改变后端的只读与读写设置。

| 根卷与后端 | 运行时长，秒 | 读请求 | 累计读取字节 | 写入 / 刷新次数 | 首见 rootvp，秒 | 进入 I/O 属性初始化，秒 | 有效采样 |
|---|---:|---:|---:|---:|---:|---:|---:|
| APFS 只读 | 120.020 | 65 | 257,024 | 0 / 0 | 46.039 | 46.410 | 4,808 |
| APFS 可写 | 120.018 | 65 | 257,024 | 0 / 0 | 46.677 | 47.085 | 4,794 |
| HFS+ 只读 | 120.035 | 20 | 65,024 | 0 / 0 | 44.904 | 45.249 | 4,727 |
| HFS+ 可写 | 120.017 | 20 | 65,024 | 0 / 0 | 45.567 | 45.746 | 4,679 |

四次均出现预期挂载日志，分别对应 `disk1s1 ramdisk` 和 `disk0s1 A1EMPTY`。每一对的有序读请求记录（起始扇区、扇区数）摘要一致。没有读写错误或合并请求。副本退出时摘要不变，原始文件复核通过。QMP 的 RESUME 到 STOP 给出运行时长，其他时间取自采样插件，受模拟和板端调度影响。

* 通过进程文件描述符、inode、QMP 的只读标志与客体协商结果交叉检查。仅只读组提供且接受 `VIRTIO_BLK_F_RO`，四次均接受 `VIRTIO_BLK_F_FLUSH`。块设备权限不代表文件系统实际采用的挂载模式。参见 [VirtIO 1.2 第 5.2 节](https://docs.oasis-open.org/virtio/virtio/v1.2/virtio-v1.2.html)。
* 启动前检查后端各计数为零，暂停后用顶层块设备统计核对读写跟踪。统计口径见 [QEMU query-blockstats](https://www.qemu.org/docs/master/interop/qemu-qmp-ref.html#command-query-blockstats)。初测发现进程文件上限只有 32,768,000 字节，低于盘长，已排除初测。表中四轮均重新运行，实测上限 536,870,912 字节。
* 19,008 个有效采样中观察到根块设备节点 `rootvp`，没有观察到非空根目录节点 `rootvnode`。异常跟踪未见 EL1 返回 EL0 或来自 EL0 的系统调用，串口没有观察到 panic。采样不保证覆盖短暂状态。结果只说明本配置在约 120 秒内未因放开写权限而继续启动。根目录与首个进程的关系见 [ROOT.md](ROOT.md)，恢复卷内容与缺失项见 [USERSPACE.md](USERSPACE.md)。

## 另一组实验验证 eMMC 写入

[test-write.sh](test-write.sh) 仅在本板 `/userdata` 的 ext4 分区上创建私有临时目录和一个新稀疏文件。核对挂载点、设备号 179:8、分区、文件类型、inode、实际打开权限及 O_DIRECT。虚拟机只接触该文件，无宿主块设备直通。逻辑容量与上面的 APFS 整盘相同，内容由测试程序独立生成，无文件系统和 Apple 数据。

[自编程序](block-test.c)在 128 MiB 虚拟机上检查 PCI 能力、容量和协商结果。它使用 8 项分离队列、轮询和 4 KiB 数据块，第一步检查首尾两页。以下三行各对应一个独立进程。

| 阶段 | 读 / 写 / 刷新次数 | 观察结果 |
|---|---:|---|
| 故意缺少尾标记，可写 | 2 / 0 / 0 | 校验失败即停，整盘摘要不变 |
| 宿主补齐标记，可写 | 8 / 2 / 1 | 先确认目标为空，再写、刷新、读回并复核首尾。共完成 11 个请求，队列跨过末项 |
| 新进程只读重开 | 6 / 0 / 0 | 两个数据块共 8,192 字节和两端标记全部正确 |

按每扇区 512 字节计算，两处写入从 LBA 2048 和 733168 开始，各写 8 个扇区。末端标记位于 LBA 733176。每轮退出后宿主还执行文件同步并计算整盘 SHA-256。[复核程序](check_disk.py)在工作机上独立重建各阶段的预期字节流，与三轮摘要、队列跟踪和块统计对照。临时文件和目录已删除。此测试未验证断电持久性、原生 eMMC 驱动或 XNU 写文件。

## 复现与恢复

只复核已公开的[统计记录](disk.log)时，无需板子和系统素材。在本目录执行以下命令。

```sh
python3 -B check_disk.py
python3 -B test_disk.py
```

实机实验使用独立、属主为 root、权限 0700 的 tmpfs 工作目录。按 [NETWORK.md](NETWORK.md) 构建 `volume/input-qemu`，准备 [witness.sha](witness.sha) 中指定的两项运行库。按本项目 [构建说明](README.md) 执行 `make build/block-test.bin`。把产物放到板端工作目录顶层，与 `witness.sha` 和 `test-write.sh` 一起使用。这个程序仅适用于脚本创建的虚拟机，不能直接在物理板上跳转执行。

```sh
sha256sum -c witness.sha
bash test-write.sh
```

XNU 对照另外需要有权使用的本地输入，限制见 [BOOT.md](BOOT.md)。使用 [VOLUME.md](VOLUME.md) 的 GPT 片段、恢复卷和 MSI 启动文件，[STORAGE.md](STORAGE.md) 的 HFS+ 空盘及 [ROOT.md](ROOT.md) 的 `root.so`。在私有工作目录执行 `python3 -B check_disk.py --hfs-args hfs-msi.args`。按 [disk.sha](disk.sha) 布置文件，把 `run-disk.sh` 和清单放在板端工作目录顶层。每组单独运行，使用可信工作机当次提供的 UTC 时间，格式为 `YYYY-MM-DDTHH:MM:SS`。

```sh
sha256sum -c disk.sha
bash run-disk.sh apfs ro "$utc"
bash run-disk.sh apfs rw "$utc"
bash run-disk.sh hfs ro "$utc"
bash run-disk.sh hfs rw "$utc"
```

脚本逐次打印新的结果目录。将四轮的 `report counts io api qmp` 分别存入私有证据目录的 `apfs_ro apfs_rw hfs_ro hfs_rw`。另存 `witness/report` 及 `witness/{guard,rw,ro}` 各自的 `qmp` 和 `io`。在工作机运行 `python3 -B check_disk.py --collect "$evidence"`。采集器按本次观测严格检查，行为变化时需要重新评估。不要公开原始串口、路径或 QMP 文件。

脚本不改启动项。正常退出会删除临时盘。若意外中断，先确认本次进程已退出，再核实本次目录和文件归属，仅清理对应的 `copy.raw` 或 `probe.raw` 及其空目录。勿按通配符批量删除。
