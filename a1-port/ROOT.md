# A1 的根设备与 BSD 根目录

在后续[带虚拟 USB 声卡的 APFS 实验](SOUND.md)中，两次启动均在首次采到根块设备节点前命中 vnode_lookup 和 vnode_lookupat。保持端口配置、移除声卡的对照未命中。下文六次记录仍是原配置的结果。

后续的[线程与等待事件实测](SCHED.md)把属性初始化后的执行位置进一步缩小到 IOLockSleep。三次启动各自的线程标记均连续匹配，未观察到被监测的唤醒入口使用对应事件。

另见[根盘权限对照](DISK.md)。后续四次单核启动分别测试了只读和可写的临时副本。

**六次板端启动中都能观察到根设备节点，但没有观察到 BSD 根目录节点生效。** 其中三次加测了调用后的续执行位置。根设备查找和磁盘 I/O 属性初始化都出现了配对的续执行记录。没有证据表明系统已经创建并执行第一个用户程序，也无法据此认定是某个驱动导致停顿。

## 为什么要分别检查

Apple 公开的 [vfs_mountroot](https://github.com/apple-oss-distributions/xnu/blob/f6217f891ac0bb64f3d375211650a4c1ff8ca1ea/bsd/vfs/vfs_subr.c#L1203-L1383) 先取得块设备节点 rootvp，再调用文件系统的挂载方法，之后会设置 I/O 属性、启动文件系统并查询卷属性。在 [bsd_init](https://github.com/apple-oss-distributions/xnu/blob/f6217f891ac0bb64f3d375211650a4c1ff8ca1ea/bsd/kern/bsd_init.c#L895-L931) 中，根卷挂载调用成功后才取得并设置根目录节点。该版本的 [set_rootvnode](https://github.com/apple-oss-distributions/xnu/blob/f6217f891ac0bb64f3d375211650a4c1ff8ca1ea/bsd/kern/bsd_init.c#L426-L444) 会把新目录写入 rootvnode。后续还有 [用户任务初始化和加载首个程序](https://github.com/apple-oss-distributions/xnu/blob/f6217f891ac0bb64f3d375211650a4c1ff8ca1ea/bsd/kern/bsd_init.c#L1046-L1109)。

这里参照公开版 xnu-12377.1.9。实机运行的版本是 26B131 VMA2、Darwin 27.2.0。两者版本不同，公开源码只能帮助理解观测项，不能精确定位实测二进制的停顿行号。APFS 的 mount-complete 表示文件系统报告了一次挂载事件，尚不足以说明 BSD 已将该卷用作进程访问的根目录。

## 记录

[六次实测数据](root.log)来自 DshanPi A1 上六个独立的 QEMU 单核 TCG 进程，每个限时 180 秒。采用板上原有的 Buildroot。运行时间有部分重叠，测试组之间的秒数不可用作速度排名。现场输入只在私有测试目录中使用，未连接主机磁盘或外部网络。

| 配置 | 首次观察到块设备，秒 | I/O 属性入口，秒 | 调用后续执行，秒 | 有效采样 | 最后采样，秒 | 读请求 |
|---|---:|---:|---:|---:|---:|---:|
| VMApple APFS 初测 | 47.504 | 47.882 |   | 9003 | 177.504 | 65 |
| md0 APFS 初测 | 58.023 | 58.314 |   | 1893 | 178.324 | 0 |
| USB HFS+ 初测 | 62.149 | 62.595 |   | 9424 | 177.274 | 20 |
| VMApple APFS 复测 | 51.535 | 51.969 | 52.036 | 8029 | 176.546 | 65 |
| md0 APFS 复测 | 60.790 | 61.149 | 61.150 | 1914 | 176.411 | 0 |
| USB HFS+ 复测 | 72.068 | 72.679 | 72.780 | 9573 | 177.077 | 20 |

表中的入口时间取自字段观测器，续执行时间来自另一插件。两者计时起点略有差异，表内不相减估算耗时。首轮仅启用字段和函数入口观测，表中用空栏表示没有观测调用后的执行位置。复测额外启用续执行观测。读取次数统计 VMApple 的 VirtIO 请求或 USB 盘的 SCSI 读取。md0 直接从客体内存取数据，不统计块设备读取。两次 VMApple 均完成 65 个请求、257024 字节。两次 HFS+ 对照均从空白测试盘读取 20 次。客体未发出已监测的写请求。

六次各有一次 IOFindBSDRoot 和一次 vfs_init_io_attributes 入口。三个复测均先后执行到了这两次调用各自的链接地址。每轮在 I/O 属性入口或续执行位置之后仍观测超过 60 秒。共获得 39,836 个有效样本，读取失败 0 次。每个有效样本都显示 kernproc 非空，rootvnode 为空。也没有看到被监测的 vnode_open、vnode_lookup、vnode_lookupat、proc_isinitproc 或 vfs_rootvnode 入口。EL1 返回 EL0、EL0 返回 EL1、来自 EL0 的 SVC 均为 0。空白 HFS+ 没有可执行的系统文件，只用于比较挂载过程。

**排查范围**　当前先检查文件系统挂载方法之后的收尾和向 BSD 交付根目录的步骤。没有依据将等待归因于 Finder、登录界面或网卡配置。不同文件系统出现相同观测结果也不能证明底层原因相同。采样有间隔，不能排除两次采样间的短暂状态、内联实现或其他入口。此次没有更改内核、认证流程或启动安全设置。

### 显示路径与根目录

在同一公开源码版本中，VFS 初始化 I/O 属性之后调用的 [vc_progress_setdiskspeed](https://github.com/apple-oss-distributions/xnu/blob/f6217f891ac0bb64f3d375211650a4c1ff8ca1ea/osfmk/console/video_console.c#L2639-L2643) 只更新启动进度条调速变量，函数体没有等待显示设备的操作。现有证据不足以把根目录尚未生效归因于屏幕。后续的 [Mali 显示实测](GPU.md)只改进板端画面呈现。

## 观测方法

* [标签生成器](root_points.py)校验内核摘要、公开符号、段、节和范围。只生成本地头文件，禁止上传生成的地址表和由其构建的插件。
* [字段观测器](root_watch.c)使用 QEMU 插件 API 7，对 35 个公开入口计数。在根设备查找期间及以后，通过中断和部分入口回调抽样 6 个固定大小的导出变量。page_size 为 16384、page_shift 为 14 时才接受样本。不会跟随指针，输出不含原值。states 的每项依次为毫秒、采样来源、rootdev 不等于 NODEV、rootvp 非空、rootvnode 非空、kernproc 非空。rootdev 不等于 NODEV 这一项不能单独用来判定根设备已就绪。仅在变化时及约每 5 秒记录状态，同时单独统计有效样本和读取失败数。calls 中的三项为次数、首次和最后一次命中的毫秒数。
* [续执行观测器](vfs_flow.c)在两个公开函数入口读取一次普通链接寄存器，将未改动的值与后续执行的翻译块入口作相等比较。所有非零地址的块都在翻译时安装条件检查，覆盖事先缓存的翻译块。单核、单个待匹配调用，重叠或重复入口视为无效。不会修改客体寄存器、内存或执行流，不导出寄存器值。命中只说明执行到了对应的续执行位置，不判断返回码、线程身份或业务成功。

## 构建、复核和清理

遵循 [BOOT.md](BOOT.md) 的授权和本地素材说明。沿用 [CLOCK.md](CLOCK.md) 的 API 7 头文件和 Ubuntu 交叉编译环境、[NETWORK.md](NETWORK.md) 的配对虚拟设备目录，以及 [INPUT.md](INPUT.md) 的空白 HFS+ 输入。在私有构建目录执行以下命令。

```sh
python3 -B root_points.py inputs/KernelCache.raw build/root_labels.h
make build/root.so build/vfs-flow.so
cp build/root.so build/vfs-flow.so run-root.sh run-volume.sh "$stage/"
```

把 stage 内容放到板上经核实、权限为 0700 的私有 tmpfs。每次启动前以工作机的最新 UTC 单独设置 utc 变量，格式为 YYYY-MM-DDTHH:MM:SS。普通复现时可逐个运行。首组令 flow=0，复测令 flow=1，每轮分别执行三条命令。

```sh
unset A1_ENDPOINT A1_RX_TRIAL A1_WIRE A1_DSI
A1_FLOW="$flow" A1_ROOT_WATCH=1 A1_CAP_ORDER=on A1_PEER=1 A1_PAIR=1 \
  sh run-volume.sh net-frame 512 disk1s1 "$utc"
A1_FLOW="$flow" sh run-root.sh md "$utc"
A1_FLOW="$flow" sh run-root.sh hfs "$utc"
```

正常结束为 QEMU 达到时限，status 记录 124，外层脚本成功返回。VMApple 路径使用已有的隔离板内对端，另外两组没有网络。脚本退出时清理本次临时 GPT 盘，不改启动项。中断后先确认本次进程退出，不要删除其他目录。确认没有 ram、gpt.img 和 wire 后，在工作机私有证据目录中保存每组结果，命名为 base-volume、base-md、base-hfs、paired-volume、paired-md、paired-hfs。不要上传原始串口或网络记录。

```sh
python3 -B check_root.py --collect "$evidence"
python3 -B test_root.py
python3 -B verify.py --build build --inputs inputs
```

[复核程序](check_root.py)严格回归本次结果。未来出现 rootvnode 非空、用户态执行或其他新的行为时会提示重新核对，不应将进一步启动误判为板卡故障。
