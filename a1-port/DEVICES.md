# DshanPi A1 上的恢复盘、输入与无线测试

新增[板载 Wi-Fi 与蓝牙并行实测](COMBO.md)，两个驱动都在运行时，分别按两种加载顺序测试被动扫描和蓝牙本机查询。

三个实验分别运行。恢复盘与 USB 输入在 A1 的 Buildroot 上运行 ARM64 QEMU 11.1.4，Wi-Fi 测试直接使用原板的 Linux 驱动。尚未进入 macOS 桌面。

| 实验 | 两次实测 | 尚未证实 |
|---|---|---|
| [首次 APFS](md0-first.log) · [复测](md0.log) | XNU 选择 md0，kernel_task 挂载 APFS 卷 ramdisk。卷大小 356 MiB | 根快照认证、launchd、系统与数据卷、图形会话 |
| [首次 USB](hid-first.log) · [复测](hid.log) | 两个 HID 接口由 IOHIDEventDriver 打开。虚拟 Shift 键按下与释放、两个绝对坐标均有端点完成记录 | 实体触摸输入、应用层处理与可见光标 |
| [首次 Wi-Fi](radio-first.log) · [复测](radio.log) | 板载 MT7921E 绑定 wlp1s0，被动扫描在 2.4/5 GHz 分别发现 10/6 和 7/2 个 BSS | 连接、DHCP、吞吐、漫游及客体 Wi-Fi |

## 恢复内存盘

使用与原内核匹配的 VMA2 26B131 RestoreRamDisk。取自已有授权的恢复包中对应 BuildManifest 的 141-12288-179.dmg，原文件为 373,293,083 字节。脚本固定核对原始 IM4P 的 SHA-384、27 字节封装和裸 APFS 容器的 SHA-256。只接受该明文输入，不处理加密文件。输入和派生的磁盘均不在仓库中。使用限制见 [启动说明](BOOT.md)。

客体声明 1.5 GiB 内存，虚拟机提供 2304 MiB。设备树在 /chosen/memory-map 的一个空记录中填入 RAMDisk，指定起点 0x68400000 和长度 0x16400000。引导参数的首个可用地址移动到 0x7e800000。通过 QEMU loader 装入临时内存，未挂载主机块设备，未接入网络。XNU 的公开 [IOKitBSDInit.cpp](https://github.com/apple-oss-distributions/xnu/blob/main/iokit/bsddev/IOKitBSDInit.cpp) 可用来核对内存盘接口。

两次都观察到 `BSD root: md0` 和 `md0s1 mount-complete volume ramdisk`。日志还包含根快照名称缺失与 `Need authenticator (81)`。内核明确报告该卷没有 System 或 Data 角色。观察窗口内最后一条来自 AppleVPKeyStore，不能由此认定该驱动是阻塞原因。没有改动内核、替换信任材料或关闭认证检查。恢复盘挂载成功不代表完成了系统验证或已经运行恢复用户空间。

## USB 键盘、指针和以太网

使用 [存储实验](STORAGE.md) 中新建的 A1EMPTY 空 HFS+ 盘。没有连接宿主输入设备。普通启动下 USB HID 与 CDC 驱动均报告延迟匹配。仅在这块空盘的独立测试中增加单用户参数 `-s`，XNU 随后报告重新匹配 3 个设备。此行为可对照 [IOKitBSDInit.cpp](https://github.com/apple-oss-distributions/xnu/blob/main/iokit/bsddev/IOKitBSDInit.cpp) 与 [IOService.cpp](https://github.com/apple-oss-distributions/xnu/blob/main/iokit/Kernel/IOService.cpp)。

脚本等到两个 HID 接口均打开，才通过进程自己的 [QMP 输入接口](https://github.com/qemu/qemu/blob/master/qapi/ui.json) 发送事件。首次人工验证使用定时发送。核验按每次实际分配的槽位关联 USB 端口和端点，不要求槽位恒定。键盘报告为 8 字节，指针报告为 6 字节。指针传输的 `CC_SHORT_PACKET` 对应请求 8 字节、实际 6 字节、剩余 2 字节。传输完成记录无法单独证明图形应用收到了事件。

端口 4 的隔离 USB 网卡通过 AppleUSBECMControl 分配了中断端点，未观察到以太网数据端点启用。两次抓包文件均只有 24 字节文件头，无帧。未桥接 eth0、eth1 或 Wi-Fi。原始抓包和未筛选日志不上传。

## 复现虚拟设备

先按 [存储实验](STORAGE.md) 在工作机生成新的 stage 和空白 HFS+ 盘。新版 storage.py 会同时生成 io.args 和 events.ctl。仅测试 HID 无需恢复盘文件。下列命令在 a1-port 目录执行。

```sh
cp devices.sha run-devices.sh "$stage/"
# 仅在运行 md0 前准备恢复盘
python3 -B recovery.py inputs "$stage/recovery"
cp recovery.sha "$stage/"
(cd "$stage" && sha256sum -c storage.sha && sha256sum -c devices.sha && sha256sum -c recovery.sha)
```

复制 stage 内容到已核实的 A1 私有 tmpfs 临时目录，保持相对路径。预留足够的 RAM 和至少 500 MiB 的临时目录空间。按需分别执行 `sh run-devices.sh hid` 或 `sh run-devices.sh md0`。HID 实验通过 QMP 退出，检查数字为 0 的退出状态。md0 实验限时 275 秒，超时返回 124。两者均需复制相应的 trial 目录回工作机核验。

```sh
python3 -B check_devices.py hid PATH_TO_HID_TRIAL
python3 -B check_devices.py md0 PATH_TO_MD0_TRIAL
python3 -B test_devices.py
```

## 板上 MT7921E

现场 PCIe 地址为 0000:01:00.0，标识 14c3:7961，子系统 11ad:3802，ASIC 修订号 79610010。PCIe 链路为 5 GT/s ×1。原内核启用了 CFG80211 和 MAC80211，未编入 MT7921E。测试用 SDK 内核源码构建 mt76、mt76-connac-lib、mt7921-common 和 mt7921e 四个模块。参考 [Linux Wireless MediaTek 文档](https://wireless.docs.kernel.org/en/latest/en/users/drivers/mediatek.html)。

实机内核为 6.1.75，使用 GCC 13.3 编译。模块使用 SDK 自带的 GCC 10.3.1。此 SDK 没有现成的 vmlinux.o，因此单独构建时 modpost 会报告未解析的内核符号。两次测试均由运行中的内核以正常 insmod 方式解析和装载，未强制加载。版本字符串及模块结构大小与板上已有模块相符，不能推广为跨版本 ABI 保证。首次构建的 DWARF 包含绝对路径。最终脚本用前缀映射消除目录差异，并在不同路径下核对过所有模块摘要。

实测的 Ubuntu SDK 主机已安装 linux-firmware 20220329.git681281e4-0ubuntu3.39，脚本只复制两份 MT7961 Wi-Fi 固件到临时工作目录。文件与模块均由 mt7921.sha 校验。不要把该临时目录提交到仓库。模块测试仅针对已经验证过的内核配置，要求没有已绑定驱动、无线管理进程或既有固件搜索路径。加载内核模块有系统稳定性风险，测试前保存工作。

1. 从板上只读复制 /proc/config.gz 到 Ubuntu 工作目录，命名为 a1-live.config.gz。勿把配置提交到仓库。
2. 在 Ubuntu 源码目录运行下列命令。若 SDK 路径不同，设置 SDK 环境变量。脚本在全新目录内复制内核源码和构建，原 SDK 不变。

```sh
bash build-mt7921.sh a1-live.config.gz radio-build
```

3. 仅将 radio-build/wlan 目录传至 A1 上的私有 tmpfs。进入该 wlan 目录，执行 `sh run-mt7921.sh >radio.log 2>&1`。在工作机上用 `python3 -B check_devices.py wifi radio.log` 检查是否取得两个频段的证据。周围接入点的数量会变化。

脚本在加载网卡模块时临时设置固件查找路径，扫描前恢复，仅读取聚合数量，不收集 SSID 或 BSSID。结束时关闭该接口并逆序卸载本次加载的模块。复测后 eth0 仍有载波，原有固件搜索路径为空，设备已解除绑定，内核 tainted 值为 0。若发生非正常断电或内核崩溃，重新启动原 Buildroot 即可清除临时模块。本次无开机服务、无持久网络设置，也没有写入 eMMC 分区镜像。
