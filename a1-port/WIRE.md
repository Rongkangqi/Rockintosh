# A1 有线网口到虚拟机的接收验证

[后续双向测试](ARP.md)通过网络根设备模式让 XNU 直接处理内层 ICMP 请求。以下记录保留磁盘启动的接收队列对照。

**第二轮实机复测**　板端接收程序绑定 eth0 时现使用接口字符串的实际长度（含结尾的零），同时增加 QMP 队列读取。[复测记录](wire-repeat.log)中，首条错误帧被拒绝。APFS 挂载后、三条有效帧发出前，RX 和 TX 完成索引均为 0。发出后 RX 为 3、TX 为 0。再过 30 秒读取，结果相同。两次读取的 RX 缓存索引 shadow-avail-idx 都为 9，TX 为 0。该字段是设备模型缓存的索引，不能单凭它推断客体内存中的实时可用描述符数量。板端物理收发计数增量为 11 和 5，未观察到错误增长。

XNU 路径使用固定的测试帧类型，不要求协议栈返回 ICMP。独立的 [Linux 双向回显对照](LOOP.md)使用 IPv4 与 ICMP，能够检验从虚拟网卡发回 Windows 的通路。对照中的 640 个回包均来自 Linux 客体。

[本轮记录](wire.log)把 Windows 与 A1 的直连网线加入了原有的[板内网卡实验](NETWORK.md)。物理接口为 Linux eth0，协商 1000 Mb/s 全双工。仅对本次连接临时配置 IPv4 链路本地地址，先核对另一端的网卡地址与 4 次 1200 字节回显。测试结束后该接口的 IPv4 地址和路由计数都恢复为 0。未改动 Windows 网卡设置或无线接口。

## 如何区分物理接收、队列完成与协议栈处理

Windows 在同一对链路本地地址间发送 4 个 UDP 数据报。每个载荷都携带一帧测试数据。板端[接收程序](wire_peer.c)仅绑定 eth0 和指定对端，核对长度、测试地址、类型及每个字节。首帧的最后一字节被有意改错，程序拒绝它。其余三帧直接从收包缓冲区送入 QEMU 私有 Unix 套接字，没有在板上重新生成。物理接口计数增加 9 个接收包和 5 个发送包，错误计数无增长。计数包含回显和邻居解析流量。

| UDP 载荷 | 结果 | 虚拟网卡填入长度 |
|---|---|---:|
| 60 字节，负对照 | 拒绝 | 无 |
| 60 字节 | 通过 | 72 |
| 94 字节 | 通过 | 106 |
| 142 字节 | 通过 | 154 |

使用现有[逐帧检查器](check_network.py)比较 QEMU 捕获的每个字节，确认只有三帧且顺序一致。每次 virtqueue_pop 后观察到填入和提交，长度比测试帧多 12 字节。首次提交后紧接一条 GICv2m 写入记录，不能凭此证明 XNU 已处理中断。接收程序只将三帧已知测试数据送向虚拟机，没有开放通用转发或将客体流量送往物理网络。

[联合检查器](check_wire.py)还要求原始 XNU 挂载 disk1s1、无客体写盘，网络观察符合之前的三帧对照。未观察到该虚拟接口注册到 BSD、上层收包、客体发包或 EL0 执行。上表不能证明 macOS 已取得 IP 地址、能响应 ping 或能使用互联网。eth1 仍无载波。

## 重复验证

环境、授权与私有输入要求同 [NETWORK.md](NETWORK.md)。使用原有三帧对照的 stage，在 SDK 中执行 `make build/wire-peer.elf`，复制新增程序到 stage 的 volume 子目录并更新 run-volume.sh。固定摘要不匹配会停止。保持 Linux eth0 与 Windows 物理网口直连，仅允许后者已有一个首选的 169.254/16 地址，前者没有 IPv4 地址和路由。

板上使用新的 UTC 启动 180 秒观测。下面的设置只作用于本次命令。

```sh
unset A1_DSI A1_ENDPOINT
A1_CAP_ORDER=on A1_PEER=1 A1_PAIR=1 A1_RX_TRIAL=three A1_WIRE=1 \
  sh run-volume.sh net-frame 512 disk1s1 "$utc"
```

将开头的 vol. 目录名与已核实的板端私有 tmpfs 路径组合成绝对路径 $trial。挂载标记 disk1s1 mount-complete volume ramdisk 在本次 guest.serial 出现且 qmp 文件中已收到 before1 响应后，从直连的 Windows 使用 PowerShell 7 和已核实的 ADB 连接执行以下命令。板端接收器最多等待 125 秒获取端点。

```powershell
./Test-A1Ethernet.ps1 -Adb $adb -AdbPort $port -TransportId $transport `
    -InterfaceIndex $ethernet -WireTrial $trial | Tee-Object -FilePath host.txt
```

含 QMP 的复测使用 `python3 -B check_wire.py --repeat "$trialCopy" host.txt`。请等板上测试结束后再复制完整证据目录，保留本次 qmp 文件供私下核对。旧的三帧实验没有 QMP 快照，仍可按下述方法核对。

Windows 端使用 UDP 源端口 51377，板端使用 51376，测试结束即关闭。临时地址有 45 秒有效期，脚本在 finally 中主动移除。中断时先等有效期结束，再检查 eth0 的地址、路由和本次进程。只处理本轮创建的文件。确认 RAM、GPT 临时文件与 link.addr、link.tmp 均已删除后，在私有环境执行 `python3 -B check_wire.py --collect "$trialCopy" host.txt`。发布的 JSON 只含筛选后的统计与摘要。原始抓包、网络地址、串口和诊断记录不要提交。
