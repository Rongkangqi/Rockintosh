# XNU 挂载 APFS 前后接入 USB 键鼠

[后续 USB 联测](ECM.md)记录同一 xHCI 控制器上的键鼠与以太网并发收发，以及 APFS 单用户启动时的一次输入时序失败。

**在单用户诊断模式下，虚拟键鼠可在挂载恢复卷后接入，拔出再接也能继续分发按键和指针事件。** 测试运行在 DshanPi A1 的 Buildroot 6.1.75 上，使用 QEMU 11.1.4 TCG 的虚拟 xHCI 控制器和合成动作。没有读取主机输入、传递实体 USB 设备或运行桌面。

## 实测

每轮单独启动一次原始 Darwin 27.2.0 内核，1 个模拟 CPU，XNU 识别 4 GiB 内存，按[卷 UUID](SELECT.md)挂载 disk1s1。只读 358 MiB GPT 临时盘在 tmpfs，各轮读取 65 次共 257,024 字节，写请求为 0。脚本检查启动前后镜像摘要。各轮没有观测到 EL1 返回 EL0、来自 EL0 的异常或用户态 SVC。

| 记录 | 初次接入 | 单用户参数 | 累计 HID 打开 | 初次分发 | 重接后分发 |
|---|---|---|---:|---:|---:|
| [cold](plug-cold.log) | 开机前 | 有 | 4 | 5 | 5 |
| [late](plug-late.log) | 挂载后 | 有 | 4 | 5 | 5 |
| [normal](plug-normal.log) | 挂载后 | 无 | 0 | 未发送 | 未进行 |

每次接入包含端口 2 的 USB 键盘和端口 3 的绝对指针。先等挂载，再等本轮两个 IOUSBHostHIDDevice 的打开记录。通过虚拟机私有管道依次发送 Shift 按下、释放和指针按下、拖动、释放。每一步都等到 XNU 的服务分发入口计数增加才发送下一步。校验器按顺序比对 QEMU 输入参数、输入同步、键盘或指针调用、驱动和服务分发。没有跟踪按键进入窗口、字符生成或屏幕光标。

两组诊断模式先验证 5 次输入，再单独拔出键盘和指针。脚本等到每个设备 ID 对应的 DEVICE_DELETED 事件，具体语义见 [QEMU QMP 手册](https://www.qemu.org/docs/master/interop/qemu-qmp-ref.html#event-device-deleted)。主机删除通知和客体处理断开分开计数。第一次试运行中，控制器初始化也会打印整批槽位禁用事件，导致对照脚本在拔出后提前停止。现按 xHCI 地址分配记录跟踪活动槽位，只统计这两个槽位各自的释放。随后使用新设备 ID，先请求接入指针再接入键盘，等待两台设备重新打开并再测 5 次。请求顺序和客体分配地址的顺序可不同。

普通启动组与 late 组使用同一份设备树，核对板端的参数页，命令行字段以外完全一致。普通启动组在挂载后插入两台设备，能分配地址，只看到控制端点。两台 HID 均报告延迟匹配，在 25 次轮询中没有打开，因此没有发送事件。单用户诊断组能处理后来接入的两台设备。Apple 公开的 [IOKitBSDInit.cpp](https://github.com/apple-oss-distributions/xnu/blob/f6217f891ac0bb64f3d375211650a4c1ff8ca1ea/iokit/bsddev/IOKitBSDInit.cpp) 在指定 `-s` 时会调用 startDeferredMatches。这与观测相符，不能断定已知所有原因。公开源码和此次内核的版本可能不同。

## 复测与清理

按 [SELECT.md](SELECT.md) 和 [PANEL.md](PANEL.md) 准备本地输入、启动参数和单核观测插件。板上私有工作目录必须位于 tmpfs，由 root 所有且权限 0700。按 [hotplug.sha](hotplug.sha) 放置输入，还需 [run-hotplug.sh](run-hotplug.sh)。不需要图形会话、HDMI 线或物理键鼠。脚本参数依次为 cold、late 或 normal 中的一项和工作机当次 UTC 时间，格式 YYYY-MM-DDTHH:MM:SS。每次只运行一组。

```sh
sha256sum -c hotplug.sha
bash run-hotplug.sh cold "$utc"
```

等待程序退出再从 result 指定的独立目录取回 report 和 trace。report 只记录成功的 QMP 应答、断开事件判定和串口统计。trace 保留输入顺序、选定的 xHCI 事件和 XNU 函数分类与毫秒计时。两份记录各自有序，合并后不能当作单一时间轴。工作机上的检查命令如下。

```sh
python3 -B check_hotplug.py --collect cold --folder "$cold"
python3 -B check_hotplug.py --collect late --folder "$late"
python3 -B check_hotplug.py --collect normal --folder "$normal"
python3 -B check_hotplug.py
python3 -B test_hotplug.py
```

检查器对照此次实测，普通启动出现新的进展也会提示差异。虚拟机最长运行 210 秒。正常退出时移除临时磁盘、串口和通信管道，保留两份缩减记录。异常中断时仅核查本轮 result 目录，确认相关进程退出后再逐项清理。未改动系统分区、启动项或物理 USB 驱动。
