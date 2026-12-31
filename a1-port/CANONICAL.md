# 21G115 的安装清单与 APFS 重映射

在 DshanPi A1 的单核 QEMU TCG 中使用 Monterey 恢复 RAM 盘自带的工具。完整 System 是否通过认证，要看带发行包 Image4 的校验结果和后续独立启动。以下记录只讨论安装清单、卷元数据和工具的返回值。

[原始输入](RELEASE.md) · [覆盖层](LAYOUT.md) · [运行器](release-test.sh) · [两轮输入试验](canonical.log) · [工具与对象计数](tree.log)

## 为何需要字典

| 板端试验 | 原始工具报告 | 客体磁盘读写 |
| --- | --- | --- |
| seal-meta | dry run 下拒绝重映射，返回 64。后续检查确认未封印 | 598 次读，2,386,944 字节，0 次写 |
| seal-apply | 把 mtree.txt 直接交给重映射参数，解析器在首行的井号处报错，返回 65 | 838 次读，93,346,816 字节，0 次写 |
| tree-help | 恢复盘内的 mtree 显示 `-m xml dictionary`，mount_tmpfs 显示可限制容量 | 只接 md0，虚拟 USB 存储读写均为 0 |

前两轮都在单独的覆盖层上进行，挂载时已确认 System 和安装输入只读，正式试验前卸载 System。两轮都在扫描文件系统树之前停止。覆盖层和原始六卷记录的 SHA-256 相同，底盘和只读安装介质复核通过。第二轮没有执行后续的带票据校验。第三轮用无效选项取得 mtree 用法，返回 1。文件清点另因没有 shasum 返回 1，能找到 plutil、head、wc 和 stat。

参考 Apple 公开的 [mtree 参数及字典输出](https://github.com/apple-oss-distributions/file_cmds/blob/659a8a301e2acf0343f8b8673a154a2ca4d07084/mtree/mtree.c#L198) 和 [元数据比较逻辑](https://github.com/apple-oss-distributions/file_cmds/blob/659a8a301e2acf0343f8b8673a154a2ca4d07084/mtree/compare.c#L588)。公开源码版本与实机版本可能有差异，实际可用参数由第三轮确认。输入是原始 mtree 文本，输出才是属性列表。全程保持系统完整性保护开启。

## 核对路径和对象

从 [metadata.hfs 的构建步骤](RELEASE.md) 取得原清单，核对介质和清单摘要。仅对 21G115 这一固定版本计数。每条 inode 与 siblingid 一一对应，每个非零 siblingid 互异且不与任何 inode 重合。所有多路径的 inode 都有非零 siblingid，其余都为零。

| 统计项 | 实测 |
| --- | ---: |
| 路径数，含根目录 | 572,453 |
| 有多个路径的 inode | 28,988 |
| 这些 inode 对应的路径数 | 99,372 |
| 硬链接重复计数 | 70,384 |
| 去重后的 inode，含一个根目录 | 502,069 |
| 普通文件 | 367,099 |
| 目录，不含根目录 | 128,025 |
| 符号链接 | 6,944 |

后面三项与 [ASR 后独立读到的 APFS 计数](layout.log) 一致。总量相符无法证明逐路径一致，也不证明扩展属性、时间戳或文件内容通过校验。

## 复现

1. 按 [六卷试验](LAYOUT.md) 与 [封印试运行](RELEASE.md) 准备验证过的私有镜像、m12 运行目录和 metadata.hfs。只在板上临时运行器中使用以下命令。每次启动前更新 UTC 时间，等待上一轮完整结束。不要并发使用该目录。
2. 无外接虚拟盘的帮助模式用 `sh local-session.sh tree-help "$utc"`。复现两种错误输入时，分别把下列 mode 设为 seal-meta 和 seal-apply。正式字典试验使用 seal-tree。trial 指向成功的 install-shadow 记录，不能指向临时试验结果。

```sh
sh local-session.sh "$mode" "$utc" "$trial" "$(cat "$trial/disk-sha")"
```

3. seal-apply 和 seal-tree 检查 /userdata 剩余空间大于 16 GiB，单独创建仅属本轮的私有目录和布局副本。限制副本大小并核对文件身份。底层 24 GiB 虚拟盘以只读方式打开，原有布局留在 tmpfs，宿主 eMMC 分区不会作为客体设备传入。每轮都可能留下一个副本。恢复时停止试验、核实原始摘要、恢复原先的临时运行器即可，无需重刷引导。保留有用的覆盖层时也要保留与它配套的原始盘。
4. seal-tree 从原始 21G115 启动，核实 System、metadata.hfs 只读后，在 /mnt7 挂载最大 128 MiB 的临时内存盘。用 Apple 自带的 mtree 生成 map.plist。要求退出码为零、文件非空、plutil 检查成功，随后卸载 System。仅把工具原样输出的字典交给 apfs_sealvolume，对照同版 System.img4，成功才执行带 Image4 的 apfs_checkseal。不导入 digest.db，不跳过摘要计算或签名检查。
5. 原始串口、目录、磁盘和 Apple 文件留在本地。先取回各轮的 counts、samples、serial、sent、rc 及磁盘轮次的 access、before、checked、release-check、base-sha、source-sha 和 layer-sha。writer 指向原六卷写入轮。在工作机执行以下命令复核原始证据。仓库附带脱敏统计，可不传参数直接执行两个检查脚本。

```sh
python3 -B check_canonical.py --collect "$writer" "$meta" "$apply"
python3 -B check_tree.py --collect "$private/metadata.hfs" "$tools"
```
