# A1 千兆直连的双向验证

**Linux 对照客体已在两种中断配置下各完成 320 次回显。** 对照客体使用 SDK 的 Linux 6.1.75，未加载 Apple 文件。后续 [XNU 单独实测](ARP.md)也完成了两轮各 320 次回显。两批实验都使用板上的原 Buildroot 和 QEMU 单核 TCG，走板载 eth0，回包分别统计。

## 报文经过哪些设备

Windows 物理网口 → 直连网线 → A1 的 eth0 → [板端程序](wire_peer.c) → QEMU 私有 Unix 套接字 → VirtIO 网卡 → Linux 客体的 ICMP 处理程序。回复沿原路返回。物理链路使用 IPv4 链路本地地址与 UDP 封装。内部帧使用独立的两端测试地址和静态邻居，未建立通用网桥或互联网连接。

Windows 先与板端 Linux 做四次 1,200 字节的普通 ping，核对邻居。再发送故意改坏最后一字节的 60 字节测试帧，[板端校验](loop-peer.h)只允许它作为第一条负对照，拒绝将它转给客体。随后 [Windows 脚本](loop_echo.py) 循环 80 组，每组内层以太网帧长度为 60、95、142、1,472 字节。逐次等回复后再发下一帧。请求与回复使用 [RFC 792 的 ICMP 回显格式](https://www.rfc-editor.org/rfc/rfc792.html)。校验内容包括地址、方向、序号、长度、IPv4 和 ICMP 校验和及载荷的每个字节。

板端使用与 [XNU 直连测试](WIRE.md) 同属 VirtIO 的非过渡型 PCI 网卡，插槽 2，分离队列。对照使用 `input-qemu`、256 MiB、Cortex-A53 模型和 Linux 的设备树。XNU 使用 `order-qemu` 和它自己的启动配置。这两组不能作为只有一个变量变化的因果实验。

## 两次独立启动的结果

| [核验记录](loop.log) | GICv3 与 ITS | GICv2 与 GICv2m |
|---|---:|---:|
| Windows 收到正确回复 / 请求 | 320 / 320 | 320 / 320 |
| 客体收 / 发字节 | 141,520 / 141,520 | 141,520 / 141,520 |
| 客体收 / 发中断增量 | 320 / 320 | 320 / 320 |
| QEMU 收 / 发队列完成索引 | 320 / 320 | 320 / 320 |
| 客体错误 / 丢弃 | 0 / 0 | 0 / 0 |
| 板载 eth0 收 / 发包增量 | 326 / 325 | 326 / 325 |

每条队列有 256 项，收发各完成 320 个请求，均跨过队列末项。Windows 计算的两方向有序字节流摘要分别与虚拟网卡侧捕获结果相符。物理计数还含邻居解析、普通 ping 和负对照，不等于客体统计。本次没有测吞吐量或网络栈并发性能。两次均确认临时地址和路由已清除。

初测在 GICv3 搭配 GICv2m 时虽有 32 个回复，但 Linux 输出 MSI 设置和撤销警告。表中仅纳入分别使用 ITS 与 GICv2m、没有出现该警告的两次复测。修正了板端绑定接口时传入的字符串长度，最终统计均经修正后的程序复测。不可据此推断 XNU 也触发了同样的警告。

## 复现与恢复

本目录内运行 `python3 -B check_loop.py` 和 `python3 -B test_loop.py` 即可离线检查摘要和合成帧。实机对照无需系统恢复盘。使用 Ubuntu 上的 100ask RK3576 SDK，以及 [NETWORK.md](NETWORK.md) 的模拟器和依赖。SDK 默认位于 `$HOME/100ask-rk3576_SDK`。需安装 cpio、内核构建工具、SDK 原有的交叉工具链和静态 C 库。

```sh
bash build-loop.sh build-loop
make build/loop-peer.elf build/loop.cpio
cp build-loop/loop.Image build/loop.cpio build/loop-peer.elf loop.sha run-loop.sh "$stage/"
(cd "$stage" && sha256sum -c loop.sha)
```

[构建脚本](build-loop.sh)使用独立的新目录复制 SDK 内核源码并执行最小配置，预留约 2 GiB。原 SDK 不做原地构建。两次独立生成的 5,605,384 字节内核逐字节相同。[客体 PID 1](loop-init.c)只配置测试接口和读取内核统计。回显由 Linux 协议栈处理。代码仓库及交付包不包含 Linux 镜像、静态运行库和抓包。

按 [WIRE.md](WIRE.md) 核对物理直连和已确认的 ADB 设备。在板端将这些文件放入原有私有 tmpfs 工作目录，确保 `loop-peer.elf` 可执行。分别运行 `bash run-loop.sh its` 与 `bash run-loop.sh v2m`。每次等到 `ready=` 后，将本轮板端目录的绝对路径传给直连工作机的 PowerShell 7。

```powershell
./Test-A1Ethernet.ps1 -Adb $adb -AdbPort $port -TransportId $transport `
  -InterfaceIndex $ethernet -WireTrial $trial -EchoGuest | Tee-Object -FilePath host.txt
```

每轮等脚本显示 `complete`。将 `host.txt` 和该轮的 `profile peer ingress errors serial qmp local.pcap` 放到工作机私有目录下的 `its` 或 `v2m` 子目录。执行 `python3 -B check_loop.py --collect "$evidence"` 逐帧核对。原始串口、QMP 和抓包不公开。核验器严格比对这次记录，其他调度条件下中断合并可能改变计数。

未修改 Windows 网卡设置。板上没有临时 IP 的情况下才会分配 45 秒有效期的地址，退出时主动清除。如果中断，请先等地址失效以及本次进程结束，再确认 eth0 未遗留地址或路由。只移除本轮已核对的临时文件，不要清理其他用户或任务的目录。
