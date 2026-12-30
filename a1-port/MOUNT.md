# 在 RK3576 的 Monterey 恢复终端挂载发行镜像

在百问网 DshanPi A1 上，Buildroot 启动单核 AArch64 QEMU TCG。三次全新启动都从原始 21G115 恢复 RAM 盘 md0 进入单用户终端，均报告系统完整性保护已开启。通过虚拟 xHCI 把 **完整系统盘和 Base System 分别挂为只读副盘**，读完由客体执行 umount。三次合计 6,422 次 SCSI 读，零写入。两次尝试从系统盘运行命令都被安全策略拒绝。尚未从这两张盘启动到 macOS 桌面。

[板端脚本](run-a64.sh) · [脱敏记录](m12-mount.log) · [核对程序](check_m12_mount.py) · [反例测试](test_m12_mount.py) · [磁盘布局](monterey-volumes.log)

## 两张盘的区别

|试验|客体观测|SCSI 读次数|读取字节|写次数|
|---|---|---:|---:|---:|
|os-read|Macintosh HD，只读|376|1,530,880|0|
|os-tools|Macintosh HD，只读，读取两个程序并尝试运行|346|1,408,000|0|
|base-read|macOS Base System，只读且显示 sealed|5,700|23,337,984|0|

三次都识别到 disk1s1，挂到 /mnt8 后进入相应目录。各次 NBD 比 SCSI 多读一次 512 字节的初始探测，服务端均正常断开、没有拒绝请求。Base System 检查最近改动的容器状态花了约三分钟，挂载前可在 counts 中看到读次数增长。

在两张盘上读取 SystemVersion.plist 都得到 macOS 12.6、构建 21G115。下表记录客体 stat 得到的字节数，已用独立的 APFS 解析器逐项复核。

|文件|系统盘|Base System|
|---|---:|---:|
|/sbin/launchd|976,336|484,816|
|/usr/lib/dyld|2,177,216|735,424|
|/usr/libexec/configd|1,214,560|591,968|
|Finder.app 主程序|22,958,944|未测|
|loginwindow.app 主程序|2,754,560|未测|
|SkyLight 内的 WindowServer|221,408|未测|

Base System 的 Applications 目录列出了 DiagsLoader 和 Safari。两张盘各有一个 System 角色卷，未发现卷组和快照。按 [Apple APFS 参考手册](https://developer.apple.com/support/downloads/Apple-File-System-Reference.pdf) 的 apfs_incompatible_features 定义，系统卷为 0x01，Base System 为 0x21。后者含有 0x20 的封印标志，和客体 mount 输出一致。这个标志本身不能证明已通过启动时的[签名系统卷验证](https://support.apple.com/guide/security/signed-system-volume-security-secd698747c9/web)。这三次仍报告缺少启动交接中的 system-volume-auth-blob。

## 文件内容和执行结果

恢复盘的 cksum 读取了系统盘上的两个程序。工作机通过 [dissect.apfs](https://github.com/fox-it/dissect.apfs) 读取同一分区，再计算 POSIX cksum。两端读出的长度和校验值一一相符。7-Zip 22.01 可以列目录，单独提取 uname 时报告 Data Error，未用该次输出作为校验依据。

|系统盘路径|字节|POSIX cksum|在恢复终端执行 chroot /mnt8 后的观测|
|---|---:|---:|---|
|/usr/bin/uname|150,480|78922715|AMFI 报告加固运行时不允许在 chroot 中执行，状态 137|
|/usr/bin/sw_vers|150,880|3098410067|AMFI 报告当前信任缓存中无对应平台程序，安全策略拒绝执行，状态 137|

两个进程均被信号 9 终止。此处没有执行成功的系统盘命令。上轮 [uname 成功记录](A64.md) 来自恢复盘自身。校验值用于复核读取内容，不能用于证明代码签名或系统卷认证。保留系统完整性、程序签名和卷认证检查，未编辑 Apple 程序。

## 用恢复工具创建 APFS 辅助卷

每轮各建一个全新的内存稀疏文件作为唯一的 USB 测试盘。此时没有连接 Windows 上的镜像，未暴露主机的块设备。脚本先检查启动根、设备节点和预写的首扇区标记，才允许执行 newfs_apfs。首次在底层存储创建 Preboot，再用 -A 追加其他卷。以下结果均来自独立的恢复客体。

|试验|容量|追加目标|命令结果|取回磁盘后读取的角色值|
|---|---:|---|---|---|
|role-store|1 GiB|底层 rdisk0|两次追加均返回 66，底层磁盘未被识别为容器|Preboot 16|
|role-small|1 GiB|合成的 disk1|追加 Recovery 成功，VM 返回 73，内核报告槽位 2 已达上限 2|Preboot 16、Recovery 4|
|roles|1.5 GiB|合成的 disk1|三次创建均成功，读取 191 次，写入 94 次|Preboot 16、Recovery 4、VM 8|

[Apple APFS 规范](https://developer.apple.com/support/downloads/Apple-File-System-Reference.pdf)将 nx_max_file_systems 与容器容量关联，每 512 MiB 一个名额，不足一份向上取整，另有总数上限。这里直接读取了各盘 NXSB 容器头的该字段，分别为 2、2、3。每个卷的角色均通过卷头中的数值独立确认。恢复工具在每一轮结束时用 fsck_apfs -n 检查所有已创建的卷及其容器。取回的私有盘副本与板端文件的完整 SHA-256 一致。

这些是空的辅助卷，尚无 System/Data 配对、可用的引导文件或系统快照。它们没有写入 eMMC。板端临时盘在核对后已清理，原来的 Buildroot 仍在运行。

## 显示与外设驱动的范围

对同一版发行盘的清点分两层。首先核对两个卷上 AppleVirtualGraphics、AppleParavirtGPU 和 AppleVirtIO 的 Info.plist。系统盘在各自的 Contents/MacOS 目录有同时包含 x86_64 与 arm64 的程序。在 Base System 对应三个路径没有找到独立程序，保留的匹配信息不能证明驱动已加载。

然后用 [内核清点程序](check_m12_io.py) 核对这次实际加载的 KernelCache。其预链接元数据有 AppleParavirtGPUARM 与 ParavirtMapperDevice，分别匹配 ARM 设备树中的图形和 IOSurface 设备。系统盘 AppleVirtualGraphics 的 PCI 配置包含 Bochs 帧缓冲匹配，内核缓存的匹配表中未找到 AppleBochVGAFB。没有据此推断简单添加一块虚拟 PCI 显卡就能显示桌面。对本机的证明仍限于[已有帧缓冲显示试验](MONTEREY.md#补充实测)和 [VirtIO 队列试验](MONTEREY-IO.md)。

使用 `python3 -B check_m12_io.py --inputs "$private"` 检查已知 KernelCache.raw，磁盘上的驱动范围由下方 --offline 步骤核对。

## 安装边界

随系统盘提供的 21G115 手册 asr(8) 的 ROSV Volume Groups 小节区分单卷来源和已配对的来源。单卷恢复不能指望自动得到配对的 Data 卷，恢复到已有卷组还可能删除原有 Data 卷。因此本轮没有对任何现有卷执行 asr restore。diskutil(8) 的 apfs addVolume 提供 -groupWith。恢复 RAM 盘的 usr/sbin 下有 asr 和 asr_ramdisk，没有 diskutil。离线检查确认另外两张镜像都包含 diskutil、asr、diskarbitrationd 及其启动清单，检查项见 INSTALL_SIZES。磁盘里的程序还没有在它们所属的系统环境中启动。

[参考项目 Pectin 的安装器](https://github.com/Cosmo/pectin/blob/main/tools/prepare/README.md)在 Mac 上准备卷组和独立的 iBoot 容器。[QEMU 文档中的 VMApple 路径](https://www.qemu.org/docs/master/system/arm/vmapple.html)也从已安装的 macOS 12 虚拟机出发。这两种流程和本试验的 virt 机型不同。下一道关口是通过正常安装或恢复流程取得配对的 System 与 Data、有效的预启动内容和通过认证的启动交接。需要能验证的已安装环境，单靠复制发行盘或建立几个空卷仍不够。板载网卡、Wi-Fi、HDMI、图形加速等是否在完整 macOS 中工作，仍须分别实测。

## 如何复核

只在有权使用对应系统素材的环境中操作。公开仓库和压缩包不含 Apple 文件、磁盘镜像或完整客体日志。普通验收只需运行 `python3 -B check_m12_mount.py` 与 `python3 -B test_m12_mount.py`，也已接入 verify.py。

1. 按 [Monterey 准备说明](MONTEREY.md) 取得经完整哈希校验的 os.raw、base.raw，按 [AArch64 准备说明](A64.md) 准备私有 tmpfs 工作区、m12-a64-qemu、未修改的恢复盘、tty.args 与离线运行器。确认没有其他试验占用 m12/active，tmpfs 剩余空间大于 1.75 GiB。保存原有临时启动脚本，将 run-a64.sh 放在板上 m12/local-session.sh。所有板端启动命令都在该私有 m12 目录运行。UTC 时间参数形如 2026-12-30T02:00:00，每次使用实际 UTC 时间。
2. 在工作机新建隔离的 Python 3.12 环境，另装 `dissect.apfs==1.1`。独立检查使用 `python3 -B check_m12_mount.py --offline "$private" --cksum "$cksum"`，指定包含两张原始 GPT 的私有目录及 POSIX cksum 程序路径。检查只读打开文件，按固定分区边界取数据，先核对整盘散列和布局。
3. 每轮只连接一张盘。在工作机执行下方命令，disk 取 os.raw 或 base.raw。出现 ready 和正确长度后，在 90 秒内从板端启动对应模式。终端输入来自本项目的固定串口命令，不接入交互式网络服务。

```sh
python3 -B readonly_nbd.py --adb "$adb" --port "$port" --transport "$transport" --stage "$stage/m12" --disk "$private/$disk"
```

4. 板端分别对 os.raw 运行 `sh local-session.sh os-read "$utc"`、`sh local-session.sh os-tools "$utc"`，对 base.raw 运行 `sh local-session.sh base-read "$utc"`。各轮独立重启客体和 NBD 服务。记录试验第二行输出的相对目录，保存 serial、counts、samples、rc。把当轮 NBD 服务退出时的 reads、bytes、rejected、disc 一行保存为同目录 nbd 文件。等待服务清理套接字与导出文件再继续。原始串口日志及临时导出名不得上传。
5. 确认没有 NBD 服务和上轮客体，单独运行 `sh local-session.sh role-store "$utc"` 作对照，再分别运行 `sh local-session.sh role-small "$utc"` 和 `sh local-session.sh roles "$utc"`。三种模式各自只在 tmpfs 创建一个新的空盘，不需要指定任何目标设备。除上述四个试验文件外，把每轮的 roles.raw 私下取回复核，复制前后核对 SHA-256。不得把真实块设备、已有数据盘或别的镜像接入这三种模式。
6. 在有 dissect.apfs 的工作机环境中运行 `python3 -B check_m12_mount.py --collect "$os_read" "$os_tools" "$base_read" "$roles" "$control" "$small"`。六个参数分别为本地对应试验目录，最后两个依次为 role-store、role-small。输出仅含固定字段。虚拟时钟与调度计数可有变化。核对完成并确认没有客体后，仅清理本次新建且已核实归属的临时文件，恢复原有的 local-session.sh。未设置开机任务，正常重启会释放私有 tmpfs。
