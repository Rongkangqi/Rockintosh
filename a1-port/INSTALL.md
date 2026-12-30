# 在板上直接读取 Monterey 安装包中的原始 DMG

后续独立试验采用 [hdik 的临时写入层](SHADOW.md)，保留以下三轮作为对照。

DshanPi A1 上的 Buildroot 使用 AArch64 QEMU TCG 运行 21G115 原始恢复盘。恢复客体通过虚拟 USB 看到一个只读 HFS+ 卷，其中只有一个常规文件 System.dmg。客体用 hdik 打开该 DMG，再用自身的 APFS 驱动挂载其中的 Macintosh HD。从内层系统卷读到 macOS 12.6 与 21G115，随后卸载并弹出。asr info 可以列出源卷和两个分区的校验信息。

[只读文件映射](install_carrier.py) · [板端启动](run-a64.sh) · [脱敏计数](install.log) · [检查程序](check_install.py) · [测试](test_install_carrier.py)

## 安装源如何到达客体

1. 工作机只读打开本地 21G115 IPSW，先检查整个文件的 SHA-256。ZIP 内 OS 成员采用直接存储，固定长度 12,513,842,166 字节。复用 [monterey_media.py](monterey_media.py) 核对成员类型、边界、目录、UDIF 尾部信息和分段表。未向仓库写入任何 Apple 文件。
2. 按照 [Apple TN1150](https://developer.apple.com/library/archive/technotes/tn/tn1150.html) 生成 12 GiB HFS+ 空间的卷头、分配位图、目录树、区段树和备份卷头。文件数据从分配块 128 开始按需映射到该 ZIP 成员，未分配空间和文件尾部填充均返回零。不会向客体提供相邻的 ZIP 成员。其余 HFS+ 元数据占用约 513 KiB。工作机从该虚拟文件连续读取全部字节，核对了成员 CRC32。此项验证传输内容，不能证明启动签名有效。
3. 使用 [只读 NBD 服务](readonly_nbd.py) 和 ADB 反向转发，仅接受一次连接。QEMU 同时把源设置为只读。客体在 /mnt8 挂载 disk0，核对文件长度。hdik 使用 -nomount 连接映像，识别 disk1s1、disk1s2 和合成的 disk2s1。在 /mnt9 以只读方式挂载 disk2s1，读取系统版本，卸载后用 hdik 弹出 disk1。最后执行 asr info 并卸载外层卷。
4. 这轮从 USB 存储发出了 56 次 SCSI 读取、共 9,611,776 字节，零写入。NBD 统计为 109 次读、9,612,288 字节。请求可被拆分，另有首次探测的 512 字节。没有被拒请求，正常断开。不同于[展开磁盘实验](MOUNT.md)，这轮没有向客体提供 os.raw，也没有把源 DMG 写入板载存储。

## 恢复工具的返回值

asr info 返回 0，列出了 Macintosh HD、分区号 0 和 1 以及两项 SHA-256 摘要字段。它也报告无法初始化 DiskArbitration 和无法阻止空闲休眠。此处只观察到能读取信息，未据此认定已完成整盘验证。系统盘仍提示未加入 APFS 卷组。

## 在全新 APFS 目标盘上验证恢复路径

每轮在板载 /userdata 新建私有 0700 目录和 0600 的 24 GiB 稀疏文件，作为唯一可写的虚拟 USB 磁盘。目标盘的容量由实验选定，足以容纳约 16.2 GB 的原始 GPT 内容。只在原始恢复盘单用户终端执行固定命令。脚本依据首扇区标记辨认目标，确认另一块盘的 HFS+ 为只读且 DMG 长度正确，再次比对目标标记才允许 newfs_apfs 建立 A1Target。按 21G115 的 asr(8) 手册，目标使用合成的 APFS 容器 disk2，允许新建卷。两轮均保留默认验证，不传擦除和自动确认参数。

**直接使用文件路径。** install-target 试验中，disk0 是源，disk1 是目标。目标验证成功，随后 asr 无法自行连接 /mnt8/System.dmg，报告 Device not configured 并返回 1。结束后 disk2 仍只有原先的 disk2s1，容器与卷通过 fsck_apfs -n 检查。目标文件实际分配 4,333,568 字节。新建文件系统产生了写入，不应将其记为系统恢复进度。

**先挂载再以卷为源。** install-volume 试验中顺序恰好反转，disk1 是源，disk0 是目标。hdik 创建 disk3，系统合成 disk4s1。挂载在 /mnt9 后经确认是 APFS 只读卷。asr restore 的源参数改为 /mnt9，目标仍为合成容器 disk2。两项验证都返回 done。APFS 随后在目标创建过 disk2s2，复制阶段报告 `Volume replication failed - Read-only file system`，状态 1。失败后 disk2s2 消失，目标盘剩余的 disk2s1 与容器均通过只读检查。目标文件实际分配 4,399,104 字节。原始串口和两轮磁盘计数见私有记录，公开摘要不包含 UUID 或文件内容。

第一种方式停在连接镜像，第二种已进入卷复制。两次都报告 DiskArbitration 不可用。目标曾有成功的写入，现有信息不足以确认在哪个对象上发生了被拒的写入。可用 hdik(8) 提供的临时 shadow 文件单独验证源盘写入依赖，原始 IPSW 仍应保持只读。尚无经过验证的系统恢复、有效的启动卷组或桌面。

[参考项目 Pectin 的卷组准备代码](https://github.com/Cosmo/pectin/blob/main/tools/prepare/apfs.py#L240-L269)在 Mac 上处理工作副本，另行扩容、创建辅助卷并配对 System 和 Data。它使用的较新版本系统和这里的 21G115 有差异。复制单个系统卷后还需核对配对、预启动内容和签名系统卷的启动交接。

## 复核步骤

只使用有权使用的本地系统素材。程序不下载 IPSW，运行所需的 Apple 文件、工作盘、原始串口输出、设备标识和导出参数均不进入仓库。

1. 按 [AArch64 试验说明](A64.md) 完成恢复环境准备，在已验证的私有 tmpfs 工作区备份原临时启动脚本。确认没有活动试验，将 run-a64.sh 作为 m12/local-session.sh 放入板端，将 install-clean.sh 放在同目录。检查原始恢复盘与 tty.args 的固定散列，确认离线运行器可用。
2. 工作机运行 `python3 -B check_install.py --ipsw "$ipsw"`，核对本地文件和完整虚拟文件范围。每轮启动独立的只读进程，命令如下。参数与 [NBD 启动说明](MONTEREY.md) 一致，ipsw 指向本地 21G115 完整文件。

```sh
python3 -B install_carrier.py --adb "$adb" --port "$port" --transport "$transport" --stage "$stage/m12" --ipsw "$ipsw"
```

3. 等待 ready 12884901888 后在 90 秒内启动板端试验。板端在私有 m12 目录运行 `sh local-session.sh install-info "$utc"`，utc 用实际 UTC 时间，格式为 YYYY-MM-DDTHH:MM:SS。记录第二行输出的试验目录。等待客体退出，检查源端已正常断开且套接字、临时令牌与 active 均已清理。
4. 仅在指定板子上且 /userdata 的独立 ext4 文件系统空闲超过 32 GiB 时运行后两轮。确认没有遗留 install-stage，重新启动同一只读服务，执行 `sh local-session.sh install-target "$utc"`。完成并按第 5、6 步保存记录和清理本轮空盘后，重新启动服务，再执行 `sh local-session.sh install-volume "$utc"`。两种恢复模式只允许使用各自新建的稀疏文件，禁止附加实体盘和已有镜像。板上需要持续供电。恢复速度没有保证，运行器的最终超时为 12 小时。若确认失去进展且需要终止当前临时客体，核对本次目录和进程后可在该目录创建空文件 stop，让监视程序请求退出。被中断的试验不能作为正常完成的证据。
5. 三轮分别私下取回 serial、counts、samples 和 rc，另将工作机对应服务的 reads、bytes、rejected、disc 一行保存为同目录 nbd 文件。后两轮另取 medium、geometry、sectors。运行 `python3 -B check_install.py --collect "$info" "$target" "$volume"`，参数依次为三轮记录的本地目录。已发布的记录可用 `python3 -B check_install.py`、`python3 -B test_install_carrier.py` 和 verify.py 复核。
6. 当恢复返回失败、没有留下新系统卷、检查与卸载均成功时，先确认没有活动客体，再运行 `sh install-clean.sh "$trial"`。参数为当轮板端输出的第二行相对目录名，保留开头的 ./。脚本核对试验目录、独占状态、磁盘身份、逻辑与分配大小、整盘 SHA-256 和失败标志，才会删除本轮新建的临时文件与空目录。成功恢复或记录不完整时不要使用该清理流程。意外断电会丢失 tmpfs 中的记录，须私下逐项核实文件归属，不能批量删除已有文件。所有试验结束后恢复临时启动脚本。两次失败试验均已清理，未改分区或设置开机任务。
