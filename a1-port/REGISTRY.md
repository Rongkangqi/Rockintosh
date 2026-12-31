# 从 Monterey 客体内部核对网卡、键鼠、USB 与声音

DshanPi A1 上的四次新启动都进入了 macOS 12.6 21G115 恢复 RAM 盘的单用户终端。使用系统原有的 ioreg 读 IOService 树，检查[上次从 QEMU 观察到的队列](MONTEREY-IO.md)对应哪些实际服务。没有挂接本地系统盘、外部网络、真实 USB 设备或实体音频后端。恢复客体报告 SIP 已开启。

[运行器](run-a64.sh) · [脱敏数据](registry.log) · [复核程序](check_registry.py) · [反例测试](test_registry.py)

|模式|虚拟 PCI 槽位|隔离网络后端|IOService 节点数|串口输入字节|
|---|---|---|---:|---:|
|registry|xHCI 1，键盘 2，鼠标 3，网卡 4|无对端的 Unix 套接字|113|373|
|registry-audio|声卡 1，键盘 2，鼠标 3，xHCI 4，网卡 5|无对端的 Unix 套接字|116|531|
|registry-link|与上一行相同|只有一个端口的 QEMU hub|116|531|
|registry-repeat|与 registry-audio 相同|无对端的 Unix 套接字|116，复查 116|735|

四轮都使用板端 Buildroot、独立网络命名空间、单核 AArch64 QEMU TCG 和 2,816 MiB 客体内存。三次声卡测试的后端为 none。四个会话全部收到终端最终响应，没有输入丢失、SCSI 读写或内核 panic。表中记录的是在各自查询时刻捕获的节点数，不要求每次重跑时其他服务都处于相同的启动阶段。

## 虚拟网卡

四轮均出现 AppleVirtIOPCITransport → AppleVirtIONetwork → IOEthernetInterface → IONetworkStack。每一级在服务树里均为 registered、matched、active。另以 IONetworkInterface 为根查询，四次得到相同的名称前缀 en、接口类型 6、MTU 1500、标志 2082 和 IOInterfaceState 0。均未观察到 IOInterfaceUnit 或 BSD Name。三轮带声卡的测试还单独查询了控制器，IOLinkStatus 为 3，IOLinkSpeed 为 10,000,000,000。这个数字是虚拟控制器公布的属性，没有测量吞吐量，不能用于描述板载网口速率。

[Apple 的 IONetworkInterface.h](https://github.com/apple-oss-distributions/IONetworkingFamily/blob/main/IONetworkInterface.h#L139-L154) 把状态的最低位定义为是否已在数据链路层注册。因此在本次取样时，IOKit 服务已匹配，但没有数据链路层注册的证据。仅更换隔离网络后端没有改变该状态。没有证据表明本轮可通过 en0 正常传输数据。[另一版本的有线收发测试](ARP.md)使用不同的内核与网络启动方式。

离线核对同一构建的三个文件系统。以下为文件长度，单位为字节，空缺表示在指定路径没有找到文件。

|文件|恢复 RAM 盘|完整系统卷|Base System|
|---|---:|---:|---:|
|usr/libexec/configd|空缺|1,214,560|591,968|
|InterfaceNamer.bundle/Contents/Info.plist|空缺|1,451|1,451|
|com.apple.configd.plist|空缺|1,217|1,217|
|sbin/ifconfig|空缺|269,232|121,776|
|sbin/ping|空缺|202,944|88,256|
|usr/sbin/ipconfig|空缺|280,704|133,248|

[Apple 的 InterfaceNamer 实现](https://github.com/apple-oss-distributions/configd/blob/main/Plugins/InterfaceNamer/ifnamer.c#L1163-L1186)有提交接口编号和注册请求的流程。代码仅供解释接口编号的来源。以上是文件清点和状态取样，没有运行完整系统的网络配置服务，无法确定缺少这些文件是否为唯一原因。也没有验证 InterfaceNamer 在另外两张盘上能否载入。

## 键盘、鼠标和 USB

四轮都发现两个独立的 AppleVirtIOInput 分支，分别经 AppleVirtIOInputKeyboard 和 AppleVirtIOInputMouse 到达 IOHIDInterface。单独查询 IOHIDDevice，键盘的 PrimaryUsagePage 与 PrimaryUsage 为 1 和 6，鼠标为 1 和 2。虚拟 AppleUSBXHCIPCI 下有四个 USB 2 端口、四个 USB 3 端口。这是虚拟控制器布局，与板上物理插座数量无关。本轮没有在图形应用或终端中通过这些 HID 设备输入字符，命令从 PL011 串口送入。

## 声卡

三次带声卡的启动中均能看见 AppleVirtIOSound，但匹配结果有差异。

|模式|声卡对应的 PCI 传输节点|AppleVirtIOSound|IOAudioEngine 节点数|
|---|---|---|---:|
|registry-audio|registered、!matched、active|!registered、!matched、active|0|
|registry-link|registered、matched、active|registered、matched、active|0|
|registry-repeat|registered、matched、active|registered、matched、active|0，复查 0|

registry-audio 与 registry-repeat 的虚拟硬件和网络后端相同，首次取样状态不同。无法把声卡匹配变化归因于网络后端。第四轮首次和稍后复查的状态一致，最后单独查询声音节点也仍为 matched。三轮都没有播放音频，也没有验证 macOS 到板载 ES8388 的传输。

## 复核和恢复

1. 沿用 [AArch64 恢复终端准备流程](A64.md)。先保存之前的临时启动脚本。把本版 run-a64.sh 作为临时 local-session.sh 放在板端私有 m12 目录，要求无活动试验。无需 eMMC 上的 ASR 文件。每次更新 UTC 时间，格式为 YYYY-MM-DDTHH:MM:SS。
2. 依次执行 `sh local-session.sh registry "$utc"`、`sh local-session.sh registry-audio "$utc"`、`sh local-session.sh registry-link "$utc"` 和 `sh local-session.sh registry-repeat "$utc"`。每次等上次退出。使用 Apple 原有 ioreg，查询 IOService 全树并按接口、输入设备和音频引擎类分别复核。后三次增加网卡的单层属性查询。第四次使用第二次的配置，追加 IOService、IOAudioEngine 和 AppleVirtIOSound 查询。
3. 每个目录私下保留 serial、counts、samples、sent 与 rc。核对会话已退出，没有遗留的连接或自启改动，恢复之前的临时脚本。只将固定的类名匹配计数、状态字段和统计值写入公开记录。原始 ioreg 输出包含设备标识，不应公开。
4. 在工作机运行 `python3 -B check_registry.py --collect "$plain" "$sound" "$hub" "$repeat"`。可选的 `python3 -B check_registry.py --offline "$private"` 需要 Python 3.12、dissect.apfs==1.1 和私有的 restore.img、os.raw、base.raw，按[原有镜像流程](MOUNT.md)准备。复核仓库记录仅需 `python3 -B check_registry.py` 与 `python3 -B test_registry.py`。
