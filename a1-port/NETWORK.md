# A1 的 APFS 启动、网卡接收和键鼠显示联测

[后续 en0 启动对照](ARP.md)已观察到 BSD 注册、ARP 与 640 次 IPv4 回显。下文是 APFS 根设备模式的结果。

[后续暂停前后对照](PANEL-RX.md)增加了网卡队列快照和抓包文件分段校验。用 QMP 暂停时，抓包条数可能增长，接收完成数需要独立核对。

**实机进度**　DshanPi A1 继续运行原 Buildroot 6.1.75。板上 QEMU 11.1.4 在一台虚拟机中启动原始 26B131 VMA2 内核，挂载 VMApple 盘上的 APFS 恢复卷，接收合成网络帧与键鼠输入，并把启动画面呈现到板载 DSI-1。没有观察到用户态执行。网络接口已触发发布回调，未观察到注册到 BSD 或协议栈接收数据。

[八次实验摘要](network.log)按独立进程记录。每次使用相同的单核 TCG、时钟和只读临时盘，限定 180 秒。采样按整秒计时，可能相差一秒。每次 65 次读，共 257024 字节，未观察到客体写盘。串口按顺序识别 disk0s1 容器、BSD 根卷 disk1s1、卷角色 0 与挂载完成。详细存储路径见 [VOLUME.md](VOLUME.md)。

## 数据在哪里停下

| 组别 | 板内对端写成功 | 抓包记录 | 完成接收队列填入 | 其他观察 |
|---|---:|---:|---:|---|
| quiet | 0 | 0 | 0 | 同样连接和断开，作为无数据对照 |
| three | 3 | 3 | 3 | 复核此前的三帧结果 |
| cycle | 288 | 10 | 9 | 原版 QEMU 接收逻辑 |
| diag | 288 | 10 | 9 | 第 10 帧进入缓冲区不足分支 1 次 |
| usb、mouse、tablet、display | 每组 3 | 每组 3 | 每组 3 | 与输入实验同时进行 |

[板内测试程序](frame_peer.c)只连接该进程私有目录中的 Unix 域套接字。没有桥接物理网口、Wi-Fi 或外部网络。发送时间从连接后第 85 秒开始，间隔 100 毫秒，依次循环 60、94、142 字节，包含可校验的序号数据。套接字写入成功只证明数据进入宿主的发送路径。抓包仅在本地逐帧验证格式、长度和内容，接收队列按取出、填入和提交的次序核对。长度为 72、106、154 字节，包含 12 字节的虚拟网卡头。

网卡通告的队列容量为 256 个描述符。每个接收请求可能使用多个描述符，通告容量无法证明客体已经提供了同等数量的可用缓冲区。两次扩展实验中，第 10 帧已被抓包，未产生对应的填入和提交。没有把之后的 278 帧计为客体丢包，也没有看到客体发送其他帧。

[诊断构建](observe_rx.py)在固定版 [QEMU 网卡接收函数](https://github.com/qemu/qemu/blob/master/hw/net/virtio-net.c)判定当前可用缓冲不足时，只增加一条固定文本记录，不改变分支结果。对照 [QEMU stream 后端](https://github.com/qemu/qemu/blob/master/net/stream_data.c)，当异步投递返回 0 时后端暂停读取。这解释了第 10 帧之后抓包停止。尚不能确定客体为何没有继续提供可用缓冲。

### XNU 网络层

[入口生成器](net_points.py)在本地校验内核摘要，读取公开导出的函数名称。分别检查内核与 IONetworkingFamily 的 42 个入口确实位于可执行代码段。[TCG 插件](net_trace.c)只计数这些入口的执行次数和时间，不读取寄存器、客体数据或包内容。摘要中的 points 为观察全集，api_ms 只列出非零值。检查器要求原始记录中每个入口都有独立的结束计数，包括零值。

* 每组都看到控制器启动、连接接口、接口初始化、链路状态设置和一次 interfacePublished。该回调在数据投递前已执行。
* 每组都看到 3 次通用 ifnet_attach，全部早于虚拟以太网接口发布，无法归到这张网卡。未命中 IONetworkStack 的单接口注册、批量注册、分配单元号、挂到 BSD 等入口。参见 [Apple 的 IONetworkStack.cpp](https://github.com/apple-oss-distributions/IONetworkingFamily/blob/main/IONetworkStack.cpp)。
* 未命中 inputPacket、flushInputQueue、ifnet_input、ifnet_input_extended 或 ether_demux。接口语义可参见 [IONetworkInterface.cpp](https://github.com/apple-oss-distributions/IONetworkingFamily/blob/main/IONetworkInterface.cpp) 和 [XNU 网络 KPI](https://github.com/apple-oss-distributions/xnu/blob/main/bsd/net/kpi_interface.h)。静态入口观察无法排除内联、替代路径或调用失败，不能据此断言某一系统进程一定是唯一缺失项。

## 根卷挂载与用户空间

每组完整观察到 EL2 返回 EL1，内核继续接收异常，EL1 返回 EL0、EL0 返回 EL1 和来自 EL0 的 SVC 均为 0。只读启动观察器再次记录到 IODTNVRAM、IORTC 和 AppleUSBHostResources 返回对象。两次 IOAESAccelerator 等待都采用不设超时的参数，其中一次出现在 AppleAPFSContainer 查询之后，未配对到返回。缓存翻译块可能导致漏报。不同日志流没有全局时序，不能据此确认具体哪一条线程阻止用户态执行。没有重试硬件身份实验、修改内核或变更认证行为。

[Apple 公开的 bsd_init.c](https://github.com/apple-oss-distributions/xnu/blob/main/bsd/kern/bsd_init.c)可用于区分查找根设备、挂载以及启动用户程序。公开源码与实测内核版本可能不同。恢复盘缺少完整系统与桌面程序，详见 [USERSPACE.md](USERSPACE.md) 和 [CLOCK.md](CLOCK.md)。

## 输入和板载显示

| 组别 | 输入设备 | QMP 合成动作 | VirtIO 8 字节填入 | XNU HID 报告入口 |
|---|---|---:|---:|---:|
| diag | USB，未发送 | 0 | 0 | 0 |
| usb | USB 键盘和绝对指针 | 5 | 0 | 0 |
| mouse | VirtIO 键盘和相对鼠标 | 5 | 13 | 5 |
| tablet、display | VirtIO 键盘和绝对指针 | 各 5 | 各 13 | 各 5 |

[固定脚本](apfs-input.sh)等挂载完成后再发送 Shift 按下和松开、指针按下、移动和释放。每次都检查 QMP 回复与具体事件。VirtIO 组的报告间隔与合成动作相符，20 个观察入口中只命中 IOHIDDevice 的报告处理函数。没有看到 IOHIDEventService 事件分发。之前的 [HFS+ 空盘检查](INPUT.md)使用不同的启动环境，不能把当时的分发结果套用到这次 APFS 启动。

display 组在看到挂载完成后才启动只读窗口。显示进程从 1792 MiB 私有内存文件中只映射客体帧缓冲，480×800 原尺寸呈现 16 秒。Weston 报告 39 次提交、39 次呈现、39 次 DSI-1 匹配、0 次丢弃。刷新周期 16697278 纳秒。未接收真人输入，没有证明画面响应键鼠或进入桌面，也没有 HDMI 链路测试。窗口结束后保留同一台虚拟机运行至观察时限。

## 离线复核与实机复现

在 a1-port 下执行 `python3 -B verify.py` 和 `python3 -B test_network.py`。无需 Apple 输入即可检查汇总数据和反例。原始证据留在私有目录，文件摘要仅供本地比对。离线回归检查覆盖本批特定结果，不能独立认证设备来源。新版本若改变读写、接口调用或启动行为，应单独分析。

只有具备相应授权的环境才可使用系统素材。参见 [Apple macOS 27 标准许可第 2.J 条](https://www.apple.com/legal/sla/docs/macOS27.pdf#page=5)对非 Apple 品牌硬件的限制。仓库没有系统镜像、原始日志、抓包、私有符号地址、第三方程序或密钥。

先按 [VOLUME.md](VOLUME.md) 完成配对实验的私有 stage，保留 volume/stable 和已有清单。沿用 [CLOCK.md](CLOCK.md) 及 [INPUT.md](INPUT.md) 的插件 API 7 头文件、build/boot_labels.h 和 build/hid_labels.h。Wayland 依赖见 [BOOT.md](BOOT.md)。在 Ubuntu SDK 的 a1-port 目录执行下列命令，`$deps` 沿用原构建的依赖目录。

```sh
python3 -B net_points.py inputs/KernelCache.raw build/net_labels.h
make build/net.so build/paired.so build/hid.so build/net-peer.elf build/bootview.elf
sh build-emulator.sh --input "$deps" input-build
sh build-order.sh input-build
sh build-input.sh input-build
mkdir -p "$stage/touch"
cp build/net.so build/net-peer.elf input-build/input-qemu input-build/input.sha "$stage/volume/"
cp build/paired.so "$stage/rtc/"
cp build/hid.so "$stage/touch/"
cp build/bootview.elf run-volume.sh apfs-input.sh net.sha endpoint.sha "$stage/"
(cd "$stage" && sha256sum -c net.sha && sha256sum -c endpoint.sha && sha256sum -c volume/input.sha)
```

`--input` 增加虚拟输入设备，不打开 Linux 宿主输入后端。增量构建要求先有同目录的升序能力列表版本。现场程序按其本地构建摘要核对，公开回归记录按实测程序摘要检查。将 stage 内容放入板上已核实的私有 tmpfs。每次启动前在工作机获取新的 UTC 并传入板端变量 `utc`，格式同 [VOLUME.md](VOLUME.md)。下列为各个运行模式示例。最后一条会在板上已连接的 DSI-1 短暂显示客体画面，需 Weston 正在运行，启动前在 tmpfs 留出至少 2.5 GiB。

```sh
export A1_CAP_ORDER=on A1_PAIR=1 A1_PEER=1
unset A1_DSI A1_ENDPOINT
A1_RX_TRIAL=quiet sh run-volume.sh net-frame 512 disk1s1 "$utc"
A1_RX_TRIAL=three sh run-volume.sh net-frame 512 disk1s1 "$utc"
A1_RX_TRIAL=cycle sh run-volume.sh net-frame 512 disk1s1 "$utc"
A1_RX_TRIAL=cycle A1_ENDPOINT=diag sh run-volume.sh net-frame 512 disk1s1 "$utc"
A1_RX_TRIAL=three A1_ENDPOINT=usb sh run-volume.sh net-frame 512 disk1s1 "$utc"
A1_RX_TRIAL=three A1_ENDPOINT=mouse sh run-volume.sh net-frame 512 disk1s1 "$utc"
A1_RX_TRIAL=three A1_ENDPOINT=tablet sh run-volume.sh net-frame 512 disk1s1 "$utc"
A1_RX_TRIAL=three A1_ENDPOINT=tablet A1_DSI=1 sh run-volume.sh net-frame 512 disk1s1 "$utc"
```

## 清理和复核原始数据

本批只用 tmpfs，没有打开 eMMC 文件或物理分区。退出时删除本次 gpt.img 和可选的 ram 文件。正常结束时 QEMU 子进程退出码 124 指到达时限。若中途停止，先等相应的 timeout 进程结束，确认本次窗口和 QEMU 已退出。只处理本次 vol. 目录，避免复制或发布 ram、gpt.img、原始串口、控制日志或抓包。重启后 tmpfs 清空，未更改引导设置或自动启动项。

在确认临时盘和内存文件已经删除之后，按上表名称将八个记录目录分别保存在本地私有目录 `$evidence/rx-名称` 下，例如 rx-display。`python3 -B check_network.py --collect "$evidence"` 解析这些文件，只有经过固定字段和结果检查后才输出 JSON。`python3 -B verify.py --build build --inputs inputs` 可再校验本地程序和固定内核的公开接口标签。
