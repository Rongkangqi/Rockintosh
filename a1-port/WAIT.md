# 根卷线程、平台等待与 USB 声卡

**两次 APFS 启动中，根卷线程唤醒另一条平台线程后进入睡眠。那条线程恢复后等待 IOAESAccelerator 发布，未观测到服务等待返回。** 接入或移除虚拟 USB 声卡都出现相同顺序。根目录仍未生效，未进入 EL0。这个结果定位了当前配置下的一项实际等待，不能说明解决这一项就能进入桌面。

## 两条线程的时间关系

DshanPi A1 的原有 Buildroot 6.1.75 运行发行版 QEMU 11.1.4。两个独立进程各用一个模拟 CPU 和 2,304 MiB 内存，均加载相同的 26B131 VMA2 内核和 APFS 恢复内存盘，限时 180 秒。两个进程的部分运行时间重叠，时间只用于判断同一轮内的先后顺序。两组 xHCI 端口配置相同，不接外部网络或物理声卡。

| [实测记录](wait.log)，单位为秒 | 保留端口 | 接入虚拟声卡 |
|---|---:|---:|
| 平台线程先前进入 IOLockSleep | 60.910 | 61.804 |
| 根卷线程调用 IOLockWakeup | 68.023 | 70.143 |
| 根卷线程等待另一事件 | 68.024 | 70.144 |
| 先前的平台线程回到睡眠调用后的执行位置 | 68.037 | 70.154 |
| 进入服务匹配等待 | 68.050 | 70.166 |
| 最后一次根目录采样 | 177.654 | 179.775 |

两轮在平台调用之前还各记录到一次额外的内核唤醒。仅端口组在第一次 vfs_fsprivate 之前调用 thread_wakeup_thread，声卡组在两次 vfs_fsprivate 之间调用 thread_wakeup_prim。记录保留了这些差异，没有将它们计入后面的平台唤醒。旧实验仍按当时的调用顺序验证。

根卷线程进入睡眠后，五个受监测的唤醒入口在两组中分别命中 654 和 665 次，都没有使用该线程正在等待的事件标记。独立观察器分别取得 1,942 和 2,057 个有效样本，读取失败均为 0，未见 rootvnode 生效。

* [原有观察器](ORIGIN.md)确认启动线程从 IOFindBSDRoot 到 vfs_init_io_attributes 使用相同线程标记，属性初始化后经 IOPlatformExpert 匹配进入 AppleARMPE 平台方法。
* [新增观察器](wait_trace.h)在该线程首次发出唤醒之前，分别记下 13 和 21 次相关锁调用。在两组中各找到一次锁和事件都相同的更早睡眠，没有发现中间的同锁同事件唤醒。之前睡眠的返回位置属于 AppleARMPlatform。随后在同一条平台线程上观测到这个返回位置。原理见 Apple 的 [IOLocks.cpp](https://github.com/apple-oss-distributions/xnu/blob/main/iokit/Kernel/IOLocks.cpp#L78-L103)。
* 平台线程的 serviceMatching 使用与已知类名相符的静态标签，返回的字典标记和紧随其后的 waitForMatchingService 参数相同。两次调用的返回位置都属于 AppleVirtualPlatform。超时参数符合 [IOService.h](https://github.com/apple-oss-distributions/xnu/blob/main/iokit/IOKit/IOService.h#L859-L866) 的无限等待定义。之后都观察到 lck_mtx_sleep 和 assert_wait。公开源码用于解释 API，与实测内核版本可能存在差异。
* 这些观测把[早先的服务等待](CLOCK.md)和根卷线程关联起来。这里只做只读的启动兼容性判断，没有添加服务实现、提供硬件身份材料、改动内核或改变安全策略。原有带额外设备的试验曾触发身份保护退出，本轮未重试那个配置。现有设备和恢复盘仍不足以证明可以启动完整系统。

## USB 声卡产生的查找

只有声卡组观察到两次 vnode_lookup。它们的线程标记相同，与 IOFindBSDRoot 的线程标记不同。两次返回位置都属于 AppleUSBAudio，观测到的结果都符合 ENOENT。Apple 的 [vnode.h](https://github.com/apple-oss-distributions/xnu/blob/main/bsd/sys/vnode.h) 将返回值定义为错误码，[errno.h](https://github.com/apple-oss-distributions/xnu/blob/main/bsd/sys/errno.h#L88) 将该码定义为未找到文件或目录。没有采集路径，也不能据此判断缺的是哪个文件。独立的[音频检查](SOUND.md)仍只发现 USB 配置，未见等时数据包。

## 证据范围

只比对线程、锁、事件、字典和续执行位置的临时标记，不从指针读取对象。使用[本地映射](origin_points.py)判断返回位置所属映像。尾调用和线程标记复用都可能影响归属。只跟踪一次调用链和列出的公开函数。未观测到返回的结论只覆盖本次窗口。自编 EL1 对照验证两种查找结果、跨线程恢复、匹配字典与服务返回。真实启动另外由[根目录观察器](ROOT.md)检查挂载、节点和执行级别。首轮预试只核对至平台线程恢复及进入服务等待，表中使用加入字典比对后重新启动的两轮。

## 复现与清理

在 a1-port 目录内运行 `python3 -B check_wait.py` 和 `python3 -B test_wait.py` 可离线核对记录。使用 Ubuntu SDK 及[原平台实验](ORIGIN.md)相同的插件 API 7 头、私有 tmpfs 工作目录、运行时依赖和原始输入。工作机先生成已有的 sched.map 和 origin.map，已核对的一致副本可以复用。只运行对照时无需这两份映射和 Apple 输入。

```sh
make build/wait-control.bin build/wait.so
cp build/wait-control.bin build/wait.so wait.sha run-root.sh run-sched-control.sh "$stage/"
```

写入板端已核对的私有临时目录后，先执行自编对照。真实启动需要 [ROOT.md](ROOT.md) 的内存盘环境。每次启动前都将 utc 设为当时的工作机 UTC。不要在裸机引导器中运行对照程序。

```sh
A1_SCHED=wait bash run-sched-control.sh
unset A1_FLOW
A1_SCHED=wait A1_SOUND=ports sh run-root.sh md "$utc"
A1_SCHED=wait A1_SOUND=1 sh run-root.sh md "$utc"
```

三个结果目录在工作机依次命名为 control、ports、md。对照需保留 sched、origin 和 wait。两个内核结果需保留 profile、status、runtime.sha、integrity、guest.serial、counts、sound-mode、pci.api、pci.api.origin、pci.api.sched、pci.api.wait。声卡组另需 usb.pcap 和 stream.wav。用 `python3 -B check_wait.py --collect "$evidence"` 汇总。只发布通过检查的汇总，不发布原始记录、映射、插件二进制或系统输入。确认进程退出及摘要相符后，仅清理本次临时目录，不改动 eMMC 或启动项。
