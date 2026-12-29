# A1 实时时钟和挂载后的启动检查

在 RK3576 板载 Linux 上用单核 QEMU TCG 引导。全部运行从现有 tmpfs 加载，未改变 Buildroot 时钟或 eMMC。下列六组均由 kernel_task 挂载 md0s1，均未观察到 AArch64 EL0、来自 EL0 的异常或用户态 SVC。恢复卷缺少完整系统和图形会话，见[目录和首次运行检查](USERSPACE.md)。[实验记录](clock.log)按组保存，串口只保留固定匹配片段。各组的计数、驱动观察和串口来自不同输出流，行号不能当成跨流时序。

| 配置 | QEMU 11.1.4 | PL031 读 / 写 | 最后串口活动（秒） | 观察结束 |
|---|---|---|---:|---|
| baseline | 发行版 | 0 / 0 | 110 | 240 秒限时 |
| rtc | 发行版 | 3 / 1 | 57 | 240 秒限时 |
| observe | 发行版加入口观察 | 3 / 1 | 57 | 240 秒限时 |
| paired | 发行版加调用关联 | 3 / 1 | 57 | 240 秒限时 |
| control | 自编版加调用关联 | 3 / 1 | 47 | 240 秒限时 |
| model | 同一自编版，额外系统总线设备 | 3 / 1 | 46 | 第 47 秒触发保护退出，状态 86 |

最后活动由串口文件与设置文件的修改时间相减取得，分辨率为秒。这个时间不能表示准确的挂载耗时或桌面启动速度。各进程独立，部分运行时间重叠，CPU 负载和 RTC 基准时刻不同。最末一次采样可能比 timeout 多 1 秒。

## 实时时钟

[rtc.py](rtc.py) 从原始设备树取回 PL031 叶节点，只将 reg 改到 ARM virt 的 PL031 位置。父总线基址为 0x08000000，偏移为 0x01010000，占 4 KiB。没有新增闹钟中断。引导参数只更改设备树长度。另有一套空盘配置供[外设联测](IO.md)使用。生成完毕后删除新增节点做反向校验，要求其余设备树逐字节不变。可对照 [ARM virt 地址分配](https://github.com/qemu/qemu/blob/v11.1.0/hw/arm/virt.c) 和 [PL031 寄存器](https://github.com/qemu/qemu/blob/v11.1.0/hw/rtc/pl031.c)。

Buildroot 当时的日期在 1970 年。每个进程单独用工作机 UTC 设置客体日期，使用 QEMU 虚拟时钟。除基线外均读到一次控制寄存器、两次秒数，秒数符合各自的 UTC 和运行窗口。观察到 IORTC 发布，三组带调用关联的实验都收到 IORTC 服务对象。实测范围仅覆盖读取和驱动匹配，未验证 RTC 跨重启保持时间。

## IOKit 与停止条件

[观察器](startup_trace.c)使用 TCG 插件 API 7。它按固定版本内核的公开接口名称标记 19 个入口，只在运行时比对静态字符串地址，不转储客体内存。配对模式把服务字典的返回结果与同栈、同字典、250 毫秒内的下一次等待相联，再按返回位置和栈核对结果。只跟踪四种服务。接口定义见 [IOService.h](https://github.com/apple-oss-distributions/xnu/blob/main/iokit/IOKit/IOService.h) 和 [IOService.cpp](https://github.com/apple-oss-distributions/xnu/blob/main/iokit/Kernel/IOService.cpp)。公开版本只用于解释 API。

三组都记录到 IODTNVRAM、AppleUSBHostResources 和 IORTC 返回对象。对 IOAESAccelerator 的两次等待均使用不设超时的参数，第二次出现在查询 AppleAPFSContainer 之后。未捕获匹配的返回回调。已缓存的翻译块可能漏报返回，缺失记录不足以证明线程一直阻塞或此处是唯一障碍。

control 和 model 使用相同的 ARM64 程序、内核、参数策略与恢复盘。model 在虚拟总线上接入 QEMU 自带的设备模型和相应的树节点。[构建准备脚本](prepare_model.py)在需要硬件绑定身份时直接结束虚拟机，不使用示例身份或替代密钥。此次实际到达了这个条件，进程退出码 86。已停止这条实验路径。保留保护逻辑和原始退出结果用于审计，未修改 Apple 内核或认证策略。当前脚本会把 86 传给外层调用方，原记录取自 QEMU 子进程的 status 文件。

## 构建与校验

无需 Apple 输入即可执行 `python3 -B verify.py`。校验包含六组时间窗口、PL031 秒数、EL0 计数、挂载标志、等待与返回、程序摘要及保护退出。`python3 -B test_clock.py` 检查损坏或相互矛盾的日志。原始串口、静态地址标签、插件二进制、第三方库与恢复盘不分发。原日志摘要用于在本地比对，离线检查无法独立认证实验来源。

Ubuntu x86_64 上的构建依赖见 [model-build.lock](model-build.lock)。脚本只写新目录，读取已备好的输入，不联网，不修改系统工具。输入按清单的相对路径放置，另备官方签名和发布者公钥。

* [QEMU 官方下载与签名说明](https://www.qemu.org/download/)提供的发布者指纹为 `CEACC9E15534EBABB82D3FA03353C9CEF108B584`。准备 [源码归档](https://download.qemu.org/qemu-11.1.4.tar.xz)、[签名](https://download.qemu.org/qemu-11.1.4.tar.xz.sig) 和名为 `qemu.pub` 的发布者公钥。
* pkgs 中的 ARM64 开发包来自 Debian bookworm 和 trixie，Python wheel 来自 PyPI。hostdeps 中是 Ubuntu noble 的三个 Clang 15 包。另将 noble 的 libc6 2.39-0ubuntu8.14 amd64 包保存为 clang-libc.deb。仅在新目录内使用该运行库和编译器副本。
* libs 中的 libfdt 和 libnettle 来自 [usb-arm64.lock](usb-arm64.lock) 对应运行库，其余七个库从 A1 原系统 /usr/lib 按文件名取实际内容。主机需要 Python 3.10、venv、GnuPG、dpkg-deb、GNU tar、xz、GCC、libLLVM-15.so.1、pkg-config、glib 开发头、patchelf、file 和百问网 SDK 提供的 AArch64 工具链。SDK 默认目录可用环境变量 SDK 指定。

```sh
sh build-emulator.sh "$deps" model-build
make build/rtc.bin build/model.bin build/transitions.bin
```

实测从全新目录重建成功。二进制包含构建路径，两份 12,678,640 字节的程序摘要不同。两者分别在同一块 A1 上通过[自编 EL0 对照](selftest.log)。本次 XNU 实验使用第一份，第二份只执行自编对照。任意新构建都应使用同次生成的 build.sha。对照不要求启用额外设备，也不需要恢复盘或内核。在已准备好 usb-run 的 A1 私有 tmpfs 中放置 transitions.bin、run-selftest.sh 和 rtc 目录下的 a1-qemu、build.sha，运行 `sh run-selftest.sh original`。独立进程应记录 3 次 EL0 返回和 3 次用户态 SVC。脚本的 rebuilt 选项用于同时存放第二份程序，文件名和清单内路径须对应 rtc/a1-rebuilt 与 rtc/rebuilt.sha。

## 本地复核

系统素材和使用条件见 [BOOT.md](BOOT.md) 及 [Apple 许可第 2.J 条](https://www.apple.com/legal/sla/docs/macOS27.pdf#page=5)。仅在具备相应授权的环境使用。现有运行结果可离线复核，无需重启开发板。下列准备命令在 a1-port 中执行，stage 延用 [DEVICES.md](DEVICES.md) 的布局，含 md0 与只读空盘。可选插件只在本地生成，头文件取自 [QEMU API 7](https://raw.githubusercontent.com/qemu/qemu/v11.1.0/include/plugins/qemu-plugin.h) 并放在 build/qemu-plugin.h，Makefile 会核对其摘要。

```sh
python3 -B rtc.py inputs "$stage/rtc"
cp build/rtc.bin build/model.bin "$stage/rtc/"
cp rtc.sha model.sha io-clock.sha run-clock.sh run-io.sh "$stage/"
python3 -B startup_map.py inputs/KernelCache.raw build/boot_labels.h
make build/startup.so build/paired.so
cp build/startup.so build/paired.so "$stage/rtc/"
cp model-build/a1-qemu model-build/build.sha "$stage/rtc/"
(cd "$stage" && sha256sum -c rtc.sha && sha256sum -c io-clock.sha && sha256sum -c model.sha)
```

`run-clock.sh` 接受配置名与工作机传入的 UTC，格式为 `YYYY-MM-DDTHH:MM:SS`。baseline 和 rtc 不使用插件。observe、paired 及 control 会检查实测插件摘要，工具链不同时需要重新核对。所有测试均使用单核虚拟机，禁用网络、真实磁盘和输入转发。用 Ctrl+C 终止前台实验或等计时器回收，核对恢复盘 SHA-256 和进程退出。重启会清除 tmpfs，无需写回 U-Boot 环境。

六个本地记录目录按 `clock-配置名` 存放后，可通过 `python3 -B check_clock.py --reduce "$records" --output fresh.log` 从原件重提取本次记录。程序刻意拒绝不同实验二进制或新行为，需单独复核新结果。
