# DshanPi A1 上的 macOS 12.6 恢复用户态

## 两个系统镜像的卷组清点

用 [monterey_volumes.py](monterey_volumes.py) 对两个已核对过散列的 GPT 做了只读清点。程序检查 GPT、APFS 容器与相应检查点、容器对象映射和卷超级块。只支持这两份 21G115 镜像的单叶映射，未遍历文件内容。使用 `python3 -B monterey_volumes.py "$private"` 检查同一目录中的 os.raw 和 base.raw，预期为[脱敏的卷头记录](monterey-volumes.log)。

| 镜像 | 4096 字节块数 | 登记卷数 | 卷角色 | 卷组字段 | 快照计数 |
|---|---:|---:|---|---|---:|
| os.raw | 3908608 | 1 | System | 全零 | 0 |
| base.raw | 461824 | 1 | System | 全零 | 0 |

字段含义见 [Apple File System Reference 的容器](https://developer.apple.com/support/downloads/Apple-File-System-Reference.pdf#page=27)及[卷结构定义](https://developer.apple.com/support/downloads/Apple-File-System-Reference.pdf#page=52)。两份镜像各自的容器里都没有独立的 Data 或 Preboot 卷，与此前系统盘启动时报告没有卷组的结果一致。这里读取的是卷头声明，未检查已安装系统的内容或启动有效性。不能把空盘上创建文件系统当作已完成系统安装。[Pectin 的制盘流程](https://github.com/Cosmo/pectin/blob/main/tools/prepare/README.md)在 Apple Silicon Mac 上准备系统卷组和独立的 iBoot 容器，板型、系统版本与此处不同。

## 启动结果

**三次新建的虚拟机都实际运行到 Apple 的 launchd 和 restored_external。** 这是 DshanPi A1 上的单核 QEMU TCG 实验，物理宿主仍是 Buildroot。板子没有重启，没有刷写分区。完整系统卷还没有通过根卷认证，未进入登录界面或桌面。

## 补充实测

**板载 DSI 与用户态同时运行。** panel 组用 2 GiB 客体，在观测到第一次返回 EL0 后才启动 16 秒只读查看器。第 43 次轮询确认用户态标记。输入像素来自虚拟机 480×800 的帧缓冲，Weston 报告已在 DSI-1 全屏呈现 25 帧，25 帧匹配目标屏、零丢弃、零触摸转发。这里的像素属于恢复环境，未证明有 WindowServer、桌面或真人交互。页数、应用日志和屏幕反馈来自同一次运行，见 [panel 记录](monterey.log)。

* [附加介质程序](monterey_base.py)按固定清单重新核对 BaseSystem、原始模块和卷载荷。1822091027 字节的 UDIF 展开为 1891665408 字节的 GPT，六段 CRC 通过。7-Zip 22.01 无法打开这个 APFS 分区，因此未对其目录作可执行文件存在的断言。XNU 确认了 macOS Base System 卷和最近的有效检查点，但直接使用 disk1s1 时仍按普通系统卷索取认证数据，未取得所需的根快照载荷，随后 panic。服务端 5,661 次读，共 23,174,656 字节，SCSI 层 5,660 次共 23,174,144 字节。零写入。
* mapped 组以 2 GiB 客体加载同一完整系统卷，在 /chosen/memory-map 传递原始 SystemVolume 载荷的地址和长度。仍未取得认证数据。服务端 270 次读取，共 1,093,120 字节，未收到写入。四轮完整系统盘测试均未通过根卷认证。

在主文的准备基础上，编译面板查看器需要 [屏幕实验的 Wayland 依赖](SCREEN.md)。可先只做 panel，再单独构建附加介质。工作机命令如下。

```sh
make build/monterey-view.elf
python3 -B monterey_base.py "$IPSW" "$private"
```

panel 需要板端原有 Weston、已连接的 DSI-1、可用 tmpfs 空间超过 2816 MiB。在 m12 放入额外的 monterey-view.elf 并设置 0700。执行 `sh local-session.sh panel "$utc"`，本轮查看器只读取指定像素区，退出时移除临时内存文件。除 serial、counts 和 rc 外另保留 view 用于生成报告。不要导出 ram。base、mapped 另需把新增的 .adt、.args、.payload 和 .tc 放入同一私有目录。分别为 base.raw 和 os.raw 启动一次工作机只读服务，按主文方式在板上运行 base 和 mapped。原始镜像仍保留在工作机。

## 从内核到进程

[实测记录](monterey.log)每行对应一个独立进程。[提取器](monterey_report.py)只输出固定的里程碑、计数和相对时刻。以下时间只用于同一进程内的先后比较。运行到限时的进程由 timeout 终止，返回 124。客体 panic 并请求重启时，启用 -no-reboot 的 QEMU 可能正常退出并返回 0。两者都不能直接表示是否启动成功。

| 配置 | 观测 |
|---|---|
| context-check | 无 Apple 输入。自编固件验证 B 上下文切回、内核 A 状态恢复、EL0 进入 SVC，以及 EL1 和 EL0 之间的双向指针认证。 |
| empty、ram、usb | 无盘时等根设备。HFSX 内存盘为 md0，虚拟 USB 外接同一镜像为 disk0，均可挂载。 |
| ram-observe | 39.584 秒时等待 IOAESAccelerator，没有观测到对应返回。 |
| vm-ram | 上游 VMApple 设备接入后，39.833 秒开始等待，40.964 秒发生挂载变化，41.054 秒观察到服务返回。到达交换子系统，随后遇到未实现的 HVC 0xc1000003。 |
| ctx-ram | 完成上下文切换，内核尝试加载 /sbin/launchd。缺少配套信任缓存，AMFI 拒绝执行，PID 1 被终止。 |
| recovery | 加载原版 RestoreTrustCache。1 GiB，65,536 页，32,434 次返回用户态、11,815 次用户态 SVC。launchd 成功启动 restored_external，随后在 /mnt5 创建 tmpfs 时收到 Invalid argument。 |
| large | 2 GiB，131,072 页，33,328 次返回用户态、12,634 次用户态 SVC。成功启动 restored_external，多一次挂载变化，未见 /mnt5 报错，进入 enable_usb。未接入物理 USB 设备模式。 |
| os、volume、object | 均选中 disk1s1。APFS 尝试挂载 Macintosh HD，报告没有卷组且读不到 system-volume-auth-blob。系统要求根卷认证，随后 panic 并请求重启。 |

SVC 为 EL0 发起的同步调用次数，不代表成功调用数或不同进程数。没有用自编 EL0 程序代替系统进程证据。串口中的 launchd 自身日志、恢复服务成功启动的记录、异常级别切换和根目录 API 命中相互印证。没有采集用户键盘、摄像头、HDMI 输入或个人卷。

## 实现范围

* [21G115 准备程序](monterey.py)核对同一版本的原始内核、设备树与恢复盘。入口为 0x6359d488，启动参数采用 [XNU 8020 的 ARM64 定义](https://github.com/apple-oss-distributions/xnu/blob/xnu-8020.140.41/pexpert/pexpert/arm64/boot.h)。固件使用 RNDR 提供 64 字节新熵。预试发现该字段只有四字节对齐，改成两个对齐的 32 位写入。较早的基础组和 vm-ram 固件入口横幅沿用了旧版本字符串，实际跳转地址正确，发布文件已更正横幅。26B131 的入口和布局不变。
* [新建测试虚拟机](monterey_machine.py)只在 QEMU virt 上连接上游 VMApple 外设，设备源文件与签名源码包相同。保留 [旧实验](CLOCK.md)的独立构建与退出结果。该虚拟设备的内部状态不能提供真实 Apple 硬件身份或机密性，只可用于一次性的公开发布介质测试，不应输入个人信息、使用个人磁盘或持久保存敏感数据。
* [EL2](virt.S)按 [Apple 的 VMApple 定义](https://github.com/apple-oss-distributions/xnu/blob/xnu-8020.140.41/pexpert/pexpert/arm64/VMAPPLE.h)处理 3、4、5 号上下文请求。参考 [pac_asm.h](https://github.com/apple-oss-distributions/xnu/blob/xnu-8020.140.41/osfmk/arm64/pac_asm.h)和[用户上下文临时切换](https://github.com/apple-oss-distributions/xnu/blob/xnu-8020.140.41/osfmk/arm64/machine_routines_asm.s)。[模拟器扩展](a1-contexts.h)用 QEMU 随机源为新选择符分配独立状态，按异常级别恢复寄存器，继续使用 QEMU 原有指针认证指令。仅单核，两个表各最多 2,048 项。未实现迁移、快照恢复或嵌套的临时切换。请求不合法或容量耗尽时停止。
* [介质准备](monterey_media.py)仅接受固定 SHA-256 的本地 IPSW。恢复盘和系统盘各用其原始模块，再按清单 SHA-384、固定文件散列和条目数核对。按 [XNU 的序列化结构](https://github.com/apple-oss-distributions/xnu/blob/xnu-8020.140.41/osfmk/arm/trustcache.c)在内核之前放置，使用 [TrustCache 内存映射](https://github.com/apple-oss-distributions/xnu/blob/xnu-8020.140.41/osfmk/arm64/arm_vm_init.c)。未修改 Apple 内核、模块条目、系统程序或根卷安全设置。本实验没有实现 iBoot 硬件信任链。实测内核为 8020.140.49，引用的公开源码为 8020.140.41，存在版本差异。

## 磁盘与可见文件

[Apple 的 12.6 21G115 IPSW](https://updates.cdn-apple.com/2022FallFCS/fullrestores/012-40537/0EC7C669-13E9-49FB-BD64-9EECC1D174B2/UniversalMac_12.6_21G115_Restore.ipsw)中，RestoreRamDisk 为 167,546,880 字节的 HFSX 恢复环境，包含恢复服务，没有 Finder 或 WindowServer。OS 项是独立的 UDIF。展开后整个 GPT 为 16,219,407,872 字节。LZFSE、直接存储和 IGNORE 三类范围按位置展开，IGNORE 补零但不计入该文件的分区 CRC。APFS CRC 为 0x220ebc5c。验证了七段 CRC、内层 ZIP 校验和、整包及输出盘散列，独立的完整解压也得到同一磁盘。参见 [QEMU DMG 驱动](https://github.com/qemu/qemu/blob/v11.1.0/block/dmg.c)。

[离线清点](monterey_inventory.py)用 7-Zip 22.01 读取从 LBA 409634 开始、长 31268864 个扇区的 APFS 分区，列出 572,452 项。其中 /sbin/launchd 为 976,336 字节，/usr/lib/dyld 为 2,177,216 字节，/usr/libexec/configd 为 1,214,560 字节。Finder 主程序为 22,958,944 字节，SkyLight 内的 WindowServer 为 221,408 字节，loginwindow.app 主程序为 2,754,560 字节。只核对了目录、模式和大小。参考 [Apple APFS 格式](https://developer.apple.com/support/downloads/Apple-File-System-Reference.pdf)。

系统盘通过 [NBD](https://github.com/NetworkBlockDevice/nbd/blob/master/doc/proto.md) 和 ADB reverse 从 Windows 提供，xHCI 向 XNU 暴露 USB 存储。只允许固定镜像、一次连接、临时导出名和对齐读请求。Windows 只监听回环地址，板端使用私有目录的 Unix 套接字。不要把临时导出名或运行记录复制到公共位置。服务端和 SCSI 的统计层次不同，启动前探测还会读 512 字节。恢复 USB 组为 19 次共 44,032 字节，SCSI 18 次共 43,520 字节，零写。三轮完整系统盘各为 270 次共 1,093,120 字节，SCSI 各 269 次共 1,092,608 字节。服务端均无被拒请求，正常断开。

## 复现与恢复

只在有权使用相应系统素材的环境进行。仓库和实验包不提供 Apple 文件、信任缓存、完整设备树、私有观察器映射或 QEMU 程序。离线验收不依赖这些输入。Ubuntu SDK 编译固件，工作机使用 Python 3.9 或更新版本，介质准备另需 lzfse 0.4.2.post1。请使用新的私有目录，完整磁盘和临时清点副本各需约 16 GB 额外空间。固定文件 SHA-256 用于复现实验，不能替代上游签名验证。

```sh
python3 -B test_monterey.py
python3 -B check_monterey.py
make build/monterey.bin build/monterey-vm.bin build/monterey-ctx.bin build/monterey-os.bin build/context-test.bin build/offline.elf
python3 -B monterey_media.py "$IPSW" "$private" --full
python3 -B monterey_inventory.py "$private/os.raw" --tool 7z
```

只跑恢复环境可省略 --full 和目录清点。完整工程可用 `python3 -B verify.py --build build --monterey-inputs "$private"` 核对。旧的 --inputs 仍专供 26B131。要重建模拟器，在 Ubuntu SDK 中按 [CLOCK.md](CLOCK.md) 准备 [model-build.lock](model-build.lock) 所列文件、签名和公钥。模拟器使用新的构建目录，观察器另用空目录，避免与原版本混用。以下代码从 a1-port 目录执行。

```sh
sh build-emulator.sh --monterey "$deps" "$qbuild"
sh build-contexts.sh "$qbuild"
mkdir -m 700 "$obs"
mkdir -m 700 "$obs/build"
cp Makefile startup_trace.c startup_pair.h "$obs/"
cp "$plugin_header" "$obs/build/qemu-plugin.h"
python3 -B startup_map.py --monterey "$private/KernelCache.raw" "$obs/build/boot_labels.h"
make -C "$obs" build/paired.so
```

按 [DEVICES.md](DEVICES.md) 和 [LOCAL.md](LOCAL.md) 准备板端原有 usb-run 运行库、offline.elf、COM8 核对标记 port。实际板端阶段目录为 /tmp 下由 root 创建的 0700 私有目录。下面的 stage 指它的路径。只在已经确认串口和 ADB 传输均指向目标板后操作，先用 `mkdir -m 700 "$stage/m12"` 创建空目录。通过 ADB 把下列普通文件放到 m12，目录外不新建客体文件。

| 来源 | 在 m12 内的文件名 |
|---|---|
| run-monterey.sh，monterey.sha | local-session.sh，monterey.sha |
| build/monterey.bin、monterey-vm.bin、monterey-ctx.bin、monterey-os.bin | boot.bin、vm.bin、ctx.bin、os.bin |
| build/context-test.bin，观察器 build/paired.so | context-test.bin、paired.so |
| qbuild 内的 monterey-qemu、context-qemu | 保持原名，权限 0700 |
| private 内的 KernelCache.raw、restore.img、*.args、*.adt、*.tc | 保持原名。os.raw 保留在工作机 |

基础对照 empty、ram、ram-observe、usb、system 另用 [NETWORK.md](NETWORK.md) 构建的 ../volume/input-qemu。各模式仅检查其使用的文件。依赖的 SHA-256 见 [monterey.sha](monterey.sha)，构建环境改变可能导致程序散列不同，必须先独立核对差异。原始工作机磁盘不要传给开发板。

在板端 m12 执行下列命令。utc 由工作机给出当前 UTC，格式为 YYYY-MM-DDTHH:MM:SS，不依赖 Buildroot 的日期。先跑 context-check，然后用 large 运行 2 GiB 恢复环境。

```sh
sh local-session.sh context-check "$utc"
sh local-session.sh large "$utc"
```

系统盘先在工作机执行下列命令。stage 参数必须为板端绝对路径，transport 为 ADB transport ID。等看到 ready 后 90 秒内在板端执行一轮 `sh local-session.sh object "$utc"`。os、volume、object 分别是无载荷、chosen 载荷、boot-object-manifests 载荷对照。usb 模式需另启一个服务并选择 restore.img。不要同时启动两轮。

```sh
python3 -B readonly_nbd.py --adb "$adb" --port "$port" --transport "$transport" --stage "$stage/m12" --disk "$private/os.raw"
```

将打印的 test.* 目录内的 serial、counts、rc 放回工作机私有目录后，用 `python3 -B monterey_report.py large "$run"` 提取对应结果，按模式替换参数。context-check 只需 serial。早期预试的 SCSI 扇区统计在提取时统一换算为字节。正常停止后临时转发会自动撤销。若 ADB 中断，恢复同一传输后检查反向转发列表，仅删除本轮的 localfilesystem 端点，确认模拟器结束后再清点并删除本次的临时文件。板上没有新增开机项或分区改动，重启 Buildroot 也会清除 tmpfs。

## 离桌面还差什么

[Apple 的签名系统卷说明](https://support.apple.com/guide/security/signed-system-volume-security-secd698747c9/web)与 [QEMU VMApple 启动前提](https://www.qemu.org/docs/master/system/arm/vmapple.html)描述了启动验证和已安装虚拟机的要求。这里直接读取的是安装包里的 OS 镜像，缺少可验证的已安装卷组和完整的启动交接。当前结果无法证明本机启动、图形登录、桌面网络、图形加速或实体 USB 设备模式可用。板载 HDMI 测试仍缺线，未改变其他版本的外设结论。
