# XNU 的 en0 与板载千兆网口

[后续 USB ECM 测试](ECM.md)移除 PCI VirtIO 网卡后，使用同一套 Windows 对端与封装，另完成两轮各 320 次回显。下文仅统计 VirtIO 网卡实验。

**两次独立启动，各完成 320 次 IPv4 回显。** Windows 与 A1 用一根千兆网线直连。板上的 Buildroot 负责实体 eth0，XNU 通过虚拟 VirtIO 网卡收发内层以太网帧。每次均在网络根卷挂载报错 45 后开始 Windows 测试。此时启动主流程停住，网络协议栈仍能回应。没有进入 macOS 用户空间，没有对外联网。

[五组实验](arp.log) · [第二轮直连](arp-repeat.log) · [核验程序](check_arp.py) · [板端启动脚本](run-arp.sh)

## 为什么改启动参数

[此前的 APFS 启动](NETWORK.md)只观测到接口发布，接收队列填入 9 帧后停止。Apple 公开的 [IOKitBSDInit.cpp](https://github.com/apple-oss-distributions/xnu/blob/main/iokit/bsddev/IOKitBSDInit.cpp#L784-L914) 在网络根设备分支查找并注册网络接口。[bsd_init.c](https://github.com/apple-oss-distributions/xnu/blob/main/bsd/kern/bsd_init.c#L1075-L1085) 将根文件系统挂载函数改为 netboot_mountroot。[netboot.c](https://github.com/apple-oss-distributions/xnu/blob/main/bsd/kern/netboot.c#L404-L450) 从设备树取得已有的启动应答。这里引用公开源代码解释实验假设，实际行为由 26B131 内核的串口、函数入口计数、队列和帧记录交叉确认。

保留原始内核，启动参数只有 `-v serial=3 rd=disk1s1` 或 `-v serial=3 rd=en0`。后者触发网络根设备流程。原设备树的 `/chosen/bootp-response` 是 300 个零字节。测试版填入同长度的合成 BOOTP 应答，客体使用 192.0.2.1/24，测试端为 192.0.2.2。地址仅在测试帧中使用。没有 DHCP 租约、可用网关或网络根镜像。

## 为什么磁盘启动还缺一步

Apple 公开的 [IONetworkStack::interfacePublished](https://github.com/apple-oss-distributions/IONetworkingFamily/blob/main/IONetworkStack.cpp#L405-L427) 把新接口放入等待命名的集合。常规用户态路径可见 configd 的 [InterfaceNamer 选择单元号](https://github.com/apple-oss-distributions/configd/blob/main/Plugins/InterfaceNamer/ifnamer.c#L2542-L2552) 和 [提交注册请求](https://github.com/apple-oss-distributions/configd/blob/main/Plugins/InterfaceNamer/ifnamer.c#L1164-L1186)。网络根设备分支则会在内核内主动注册接口，同时把该设备标为网络根。当前没有看到这条分支能继续选择本地磁盘根卷。

本轮磁盘启动没有进入 EL0。[恢复盘清单](inventory.log)显示有 SystemConfiguration 框架，但没有发现独立的 configd、启动配置或 InterfaceNamer 同名文件。目录检查无法排除功能被静态编入其他组件，也不能据此判断内核在进入用户态之前停下的原因。下一步要单独验证磁盘启动的用户进程和接口命名服务。

## 同盘对照

DshanPi A1 运行原 Buildroot 6.1.75、QEMU 11.1.4、单核 TCG、1792 MiB 内存。六次都挂接同一只读 GPT 恢复盘，PCI 插槽 1 为 xHCI，2 为网卡，3 为 VMApple 块设备。每轮上限 105 秒。表中的 RX 和 TX 以客体为准，包含 ARP。

| 组别 | 根设备 | BOOTP | 读盘请求 | RX / TX | 启动结果 |
|---|---|---|---:|---:|---|
| disk | disk1s1 | 测试地址 | 65 | 0 / 0 | APFS 恢复卷完成挂载，未观察到 BSD 网卡注册 |
| bare | en0 | 全零 | 37 | 0 / 0 | en0 已注册，设置零地址报错 22 |
| quiet | en0 | 测试地址 | 37 | 0 / 1 | 客体主动发一帧 ARP 公告，根卷报错 45 |
| echo | en0 | 测试地址 | 37 | 2 / 3 | 板内对端收到 ARP 和 ICMP 应答，根卷报错 45 |
| wire × 2 | en0 | 测试地址 | 每轮 37 | 每轮 321 / 322 | 两轮均在根卷报错 45 后完成直连回显 |

六次都没有客体写盘或 EL0 切换。disk 和 quiet 的关键差别是根设备选择。当前仍未在一次启动里同时得到 APFS 挂载和 BSD 网络收发。另一次无盘探索给出了不存在的测试镜像路径，内核报告镜像附加失败 111 并 panic。正式对照都省略了该路径。

## 区分接收队列与真正的应答

1. 每轮直连的板端程序从私有 Unix 套接字收到客体的 42 字节 ARP 公告，发出限定地址的 60 字节 ARP 请求，核对 42 字节应答。ARP 三帧在板内完成。
2. Windows 核对直连网卡和板上地址状态。只在 eth0 临时添加一个链路本地 IPv4 地址。四个 1200 字节物理链路 ping 检查通过后，脚本发送一条末字节错误的负对照，板端拒绝。随后发送 80 组长度为 60、95、142、1472 字节的以太网帧，每条都等待 ICMP 回复。
3. 外层使用仅绑定 eth0 和指定对端的 UDP。板端[转发器](wire_peer.c)按[固定格式](loop-peer.h)逐字节校验两个方向，不生成 ICMP 回复。QEMU 位于仅有 lo 的新网络命名空间。转发器单独位于宿主网络命名空间，借助文件系统中的 Unix 套接字与 QEMU 相连。
4. 每轮 321 次接收均经过 inputPacket、ifnet_input_extended 和 ether_demux，其中一次到达 ARP 处理函数。321 次 RX 和 322 次 TX 队列完成与 643 条抓包记录按方向、顺序和长度对应。ifnet_output_raw 只命中两次，不能用它代替所有发送计数。
5. 每轮有效 ICMP 以太网帧每方向共 141,520 字节。校验器检查 IPv4 与 ICMP 校验和、序号、载荷，比较 Windows 两方向的 SHA-256 与虚拟网卡抓包。两轮请求摘要相同，应答摘要不同。每轮 eth0 计数增量收 327、发 326、错误 0，包含邻居解析等额外流量。结束后 IPv4 地址和路由均恢复为 0。

这些结果只验证受限的双向通路。千兆是物理协商速率，未测吞吐率。没有开放通用二层网桥、互联网路由、Wi-Fi 或第二个网口。此前的 [Linux 对照客体](LOOP.md) 另有 640 次回显，未计入本页。

## 复测和清理

按 [NETWORK.md](NETWORK.md) 与 [LOCAL.md](LOCAL.md) 准备已获授权的私有输入、QEMU、库及插件。以下在 SDK 的 a1-port 目录执行。$stage 指向本轮私有目录，$inputs 包含原始 DeviceTree.raw。私有文件不随仓库提供。

```sh
umask 077
make build/offline.elf build/arp-peer.elf build/arp-wire.elf
python3 -B check_arp.py --prepare "$inputs" --out "$stage/ipboot"
cp build/arp-peer.elf build/arp-wire.elf "$stage/ipboot/"
cp build/offline.elf arp.sha run-arp.sh "$stage/"
```

将 stage 放在板上 0700 的 root 私有 tmpfs。核对 [arp.sha](arp.sha) 所列文件与 usb-run 库清单，确认留有恢复盘副本所需空间。每轮在该目录运行 `sh run-arp.sh "$mode" "$utc"`。模式依次为 disk、bare、quiet、echo、wire、wire。UTC 参数格式为 YYYY-MM-DDTHH:MM:SS。脚本打印本轮目录名，等待对应进程结束并复核、删除临时盘。正常超时码为 124。重叠运行的两组仅用于检查可重复性，耗时不能用于比较性能。

只有 wire 需要接线。按 [WIRE.md](WIRE.md) 核实 Windows 物理网口和板子之间的独立直连。设置已有 ADB 路径、端口、板号、网卡索引，$trial 为本轮 ip. 开头目录在板上的绝对路径。等到 peer 出现 `arp=ok` 且 serial 报错 45 后，在 105 秒窗口内执行。将命令输出保存到私有记录的 host 文件。

```powershell
./Test-A1Ethernet.ps1 -Adb $adb -AdbPort $port -TransportId $id -InterfaceIndex $index -WireTrial $trial -XnuGuest |
    Set-Content -Encoding utf8 -Path "$evidence/host"
```

板上结束后核实 eth0 没有残留 IPv4 地址或路由。每轮从本轮目录保留 control、err、stdout、rc、serial、net、frames、peer，直连另需 ingress 和 Windows 记录 host。在受控的私有环境中复核，公开时仅导出校验器生成的摘要。

```sh
python3 -B check_arp.py --collect "$disk" "$bare" "$quiet" "$echo" "$wire"
python3 -B check_arp.py --collect "$repeat"
python3 -B test_arp.py
python3 -B verify.py --build build --inputs "$inputs"
```

若连接或程序中断，先等限时进程退出。核实临时 IPv4 配置已清除，其有效期最多 45 秒。只清理本轮已核对的 ip. 目录和自己生成的 ipboot 文件。不要上传启动参数二进制、设备树、客体串口、主机网络地址或原始抓包。此实验不写 eMMC，也不更改启动项。
