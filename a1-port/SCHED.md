# 根卷挂载后，哪个线程在等待

[后续调用位置复测](ORIGIN.md)在 APFS、HFS+ 和 md0 三条路径中都观察到 AppleARMPE 使用同一把锁先唤醒一个事件、再等待另一个事件。

**三次单核 XNU 启动都观察到根卷初始化线程进入 `IOLockSleep`。在随后的 71.6 至 115.5 秒内，五个受监测唤醒入口均未出现匹配该事件的调用，也未观察到这个线程从该调用返回。** 三条存储路径都完成了预期挂载，仍未见 BSD 根目录生效或 EL0 执行。尚不清楚哪个组件负责唤醒。

## 板端结果

百问网 DshanPi A1、原 Buildroot 6.1.75、板上 QEMU 11.1.4 单核 TCG。使用同一 26B131 VMA2 内核。三次均关闭网络，未直通主机磁盘。前两组来自 [VirtIO 磁盘对照](DISK.md) 的只读配置，第三组来自 [内存盘实验](ROOT.md)。三台虚拟机各自运行，部分时间重叠。下表计时来自各自的插件单调时钟，不能用于比较启动速度。

| [实测记录](sched.log) | APFS / disk1s1 | HFS+ / disk0s1 | APFS / md0s1 |
|---|---:|---:|---:|
| 读盘请求 | 65 | 20 | 内存加载 |
| I/O 属性初始化续执行位置，秒 | 48.484 | 48.988 | 64.370 |
| vnode_get 续执行位置，秒 | 48.488 | 未命中此入口 | 64.375 |
| IOLockSleep 入口，秒 | 48.490 | 49.000 | 64.379 |
| 进入等待后继续观察，秒 | 71.920 | 71.599 | 115.546 |
| 等待期间的唤醒入口调用 / 匹配事件 | 570 / 0 | 572 / 0 | 698 / 0 |
| 根目录字段有效采样 | 4,734 | 4,518 | 1,744 |
| 观测器读取失败 | 0 | 0 | 0 |

[根设备查找](ROOT.md)与 `vfs_init_io_attributes` 使用的线程标记相同。属性初始化的续执行位置在三轮均被同一标记命中。两轮 APFS 随后各执行了两次 `vfs_fsprivate`，一次 `vnode_get` 并回到其续执行位置。HFS+ 则执行了五次 `vfs_fsprivate` 和两次 `vnode_mount`，这段没有观测到 `vnode_get`。

再往后，三轮的受监测入口顺序相同。先是 `IOLockWakeup` 和 `thread_wakeup_prim`，再是 `IOLockSleep`、`lck_mtx_sleep` 和 `assert_wait`。后三者各自接收的事件标记比较相等。前两次调用在等待建立之前，不计入表里的唤醒统计，也未将它们解释成丢失的通知。1,840 是入口命中次数，包装函数可能调用更底层的函数，不能据此统计独立唤醒的线程数。

三轮共 10,996 个有效字段采样，均未见非空 `rootvnode`。从属性初始化的续执行位置起，带有其他标记的中断采样分别为 4,211、4,203、1,243 次。HFS+ 和 md0 各有一次同标记的中断采样，时间分别为 48.997 与 64.371 秒，均早于本轮 `IOLockSleep`。内核仍有其他活动。中断是离散采样，不能按该计数估算线程运行时间。

## 观测边界

* [公开版 XNU 的 current_thread_fast](https://github.com/apple-oss-distributions/xnu/blob/f6217f891ac0bb64f3d375211650a4c1ff8ca1ea/osfmk/arm/cpu_data.h) 使用 TPIDR_EL1 获取当前线程。[观测器](sched_watch.c)只比较这个标记是否相等，不跟随指针。同一线程上下文中也可能执行中断处理程序。
* [IOLocks.cpp](https://github.com/apple-oss-distributions/xnu/blob/f6217f891ac0bb64f3d375211650a4c1ff8ca1ea/iokit/Kernel/IOLocks.cpp) 和 [调度接口声明](https://github.com/apple-oss-distributions/xnu/blob/f6217f891ac0bb64f3d375211650a4c1ff8ca1ea/osfmk/kern/sched_prim.h) 给出了事件参数的位置。插件在等待入口暂存一个不透明标记，在 `IOLockWakeup`、`thread_wakeup_prim`、`thread_wakeup_thread`、`wakeup`、`wakeup_one` 五个入口上进行相等比较。它不读取事件对象内容，不输出寄存器、地址、参数或线程标记，不主动唤醒线程。
* 续执行检查只比较入口时的链接寄存器与随后执行的块起点，并要求线程标记一致。它不能判断返回值。公开源码与实测内核版本不同，未覆盖内联调用、未导出的路径、线程标记复用、超时或其他恢复方式。结果不能证明永久死锁，也不能据此归因到某一驱动。
* [自编 EL1 对照](sched-control.S)在同一虚拟 CPU 上切换两个合成标记。第一组等待有两个匹配的唤醒入口，并回到原标记。第二组的两个唤醒入口均不匹配，另一个标记经过相同续执行位置时被排除。两组合计匹配 2/4，一次同标记返回，一次异标记拒绝。合成标记只用于验证观察逻辑，没有运行第二个操作系统线程。

## 复现与清理

在本目录执行 `python3 -B check_sched.py` 和 `python3 -B test_sched.py` 可离线复核。公开记录中 `entries` 为毫秒、阶段、动作和入口名称。阶段 0 表示查找根设备，1 表示属性初始化期间，2 表示其后。`counters` 的五项依次是同标记阶段 1 次数、同标记阶段 2 次数、其他标记次数、同标记首次及末次时间。查找和属性初始化入口单独见 `stats`。`pending` 为 [名称表](sched_points.py) 从零起算的编号，38 对应 `IOLockSleep`。遇到新启动进展时，严格回归检查会要求重新核对原始记录。

按 [CLOCK.md](CLOCK.md) 将 QEMU API 7 头文件放在 `build/qemu-plugin.h`，使用 SDK 工具链构建。对照只需要 [NETWORK.md](NETWORK.md) 的 `volume/input-qemu`、两项动态库和下列文件，无需 Apple 输入。仅在本板私有 tmpfs 工作目录执行，不能直接将对照加载到物理 CPU。

```sh
make build/sched-control.bin build/sched.so
cp build/sched-control.bin build/sched.so sched.sha run-sched-control.sh "$stage/"
# 板端
bash run-sched-control.sh
```

XNU 实测另需具备使用授权的原有本地输入，适用范围见 [BOOT.md](BOOT.md)。沿用 [DISK.md](DISK.md) 的启动材料和 [ROOT.md](ROOT.md) 的 md0 配置，在私有工作机生成一次本地索引。该文件与输入保持私有，勿提交仓库。

```sh
python3 -B sched_points.py inputs/KernelCache.raw "$stage/sched.map"
cp run-root.sh run-disk.sh "$stage/"
(cd "$stage" && sha256sum -c sched.sha)
```

在板上复核工作目录，分别用可信工作机提供的当次 UTC（YYYY-MM-DDTHH:MM:SS）执行以下命令。可以逐轮运行。脚本无须改动启动项或写入 eMMC。

```sh
unset A1_FLOW
A1_SCHED=1 bash run-disk.sh apfs ro "$utc"
A1_SCHED=1 bash run-disk.sh hfs ro "$utc"
A1_SCHED=1 sh run-root.sh md "$utc"
```

每轮结束后按脚本打印的目录取回证据。将自编对照的 `sched` 放入私有目录 `control`。两次只读盘的 `sched api io qmp report counts` 分别放入 `apfs`、`hfs`。内存盘的 `pci.api.sched pci.api counts integrity runtime.sha status profile guest.serial` 放入 `md`。在工作机执行 `python3 -B check_sched.py --collect "$evidence"`，只保留检查过的汇总数据作为公开记录。使用 `--build build --inputs inputs` 时另核对控制镜像和符号映射摘要，若本地构建了 `sched.so`，也核对其摘要。

正常退出时脚本移除本轮临时磁盘。异常中断后先确认本次进程结束，再按 [DISK.md](DISK.md) 处理对应的副本。原始串口、QMP 和 `sched.map` 只在私有目录使用。
