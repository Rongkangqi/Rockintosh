# A1 的虚拟 USB 声卡与 ES8388 播放

后续[查找与平台线程对照](WAIT.md)中，两次文件查找的返回位置都落在 AppleUSBAudio，均返回未找到。接入与移除声卡都出现相同的平台服务等待。

**板端 Linux 客体两次经 USB 声卡、QEMU 和静音转发程序把 4 秒 PCM 送到 A1 的 ES8388。XNU 挂载 APFS 后只观察到 USB 配置，没有开启播放流。** 暂未验证扬声器、耳机、麦克风、音质或 macOS 用户程序。之前的 [USB 联测](IO.md)使用空白 HFS+ 和空音频后端。

## 实测链路

所有实验均在 DshanPi A1 原有 Buildroot 6.1.75 的私有 tmpfs 内运行发行版 QEMU 11.1.4。单核 TCG、NEC xHCI 的 USB 端口 5，48 kHz、双声道、16 位小端。没有物理 USB 直通或网络连接。USB 统计来自虚拟声卡自己的抓包。没有录音，没有设置板端混音器或改动音量。

| [记录](sound.log) | Linux 仅文件 | Linux 接板载声卡 1 | Linux 接板载声卡 2 | XNU 内存盘每轮 |
|---|---:|---:|---:|---:|
| USB 控制请求数 | 48 | 48 | 48 | 15 |
| 成功配置设备 | 1 | 1 | 1 | 1 |
| 切换至流接口备用设置 1 | 2 | 2 | 2 | 0 |
| 成功配对的等时 OUT 包 | 5,995 | 5,995 | 5,995 | 0 |
| WAV 后端实际样本帧数 | 287,712 | 287,760 | 287,760 | 0 |
| 送入物理播放进程的帧数 | 0 | 192,000 | 192,000 | 0 |

三轮 Linux 对照中，流接口的备用设置依次为 0、1、0、1、0。第一次切到 1 时没有传输，全部等时包集中在第二次。按抓包时间，首末包相隔约 5.994、5.994 和 6.001 秒。仅检测到启用接口还不能说明有采样数据送出。

[测试内核的首个进程](sound-init.c)通过 [ALSA PCM 接口](https://github.com/torvalds/linux/blob/v6.1/include/uapi/sound/asound.h)写入 288,000 帧全零采样，六次确认设备运行，排空、关闭并请求虚拟机关机。每个等时包为 192 字节，即 48 帧。三次 Linux 记录均比程序提交的数量少 240 帧。仅文件一轮的后端又少 48 帧。未确定差异发生在哪一步，不据此报告无损或零丢帧。WAV 后端的头部长度字段实测保留零值，因此按文件长度减去 44 字节头后计数，另核对格式和每个采样值。

三次 Linux 实验的控制请求中，各有 10 次 SET_RES 返回抓包状态 -121。对应设置音量控制分辨率的请求，与等时数据包分开计数。可核对 [Linux 的 USB 混音器](https://github.com/torvalds/linux/blob/v6.1/sound/usb/mixer.c#L1197-L1206)、[QEMU 虚拟声卡](https://github.com/qemu/qemu/blob/v11.1.0/hw/usb/dev-audio.c) 和 [USB 抓包状态映射](https://github.com/qemu/qemu/blob/v11.1.0/hw/usb/pcap.c)。-121 汇总了多种异常，不能据此判定唯一原因。

[转发程序](sound-relay.c)等待临时文件累计至少 0.75 秒的 PCM，按 100 毫秒分块读取。每块检查全零后才写入管道，遇到非零采样立即停止。宿主 aplay 直接打开 hw:0,0，播放器和转发程序都需成功退出。两次播放中每隔约 1 秒读一次硬件指针，分别为 47,000 → 96,456 → 145,928 和 47,992 → 97,408 → 146,592。三次采样时每次都处于 RUNNING，结束后均关闭。全零输入无法通过波形区别重采样与静音填充，硬件进度也不能证明实际发声。

## XNU 恢复盘与文件查找

两轮 XNU 使用同一款虚拟声卡和文件后端，均未接物理声卡。中间还启动了一轮相同 xHCI 端口配置、未添加虚拟声卡的对照。每轮独立限时 180 秒，后两轮部分时间重叠。Linux 使用自己构建的 6.1.75 测试内核和 Cortex-A53 模型，XNU 使用 26B131 VMA2 和 max 模型。两者用于检验各自传输到了哪一步。

| [根目录观察器](ROOT.md) | 声卡首轮 | 仅端口 | 声卡复测 |
|---|---:|---:|---:|
| 挂载 md0s1 | 是 | 是 | 是 |
| vnode_lookup / vnode_lookupat 调用次数 | 2 / 2 | 0 / 0 | 2 / 2 |
| 两种调用的最早至最晚时间，秒 | 58.630–58.720 | 未观测到 | 59.443–59.496 |
| 首次采到根块设备节点，秒 | 58.947 | 57.104 | 59.817 |
| 有效样本数 | 2,068 | 1,906 | 2,018 |
| 根目录非空样本 / EL0 返回 | 0 / 0 | 0 / 0 | 0 / 0 |

两轮声卡实验均出现 AppleUSBAudioStreamNode 和 AppleUSBAudioControlNub 相关消息，各收到 15 条 USB 控制请求。未发现切换到备用设置 1 或提交等时 OUT 包。两个查找入口在这两轮中都早于第一次采到块设备节点。这里记录的是首次采样时刻，不能据此推断节点精确建立时间。没有读取被查找的路径、调用者或返回结果。声卡与查找同时出现，仍不足以证明查找是声卡发起的。三轮均未命中 vnode_open、vfs_rootvnode 或 proc_isinitproc。

## 复现和恢复

从 a1-port 运行 `python3 -B check_sound.py` 和 `python3 -B test_sound.py` 可离线核对记录。板测沿用 [Linux 网络对照](LOOP.md)的 SDK 工具链和 [USB 实验](DEVICES.md)的发行版 QEMU 及依赖。音频内核单独构建，不修改 SDK 源目录。

```sh
A1_GUEST=sound bash build-loop.sh build-sound
make build/sound.cpio build/sound-relay.elf
cp build-sound/sound.Image build/sound.cpio build/sound-relay.elf sound.sha run-sound.sh "$stage/"
(cd "$stage" && sha256sum -c sound.sha)
```

把所需文件传入已核验的板上私有 tmpfs，目录权限 0700。确认声卡空闲，执行 `chmod 700 sound-relay.elf`。先执行一次 `bash run-sound.sh file`，然后分两次执行 `bash run-sound.sh codec`。每次保存新的结果目录。与板载声卡联测时不要运行其他音频任务。每次确认宿主播放和录音节点都回到 closed。

XNU 另需 [ROOT.md](ROOT.md) 的私有输入和观察器。更新板上的 run-root.sh，按该文设置当前 UTC。不要同时开启其他探针选项。

```sh
unset A1_FLOW A1_SCHED
A1_SOUND=1 sh run-root.sh md "$utc"
A1_SOUND=ports sh run-root.sh md "$utc"
A1_SOUND=1 sh run-root.sh md "$utc"
```

每次启动前重新取工作机 UTC。将三次 Linux 结果分别放入工作机私有目录下的 file、codec1、codec2，三次 XNU 结果按上面的顺序放入 md、ports、repeat。保留各自生成的状态、计数、日志，以及有声卡时生成的 usb.pcap 和 stream.wav。运行 `python3 -B check_sound.py --collect "$evidence"`。程序按这次实测值检查，遇到新的帧数、控制请求或用户态事件时应单独核实。发布时只使用汇总。等各进程退出，按本轮打印的目录清理临时文件。没有安装板端启动项。
