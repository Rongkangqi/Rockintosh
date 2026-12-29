# XNU 内存容量和 4 GiB 以上的物理地址

在 DshanPi A1 的 Buildroot 上分别启动三个 QEMU 进程，比较来宾看到的容量和实际使用的地址。**XNU 可识别 4 GiB 内存。把 1 GiB 的主内存区域整体放到 4 GiB 地址以上时，XNU 仍能使用虚拟块设备并挂载 APFS。** 三组仍然没有进入用户空间。

## 控制变量

* 相同的板上 QEMU 11.1.4 TCG 单核、4672 MiB 虚拟机 RAM、低地址 GICv3 和 PCI 窗口。固定 26B131 VMA2 内核与只读恢复卷，内核文件内容不变。没有向虚拟机传入物理磁盘。
* [参数生成器](highmem.py)只接受原始 MSI 设备树的固定摘要。扩容组同时修改树中的 dram-size、memory/reg 长度及 boot_args 中的两处长度。上移组保持原来的长度，将内存基址和首个可用地址增加 3 GiB。三组不改变内核虚拟地址与启动命令行。
* 上移组使用单独构建的 [QEMU 引导程序](virt.S)，将内核映像、入口、设备树和参数的物理地址同步增加 3 GiB。EL2 程序、栈、串口和帧缓冲仍在低地址。地址只适用于虚拟机，不可作为 RK3576 原生跳转目标。
* [板上统计工具](residency.c)以只读方式打开本次进程已封闭大小的 RAM memfd，在无读写权限的映射上用 mincore 统计驻留的 4 KiB 宿主页。不读取内存内容。每次只在加载后运行前、暂停后各采样一次。启动日志中由 XNU 统计的页大小为 16 KiB，不能与宿主页数直接相加。

## 实测

| 项目 | 对照组 | 扩容组 | 上移组 |
|---|---:|---:|---:|
| XNU 主内存基址 | `0x62f04000` | `0x62f04000` | `0x122f04000` |
| XNU 可用总量 | 1 GiB | 4 GiB | 1 GiB |
| 空闲页与常驻页 | 59837 + 5699 | 255674 + 6470 | 59837 + 5699 |
| 4 GiB 以上宿主驻留页，启动前 → 暂停后 | 0 → 0 | 0 → 0 | 19982 → 25216 |
| VirtIO 磁盘描述符表 | `0x6976c000` | `0x6a528000` | `0x129400000` |
| 读请求完成数 | 65 | 65 | 65 |
| 根目录状态采样 | 5255 | 5305 | 4964 |
| EL1 返回 EL0 | 0 | 0 | 0 |

扩容组识别了更多可用页，但两次驻留采样中，原 1 GiB 区间以上均为零。这个结果不能证明每个可用页都能承受负载。上移组从一开始就把内核文件加载在高地址，因此还要核对启动后新增的驻留页与队列地址。

[原始计数的脱敏汇总](highmem.log)包括 QMP 返回的设备状态及队列位置。三个虚拟机都只使用一个队列，描述符表、可用环和已用环分别位于三张连续的 4 KiB 页。磁盘读取序列与[早期磁盘对照](DISK.md)完全一致。每轮读取 257024 字节，未见写入、I/O 错误或未完成请求。每轮都看到了根设备和文件系统初始化调用，未见 rootvnode 生效或 EL0 执行。结论限于该虚拟设备，不涵盖 RK3576 硬件 DMA、IOMMU、多个 CPU 或原生 XNU。

## 复现和清理

先阅读 [启动软件及授权条件](BOOT.md)。按 [磁盘实测](DISK.md) 准备 `disk.sha` 所列的配套输入与运行库。另在 SDK 中执行以下命令。`stage` 为私有目录，生成器只创建新文件。

```sh
make build/upper.bin build/residency.elf
python3 -B highmem.py "$stage/volume/msi.adt" "$stage"
cp build/upper.bin build/residency.elf high.sha upper.sha run-disk.sh "$stage/"
(cd "$stage" && sha256sum -c high.sha && sha256sum -c upper.sha)
```

将配套目录部署到 A1 的私有 tmpfs。属主为 root，目录权限 0700，统计程序需要可执行权限。脚本要求宿主 MemAvailable 大于 6 GiB，tmpfs 剩余空间大于 1 GiB。只运行一组，待清理完毕后再启动下一组。每次从可信工作机更新 UTC，格式 YYYY-MM-DDTHH:MM:SS。

```sh
A1_DRAM=1g bash run-disk.sh apfs ro "$utc"
A1_DRAM=4g bash run-disk.sh apfs ro "$utc"
A1_DRAM=upper bash run-disk.sh apfs ro "$utc"
```

这三个可选模式只接受 APFS 只读实验，不启用网络、交互窗口或其他跟踪组合。为创建 4672 MiB 的匿名内存文件，文件大小上限改为 5 GiB。未指定 A1_DRAM 时仍用原有的 512 MiB 文件上限和原始启动布局。退出后由内核释放 memfd，脚本删除临时盘。若异常中止，按 [DISK.md](DISK.md) 核实本次进程及副本后清理。没有新增系统启动项。

从每组结果目录取回 `api counts io pages profile qmp queries report bootstrap` 到各自的私有目录。不要公开串口或原始 QMP。检查器仅对本次版本和观测值进行验收，变化需单独判断。

```sh
python3 -B check_highmem.py --collect "$low" "$large" "$upper"
python3 -B check_highmem.py --build build --inputs "$inputs"
python3 -B test_highmem.py
```

第一条解析本次采集。第二条检查仓库记录与可选的本地构建和设备树。无私有输入时运行 `python3 -B check_highmem.py` 即可检查已保存记录。
