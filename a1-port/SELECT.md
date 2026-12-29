# 在 DshanPi A1 上按 APFS 卷 UUID 选择启动盘

**增加一块空白磁盘后，XNU 仍挂载了同一个 APFS 恢复卷。** 单盘时它叫 disk1s1，双盘时变成 disk2s1。无需在启动命令行中预填盘号。此变化解决了设备枚举顺序影响选盘的问题，验证范围是固定的单卷恢复盘。尚未加载完整 macOS 系统或执行第一个用户进程。

## 两种选卷方式的实测差别

[生成程序](boot_volume.py)先验证输入 SHA-256，再核对固定 356 MiB 恢复镜像的两个 APFS 卷超级块，取一致的 apfs_vol_uuid。卷 UUID、容器 UUID 和 GPT 分区 GUID 是不同的字段。参见 [Apple File System Reference](https://developer.apple.com/support/downloads/Apple-File-System-Reference.pdf#page=57)。此处只识别固定版本的已知内容，没有实现通用的 APFS 检查点查找、对象映射或卷组选择。不要把同一个卷的两个副本同时连接到虚拟机。

* `match` 在设备树 /chosen 的 root-matching 中指定 IOMedia，要求 IOPropertyMatch 中的 UUID 等于目标卷的 UUID。引导命令行只有 `-v serial=3`。用该属性后设备树增长了 208 字节，首次试运行被旧引导程序按长度拒绝，未进 XNU。单独编译 select.bin 使预期长度与新树一致，保留原有校验。
* `absent` 只把上述 UUID 换成不存在的值。有效的卷仍能被读到，但没有被选为根卷。
* `resource` 使用相同的实际卷 UUID，指定 `rd=uuid boot-uuid=…`，走 boot-uuid-media 资源匹配路径。观察窗口内未选择根卷。该结果只针对这份镜像和当前驱动组合。

两条路径的匹配方式见 Apple 公开的 [IOFindBSDRoot](https://github.com/apple-oss-distributions/xnu/blob/main/iokit/bsddev/IOKitBSDInit.cpp)。公开版和此次 Darwin 27.2.0 的构建可能不同。程序只修改本次虚拟机的设备树和参数，没有修改 Apple 内核、卷内容或安全策略。

## 32 GiB 稀疏测试盘

[四次实测](select.log)均在同一块 A1 的 Buildroot 6.1.75 上运行。每轮单核 QEMU TCG 11.1.4，XNU 识别 262,144 个 16 KiB 页。每次限时 100 秒，从虚拟机开始运行计时。独立的 32 GiB 稀疏文件在 eMMC 的 /userdata 下，实际分配约 388 MiB。逻辑扇区和物理扇区均为 4096 字节。第一分区是 30 MiB 的空 HFS+，第二分区从 31 GiB 处开始，包含未经修改的 APFS 恢复容器。双盘时另加 64 MiB 的空白只读 VirtIO 盘，位于 tmpfs。

| 匹配方式 | 模拟磁盘数 | 目标盘读取 | 其中 APFS 读取 | 其他盘读取 | BSD 根卷 | 挂载 |
|---|---:|---:|---:|---:|---|---|
| 卷属性 | 1 | 64 | 54 | 0 | disk1s1 | 完成 |
| 卷属性 | 2 | 64 | 54 | 7 | disk2s1 | 完成 |
| 不存在的卷属性 | 2 | 36 | 26 | 7 | 未选中 | 未见 |
| boot-uuid 资源 | 2 | 36 | 26 | 7 | 未选中 | 未见 |

[板端脚本](run-select.sh)在进程内按 QEMU 设备和请求配对。输出使用临时的磁盘顺序号，不保留指针。每个读请求都有成功的读完成与请求完成。双盘各多一次未匹配到读操作的请求完成事件，没有将其算入读盘。未观察到客体写请求。事件格式见 [QEMU 块设备跟踪定义](https://github.com/qemu/qemu/blob/master/hw/block/trace-events)。

* 两组挂载成功的目标盘读取顺序、位置、大小完全一致，各读 286,720 字节。其中 APFS 范围内读 221,184 字节。两个对照组在 APFS 范围内各读 106,496 字节。辅助盘每轮读 4,608 字节。日志中的 containers 统计的是容器打开消息的次数，重复出现不代表存在多个容器。
* [GPT 规范](https://uefi.org/specs/UEFI/2.10/05_GUID_Partition_Table_Format.html)中的逻辑扇区和 [VirtIO 块请求](https://docs.oasis-open.org/virtio/virtio/v1.2/virtio-v1.2.html)的 512 字节计数单位不同。31 GiB 对应 GPT LBA 8,126,464，对应读请求起始扇区 65,011,712。目标盘前 3 个请求均覆盖保护 MBR、主 GPT 头和分区表。
* 限时退出码为 124。挂载成功的两次都观察到根块设备节点和 vfs_init_io_attributes。四次均未采到非空 rootvnode，未见 EL0 返回、来自 EL0 的异常或用户态 SVC。[平台等待](WAIT.md)与[系统卷缺失](USERSPACE.md)仍未解决。

## 菜单与输入联测

[菜单启动记录](select-menu.log)使用原有 358 MiB 小盘和 512 字节扇区，在 DSI-1 上进行两轮 4 GiB 单核自检。第二轮增加同样的 64 MiB 空白盘。两次均启用 `-s` 来观察延迟匹配。新的 [select-panel](screen.c) 先核对串口的卷属性匹配消息，从 BSD root 消息提取本轮盘号，要求同一卷报告挂载完成并且两个 USB HID 设备均已打开，随后才连接私有 QMP。退出前独立检查磁盘数、读完成数、卷名与 HID 分发。

| [菜单](run-menu.sh)模拟选中自检 | 单盘 | 双盘 |
|---|---:|---:|
| 客体画幅 | 480×800 | 1280×720 |
| 根卷盘号 | disk1s1 | disk2s1 |
| 读请求完成数 / 字节 | 65 / 257,024 | 72 / 261,632 |
| 读写错误 / 写请求 | 0 / 0 | 0 / 0 |
| 运行秒数 | 69 | 69 |
| DSI-1 展示帧数 | 79 | 79 |
| 逐像素核对 / 不符 | 30,336,000 / 0 | 30,336,000 / 0 |
| 合成键盘 / 指针分发 | 2 / 3 | 2 / 3 |
| EL1 返回 EL0 | 0 | 0 |

颜色和缩放由宿主 [Mali-G52](GPU.md) 处理，Weston 提供呈现确认。没有验证物理键鼠、应用响应、WindowServer 或图形登录。两轮画幅和磁盘数同时变化。判定盘号变化时使用上方只改磁盘数的独立对照。

## 复测与恢复

依照 [BOOT.md](BOOT.md) 确认输入和使用授权。选用 [DISK.md](DISK.md) 的板端私有目录、输入与 root.so，另备 [QUAD.md](QUAD.md) 和 [MENU.md](MENU.md) 的单核板载屏工具及菜单。无需重新格式化或分区。脚本只在原 Buildroot 6.1.75 的已核验目录下使用，不适合把实物设备当作输入路径。

工作机上的 inputs 包含固定的 DeviceTree.raw、restore.img。引导文件只在本地生成，不分发。对照和菜单均使用本轮的脚本与清单。

```sh
umask 077
python3 -B boot_volume.py "$inputs" "$stage/select"
make build/select.bin build/select-panel.elf
cp build/select.bin build/select-panel.elf select.sha select-panel.sha run-select.sh "$stage/"
cp local-session.sh run-local.sh run-menu.sh local.sha menu.sha "$stage/"
(cd "$stage" && sha256sum -c select.sha && sha256sum -c menu.sha)
```

板端目录和 select 子目录都设为 root 所有、权限 0700，位于 tmpfs。要有超过 6 GiB 的可用内存和超过 2 GiB 的 /userdata 可用空间。每轮单独运行，传入工作机新取得的 UTC 时间，格式 YYYY-MM-DDTHH:MM:SS。依次运行下列四组，每次等进程退出并检查 report 的末行。

```sh
bash run-select.sh match 4096 0 "$utc"
bash run-select.sh match 4096 1 "$utc"
bash run-select.sh absent 4096 1 "$utc"
bash run-select.sh resource 4096 1 "$utc"
```

每轮要私下取回 result 目录中的 report 与 reads。脚本用单独的输出目录、只读文件和 O_DIRECT，检查进程、挂载 ID、设备与 inode。退出时比较写入的四个区域、复核输入摘要并删除本次稀疏文件和私有串口。没有对整个 32 GiB 逐字节校验。脚本本身成功表示测量已执行，不表示挂载成功。

菜单组运行 `sh run-menu.sh demo-select "$utc"`，保存 out 目录下的 ui、ui.err、launcher.png、log、err 和 rc。`interactive-select` 供使用者手动选择，尚未验证真人输入。原有 demo 和 demo-large 不改变选择策略。检查器在工作机运行，要求无额外行，出现盘号、负对照、读序列和启动进度变化时应单独复核。

```sh
python3 -B check_select.py --collect "$one" "$two" "$absent" "$resource"
python3 -B check_select.py --menu "$menu"
python3 -B check_select.py
python3 -B test_select.py
```

复测后核对每轮 cleanup=verified 与菜单的 integrity=verified。程序未写入引导区或开机服务。异常时先确认当前进程已退出，按 result 和本次脚本确认的临时文件逐项清理，不要批量删除 /userdata。日志中不包含真实卷标识、内存指针、原始串口内容或系统文件。

## 和可用桌面的距离

此次仍使用 356 MiB 恢复镜像。32 GiB 是磁盘地址范围，增加空白区域不会增加系统文件。这次再次检查镜像目录，能找到 launchd，找不到 WindowServer、loginwindow 和 Finder。Apple 区分[恢复镜像和已经安装系统的虚拟磁盘](https://developer.apple.com/documentation/virtualization/installing-macos-on-a-virtual-machine)。[Pectin 的制盘流程](https://github.com/Cosmo/pectin#getting-started)要求 Apple 芯片的 Mac 和受支持的目标板，当前环境不具备这些条件。

板端目前能显示启动帧缓冲。核对 Linux 上的 [Reims 图形后端环境要求](https://github.com/steelbrain/reims-vgpu/blob/master/docs/install.md)，该项目的 ARM64 Linux 路径需要符合其内核版本要求的系统、KVM、Vulkan 和 udmabuf。本机仍是 6.1.75，/dev/kvm、/dev/udmabuf、/usr/lib/libvulkan.so.1 均不存在，系统的两个常用 Vulkan ICD 目录也不存在。没有安装该后端或改动内核。这里仅判断当前运行环境，不据此断言芯片不支持这些能力。
