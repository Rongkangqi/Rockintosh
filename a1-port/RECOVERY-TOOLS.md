# 21G115 恢复盘里的命令和虚拟 USB 存储

在 DshanPi A1 上，Buildroot 本机运行单核 QEMU TCG。Apple 原有的 launchd 启动了两个指定任务。接入一块 1 GiB 空白虚拟 USB 盘后，uname 返回 `Darwin 21.6.0 arm64`，ls 列出了字符设备 console、块设备 md0 和 disk0。ls 还检查了不存在的 disk1，因此退出码为 1。恢复服务中与 disk0 关联的驱动依次包含 IOBlockStorageDriver、IOSCSIPeripheralDeviceType00、IOUSBMassStorageDriver、IOUSBHostInterface、AppleUSB30XHCIPort、AppleUSBXHCIPCI。

这里的 USB 控制器和磁盘均由 QEMU 提供。没有将板上 eMMC、实际 USB 介质或主机磁盘传给客体。原系统的内核、信任缓存、可执行文件保持原样。每轮都记录到 SIP 已启用的启动消息。完整 macOS 系统卷仍未启动，详见[系统卷实测](MONTEREY.md)。

[脱敏记录](recovery-tools.log) · [检查程序](check_recovery_tools.py) · [文件摘要](recovery-tools.sha)

[两份 APFS 镜像的卷头记录](MONTEREY.md#两个系统镜像的卷组清点)显示两者均为单 System 卷，卷组字段全零，快照数为零。

## 单用户模式

| 客体配置 | 时限 | 返回 EL0 | 来自 EL0 的 SVC | 观察 |
|---|---:|---:|---:|---|
| single，serial=3 | 165 秒 | 5657 | 2696 | 有单用户启动和 sh 进程记录 |
| tty，serial=11 | 213 秒 | 5676 | 2693 | PL011 接收 FIFO 推入 16，取出 0，满 1 次 |
| console，serial=11，加虚拟键盘 | 219 秒 | 5650 | 2691 | 推入 16，取出 15，收到命令回显，没有算术结果 |

三个窗口内均未证实可交互终端。console 另有 3 次 virtqueue_pop，仅表示队列活动。所有运行的 124 均为外层 timeout 到时，不能用来判断命令退出码。开源 XNU 的[启动参数传递](https://github.com/apple-oss-distributions/xnu/blob/xnu-8020.140.41/bsd/kern/kern_exec.c#L5978-L5989)和[串口模式位](https://github.com/apple-oss-distributions/xnu/blob/xnu-8020.140.41/osfmk/console/serial_protos.h#L50-L54)用于对照，实测内核为 8020.140.49。

## 受控恢复任务

原始恢复盘是 167546880 字节的 HFSX。每个方案都从原盘重新复制，在单独的 Linux 虚拟机内创建 Library 和 LaunchDaemons 目录及指定的 plist。参考 [Apple 的启动任务说明](https://developer.apple.com/library/archive/documentation/MacOSX/Conceptual/BPSystemStartup/Chapters/CreatingLaunchdJobs.html)与 [HFS Plus 卷格式](https://developer.apple.com/library/archive/technotes/tn/tn1150.html)。校验程序按路径和文件 ID 对比 1527 份原文件的数据分支、资源分支、权限和 1169 个压缩属性，并检查新增任务的参数和权限。它只识别这一个版本的已知布局，不对空闲块和整个文件系统作完整性证明。

| 测试 | 时限 | 恢复命令或存储结果 |
|---|---:|---|
| inventory | 213 秒 | 观察到两个任务启动，窗口内均未见输出或退出码 |
| blank | 455 秒 | uname 退出 0，ls 退出 1。7 次 SCSI 读取合计 4608 字节，0 次写入 |
| scratch | 660 秒 | /bin/sh 启动，未观察到标记确认。7 次读取合计 4608 字节，0 次写入 |
| direct | 660 秒 | launchd 报告早期启动完成。未记录 Bash 任务启动。7 次读取、4608 字节、0 次写入 |
| icount | 660 秒 | launchd 开始调度任务，未确认 Bash 启动。7 次读取、4608 字节、0 次写入 |

scratch 方案通过 /bin/sh 执行固定检查，direct 只将启动程序替换为 /bin/bash。direct 组未走到恢复任务，不能据此认定 Bash 本身有问题。direct 和 icount 每累计 1000 次异常返回就记录一行 progress，依次为返回总数、返回 EL0 数、用户态 SVC 数、SCSI 读次数与写次数。direct 最后一行对应 15000 次返回，最终返回 EL0 6771 次，其中统计到从 EL0 发出的 SVC 3402 次。

icount 沿用 direct.img，在另一份新建的带标记空盘上运行。QEMU 的 [icount 参数](https://www.qemu.org/docs/master/system/invocation.html)设为 shift=4、align=off、sleep=off，每条客体指令推进 16 纳秒虚拟时间，休眠时可推进到下一次定时事件。不能将它当作真实 CPU 性能或周期测量。这次出现了启动调度事件，未见任务成功启动或退出。没有证据表明时钟改变解决了停顿。

三个带标记的虚拟盘结束时，对应 APFS 几何字段的 16 个字节仍为预置标记值，未检测到 NXSB。均没有观察到标记确认、文件系统创建、只读检查的完成消息，也没有 SCSI 写命令。**APFS 创建与读写尚未验证。**

## 复现

沿用[外设测试](MONTEREY-IO.md)的离线隔离器、运行库、m12-io-qemu 和 m12 私有 tmpfs 目录。只在没有自动启动任务、没有活动客体时更换这个临时目录里的 local-session.sh。一次只运行一项。完整串口输出、所有镜像、参数页、QMP 和中间文件留在本地，不上传。

1. 用 `python3 -B prepare_console.py "$private/large.args" "$newdir"` 生成 single.args 和 tty.args，并私下放到 m12。将 run-single.sh 暂存为 local-session.sh。在板端 m12 中执行 `sh local-session.sh console "$utc"`，其中 utc 每次取当前 UTC，格式为 YYYY-MM-DDTHH:MM:SS。single 和 tty 同理。脚本首先报告运行目录，运行期间可以从其 trial 文件首行取得本轮输出目录 out。
2. single 和 tty 在看到 sh 后，向 `"$out/keys"` 写入 `printf '%s\r' 'echo A1LOCAL-$((17+13))'` 的输出，single 再发送一个回车。console 在启动约 52 秒、观察到 first-user 后发送回车，约第 66 秒发送 `printf '%s\r' 'echo $((9*9))'` 的输出，约第 79 秒再次发送回车，均写到 `"$out/keys.in"`。另在 QMP 的 qmp_capabilities 握手后用 input-send-event 发出一次 ret 的按下和松开。时刻均从模拟器启动计，实际人工输入随启动进度变化。
3. 在 Ubuntu SDK 的隔离工作目录运行 `JOBS=6 bash build-hfs.sh hfs21` 和 `make build/hfs.cpio build/scratch.cpio build/direct.cpio`。使用与原测试一致的 RK3576 SDK 和交叉工具链。核对 recovery-tools.sha 的摘要，把生成的 hfs.Image、hfs.cpio、scratch.cpio、direct.cpio 放入 m12。将 run-recovery-tools.sh 暂存为 local-session.sh。
4. 在 m12 执行 `sh local-session.sh prepare "$utc"`。取回第二行目录下的 inventory.img 到私有目录，用 `python3 -B recovery_catalog.py "$private/restore.img" "$local/inventory.img"` 生成验证过的摘要。对照同目录的 derived，完全一致才将板端这份副本放到 m12/inventory.img。每次准备的时间戳可能不同，须按本次输出验证。
5. 分别执行 `sh local-session.sh inventory "$utc" "$digest"` 和 `sh local-session.sh blank "$utc" "$digest"`。前者只有 md0，后者还接入一块由测试脚本新建的空白普通文件。结束后各自私下保存第二行目录中的 serial、counts 和 rc。
6. 对 scratch 和 direct 各自重复准备、取回、比对和运行。准备模式分别为 prepare-scratch 和 prepare-direct，校验命令需加 `--plan scratch` 或 `--plan direct`，对应文件为 scratch.img 和 direct.img。两者只指恢复盘副本。目标盘始终为本轮脚本新建的 1 GiB 稀疏普通文件 data.img。**切勿给这些任务接入其他磁盘或在真实系统安装其 plist。** 两种方案都要求 md0、disk0、rdisk0 存在，disk1 不存在，且从第一扇区取出的字符串与测试标记相符，之后才会请求 newfs_apfs。不会将宿主存储设备传给客体。
7. 将 direct 模式的同一份已核验摘要用于 `sh local-session.sh icount "$utc" "$digest"`。每次带盘运行结束后，在 m12 执行 `sh scratch-geometry.sh ./test.XXXXXX`，使用该次实际输出的目录名，将 geometry 与本轮三个日志文件保存在一起。它只提取偏移 32 处的 16 字节，用于区分空盘、测试标记和 [APFS 容器头](https://developer.apple.com/support/downloads/Apple-File-System-Reference.pdf#page=28)。几何字段不证明卷完整，仍须单独核对 fsck_apfs。
8. 在工作机运行 `python3 -B check_recovery_tools.py --collect single tty console inventory blank scratch direct icount`，参数为八个实测目录的路径，按顺序给出。验收针对本次观察窗口，时序、输入计数和临时盘创建速度可能随负载变化。新结果如有差异，保留原记录并独立复核。恢复 m12 原有的临时 local-session.sh，确认无活动客体。板上临时目录位于内存，正常重启即清空。

### 诊断约定

* 记录中的 user、back、svc 分别是返回 EL0、从 EL0 发生异常和其中的 SVC 次数。rd 与 wr 为 SCSI 读写命令数，bytes 只累计读取字节数。
* jobs 只表示 launchd 记录启动成功。exit 收集的是每项任务实际退出码。70 到 74 对应磁盘节点或标记检查失败，75、76 分别表示创建或只读检查失败。tags 按顺序记录标记匹配、创建成功和检查成功。没有返回结果时不推断命令成功。
* 控制组的未连接磁盘试验时限为 213 秒，空盘组为 455 秒。两项配置和观察时间都变了，不能仅凭命令输出的差异断定是 USB 硬件引起的。
