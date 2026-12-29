# 双核 XNU 进入副核后的等待与定时器对照

后续的[虚拟时钟对照](TIMING.md)改变了主核的启动进度。按指令计时时，两核和四核配置都能挂载恢复卷，但仍未观察到副核确认中断。下文记录默认虚拟时钟下的行为。

板上 QEMU 能启动副核并向每个核交付定时器中断。自编程序和 XNU 的进度不同。**两次双核 XNU 都进入了副核的高地址执行阶段，随后反复执行 WFE，没有在本轮窗口内开始读盘。** [初次多核测试](SMP.md)中的单核自动启动配置保持不变。本次全部运行位于板端 tmpfs，未设置启动项，未修改 Apple 镜像或策略。

## 校准观测器

[smp-probe.S](smp-probe.S) 的独立定时器模式使用四个虚拟处理器。每个核交替写入虚拟与物理计时器的绝对截止值各 8 次，间隔为 62,500 个计数周期。GICv3 将两个 PPI 作为 Group 0 FIQ 交付。处理器核对中断号、重新读取对应计数器、检查是否提前交付、停止计时器并结束中断。之后再用 Group 1 IRQ 完成 6 次核间通信。两种计时器均由 QEMU 模拟。这里验证的是中断能否传递和是否早于设定值，不代表时延上限或实物定时器精度。

首版在单线程 TCG 下忙等，5 秒时限到达时副核 3 还未完成计时。最终对照程序在等待时加入 YIELD。所有下表记录均使用同一版对照程序。三轮都收到 64 次 FIQ，逐核确认 8 次 PPI 27 与 8 次 PPI 30，同时收到了 6 次 IRQ。

| 虚拟机与执行模式 | 写入虚拟截止值次数，依次为 CPU 0 至 3 | 对应中断输入次数 |
|---|---|---|
| 原 input-qemu，单线程 | 32、0、0、0 | 8、8、8、8 |
| 独立 index-qemu，单线程 | 8、8、8、8 | 8、8、8、8 |
| 独立 index-qemu，多线程 | 8、8、8、8 | 8、8、8、8 |

原始构建的插件将部分共享代码的事件记到了翻译时的核上。实测版本为 QEMU 11.1.4。本地代码与公开 [QEMU 11.1.0 的 gen_cpu_index](https://github.com/qemu/qemu/blob/v11.1.0/accel/tcg/plugin-gen.c#L93-L108) 相同，在 CF_PARALLEL 未置位时可将回调核编号生成为常量。单线程轮流执行多个虚拟核时，翻译块可以跨核复用，插件的核编号与运行时 GIC 的编号就可能不同。该对照说明不能用原始单线程插件的分核统计判断运行位置。上次 [SMP.md](SMP.md) 的分核数据直接取自异常与 GIC 跟踪，不使用这类插件回调。

[构建脚本](build-core-index.sh)仅在单独的系统模拟器构建中沿用 QEMU 已有的动态索引加载，保留用户态模拟器的逻辑。脚本退出时恢复源文件，以独立文件名保存可执行程序。原 input-qemu 摘要不变。该调整用于测量，不能解决客体启动停滞。

## 实机结果

| 客体配置 | 首次副核高地址执行 | 副核 WFE 次数 | 副核 WFE 采样区间 | 主核中断确认 | 磁盘读取 |
|---|---:|---:|---|---:|---:|
| 单核 single | 无副核 | 无副核 | 无副核 | 6,683 | 65 |
| 双核 single | 39.306 s | 254,718,542 | 40.370 至 134.961 s | 837 | 0 |
| 双核 multi | 39.662 s | 320,947,816 | 39.868 至 134.977 s | 630 | 0 |

单核在第 44.628 秒执行到 IOFindBSDRoot 入口，在第 48.243 秒执行到 vfs_init_io_attributes 入口，并报告 disk1s1 挂载完成。两轮双核均在主核记录到两次 ml_processor_register 和一次 PE_cpu_machine_init 入口，没有观察到 IOFindBSDRoot。三轮 EL1 返回 EL0 均为零。

双核两次均在 CPU 1 记录到 45 个低地址翻译块、向 TTBR1_EL1 和 VBAR_EL1 各写入两次的指令、一次 SCTLR_EL1 写指令，随后都有高地址执行记录。每轮 GIC 分核记录也各有一次 WAKER 写入、一次使能寄存器写入、一次组使能和一次优先级屏蔽寄存器写入。这排除了副核从未运行、再分发器完全没有收到配置写入两种解释。这里只统计访问，不判断寄存器值正确。

CPU 1 两次均观察到虚拟计时器的 PPI 27 输入拉高一次，未记录到 IRQ、FIQ 或 GIC 确认。没有观察到副核执行受监测的 DAIFClr 或进入 PE_cpu_machine_init。两次都有跨度超过 94 秒的 WFE 采样。观测还不足以判定副核停止的原因，不能据此调整中断屏蔽或断定某个驱动有问题。

[六组记录](cores.log)的前三组为定时器对照，后三组为单核及双核 XNU。各 XNU 组限时 135 秒，运行有重叠。副核 HVC、GIC 配置、定时器输入、FIQ 和 API 入口分别计数。部分窗口的中断输入线已拉高，不能据此断言相应的异常一定可交付。

[只读观测器](core_watch.c)记录低地址和高地址的翻译块执行次数、固定指令类别、17 个公开接口的入口和虚拟 CPU 空闲事件。它不采集寄存器值、内存内容或调用参数。指令回调在执行之前触发，单条记录不能证明执行成功。每条 A1CORE 事件依次为处理器编号、事件、次数、首次和最近采样的毫秒数。低地址及高地址只在首次命中时记时。其余高频事件在 64 次之后每隔 1024 次更新时间，最后采样为时间下界。unmask 专指包含 I 或 F 位的 DAIFClr 立即数指令，不覆盖通过异常返回等其他方式改变屏蔽状态。入口计数也无法排除内联或版本差异。

可参照 Apple 公开版 [PE_cpu_machine_init](https://github.com/apple-oss-distributions/xnu/blob/f6217f891ac0bb64f3d375211650a4c1ff8ca1ea/iokit/Kernel/IOCPU.cpp#L146-L167) 与 [ARM64 的 WFE 使用示例](https://github.com/apple-oss-distributions/xnu/blob/f6217f891ac0bb64f3d375211650a4c1ff8ca1ea/osfmk/arm64/cpu.c#L426-L455)。WFE 是等待事件指令，多条路径都可能使用。只凭计数无法定位具体源码行、判断哪个线程在等什么，或证明死锁。实测的 Darwin 27.2.0 和这份公开版并非同一构建。

## 复核

无需系统素材即可执行 `python3 -B check_cores.py` 和 `python3 -B test_cores.py`。复现实机测试须遵守 [BOOT.md](BOOT.md) 的输入和授权说明。使用 [NETWORK.md](NETWORK.md) 的 input-qemu 版本及 [CLOCK.md](CLOCK.md) 的 QEMU 插件头文件，SDK 上在私有构建目录中运行以下命令。input_build 指已生成 input-qemu 的工作树，运行期间不要并行构建同一工作树。

```sh
make smp
python3 -B core_points.py inputs/KernelCache.raw build/core_labels.h
make build/core-watch.so
sh build-core-index.sh "$input_build"
```

保持 [SMP.md](SMP.md) 的板上目录布局。将 index-qemu、core-watch.so、run-smp.sh、export-cores.sh 和 timers.sha 放在测试目录根部，smp-timers.bin 放到 smp 子目录。可执行程序与清单须通过摘要检查。单独运行定时器对照不读取客体内核或恢复盘。使用下列命令逐个测试。utc 取工作机当前 UTC，格式为 YYYY-MM-DDTHH:MM:SS。

```sh
A1_CORE_WATCH="$index" A1_SMP_GIC=1 sh run-smp.sh "$cores" "$tcg" "$utc"
```

依次使用参数组 `1 timers single`、`2 timers single`、`2 timers multi`、`2 1 single`、`2 2 single`、`2 2 multi`。index=1 保留原始计数问题作为负对照。index=2 使用校准后的模拟器。双核 XNU 组因没有挂载恢复盘返回非零。按顺序将六个 result 目录交给 `sh export-cores.sh`，在本地用 `python3 -B check_cores.py --collect "$summary"` 复核输出。若新版本推进了启动阶段，请复核新结果并更新回归条件。仅保留过滤后的统计，原始串口、符号表、运行时和系统材料不随包分发。清理时沿用 SMP.md 中的限定文件列表，另外逐项清理 cores 和 watch。
