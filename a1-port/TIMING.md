# 双核和四核配置下的 XNU 启动计时

后续双核复测在 84 秒内完成 65 次读取并挂载恢复卷。副核仍未确认中断。QEMU 报告的异常中观察到 ARM 指针认证失败类别，参见 [QEMU 异常分类](https://github.com/qemu/qemu/blob/master/target/arm/syndrome.h)。仅凭此前的未定义指令异常计数，不能归因于普通缺失指令或中断控制器。没有改动认证机制。此项为补充观察，未计入下表。

**在板上改用按指令计时的单线程 QEMU TCG，双核和四核配置都首次完成了 APFS 恢复卷挂载。副核仍没有确认过中断。** 这只证明主核能在这些配置下继续启动。未验证副核可调度、并行性能或 macOS 用户空间。

## 对照结果

原有 Buildroot 6.1.75，板端 QEMU 11.1.4，1792 MiB 虚拟机 RAM，XNU 获得 1 GiB，未改动的 26B131 VMA2 内核。每组使用独立进程和恢复盘只读副本，观察 210 秒宿主时间。部分组的运行时段有重叠，不根据耗时推算吞吐。以下为[脱敏记录](timing.log)中的实测值。

| 虚拟 CPU | 计时方式 | 完成读取 | 读取字节 | IOFindBSDRoot | APFS 挂载 | 副核确认中断 |
|---:|---|---:|---:|---:|---|---:|
| 2 | 默认 | 0 | 0 | 0 | 未见 | 0 |
| 2 | 每条 32 ns | 11 | 38400 | 0 | 未见 | 0 |
| 2 | 每条 4 ns | 65 | 257024 | 1 | 完成 | 0 |
| 4 | 每条 4 ns | 65 | 257024 | 1 | 完成 | 0 |

* 四组均未记录写入、I/O 错误、EL1 返回 EL0 或 SVC。后两组分别在约 45.6 秒、47.2 秒进入 vfs_init_io_attributes。挂载消息无法证明 BSD 根目录生效。单核路径上另外观察到[平台服务等待](WAIT.md)，这里没有验证相同的调用链。
* 两种计数模式同时指定 `sleep=off`。QEMU 通过指令数推进虚拟时钟，休眠时可直接推进到下一个定时器期限。因此本次结果说明对计时和执行调度敏感，不能把差异归因于某个具体超时，也不能把每指令的纳秒数换算成实际 CPU 性能。[QEMU 计时说明](https://www.qemu.org/docs/master/devel/tcg-icount.html)与[启动参数](https://www.qemu.org/docs/master/system/invocation.html)说明了 icount 与多线程 TCG 的限制。
* 四组中的每颗副核都执行过高地址代码，观察到一次 HVC、24 次未定义指令异常和两次数据中止。分类按 [QEMU ARM 异常号](https://github.com/qemu/qemu/blob/master/target/arm/cpu.h) 记录。仅计数，没有转储寄存器、异常地址或指令内容。这些计数不能直接证明某次异常导致了停滞。
* 每颗副核都进入了持续的 WFE 等待。未观察到副核的 PE_cpu_machine_init、受监测的 DAIFClr 或中断确认。两组 4 ns 模式未见副核 PPI 27 拉高，另外两组各见一次。公开 XNU 的 [cpu_machine_init](https://github.com/apple-oss-distributions/xnu/blob/main/osfmk/arm/cpu_common.c) 调用 PE_cpu_machine_init。该源码仅用来说明观察点含义，未假设与这份内核二进制完全一致。
* 分开的自编四核计时器对照在 4 ns 模式下收到 64 次 FIQ 和 6 次核间中断，未见提前触发。早期试用 5 秒宿主时限时，1 ns 和 4 ns 两种模式分别只来得及记录 3 和 14 次 FIQ。将 4 ns 组的窗口扩展至 45 秒才作为完整对照计入。初次短时观察没有作为失败的硬件判据。

## 复现

按 [CORES.md](CORES.md) 准备原版输入、可执行程序、分核计数插件和板端私有目录。授权与设备要求见 [BOOT.md](BOOT.md)。用本次 [run-smp.sh](run-smp.sh) 与 [export-timing.sh](export-timing.sh)。建议逐次运行，每次使用可信主机提供的当次 UTC，格式 YYYY-MM-DDTHH:MM:SS。

```sh
A1_CORE_WATCH=2 A1_SMP_GIC=1 A1_CPU_TIME="$timing" sh run-smp.sh "$count" single "$utc"
```

按顺序使用 `count timing` 参数对 `timers ic2`、`2 wall`、`2 ic5`、`2 ic2` 和 `4 ic2`。每次记录新的 result 目录。脚本对没有挂载的 XNU 组返回非零，必须分别检查时限、挂载和异常信息。原来的单核与多线程用法无需设置 A1_CPU_TIME，原始实验的验收规则仍保留。

```sh
sh export-timing.sh "$timer" "$wall" "$ic5" "$dual" "$quad" > timing-private.log
python3 -B check_timing.py timing-private.log
python3 -B test_timing.py
```

第一条在板端运行，后两条在工作机执行。检查器逐组交叉核对时限、异常、GIC、分核观察、读取和启动阶段。若副核开始接收中断，或启动进度有其他变化，需要重新检查结果。清理由 [SMP.md](SMP.md) 规定的本次结果目录开始，先核实进程退出和 root.img 删除。除 CORES.md 的列表外，还需清理该次的 time-mode 与 exceptions 文件。
