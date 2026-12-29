# DshanPi A1 板端连续启动与 DSI 输入

[两次热重启](CYCLE.md)使用 cycle-test 或 cycle-menu，启动项在每次进入时先移除。仅首轮成功后才安排第二轮。

后续的 [整板热重启实验](RESTART.md)单独增加了 `once` 参数。这一模式会临时写入 /etc/init.d，供下一次开机使用。下文的 repeat 和 focus 模式仍需手动启动，不写入启动项。

另有 [Mali-G52 显示模式](GPU.md)，使用相同的隔离启动流程，支持竖屏原尺寸和 1280×720 等比缩放。下文两轮记录为早先的 CPU 显示模式。

[板端启动记录](local.log)覆盖了两次独立的板上进程。Buildroot 仍负责引导，板子没有重启或改写启动分区。通过一次 ADB 命令启动测试，随后由板上的脚本顺序完成两轮。Windows 只在启动时提供 UTC，USB 线保持连接。没有验证拔掉 USB 后冷启动。

## 实测范围

| 观测项 | 第一轮 | 第二轮 |
|---|---:|---:|
| HID 观测插件 | 加载 | 未加载 |
| 单轮用时，整秒 | 59 | 59 |
| eMMC 上的只读文件 | 65 次读，257024 字节 | 65 次读，257024 字节 |
| 客体写请求和读错误 | 0 | 0 |
| XNU 根卷 | disk1s1，ramdisk | disk1s1，ramdisk |
| DSI-1 呈现反馈 | 73/73 | 72/72 |
| QMP 确认，键盘及指针 | 2 和 3 | 2 和 3 |
| IOHIDDevice 报告入口 | 5 | 未测 |
| EL1 返回 EL0 | 0 | 0 |

DSI-1 显示从第一张非黑启动帧开始。反馈由 Weston 返回，分辨率为 480×800，记录更新过的帧数。虚拟机串口报告恢复卷挂载后，窗口才连接本次运行专用的 QMP 套接字。合成测试执行 Shift 按下、失焦释放、按下指针、移动和释放，不订阅实体键鼠。QMP 确认只说明模拟器接受了命令。第二轮没有加载插件，记录中的 reports=0 不能解释为丢失了 5 次报告。APFS 路径尚未验证真人输入、应用响应或桌面。有关触摸芯片不应答的问题见 [INPUT.md](INPUT.md)。

## 本地运行与隔离

[准备脚本](run-local.sh)只允许在已核实的 6.1.75 A1 板上运行。先检查 /userdata 来自 179:8 的 ext4，预留 2 GiB 可用空间，并检查 DSI、Weston 与 tmpfs。每次新建权限为 0700 的目录，放入只读普通文件和可执行程序。两次使用同一份 GPT 文件，各自分配新的 1792 MiB 内存。启动前后均校验[文件清单](local.sha)。这些是实际 eMMC 写入，删除临时文件不保证闪存物理擦除。没有把块设备交给虚拟机。

[进程初始化](offline.c)将标准输入改为 /dev/null，关闭额外文件描述符，创建新的 Linux 网络命名空间，设置 no_new_privs 并使用最小环境。[单次会话](local-session.sh)核实命名空间与 PID 1 不同、仅有 lo，并确认 QEMU 与脚本处于同一命名空间。虚拟以太网连接到内部空集线器。窗口通过文件系统中的本地 Wayland 套接字呈现。命名空间只隔离网络，程序仍以 root 运行并依赖板上的 Buildroot 系统库和 Weston。

会话通过 /proc 校验可执行文件、两项附带动态库、根盘的挂载 ID、设备号和 inode。此次文件状态标志 02600000 包含 ARM64 的 O_DIRECT，访问模式为 O_RDONLY。该检查证明文件来自板上 eMMC 文件系统，不推断每个读取都产生一次物理介质访问。每轮仅保存异常级切换与存储计数。临时串口和内存文件在退出时删除。板上宿主显示 1970 年且没有可读的 RTC 日期。脚本以启动参数的 UTC 加上 /proc/uptime 整秒增量设置每轮虚拟 RTC，没有调整宿主时间。

## 环境和复核

先核实软件授权。标准 [macOS 27 许可第 2.J 条](https://www.apple.com/legal/sla/docs/macOS27.pdf#page=5)限制在非 Apple 品牌电脑上安装、使用或运行相关软件。仓库只包含实验源代码、摘要与检查记录，未附 Apple 二进制、系统镜像或第三方运行库。测试沿用 [NETWORK.md](NETWORK.md) 的输入构建目录和 [VOLUME.md](VOLUME.md) 的磁盘布局。恢复盘只含恢复环境，缺少完整桌面需要的系统和数据卷，见 [USERSPACE.md](USERSPACE.md)。

在 SDK 工程中沿用 [BOOT.md](BOOT.md) 的 Wayland 链接库及协议生成环境。

```sh
make build/local.elf build/offline.elf
python3 -B check_local.py
python3 -B test_local.py
```

板端私有 tmpfs 目录需要具备原有的 volume、guest、usb-run、recovery 与 touch 输入。两份新增程序放在顶层，与 run-local.sh、local-session.sh、local.sha 同目录。清单固定本次交叉编译结果和 LF 换行，缺失或摘要不符时停止。此次在板端 shell 中执行的进程组织如下。变量 utc 取工作机当前 UTC，格式为 YYYY-MM-DDTHH:MM:SS。

```sh
umask 077
out=$(mktemp -d ./lproof.XXXXXX)
setsid sh -c 'sh ./run-local.sh repeat "$1" >"$2/log" 2>"$2/err"; echo $? >"$2/rc"' \
    sh "$utc" "$out" </dev/null >/dev/null 2>&1 &
```

等到 rc 文件出现，确认返回值 0、err 为空和日志末尾有 integrity=verified 与 cleanup=verified。只复制本次 lproof 目录到本地，运行 `python3 -B check_local.py --collect "$evidence"` 生成删去临时目录名的记录。工具检查两轮时间顺序、硬件路径、盘读写、呈现反馈、输入观测和退出清理。

另有显式 `focus` 参数，仅供选择转发本窗口内的实体输入时使用。该模式无合成输入和 HID 插件，F12 退出窗口，最长 600 秒。此模式未做真人实测，早退或超时均可能返回失败。没有自动启动项。异常断电后仅检查本次新建的 /userdata/.a1-local. 加六位随机字符的目录。确认没有相关进程、文件归属和清单吻合后，按准备脚本的 cleanup 文件列表逐项删除并用 rmdir 移除空目录。不要删除其他程序或用户文件。
