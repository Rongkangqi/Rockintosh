# 在 RK3576 上检查 Monterey 发行材料和系统卷封印

**21G115 的 Base System 通过卷自身的封印检查。完整 System 的计算值与发行包所列根摘要不同，尚未通过认证。** 三轮均从原始恢复 RAM 盘 md0 进入单用户终端，系统完整性保护开启。使用 DshanPi A1 板端的 Buildroot、单核 AArch64 QEMU TCG 和 2,816 MiB 客体内存。未从待检查的系统卷进入桌面。

[原始安装盘恢复](SHADOW.md) · [六卷布局](LAYOUT.md) · [输入准备](release_volumes.py) · [客体命令](release-test.sh) · [运行器](run-a64.sh) · [记录](release.log) · [复核](check_release.py) · [测试](test_release.py)

## 发行包与完整性元数据

1. [21G115 的安装包](MONTEREY.md)通过整包 SHA-256 核对。选用 vma2macosap 的 macOS Customer 身份。12 个不同的清单摘要均在同一份原始 IM4M 中各出现一次。这是字节对应关系，不能据此宣称 Apple 已完成签名验证。
2. 按 BuildManifest 和固定文件摘要复核 BaseSystemVolume、SystemVolume、Ap,SystemVolumeCanonicalMetadata 三份原始输入。两个卷载荷各为 229 字节的 IM4P。使用 asn1crypto 封装两份 Image4，每份均包含一个原始载荷和同一份 4,076 字节的原始票据，参考 [idevicerestore 的外层结构](https://github.com/libimobiledevice/idevicerestore/blob/master/src/img4.c#L640-L681)。逐项重新解码，确保内层票据与载荷完全不变。两个文件均为 4,319 字节，放在 32 MiB 的只读 HFS+ 介质中。不自行签名，不修改票据、载荷类型或系统的验证设置。
3. 独立读取两张原始 GPT。根据 [Apple File System Reference 对完整性元数据的说明](https://developer.apple.com/support/downloads/Apple-File-System-Reference.pdf#page=150)，以卷的事务编号查对象映射。Base System 的完整性元数据版本为 2、标志为 0、摘要类型为 SHA-256，偏移 128 处的 32 字节与 BaseSystemVolume 载荷一致。完整 OS 的原始安装卷无完整性对象，未封印。两张盘用途不同。
4. [Apple 的签名系统卷说明](https://support.apple.com/guide/security/signed-system-volume-security-secd698747c9/web)区分了安装时测量与引导时检查。下面分别记录文件摘要、卷自身的封印、带 Image4 的校验和封印试运行，不能把其中一项当作完整的启动验证。

## 实机记录

|模式|SCSI 读取次数|读取字节|写入请求|结果|
|---|---:|---:|---:|---|
|apfs-help|0|0|0|只挂载 md0。三个检查与封印工具的帮助命令返回 0，apfs_boot_util 不接受该帮助调用，返回 74 并报告无法识别挂载阶段|
|release-check|153,630|1,847,805,440|0|Base System 的两个文件及卷自身检查成功。带原始票据的调用不接受 csys 载荷|
|seal-dry|947,831|15,519,669,248|1|完整 System 计算至 100%，根摘要不匹配。复查仍未封印|

### Base System

两张只读介质分别是 A1Verify 和通过 NBD 提供的 Base System。后者在工作机侧有 153,617 次读请求、1,847,774,720 字节、零拒绝、正常断开。SCSI 还包含另一张介质的访问，计数口径不同。客体确认 A1Verify 上的文件大小，同时确认 disk2s1 的挂载标志包含 sealed 和 read-only，系统版本为 12.6、构建为 21G115。

* apfs_checkdigest 检查 sbin/launchd 和 usr/libexec/configd 均返回 0。未尝试在恢复环境运行这些程序。
* 卸载后用 apfs_checkseal 指定 Base.img4，工具报告不接受 csys，无法提取根摘要，返回 65。失败发生在类型处理环节，未证明签名通过或失败。
* 单独运行默认 apfs_checkseal，返回 0。这个结果只表示该工具完成卷自身检查，未证明 Base System 可以作为本机启动根。

### 完整 System

从[验证过的六卷布局](LAYOUT.md)复制出新的内存覆盖层。QEMU 暂停启动后检查原盘打开标志为只读，只有新副本可写。验证 System 挂载状态、系统版本并卸载，随后运行 Apple 的 apfs_sealvolume，选择试运行、显示进度、保留时间字段和核对原始 System.img4。原始 eMMC 文件和已有六卷覆盖层在退出后仍与先前的 SHA-256 匹配。

* 本次运行约 12 小时。初始文件系统树 2,321,561 条记录。进度从 1% 到 100% 均有记录，最后一条进度显示加入 1,956,896 条摘要。工具报告试算树有 3,822,201 条记录。
* 工具报告根摘要不匹配并返回 65。工作机复核串口中的期望值，确认它与发行包中原始 SystemVolume 的值完全相同。之后 apfs_checkseal 返回 65 并指出卷仍未封印。未要求工具接受差异，未提交或标记启动快照。
* 即使是试运行，仍观察到一次写请求。新副本的 QCOW2 映射和文件长度不变，但与试运行前有一个 4 KiB 数据块不同。两边该块的 APFS 对象类型低 16 位均为 2。独立读取的六卷清单、文件计数、三个程序的大小和 Data 标记与试验前一致。未把试验副本合并到任何磁盘。

## 复核和恢复

1. 沿用 [AArch64 恢复客体](A64.md) 和 [六卷测试](LAYOUT.md) 的专用环境。先保存临时启动脚本。工作机的私有目录中应有原始 os.raw 和 base.raw。使用 Python 3.12、dissect.apfs==1.1、asn1crypto==1.5.1。工作目录仅限本机访问，输出文件必须是全新路径。以下命令在项目的 a1-port 目录执行。

```sh
umask 077
python3 -B release_volumes.py "$ipsw" "$private" --output "$private/release.hfs" >"$private/release-check.json"
```

2. 在板端 m12 私有目录放入本版 run-a64.sh 作为 local-session.sh，另放 install-readback.sh、layout.sh、release-test.sh 和 release.hfs。每轮更新 UTC 时间，格式为 YYYY-MM-DDTHH:MM:SS。无辅助盘的工具测试运行 `sh local-session.sh apfs-help "$utc"`。
3. 工作机用以下命令接入 Base System。服务的空闲超时只对该固定摘要的 Base System 放宽。出现 ready 后在 90 秒内启动板端 `sh local-session.sh release-check "$utc"`。等待两端退出，将工作机最后一行的四个统计字段保存为本轮私有目录中的 nbd。确认 os.sock 和 export 已清理。

```sh
python3 -B readonly_nbd.py --base-seal --disk "$private/base.raw" --adb "$adb" --port "$port" --transport "$transport" --stage "$stage"
```

4. 本地试运行要求 install-stage 指向经过恢复和验证的 eMMC 测试文件，layout-stage 指向成功的六卷写入轮，trial 指向原始 ASR 记录。脚本验证前置条件后才复制覆盖层，当前目录须在 tmpfs，并保留至少 1 GiB 可用空间。运行 `sh local-session.sh seal-dry "$utc" "$trial" "$(cat "$trial/disk-sha")"`。不要给该试验连接外部磁盘。到达 100% 不代表摘要匹配。
5. 三轮分别保留 counts、samples、serial、sent、rc，后两轮另保留 release-check。最后一轮还需 access、before、checked、base-sha、layer-sha、source-sha、layout.qcow2。无活动客体时用 [inspect_layout.py](inspect_layout.py) 对新副本复核。下列 writer 为先前六卷写入轮的工作机目录，dry 为本次试运行目录，stage 为板上 m12 的绝对路径。

```sh
python3 -B inspect_layout.py --adb "$adb" --port "$port" --transport "$transport" \
    --stage "$stage" --trial "$trial" --writer "$dry" >"$dry/inspected.json"
python3 -B check_release.py --collect "$private" "$writer" "$help" "$base" "$dry"
```

6. 所有客体停止并确认文件摘要一致后，恢复原有临时运行器。保留原始 ASR 和六卷记录，试运行的覆盖层单独归档。板上临时目录在断电后消失。未改宿主引导、启动任务或真实分区。公开结果可使用 `python3 -B check_release.py` 与 `python3 -B test_release.py` 复核，私有介质、卷摘要和原始串口记录不随代码分发。

## 发行包内的安装元数据

[canonical_volume.py](canonical_volume.py) 只处理本版安装包中固定摘要的 Ap,SystemVolumeCanonicalMetadata。63 个 PBZE 数据块用 LZFSE 展开，得到 262,302,338 字节的 Apple Archive。核对整个归档及其两个文件的摘要。digest.db 为 173,834,240 字节，mtree.txt 为 88,467,854 字节。后者有 572,453 组 inode 和 siblingid 字段。本轮只保留未改动的 mtree.txt，并与前面两个 Image4 文件一起放到新的 128 MiB 只读 HFS+ 盘。没有把 digest.db 传给客体。

准备这张额外介质需要 lzfse，实测为 0.4.2.post1。先在工作机运行 `python3 -B canonical_volume.py "$ipsw" "$private/release.hfs" "$private/metadata.hfs"`，然后把 metadata.hfs 置于板上私有 m12 目录。封印试验新增模式为 seal-meta，使用与 seal-dry 相同的参数，每次从原有六卷布局重新复制覆盖层。只给原来的试运行增加发行包的 mtree.txt 参数，仍要求对照 System.img4。此项与前三轮独立。
