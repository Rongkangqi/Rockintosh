# 同时接入 USB 外设和两种虚拟网卡

[仅接入 USB 网卡的 en0 对照](ECM.md)后来启用了批量传输，在 Windows 直连测试中完成两轮各 320 次 IPv4 回显。下文保留早期 HFS+ 磁盘启动时的状态通知基线。

后续[虚拟 USB 声卡与板载播放](SOUND.md)增加了 APFS 恢复盘测试和独立 Linux 客体对照，区分 USB 配置、实际等时传输和 ES8388 的硬件进度。

后续[PCI 中断和 VirtIO 验证](VOLUME.md)已在新的虚拟平台配置下验证 VirtIO 网卡的接收队列。以下为旧配置基线。

在 A1 的 Buildroot 上运行发行版 QEMU 11.1.4。两次分别使用独立的单核进程，均限时 185 秒，未使用自编 QEMU 新增的系统总线设备。只挂接 32 MiB 只读测试盘，音频输出到空后端，两个网络分别使用隔离的 user 后端。没有连接实体输入、声卡、eth0 或 Wi-Fi。该实验沿用[空白 HFS+ 与单用户参数](DEVICES.md)触发延迟匹配。未启动用户会话。

| [实测记录](io.log) | 未向 XNU 声明 PL031 | 声明 PL031 并设置客体 UTC |
|---|---:|---:|
| 已配置的 USB 端口 | 5 | 5 |
| HFS+ A1EMPTY 挂载 / SCSI 写请求 | 1 / 0 | 1 / 0 |
| IOHIDEventDriver 打开的接口 | 2 | 2 |
| USB 网卡分配中断端点时的客体日志时间 | 115.658 秒 | 74.299 秒 |
| USB 网卡 8 字节状态通知 | 2,151 | 3,442 |
| USB 网卡抓包帧数 | 0 | 0 |
| VirtIO 队列通知 / 网卡抓包帧数 | 0 / 0 | 0 / 0 |
| USB 声卡流接口设置 | 0，关闭 | 0，关闭 |

两次 ECM 初始化时间来自各自的串口时间戳。观察总时长相同，较早分配端点的一组有更长的时间接收状态通知。不能据通知次数比较网络性能。两轮的端口与槽位对应关系发生变化。核验程序逐轮关联槽位，未依赖固定分配顺序。

## 如何判断设备进度

* 端口 1 是空白存储盘，端口 2、3 为键盘和绝对指针。两次均看到五项驱动重新匹配和两个 HID 接口打开。键盘和指针事件的单独测试见 [DEVICES.md](DEVICES.md)。
* 端口 4 的 AppleUSBECMControl 分配了 0x81 中断端点。按 [QEMU xHCI 事件](https://github.com/qemu/qemu/blob/v11.1.0/hw/usb/hcd-xhci.c) 的槽号和端点号，统计同一端口的端点 3 上传输成功 8 字节、完成状态 CC_SHORT_PACKET、剩余 8 字节的事件。[QEMU USB 网络模型](https://github.com/qemu/qemu/blob/v11.1.0/hw/usb/dev-network.c)在该中断端点提供 8 字节的连接通知。未见以太网批量端点启用。
* PCI 插槽 2 是非过渡型 VirtIO 网卡。配置空间中出现了 BAR 写入，所有 VirtIO 状态记录仍为零，未见队列通知。每轮两个 pcap 都只有 24 字节全局头。网络尚不能使用。
* 端口 5 的 AppleUSBAudioStreamNode 和 AppleUSBAudioControlNub 都曾报告延迟匹配。QEMU 收到 SET_CONFIGURATION 1，只看到控制端点和关闭的流接口，未见音频输出端点。可核对 [QEMU USB 音频实现](https://github.com/qemu/qemu/blob/v11.1.0/hw/usb/dev-audio.c)。这和 [Linux 下的 ES8388 静音验证](SCREEN.md)分属两条路径。

## 复核和恢复

已有记录可独立运行 `python3 -B check_io.py` 和 `python3 -B test_io.py`。脚本将意外的数据流量、音频传输、磁盘写入或缺失的设备识别标志报告为与历史结果不一致。若出现新行为，应先核实原始记录。

在具备授权的环境中按 [DEVICES.md](DEVICES.md) 准备空盘和 usb-run。第二轮另需按 [CLOCK.md](CLOCK.md) 生成 rtc 目录中的 io.adt、io.args、rtc.bin 及 rtc.sha 指定的其余文件。无需恢复盘、跟踪插件或自编模拟器。把 run-io.sh、devices.sha、rtc.sha、io-clock.sha 及所需文件放入已核实的 A1 私有 tmpfs。第一次运行 `sh run-io.sh`，第二次运行 `sh run-io.sh "$utc"`。utc 取自工作机当时的 UTC，格式为 `YYYY-MM-DDTHH:MM:SS`。脚本记录 QEMU 的退出状态 124，在盘哈希未变、挂载成功的情况下自身返回 0。

将两个 trial 目录复制回私有工作区。执行 `python3 -B check_io.py --reduce "$first" "$second" --output fresh-io.log` 可从原始记录生成同格式摘要。保留原始抓包及串口文件在私有目录中。进程结束后无网桥、真实设备绑定或启动配置需要撤销，重启板子会清空 tmpfs。
