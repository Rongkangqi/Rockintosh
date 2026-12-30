# 在 RK3576 上恢复 Monterey 系统卷并验证本地根盘启动

板上的 21G115 恢复客体已把 Macintosh HD 恢复到 eMMC 上的私有虚拟盘。断开安装源后可读回版本和六个程序的大小。以该卷直接启动时，XNU 选中 disk1s2，因根卷认证失败而停止，未进入桌面。

本轮沿用[原始 IPSW](INSTALL.md)及 Apple 的 21G115 恢复终端。上轮挂载只读系统卷时，asr 建立第二个目标卷后报 Read-only file system。为定位该错误，给 hdik 增加一个全新的临时文件，仍由只读 NBD 提供安装源。板上的 Buildroot 继续运行，使用单核 AArch64 QEMU TCG。恢复和读回使用 md0，最后一次直接启动指定恢复出来的系统卷。

## 实机确认的路径

|虚拟设备|用途|本轮观测|
|---|---|---|
|disk1|从工作机只读提供原始 DMG|/mnt8 仍有 read-only 标志，System.dmg 为 12,513,842,166 字节|
|disk0|512 MiB 内存盘|/mnt7 为 HFS+，用于存放 A1.shadow|
|disk2|板上新建的 24 GiB 稀疏测试文件|APFS 容器 disk3，初始卷 disk3s1。验证后观察到新建 disk3s2|
|disk4、disk5|hdik 连接的磁盘映像和合成的 APFS 容器|disk5s1 挂载到 /mnt9，标志为 apfs, local, journaled|

盘号是本轮结果。运行器逐个核对预置扇区，不能根据表格中的盘号在其他系统执行格式化。参考当前发行版的 hdik(8) 手册，-shadow 把对源映像的写入重定向到临时文件。恢复开始前该文件的逻辑长度为 15,757,312 字节。原始安装包仍以只读方式打开，NBD 和 QEMU 的源设备也保持只读。保留系统完整性与 ASR 默认验证，未传入抹盘选项。没有将任何真实块设备交给客体。

asr 仍报告无法初始化 DiskArbitration 和无法阻止空闲休眠。两项验证均返回 done，随后显示 Replicating。在[相隔约 30 秒的四次取样](shadow-progress.log)中，目标盘占用从 85,716 KiB 增至 105,968 KiB，临时盘从 294,460 KiB 增至 331,580 KiB。与上一轮对比，这次越过了只读错误发生的位置。分配量含文件系统开销，不能当成已恢复的有效数据量或完成百分比。用 [check_install.py](check_install.py) 和 [test_install_carrier.py](test_install_carrier.py) 可核对取样、脚本摘要及异常输入处理。

## 恢复结果

**asr restore 返回 0，指定 disk3s2 为恢复结果。** 进度到达 100，卸载 /mnt9 和 hdik 弹出均成功，临时文件最终为 524,063,744 字节。HFS+ 报过 VeryLowDisk，临时盘分配达到 512 MiB。卸载临时盘后，fsck_apfs -n 检查了 disk3s1、disk3s2 及底层容器，三者均报告正常，退出码为 0。最后 /mnt8 卸载成功。板载 ext4 上的目标为 24 GiB 私有稀疏文件，实际分配 15,293,075,456 字节。保留该文件供后续测试。

|离线盘点|初始 A1Target|新恢复的 Macintosh HD|
|---|---:|---:|
|APFS 槽位|0|1|
|卷角色值|0|1（System）|
|卷组字段|空|空|
|快照数|0|1|
|封印标志|无|无|
|文件、目录、符号链接|0、0、0|367,099、128,025、6,944|
|卷分配块数|5|3,730,606|

[离线程序](inspect_target.py)分 196 次读取 802,816 字节，独立读出 21G115。文件、目录、符号链接数量与源卷一致。launchd、dyld、Finder 的大小也一致。这些检查没有逐个比较全部文件。fsck 日志把唯一快照标为 com.apple.asr 开头。普通复制快照不能证明已建立签名系统卷。盘中仍无配对的 Data 卷和 Preboot 卷。关于系统卷启动验证，参见 [Apple 平台安全说明](https://support.apple.com/guide/security/signed-system-volume-security-secd698747c9/web)。

### 时间与连接记录

- 本轮约 18 小时 30 分钟。原先给实验设了 12 小时上限，实机持续有读写，故延长了本次任务的观察窗口。原 GNU timeout 计时进程被暂时挂起，独立限时监视程序记录了 Linux 子进程的终止状态后恢复原计时进程。旧计时器返回 124，QEMU 的原始等待状态为 0。核对程序分别保留这两项，同时要求客体恢复、检查、卸载以及结束标志完整。新运行器将本模式上限直接设为 36 小时，无须复现中途延时操作。
- NBD 报告 1,515,189 次读、179,933,572,608 字节，拒绝次数为零。计数包括压缩源的重复读取。ASR 返回和内层卸载成功后，客体长时间只检查目标卷。工作机的只读服务因 900 秒空闲超时退出，退出码 1，未收到 NBD 断开请求。已确认套接字和临时导出文件清除，原始记录中保留 disc=0。后续可用 --long-restore 覆盖目标检查时间。
- [脱敏记录](install.log)的 rc 表示运行器记录的外层状态，child_wait 表示另行取得的子进程等待状态，asr 表示客体恢复工具状态。服务空闲超时另有 transport_timeout 字段。零写入要求仅用于下一轮的只读验证和直接启动试验。

## 断开安装源后重新启动客体

首轮恢复结束后不再提供 NBD。两次都由板载 Buildroot 从临时工作目录启动新的 QEMU 客体，只连接同一块 eMMC 文件虚拟盘。测试前后分别计算并比对整个目标的 SHA-256，值均未改变。原系统分区和开机配置未改动。

|启动试验|根设备|SCSI 读次数|读取字节|写次数|结果|
|---|---|---:|---:|---:|---|
|install-readback|md0|911|3,707,392|0|只读挂载 disk1s2，读回版本、六项文件大小，正常卸载|
|install-boot|disk1s2|845|3,437,056|0|尝试挂载 Macintosh HD，内核因根卷认证失败而 panic|

**读回。** 只有一块外接虚拟盘时，disk0 是底层存储，disk1 是合成容器。读到 macOS 12.6、21G115。launchd、dyld、configd、Finder、loginwindow、WindowServer 分别为 976,336、2,177,216、1,214,560、22,958,944、2,754,560、221,408 字节，逐项匹配[源卷观测](MOUNT.md)。这些是 stat 结果，没有运行图形程序。

**直接启动。** [参数生成程序](install_args.py)使用已核验的 mapped.args 生成新的启动参数页，只把根设备从 disk1s1 改为 disk1s2。沿用原版 21G115 内核、系统模块和先前核验的 SystemVolume 载荷，不加载恢复 RAM 盘，不改动 Apple 文件。实机输出 `BSD root: disk1s2`，随后尝试挂载 Macintosh HD。记录显示该卷未加入卷组，未取得所需的 system-volume-auth-blob，最终 `rootvp not authenticated`。未观察到 EL0 返回或 launchd。参见[直接启动记录](install-boot.log)和[检查程序](check_install_boot.py)。此处 0 表示外层测试程序正常退出，客体实际发生了内核 panic。

**下一步所缺的输入。** 恢复单个卷后仍需由正常安装流程创建卷组和预启动内容，并提供匹配的、可验证的启动交接。现有恢复 RAM 盘没有 diskutil。[Pectin 的准备流程](https://github.com/Cosmo/pectin/blob/main/tools/prepare/README.md)在 Apple Silicon Mac 上构建卷组和独立的 iBoot 容器，可参考其准备顺序。[QEMU 的 VMApple 文档](https://www.qemu.org/docs/master/system/arm/vmapple.html)要求已安装的 macOS 12 虚拟机、Apple Silicon 和 macOS 宿主。这里使用的是自定义 virt 机型，目前没有实测证明相关产物可以直接在 RK3576 上启动。完整 macOS 中的以太网、Wi-Fi、HDMI 输入输出和其他外设仍待验证。

## 如何复核

1. 按[安装介质测试](INSTALL.md#复核步骤)准备同一版私有输入、板端运行器和只读服务。对该轮的 install_carrier.py 命令追加 --long-restore。另将 [install-shadow.sh](install-shadow.sh) 和 [install-monitor.sh](install-monitor.sh) 放到板端专用 m12 目录，文件须用 LF 换行。[run-a64.sh](run-a64.sh) 在执行前检查前者的摘要。另需 tmpfs 空闲超过 1 GiB，/userdata 独立 ext4 空闲超过 32 GiB。不得与其他试验共用活动目录。
2. 记录 UTC 时间，在板端 m12 运行 `sh local-session.sh install-shadow "$utc"`。使用该次输出第二行的 ./test.XXXXXX 作为 trial。运行时用 `sh install-monitor.sh "$trial"` 查看统计，不读取活跃的 APFS 内容。脚本检查文件身份、类型、大小和进程，读写次数覆盖所有虚拟盘。临时盘分配量包含 HFS+ 自身开销。ASR 所需时间随载荷和板速变化，保持供电与工作机连接，本模式的运行器上限为 36 小时。
3. 退出后须等待整盘散列和 NBD 清理完成。保存[安装介质测试](INSTALL.md)所列原始记录，另保留本次 identity、disk-sha 和板端 m12 下的 install-stage 供本地核对。不要发布安装包、磁盘镜像、临时层、试验路径、散列身份文件或完整串口。
4. [inspect_target.py](inspect_target.py) 仅用于已退出的本轮测试文件。工作机使用 Python 3.12、dissect.apfs 1.1 及其依赖。运行下列命令，使用已核实的 ADB 程序、端口、传输编号和该次板端目录。目录须为本次创建的私有目录。

```sh
python3 -B inspect_target.py --adb "$adb" --port "$port" --transport "$transport" \
    --stage "$stage/m12" --trial "$trial" > "$private_trial/inspected.json"
```

程序限制单次读取至 1 MiB，最多 512 次、累计 32 MiB。用 Base64 封装块数据，避免 Windows 端 ADB 把二进制里的 LF 改为 CRLF。结束时另在板上重算整个目标文件的 SHA-256，与虚拟机退出时的值比较。只输出卷序号、角色、卷组是否存在、快照计数、封印标志、少量已知文件的大小与版本匹配情况等。这个标志本身不能证明启动认证成功。工作机用原始 21G115 系统分区和前轮的三卷测试盘交叉检查过解析器。

5. 若要准备脱敏记录，保存每轮服务的统计行到 nbd。只在 NBD 服务明确报告空闲超时时另存一行 1 到 timeout 文件。旧计时器状态为 124 的当次实验另有 extra/clock 和 extra/wait 两份独立记录。任何缺少这类证据的超时、手动中断或失败的检查都不应当作本次结果。普通新运行器正常退出时无须这两个文件。
6. 将 [install-readback.sh](install-readback.sh) 放在同一私有 m12 目录。先保存该轮试验信息，再运行下列板端命令。使用当前 UTC 时间，trial 指向完成恢复的试验相对目录。脚本要求 install-stage 指向独立 /userdata 文件系统中本次新建的目标，核对权限、文件身份、大小、已分配扇区与摘要。禁止连接安装源。每轮结束后核对其 before、checked、serial、counts、samples、rc。读回轮仍用已验证的恢复 RAM 盘作为根。

```sh
digest=$(cat "$trial/disk-sha")
sh local-session.sh install-readback "$utc" "$trial" "$digest"
```

7. 从[发行版准备步骤](MONTEREY.md)得到同版本的 mapped.adt、mapped.args、mapped.payload、system.tc。在工作机使用 `python3 -B install_args.py "$private"` 新建 restored.args，将这五个文件仅传到板端私有目录。更新 UTC 时间，在板端执行 `sh local-session.sh install-boot "$utc" "$trial" "$digest"`。这是隔离客体的根盘测试，未改变板子开机程序。看见 panic 时监测程序等 10 秒后停止客体。单纯的外层返回 0 不代表 macOS 已启动。
8. 工作机使用 `python3 -B check_install.py --collect "$info" "$target" "$volume" "$shadow" "$readback"` 检查前面三轮、临时写入轮和读回轮，参数均为私有记录目录。支持只复核前 3 或 4 轮。直接启动使用 `python3 -B check_install_boot.py --collect "$boot"`。已发布的结果可直接运行 verify.py 和 test_install_carrier.py 检查。
9. 不应对这块系统盘使用 install-clean.sh。将 install-stage 文件内容、恢复轮私有记录及身份核对信息存放在受控位置。板端 /tmp 中的输入和标记随断电消失。再次使用前需要重建原私有环境，逐一核对原目录、设备号、文件 inode、属主、硬链接数和散列，再还原这次试验的标记与记录。若有差异应停止附加，保留原文件。完成测试后恢复之前的临时运行器，保留目标文件，板载系统的启动配置不变。
