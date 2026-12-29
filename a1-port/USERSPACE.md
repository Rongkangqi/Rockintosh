# 恢复盘挂载后是否执行了用户程序

补充检查了 [XNU 网络根设备对照](ARP.md)涉及的用户空间文件。恢复卷内有 SystemConfiguration 框架，未发现独立的 configd、com.apple.configd.plist、InterfaceNamer.bundle、InterfaceNamer、ifconfig 或 ipconfig 同名目录项。该清单限于本次恢复镜像，未检查其他系统卷或二进制内部实现。

后续[启动依赖与用户页检查](PAGES.md)覆盖 207 个文件。launchd 的 57 个必需文件均可解析，八组 16 KiB 映射通过两次板端对照。对照中的 EL0 程序由本项目编写，XNU 仍未观察到首次用户态执行。

[根设备与 BSD 根目录对照](ROOT.md)进一步区分了文件系统的挂载消息和内核取得根目录这两个阶段。六次实测中都看到了块设备节点，未采到非空的 rootvnode。三次复测都执行到了 I/O 属性初始化调用之后。当前证据尚未推进到第一个用户任务。

在[VMApple 根盘联测](NETWORK.md)中，XNU 仍没有返回 EL0。只读观察器同时确认了网卡的发布、后续未见的 BSD 注册入口及 APFS 容器查询之后的服务等待。

后续[外部磁盘启动对照](VOLUME.md)沿用同一份恢复卷，改用 GPT 分区和虚拟块设备，继续追踪首次 EL0 返回。

**本轮结论**　A1 在 QEMU 11.1.4 中运行原始的 26B131 VMA2 内核。XNU 再次挂载 md0s1。在从虚拟机启动算起的 360 秒中，没有观察到从 EL1 返回 AArch64 EL0，也没有用户态 SVC。只能把未完成的阶段限定为根卷挂载至首次用户态执行之间，不能据此确定是哪一项内核服务在等待。

另见后续的[实时时钟与挂载后服务检查](CLOCK.md)。新增设备组触发硬件身份保护条件并退出。这项结果只适用于该组，不能反推原始环境的唯一阻塞点。

## 文件存在与实际执行分开检查

[目录检查](inventory.log)只读取固定摘要的 356 MiB 明文 APFS 镜像。Windows 上使用已有的 7-Zip 22.01 执行列表命令，没有提取或运行其中的程序。检查找到以下普通可执行文件。

| 路径 | 文件字节数 |
|---|---:|
| /sbin/launchd | 1,319,360 |
| /usr/lib/dyld | 2,965,824 |
| /bin/sh | 133,808 |
| /usr/local/bin/restored_external | 5,500,032 |

整个目录清单中没有以 WindowServer、loginwindow 或 Finder 为完整文件名的条目。APFS 日志还显示卷角色为 0，且不属于 System 或 Data。即使能在恢复环境执行用户程序，仍缺少经过验证的完整系统与登录会话。输入要求及许可限制见 [BOOT.md](BOOT.md)。

Apple 公开源码中的 [bsd_init.c](https://github.com/apple-oss-distributions/xnu/blob/main/bsd/kern/bsd_init.c) 调用 load_init_program。[kern_exec.c](https://github.com/apple-oss-distributions/xnu/blob/main/bsd/kern/kern_exec.c) 的发布版路径包括 /sbin/launchd。这些公开版本仅用于理解流程，不能证明特定内核已到达该函数。未在实验中修改内核、启动安全策略或信任材料。

## 独立运行的模式切换计数器

[计数与串口节选](transitions.log)来自两个先后启动的单核虚拟机。第二个虚拟机采用 [DEVICES.md](DEVICES.md) 的 md0 布局，使用内存盘、键盘和指针，没有网络、宿主盘或输入转发。QEMU 的 `-d int` 输出经管道实时计数，不落盘寄存器、内存内容或异常地址。可对照 [QEMU AArch64 异常返回实现](https://github.com/qemu/qemu/blob/master/target/arm/tcg/helper-a64.c)。

| 虚拟机 | 时间上限 | EL2 → EL1 | EL1 → EL1 | EL1 → EL0 | EL0 → EL1 | 来自 EL0 的 SVC |
|---|---:|---:|---:|---:|---:|---:|
| 自编对照 | 2 秒 | 1 | 0 | 3 | 3 | 3 |
| 原始 XNU 和恢复盘 | 360 秒 | 11 | 5093 | 0 | 0 | 0 |

[对照程序](transitions.S)自行进入 EL0，连续执行三次 SVC，第三次陷入后停在 EL1 等待中断。脚本要求对照计数完全一致才开始 md0 实验。两次进程均由 timeout 结束，退出 124 属于观察窗口到期。计数反映整个启动过程，并非全部发生在挂载之后。EL1 返回次数包含内核的异常处理，不能用于判断进度或计算运行速度。

恢复盘日志既有根快照名称缺失和 `Need authenticator (81)`，也有之后成功挂载 ramdisk 的记录。没有证据表明最后打印日志的 AppleVPKeyStore 就是具体阻塞点。后续应先用完整、来源和使用授权明确的系统介质核对平台与启动服务，再验证实际的 EL0 执行、PID 1、图形会话和重复启动。现有恢复盘不能充当桌面验收介质。

## 复现顺序

1. 依据 [DEVICES.md](DEVICES.md) 准备全新的 stage 和固定恢复盘。工作机执行下面的命令。7z 需要支持 APFS，若未加入 PATH，通过 `--tool` 提供本机程序路径。

```sh
python3 -B inventory.py "$stage/recovery/restore.img"
make build/transitions.bin
cp run-transitions.sh build/transitions.bin "$stage/"
```

2. 把完整 stage 传到确认过的 A1 私有 tmpfs。执行 `sh run-transitions.sh`。观察动态创建的 elcount.* 目录，运行中 md0.counts 为空是正常的，只有结束时才写入汇总。
3. 将该目录复制回工作机，执行 `python3 -B check_platform.py transitions ELCOUNT_DIR`。解析器检查两个运行的退出状态、对照计数和恢复盘挂载证据。若未来进入 EL0，需另外确认进程身份和服务状态。不要上传原始客体串口或系统文件。
