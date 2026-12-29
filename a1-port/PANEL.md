# APFS 启动时的 USB 键盘、绝对指针与板载显示

[热插拔对照](HOTPLUG.md)在不连接查看器的情况下验证了挂载后添加、移除和重接虚拟键鼠。

[加入虚拟网卡的后续试验](PANEL-RX.md)在同一个 XNU 实例上复测 USB 分发、网络队列、显示和根线程。

**在 DshanPi A1 上，等到 XNU 打开两台虚拟 USB HID 设备后再发输入，五个合成动作全部到达 IOHIDEventService 的事件分发入口。** 在 eMMC 上以两种画幅独立启动，各复现五次分发。显示的是启动画面。五轮没有观察到 EL0 执行，尚未运行 macOS 桌面，也没有验证真人操作。

## 同一块板上的三个对照

在原 Buildroot 6.1.75 上用单核 QEMU 11.1.4 TCG，启动同一个未改动的 Darwin 27.2.0 VMA2 内核。用只读临时盘挂载 `disk1s1` APFS 恢复卷。xHCI 端口 2 是键盘，端口 3 是绝对指针。每次都从 DSI-1 窗口的脚本模式合成 Shift 按下、释放和指针按下、拖动、释放。释放动作也测试窗口失去焦点时的清理。

| [内存盘副本实测](panel.log) | normal | early | ready |
|---|---:|---:|---:|
| 启动命令增加 `-s` | 否 | 是 | 是 |
| 连接监视器前等待 | 挂载 | 挂载 | 挂载且两次 HID 打开 |
| 触发延后匹配的设备数 | 2 | 2 | 2 |
| 打开的 HID 设备数 | 0 | 2 | 2 |
| 端点索引 3 启用次数 | 0 | 2 | 2 |
| 输入同步次数 | 5 | 5 | 5 |
| HID 观测入口总命中次数 | 0 | 12,195 | 12,680 |
| IOHIDEventService 分发次数 | 0 | 0 | 5 |
| DSI-1 呈现帧数 | 76 | 75 | 80 |

普通启动中，两台设备取得 USB 地址，只看到控制端点启用。两个单用户诊断组均打印 `deferred rematching count 2`，随后挂载完成，两个 IOUSBHostHIDDevice 被 IOHIDEventDriver 打开。Apple 公开的 [IOKitBSDInit.cpp](https://github.com/apple-oss-distributions/xnu/blob/f6217f891ac0bb64f3d375211650a4c1ff8ca1ea/iokit/bsddev/IOKitBSDInit.cpp) 在 `-s` 条件下调用 `startDeferredMatches`。[IOService.cpp](https://github.com/apple-oss-distributions/xnu/blob/f6217f891ac0bb64f3d375211650a4c1ff8ca1ea/iokit/Kernel/IOService.cpp) 中延后队列的匹配可以异步进行。公开版本和实测版本可能有差异。单用户诊断不代表常规图形登录。

仅等挂载时，在最后一次输入同步标记后，首次记录到的 HID 方法是 61.025 秒的 `report`。首次 `interrupt` 已到 63.292 秒。上万次方法调用包括周期性报告和处理回调，没有一次进入受监测的分发函数。该结果说明这次发送过早。不同调度下结果可能变化，不能把这段时间当作固定延时。早期试验保留了参数和启动前清单校验，当时还未单独记录查看器摘要，`viewer` 字段保留为空。现行脚本会额外写入 `viewer.sha`。

新查看器逐行检查正在增长的串口文件，看到挂载完成和两条完整的 HID 打开记录才连接监视器。此条件针对这组固定设备。只统计打开记录不能判定事件已被处理，还要检查后续传输和分发。

| 动作 | USB 传输 | 分发时间，秒 |
|---|---|---:|
| Shift 按下 | 8 字节，成功 | 63.448 |
| Shift 释放 | 8 字节，成功 | 64.538 |
| 指针按下 | 6 字节，短包 | 65.653 |
| 指针移动 | 6 字节，短包 | 66.758 |
| 指针释放 | 6 字节，短包 | 67.874 |

[检查器](check_panel.py)沿用 [USB 逐事件核验](INPUT.md)，为每个动作按顺序检查 QEMU 输入、对应端点的传输完成、报告、中断、事件构造、驱动和服务分发。指针传输的请求长度为 8 字节，剩余 2 字节。三组各运行约 120 秒，各读 65 次、257,024 字节，均无客体写入。

[根卷线程观测](SCHED.md)在三个对照中仍记录到 `IOLockSleep`、`lck_mtx_sleep`、`assert_wait`，最后一个事件之后均又采样了至少 60 秒。未观察到匹配唤醒、从睡眠返回或 `rootvnode` 生效。ready 组在 52.974 秒进入等待，52.975 秒记录了一次相同线程标记的中断。中断采样本身无法证明调用返回。这个观测与原有三组历史记录分开校验。

## 从 eMMC 启动两次

使用 [板端独立运行流程](LOCAL.md)。临时目录放在 eMMC 的 /userdata，读取同一份只读恢复盘，使用直接 I/O。每次在独立网络命名空间中启动，只有回环接口。USB 组不配置网卡。两轮退出后完整性与清理检查通过。

| [板端运行记录](panel-local.log) | 480×800 | 1280×720 |
|---|---:|---:|
| DSI-1 上的有效区域 | 480×800 | 480×270 |
| 呈现帧数 | 78 | 78 |
| 全屏像素比对数 | 29,952,000 | 29,952,000 |
| 不一致像素 / 丢弃帧 | 0 / 0 | 0 / 0 |
| HID 报告入口命中 | 709 | 722 |
| 按键 / 绝对指针发送 | 2 / 3 | 2 / 3 |
| 驱动 / 服务分发 | 5 / 5 | 5 / 5 |
| 虚拟盘读完成 / 写请求 | 65 / 0 | 65 / 0 |
| 运行秒数 | 67 | 67 |

eMMC 组只记录调用总数。逐事件传输对应关系取自上面的 ready 组。两轮分别沿用 `scripted` 和 `plain` 的运行槽位，USB 组两次都启用合成事件观察器。原来的 `gpu` 配置仍使用 VirtIO 键盘和指针，第二轮不加载 HID 观察器。画面由 Linux 端 [Mali-G52](GPU.md) 绘制，未验证客体 Metal、真实触控或 HDMI 信号。

## 构建、复测与恢复

沿用 [BOOT.md](BOOT.md) 的授权要求、本地明文输入，以及 [DISK.md](DISK.md)、[SCHED.md](SCHED.md)、[GPU.md](GPU.md) 中的私有工作目录和工具链。新参数通过生成器写入新文件。不要将私有镜像、启动参数、符号表或原始日志放进仓库。

```sh
make build/gpu.elf build/usb-panel.elf build/local.elf build/offline.elf
python3 -B panel_args.py "$stage/panel-test.args"
python3 -B panel_args.py --wide "$stage/usb-wide.args"
cp build/gpu.elf build/usb-panel.elf panel-test.sha usb-panel.sha "$stage/"
cp local.sha run-local.sh local-session.sh run-disk.sh "$stage/"
(cd "$stage" && sha256sum -c panel-test.sha && sha256sum -c usb-panel.sha)
```

在板端私有 tmpfs 工作目录中依次运行。每次取可信工作机的当次 UTC，格式 YYYY-MM-DDTHH:MM:SS。不要并行占用显示器。三个内存副本均由脚本创建，结束后脚本删除副本和共享内存。

```sh
A1_SCHED=1 A1_PANEL=normal bash run-disk.sh apfs ro "$utc"
A1_SCHED=1 A1_PANEL=early  bash run-disk.sh apfs ro "$utc"
A1_SCHED=1 A1_PANEL=ready  bash run-disk.sh apfs ro "$utc"
```

按每次打印的结果目录分别取回 `sched api io report qmp counts panel-mode panel args.sha viewer.sha api.hid serial view-status`，放入工作机私有证据目录下的 normal、early、ready 子目录。执行 `python3 -B check_panel.py --ram "$evidence"`。检查器针对本次三种观察结果，时序或行为变化需单独分析。

板端 eMMC 组按 [LOCAL.md](LOCAL.md) 检查空间，运行以下命令。结束时检查 rc 为 0，临时目录已移除。中断后先确认本次进程已退出，再按原说明处理这次创建的文件。没有安装启动项或刷写分区。

```sh
umask 077
out=$(mktemp -d ./pair.XXXXXX)
rc=0
sh run-local.sh usb-panel "$utc" >"$out/log" 2>"$out/err" || rc=$?
echo "$rc" >"$out/rc"
```

只取回这次的 log、err 和 rc 到单独目录，使用 `python3 -B check_panel.py --local "$pair"`。无私有输入也能用 `python3 -B check_panel.py` 和 `python3 -B test_panel.py` 复核仓库记录。`usb-panel-focus` 为手动选择的本地输入模式，不加载 HID 观察器，未做真人交互实验。
