# 在板载 Monterey 系统盘上分层测试 APFS 卷布局

在百问网 DshanPi A1 的 Buildroot 中，用单核 AArch64 QEMU TCG 复用[已恢复的 24 GiB 虚拟盘](SHADOW.md)。系统版本为 macOS 12.6，构建号 21G115。没有接入安装介质、NBD 或任何宿主块设备。板子本身未重启。

[启动脚本](run-a64.sh) · [原盘校验](install-readback.sh) · [分层接入与客体命令](layout.sh) · [离线读取](inspect_layout.py) · [脱敏记录](layout.log) · [复核](check_layout.py) · [测试](test_layout.py)

## 实机结果

**Data 文件跨客体重启读回成功。直接从 System 启动仍在根卷认证处停止，尚未进入桌面。** 三轮均在板上执行，使用同一份 eMMC 底盘。每次都启动新的 QEMU 进程，原盘完整摘要在三轮前后都与 ASR 结束时一致。

|模式|根设备|覆盖层|SCSI 读次数|读取字节数|写次数|客体结果|
|---|---|---|---:|---:|---:|---|
|layout-write|md0|新建、可写|6,124|217,981,440|89|新增四卷，标记写入、读取和全盘检查成功|
|layout-read|md0|复用、只读|580|2,351,616|0|两个卷均只读，读回相同标记，两次卸载成功|
|layout-boot|disk1s2|复用、只读|375|1,511,936|0|选中 System，根卷认证失败，内核 panic|

前两轮使用原始恢复 RAM 盘，均报告 SIP 开启。第二轮与第三轮的覆盖层摘要均等于首轮退出时的摘要。第三轮移除 RAM 盘，使用与[上一次直接启动](SHADOW.md)相同的内核、设备树、信任缓存和根设备参数。前后都报告卷未配对、缺少根快照数据和 system-volume-auth-blob，最终出现 `rootvp not authenticated`。两次均未进入 EL0。监测程序在看到 panic 后按计划退出，进程返回 0 不代表客体已启动成功。

第一轮在恢复终端用 mount_apfs 只读挂载 disk1s2，核对版本并卸载。随后以 newfs_apfs 的 -A 选项向既有容器追加四个卷，参数依次是小写 d、b、r、v。未对原有卷执行格式化。检查所有设备节点及 Data 的挂载标志后，在新卷的根目录以禁止覆盖的方式创建 .a1-data，写入固定的非敏感标记，读回并卸载。fsck_apfs -n 对六个卷和容器全部报告正常。串口输入 1,247 字节，全部取出，未报告 FIFO 满。

|设备|用途|APFS 角色数值|快照数|文件数|
|---|---|---:|---:|---:|
|disk1s1|原有空卷 A1Target|0|0|0|
|disk1s2|Macintosh HD|1|1|367,099|
|disk1s3|A1Data|64|0|1|
|disk1s4|Preboot|16|0|0|
|disk1s5|Recovery|4|0|0|
|disk1s6|VM|8|0|0|

卷头字段按 [Apple File System Reference](https://developer.apple.com/support/downloads/Apple-File-System-Reference.pdf#page=59) 读取。结合[空白盘角色试验](GROUPS.md)，这次在已有 System 的容器中追加 Data 也没有自动配对。六个卷的卷组字段均为空，System 无封印，只有一份 ASR 快照。辅助卷仍为空。System 的 128,025 个目录、6,944 个符号链接、launchd、dyld、Finder 文件大小和版本均与分层前一致。这里只核对了选定项目。

## 数据写到哪里

* eMMC 上的原盘文件与恢复轮的身份、大小、占用扇区、权限及完整 SHA-256 必须匹配。QEMU 的 file 和 raw 两层都指定只读。用 -S 暂停启动，通过 /proc 中的设备号、inode 和实际打开标志核对两个文件，再以 QMP 让客体继续。检查失败即请求退出。每次退出后重新计算整个原盘的摘要。
* 仅第一轮的 QCOW2 层可写，位于板端私有 tmpfs，文件大小上限为 256 MiB。空文件 196,992 字节，退出后 2,686,976 字节，34 个客体簇有映射。后两轮把这一层也设为只读，要求摘要与第一轮结束时一致。SCSI 写入次数是客体请求数，不能将它解释成原盘写入次数。
* 离线程序按 [QEMU 的 QCOW2 格式](https://www.qemu.org/docs/master/interop/qcow2.html#cluster-mapping)读取本次固定的 v3 格式，检查簇引用、边界与引用计数，拒绝压缩簇、内置后备路径、内部快照和未知布局。未分配簇从同一块已核对的原盘取数，显式零簇不回退到原盘。程序独立从 APFS 读取了 204 个 4 KiB 块，146 个来自板端原盘，58 个来自覆盖层，共 835,584 字节。其中包括对 Data 标记的内容核对。该程序仅支持本试验格式。
* 使用 Ubuntu SDK 的 qemu-io 写入两处测试数据和一处显式零簇，qemu-img check 验证通过。独立读取程序也通过了跨 64 KiB 簇和跨 512 MiB 二级表边界的对照。实际试验的覆盖层及串口原文仅保留在私有工作区。

## 复现与恢复

1. 先完成[原盘准备与证据保存](SHADOW.md)，沿用同一份恢复轮记录、私有 m12 目录和运行环境。运行器只接受本项目的固定板型、构建和盘面。保留原来的临时 local-session.sh，试验期间将本版 run-a64.sh 作为 local-session.sh 放在该目录，同时放入 install-readback.sh、layout.sh 和下步新生成的 empty.qcow2。m12 应位于 tmpfs，属主为 root，目录权限 0700，至少留出 1 GiB 可用空间。确保无其他试验在运行。
2. 在独立的空目录中使用 Ubuntu SDK 的 qemu-img 8.2.2。检查空盘大小、摘要和格式后将其复制到板端。文件不含原盘路径，运行器按块节点显式关联。若摘要不同，停止并核对工具版本和参数。

```sh
umask 077
test ! -e empty.qcow2 && test ! -L empty.qcow2 || exit 1
qemu-img create -f qcow2 -o compat=1.1,cluster_size=65536,lazy_refcounts=off empty.qcow2 25769803776
qemu-img check -f qcow2 empty.qcow2
echo 'c1b06086b173c86242dab51cbc7c3196079e00c91767270785b7669c518c4437  empty.qcow2' | sha256sum -c -
```

3. 在板端 m12 目录中令 trial 指向原始 ASR 的 ./test.XXXXXX 目录。每条命令单独执行，在每次启动前从工作机更新 utc，格式为 YYYY-MM-DDTHH:MM:SS。先检查上一轮已经结束且证据完整。第一轮耗时包含整个容器的只读检查。layout-stage 保存了第一轮目录名，启动后续轮次前不要更改它。

```sh
digest=$(cat "$trial/disk-sha")
sh local-session.sh layout-write "$utc" "$trial" "$digest"
sh local-session.sh layout-read "$utc" "$trial" "$digest"
sh local-session.sh layout-boot "$utc" "$trial" "$digest"
```

4. 每轮保留 serial、counts、samples、rc、before、checked、access、base-sha、layer-sha 到各自的私有工作机目录，首轮还需取回 layout.qcow2。仅在客体已经退出时执行离线检查。工作机使用 Python 3.12 和 dissect.apfs==1.1，stage 是板端 m12 目录的绝对路径，trial 仍指原始 ASR 轮，writer、reader、boot 是这三次新试验对应的本地目录。运行器关停时最后一次进入 EL0 可能尚未返回，允许 EL0 进入次数与返回次数相等或多一次。

```sh
python3 -B inspect_layout.py --adb "$adb" --port "$port" --transport "$transport" \
    --stage "$stage" --trial "$trial" --writer "$writer" >"$writer/inspected.json"
python3 -B check_layout.py --collect "$writer" "$reader" "$boot"
```

5. 公开结果可直接运行 `python3 -B check_layout.py` 和 `python3 -B test_layout.py` 复核，不需要私有镜像。复核程序核对这批观察到的成功及失败结果。若后续能进入用户空间，应为新结果保存独立证据。
6. 退出后核对无 QEMU 进程、无活动会话，恢复原有临时运行器。断电会清空板端 tmpfs，原有 eMMC 文件仍在。跨断电重建先遵循 [SHADOW.md](SHADOW.md) 恢复私有运行环境，核对底盘身份和摘要，再恢复首轮私有目录、校验记录、覆盖层及 layout-stage，重新校验属主和权限。也可在全新临时环境从原盘重新做首轮。不要合并覆盖层到原盘，不要清理原始 ASR 目录。本轮只验证客体重启，未做开发板断电恢复实测。
