# 在 RK3576 上实测 APFS System、Data 角色与卷组

本轮在 DshanPi A1 的 Buildroot 中启动单核 AArch64 QEMU TCG，使用 21G115 的原始恢复 RAM 盘。要解决的问题是[直接启动时缺少卷组](SHADOW.md)。先用独立的空盘测试能否创建角色，再单独对已恢复的本地系统卷做只读查询。三轮的根设备都是 md0。

[运行器](run-a64.sh) · [已恢复盘的只读接入检查](install-readback.sh) · [实测数据](groups.log) · [核对程序](check_groups.py) · [测试](test_groups.py)

## 同样的卷名，不同的角色值

在 21G115 随附的 diskutil(8) 手册中，apfs addVolume 的 S 和 D 分别表示 System 和 Data。恢复盘的 newfs_apfs(8) 手册给 -R 列出了 b、r、v。为核对两者是否采用相同的参数约定，我们在实机上启动两个全新的客体，各接入一块新建的 1.5 GiB 内存稀疏盘。两轮均未连接 eMMC 目标文件和 NBD 安装源。

|模式|首卷|对 A1System、A1Data 传入的参数|卷头的三个角色值|存在非空卷组标识的卷数|
|---|---|---|---|---:|
|role-pair|Preboot|大写 S、D|16、448、640|0|
|role-case|Preboot|小写 s、d|16、1、64|0|

两轮先检查 md0、唯一磁盘与首扇区标记，再用 newfs_apfs 在空盘创建 Preboot。确认合成的 disk1 存在后用 -A 追加两卷。卷名与命令顺序保持相同。两轮所有创建命令都返回 0，均出现 disk1s1、disk1s2、disk1s3。每轮 191 次读、1,051,136 字节，94 次写。fsck_apfs -n 确认三个卷与容器均正常。两份盘面均先比对板端和工作机计算的完整 SHA-256，再用独立解析器读取容器和卷超级块。

按 [Apple File System Reference 的角色定义](https://developer.apple.com/support/downloads/Apple-File-System-Reference.pdf#page=63)，System 为 1，Data 为 1 左移 6 位，也就是 64。这里只依据记录中的实际数值做判定，不推定所有版本的 newfs_apfs 都接受相同字符。卷组依据[卷超级块中的 apfs_volume_group_id](https://developer.apple.com/support/downloads/Apple-File-System-Reference.pdf#page=59)独立判断。只有角色正确、两个标识非空且相同才计为配对。小写组有期望的两个角色，尚未配对。

## 在已恢复卷上只读查询

另一次新启动只连接 [eMMC 上保存的 24 GiB 测试文件](SHADOW.md)，不接 NBD。客体只读挂载 disk1s2，确认挂载标志。测试前后都在板端计算整个文件的 SHA-256，均等于恢复结束时的记录。这轮 SCSI 读取 1,541 次、6,287,872 字节，零写入。

|命令|状态|观察|
|---|---:|---|
|系统卷里的 diskutil apfs listVolumeGroups disk1|137|恢复盘中没有该程序。系统卷上的原版程序为 1,143,776 字节。直接运行时 AMFI 报告当前信任缓存没有对应平台程序，系统策略拒绝执行，收到信号 9|
|恢复盘的 apfs.util -p /dev/disk1s2|255|输出卷名 Macintosh HD。保留原始返回码，未据此认定可以管理卷组|
|恢复盘的 apfs_checkseal /dev/rdisk1s2|65|在成功卸载后以默认检查运行。工具明确指出该卷无封印，不能验证封印|

这轮没有改变系统完整性保护、签名检查或卷内容。21G115 的 diskutil(8) 手册在 apfs addVolume 下描述了 -groupWith 参数。本次未能运行 diskutil 查询，不能把缺少查询结果解释成零个卷组。卷组字段为空的结论另有[恢复后离线清点](SHADOW.md)和本轮内核挂载消息支持。没有证据表明只补一个空 Data 卷就能完成系统安装或通过根卷认证。

## 复核方法

1. 沿用[恢复终端和内存盘的准备步骤](MOUNT.md)，将本版 run-a64.sh 放在板端专用 m12 目录作为临时 local-session.sh。每轮核对无其他客体，保留当前启动配置，禁止额外连接硬盘。内存盘试验要求临时文件系统空闲超过 1,835,008 KiB。
2. 在 m12 先运行 `sh local-session.sh role-pair "$utc"`，utc 是按 YYYY-MM-DDTHH:MM:SS 表示的 UTC 时间。核对第二行试验目录对应的 serial、counts、samples、rc、roles.raw、disk-sha。只在工作机上私下保留这些文件。核对整盘散列并确认客体退出后，释放本次新建的内存盘。更新 UTC 时间，再用 role-case 重复一次。
3. 对通过[恢复与读回验证](SHADOW.md)的目标，在同一板端目录放入配套的 install-readback.sh。使用恢复完成的那一轮相对目录名作为 trial。保持安装源断开，执行 `sh local-session.sh group-tools "$utc" "$trial" "$(cat "$trial/disk-sha")"`。取回 serial、counts、samples、rc、before、checked，检查客体退出和摘要一致。完成后恢复先前的临时入口。
4. 工作机使用 Python 3.12 和 dissect.apfs 1.1 及其依赖。运行 `python3 -B check_groups.py --collect "$upper" "$lower" "$tools"`，参数依次是上述三轮的本地记录目录。复核公开记录只需运行 `python3 -B check_groups.py` 与 `python3 -B test_groups.py`，不需要 Apple 镜像。
