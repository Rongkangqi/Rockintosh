# 根目录建立前的 AppleARMPE 平台调用

后续[跨线程观察](WAIT.md)找到与该唤醒相符的更早睡眠，恢复的平台线程进入 IOAESAccelerator 服务等待。

**三轮中，根卷初始化线程在准备匹配 IOPlatformExpert 后，都进入了 AppleARMPE 的平台调用，随后在 AppleARMPE 的同一段代码中先唤醒一个事件，再等待另一个事件。** 之前的一次唤醒使用相同的锁，传递的事件标记不同。未观察到等待对应的唤醒、从这次睡眠返回、根目录生效或 EL0 执行。

## 三种存储路径

DshanPi A1 运行原有 Buildroot 6.1.75，板端 QEMU 11.1.4 单核 TCG。三轮使用相同、未修改的 26B131 VMA2 内核。两个只读虚拟盘各自使用 tmpfs 副本，第三轮直接加载 APFS 恢复内存盘。三个虚拟机的部分运行时间重叠，时间只用于同一轮内的顺序核对。

| [实测记录](origin.log) | APFS / disk1s1 | 空白 HFS+ / disk0s1 | APFS / md0s1 |
|---|---:|---:|---:|
| 首先观察到的文件系统 | APFS | HFS+ | APFS |
| 准备 IOPlatformExpert 匹配，秒 | 51.637 | 49.297 | 64.799 |
| 进入平台方法，秒 | 51.638 | 49.298 | 64.800 |
| IOLockSleep，秒 | 51.639 | 49.299 | 64.801 |
| 等待后到最后一次根目录采样，秒 | 64.470 | 69.741 | 115.005 |
| 此后受监测的唤醒入口调用数 | 540 | 569 | 693 |
| 匹配等待事件的调用 / 睡眠返回 | 0 / 0 | 0 / 0 | 0 / 0 |
| 客体写盘 / 观察器读取失败 | 0 / 0 | 0 / 0 | 0 / 0 |

同一标记的执行顺序如下。

1. [根设备线程](SCHED.md)从 `vfs_init_io_attributes` 返回。APFS 中出现两次 `vfs_fsprivate` 和一次 `vnode_get`，后者有返回记录。空白 HFS+ 中出现五次 `vfs_fsprivate` 和两次 `vnode_mount`。对应的调用位置分别属于 APFS 和 HFS+ 的代码区。
2. `IOService::serviceMatching` 的类名参数与本地静态字符串 `IOPlatformExpert` 的位置相等。紧接着的 `AppleARMPE::callPlatformFunction` 与该匹配调用的返回位置属于同一个内核函数区间。这个阶段未看到观察范围内的四个 UTC 读写入口。
3. `IOLockWakeup`、`thread_wakeup_prim`、`IOLockSleep` 和 `lck_mtx_sleep` 的返回位置属于 AppleARMPlatform 内同一 AppleARMPE 方法区间。最后观测到 `assert_wait`。在这次睡眠之前，`IOLockWakeup` 和 `thread_wakeup_prim` 传递相同的事件标记。该标记与随后睡眠使用的不同。对应锁标记相同。睡眠之后，五个受监测的唤醒入口没有一次传入匹配的事件标记。

Apple 的 [IOService 接口说明](https://github.com/apple-oss-distributions/xnu/blob/f6217f891ac0bb64f3d375211650a4c1ff8ca1ea/iokit/IOKit/IOService.h)将 `serviceMatching` 定义为构造匹配字典，将 `callPlatformFunction` 定义为调用指定的平台功能。匹配记录本身不能证明服务查询成功。这里没有读取具体功能名、参数内容、对象或返回值，不能据此判断是哪个内部操作在等待。[IOLocks 实现](https://github.com/apple-oss-distributions/xnu/blob/f6217f891ac0bb64f3d375211650a4c1ff8ca1ea/iokit/Kernel/IOLocks.cpp)中唤醒和睡眠会将事件标记继续传给底层例程。公开版本与实测版本可能不同。

## 观测方法及限制

[本地生成器](origin_points.py)从已核对摘要的输入读取 Mach-O 文件集、函数起点、段范围和导出符号。覆盖 216 个映像的代码段，针对内核、平台和存储相关的八个映像另建 28,775 个函数区间。另存 19 个已知名称对应的 87 个静态字符串位置。原始位置和映射表只留在私有工作区。

[观察器](origin.h)复用 64 个[线程观测入口](sched_points.py)，另检查 20 个公开符号。新增入口只记录 I/O 属性初始化返回后、睡眠前的同标记执行。对服务名只做静态位置相等比较，不从客体内存读取字符串。返回位置根据链接寄存器指向的续执行位置之前一条指令归类，不读取该指令。它可能跨越尾调用，不能还原完整调用栈。每次启动单独分配区间组号，跨轮的相同组号没有身份含义。

`calls` 每行依次为相对毫秒、入口、返回位置的分类、本轮组号、映像序号和匹配到的服务名。映像 1 为内核，8 为 AppleARMPlatform，112 为 HFS+，202 为 APFS。组号 0 表示未识别。`tests` 的六列分别为此前同标记的 IOLockWakeup 次数、最近一次该调用后捕获的底层唤醒次数、两次唤醒的事件是否相同、唤醒与等待是否使用同一把锁、二者事件是否相同、等待事件是否恰好等于锁标记。`totals` 记录调用、区间组、比较、睡眠期间 IOLockWakeup 和其中锁相同的次数。

[自编 EL1 对照](sched-control.S)中的第一组使用相同锁和事件，第二组两者均不同。观察器正确区分两组并记录一次同标记返回和一次异标记排除。仅测试了观察器判定，不据此推定任何 Apple 服务可用。之前用于校准的短表试验未纳入上表，其中一次在 `assert_wait` 后同毫秒额外命中一次 `thread_wakeup_prim`，事件仍不匹配。

目前可以把三种存储路径的共同等待位置缩小到平台驱动。没有修改平台调用、唤醒事件或启动安全设置。当前镜像仍是[恢复卷](USERSPACE.md)，不具备完整桌面所需的系统文件。

## 如何复测

沿用 [启动前提及授权说明](BOOT.md)、[根盘实验](DISK.md)和[线程实验](SCHED.md)。自编对照只需 API 7 插件开发环境、板上 QEMU 及两项动态库，不需要 Apple 文件。新版本与原线程实验分开构建，普通构建的 `sched.so` 和 `sched-control.bin` 摘要保持不变。

```sh
make build/origin-control.bin build/origin.so
cp build/origin-control.bin build/origin.so origin.sha run-sched-control.sh "$stage/"
```

将文件放在板端已有的 0700 私有 tmpfs 工作目录。从该目录运行 `A1_SCHED=origin bash run-sched-control.sh`。它仅用 QEMU 的 virt 机器加载自编对照。不得将这个程序直接写入开发板的引导介质。

三次完整内核实验另需已有的私有明文输入和 [内存盘配置](ROOT.md)。在工作机从同一个固定摘要的内核生成本地映射。生成器使用排他创建，已有 `sched.map` 可以继续使用。不要公开二进制映射或原始日志。

```sh
python3 -B origin_points.py inputs/KernelCache.raw "$stage/origin.map"
cp run-disk.sh run-root.sh "$stage/"
(cd "$stage" && sha256sum -c origin.sha)
```

在板端私有目录执行以下各轮，utc 使用工作机当次 UTC，格式 YYYY-MM-DDTHH:MM:SS。仅访问只读临时盘或内存，本轮未安装引导项。

```sh
unset A1_FLOW A1_PANEL A1_PANEL_RX
A1_SCHED=origin bash run-disk.sh apfs ro "$utc"
A1_SCHED=origin bash run-disk.sh hfs ro "$utc"
A1_SCHED=origin sh run-root.sh md "$utc"
```

从各自的结果目录取回 [线程实验](SCHED.md) 指定的文件。额外在 control 中取回 `origin`，apfs、hfs 各取回 `api.origin`，md 取回 `pci.api.origin`。在工作机运行 `python3 -B check_origin.py --collect "$evidence"`，只发布通过检查的摘要。按各实验的说明确认进程已退出，临时副本已清理。离线检查可以直接执行 `python3 -B check_origin.py` 和 `python3 -B test_origin.py`。
