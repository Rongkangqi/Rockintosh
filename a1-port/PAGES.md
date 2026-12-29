# 恢复盘启动依赖与 16 KiB 用户页实测

**恢复盘上能找到四个程序静态引用的全部必需文件。板端 QEMU 也能按这些文件的段大小和权限运行自编 EL0 程序。XNU 启动仍停在取得根目录之前。** 这两项检查都没有运行 Apple 用户程序。[平台等待记录](ORIGIN.md)和[首次用户态检查](USERSPACE.md)单独记录 XNU 的实际进度。

## 盘内能找到什么

对固定的 356 MiB 明文恢复盘运行 7-Zip 22.01，仅通过管道读取文件。系统版本字段为 macOS 27.2.1（26B131），共列出 2,722 项。在 System/Library/LaunchDaemons 下找到 9 份 plist，筛出 2 项 RunAtLoad 为真且未明确禁用的作业。另选 [XNU 的默认启动程序](https://github.com/apple-oss-distributions/xnu/blob/main/bsd/kern/kern_exec.c) 和 shell 供比较。这份清单不能推断作业实际启动顺序。

| 程序 | 必需文件 | 仅经弱链接找到 | 仅经弱链接缺失 | 80000002 页数 | 8000000c 页数 |
|---|---:|---:|---:|---:|---:|
| /sbin/launchd | 57 | 3 | 1 | 1,676 | 1,661 |
| /bin/sh | 47 | 0 | 1 | 871 | 867 |
| /usr/libexec/kernelmanagerd | 172 | 21 | 37 | 16,721 | 16,648 |
| /usr/local/bin/restored_external | 191 | 10 | 34 | 18,062 | 17,985 |

* 文件数含主程序和 dyld。按盘内符号链接解析后的路径去重。某文件只要有一条不经过弱链接的路径，就计入必需文件，其下游也重新计算。缺项按引用的安装名去重。两列页数只统计必需文件的初始映射。
* [解析器](runtime_layout.py)检查 207 个不同文件、414 个 ARM64 切片，对照 [Mach-O 头](https://github.com/apple-oss-distributions/cctools/blob/main/include/mach-o/loader.h) 和 [ARM64 线程结构](https://github.com/apple-oss-distributions/xnu/blob/main/osfmk/mach/arm/_structs.h)检查段范围、对齐、虚拟区间重叠、主程序和 dyld 入口。表头保留 [CPU 子类型](https://github.com/apple-oss-distributions/xnu/blob/main/osfmk/mach/machine.h)原始十六进制值。两个切片的文件关系相同，未预测内核选择。
* [汇总](runtime.log)中的 edges 按加载命令编号分类。另计 26 条扩展 dylib_use_command，其中 20 条标记弱链接，20 条标记 upward，14 条延迟初始化，0 条重导出。标记可重叠。延迟初始化的文件也参与检查。
* 只支持这份盘中实际出现的格式和绝对安装名。文件齐全不能说明符号、ABI、系统信任检查或动态加载成功，也不涵盖运行时打开的库。目录中没有 WindowServer、loginwindow 或 Finder。完整桌面仍需具备相应使用权和系统组件的介质。

## 在 A1 上验证了什么

Buildroot 6.1.75 上两次独立启动 QEMU 11.1.4 的 virt 单核 TCG，每次内存 1,792 MiB，未连接磁盘或网络。输入是 [自编程序](pages-entry.S)、[页表与异常处理](pages.c) 和一个 8,640 字节的计数表。计数表只包含不同权限、连续页数和重复次数等统计，丢弃原始地址、段顺序和库身份。八组映射独立分配物理页，重复计算共用库，所以总量不能用来估算 macOS 的实际内存占用。

EL1 使用 36 位虚拟地址、16 KiB 页、两级页表和 16 位 ASID。用户页设为非全局。页表和异常字段可对照 Linux arm64 的 [pgtable-hwdef.h](https://github.com/torvalds/linux/blob/master/arch/arm64/include/asm/pgtable-hwdef.h) 和 [esr.h](https://github.com/torvalds/linux/blob/master/arch/arm64/include/asm/esr.h)。每轮先按 1 至 8 访问，再按 5、8、3、6、1、4、7、2 重访相同虚拟地址。每次 SVC 回读 TTBR0、TCR 和 TPIDR_EL0。切换时客体没有主动刷新 TLB，不能推断模拟器或真实 CPU 保留了哪些缓存项。

| 每个 QEMU 进程的两遍合计 | 结果 |
|---|---:|
| 检查页首标记与页尾反码 | 148,982 |
| RX 页执行自编返回指令 | 91,550 |
| RW 页原子加与读回 | 13,688 |
| 访问段后未映射的保护页 | 10,980 |
| 每个 R 或 RX 段首页拒绝写入 | 3,736 |
| 每个 R 或 RW 段首页拒绝执行 | 9,112 |
| 正常完成的 SVC | 16 |

第二遍也检查各自的用户栈和首次写入的逐页标记。两次结果逐行一致，[记录](pages.log)只保存一份。每次 QEMU 观察到 14,716 次数据异常、9,112 次指令异常和 16 次 SVC，共 23,844 次 EL0 到 EL1 切换，返回 EL0 的次数相同。这是对模拟环境的验证，未验证 RK3576 原生执行这些指令、XNU 进程切换或 launchd 启动。没有改动 eMMC、启动项或板端网络设置。

## 复现和清理

在 a1-port 目录离线检查。第二组命令仅在已有与 [恢复盘清单](inventory.log) 相符的本地输入时运行。Windows 可用 `--tool "C:/Program Files/7-Zip/7z.exe"` 指定程序。

```sh
python3 -B check_pages.py
python3 -B test_pages.py
```

```sh
python3 -B check_pages.py --image inputs/restore.img --tool 7z
```

在 Ubuntu SDK 按 [构建说明](README.md)生成自编程序和测试表。沿用[网络实验](NETWORK.md)中的板端私有 tmpfs 目录、volume/input-qemu 和 usb-run 中的两份依赖。所需文件的实测摘要见 [pages.sha](pages.sha)。运行这项测试无需把恢复盘传到板上。

```sh
make build/pages.bin build/user-pages.bin
python3 -B check_pages.py --build build
cp build/pages.bin build/user-pages.bin run-pages.sh pages.sha "$stage/"
```

把上述文件放在已核对的板端目录，运行 `bash run-pages.sh`。只供 QEMU virt 使用，不可直接写入开发板启动介质。两次运行各自新建一个目录。等对应进程退出，从打印的目录分别取回 serial、counts、status、integrity 至工作机，每次单独执行下面的校验。

```sh
python3 -B check_pages.py --collect "$evidence" > collected.log
diff -u pages.log collected.log
```

确认结果后，只清理本次新增的四个文件及对应空目录。启动超时或异常时先核对进程已经退出并保留现场。公开包只包含汇总和自编程序，不含恢复盘、解包文件或系统原始日志。
