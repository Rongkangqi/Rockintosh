# 在 RK3576 上给 Monterey 恢复源加临时写入层

本轮沿用[原始 IPSW](INSTALL.md)及 Apple 的 21G115 恢复终端。上轮挂载只读系统卷时，asr 建立第二个目标卷后报 Read-only file system。为定位该错误，给 hdik 增加一个全新的临时文件，仍由只读 NBD 提供安装源。板上的 Buildroot 继续运行，macOS 运行在单核 AArch64 QEMU TCG 客体中，根仍是 md0。

## 实机确认的路径

|虚拟设备|用途|本轮观测|
|---|---|---|
|disk1|从工作机只读提供原始 DMG|/mnt8 仍有 read-only 标志，System.dmg 为 12,513,842,166 字节|
|disk0|512 MiB 内存盘|/mnt7 为 HFS+，用于存放 A1.shadow|
|disk2|板上新建的 24 GiB 稀疏测试文件|APFS 容器 disk3，初始卷 disk3s1。验证后观察到新建 disk3s2|
|disk4、disk5|hdik 连接的磁盘映像和合成的 APFS 容器|disk5s1 挂载到 /mnt9，标志为 apfs, local, journaled|

盘号是本轮结果。运行器逐个核对预置扇区，不能根据表格中的盘号在其他系统执行格式化。参考当前发行版的 hdik(8) 手册，-shadow 把对源映像的写入重定向到临时文件。恢复开始前该文件的逻辑长度为 15,757,312 字节。原始安装包仍以只读方式打开，NBD 和 QEMU 的源设备也保持只读。保留系统完整性与 ASR 默认验证，未传入抹盘选项。没有将任何真实块设备交给客体。

asr 仍报告无法初始化 DiskArbitration 和无法阻止空闲休眠。两项验证均返回 done，随后显示 Replicating。在[相隔约 30 秒的四次取样](shadow-progress.log)中，目标盘占用从 85,716 KiB 增至 105,968 KiB，临时盘从 294,460 KiB 增至 331,580 KiB。与上一轮对比，这次越过了只读错误发生的位置。分配量含文件系统开销，不能当成已恢复的有效数据量或完成百分比。用 [check_install.py](check_install.py) 和 [test_install_carrier.py](test_install_carrier.py) 可核对取样、脚本摘要及异常输入处理。

**阶段记录。** 这里只记录复制过程，尚未验证恢复结束、关机后读回、System 与 Data 配对、根卷认证或桌面启动。待恢复工具退出并检查目标卷后再判断结果。

## 如何复核

1. 按[安装介质测试](INSTALL.md#复核步骤)准备同一版私有输入、板端运行器和只读服务。另将 [install-shadow.sh](install-shadow.sh) 和 [install-monitor.sh](install-monitor.sh) 放到板端专用 m12 目录，文件须用 LF 换行。[run-a64.sh](run-a64.sh) 在执行前检查前者的摘要。另需 tmpfs 空闲超过 1 GiB，/userdata 独立 ext4 空闲超过 32 GiB。不得与其他试验共用活动目录。
2. 记录 UTC 时间，在板端 m12 运行 `sh local-session.sh install-shadow "$utc"`。使用该次输出第二行的 ./test.XXXXXX 作为 trial。运行时用 `sh install-monitor.sh "$trial"` 查看统计，不读取活跃的 APFS 内容。脚本检查文件身份、类型、大小和进程，读写次数覆盖所有虚拟盘。临时盘分配量包含 HFS+ 自身开销。ASR 所需时间随载荷和板速变化，保持供电与工作机连接，运行器上限为 12 小时。
3. 退出后须等待整盘散列和 NBD 清理完成。保存[安装介质测试](INSTALL.md)所列原始记录，保留本次 identity 和 disk-sha 供本地核对。不要发布安装包、磁盘镜像、临时层、试验路径、散列身份文件或完整串口。
4. [inspect_target.py](inspect_target.py) 仅用于已退出的本轮测试文件。工作机使用 Python 3.12、dissect.apfs 1.1 及其依赖。运行下列命令，使用已核实的 ADB 程序、端口、传输编号和该次板端目录。目录须为本次创建的私有目录。

```sh
python3 -B inspect_target.py --adb "$adb" --port "$port" --transport "$transport" \
    --stage "$stage/m12" --trial "$trial" > "$private_trial/inspected.json"
```

程序限制单次读取至 1 MiB，最多 512 次、累计 32 MiB。用 Base64 封装块数据，避免 Windows 端 ADB 把二进制里的 LF 改为 CRLF。结束时另在板上重算整个目标文件的 SHA-256，与虚拟机退出时的值比较。只输出卷序号、角色、卷组是否存在、快照计数、封印标志、少量已知文件的大小与版本匹配情况等。这个标志本身不能证明启动认证成功。工作机用原始 21G115 系统分区和前轮的三卷测试盘交叉检查过解析器。
