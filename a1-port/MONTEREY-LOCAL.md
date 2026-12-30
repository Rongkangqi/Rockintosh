# 从 eMMC 重启进入 macOS 12.6 恢复用户态

**同一份板载文件，连续两次整板热重启都运行到了 Apple 的 launchd 和 restored_external。第三次重启只启动原 Buildroot。** 工作机通过 COM8 发起正常重启并监看结果，ADB 用于读取状态和取回记录。启动过程中不需要工作机传入系统镜像、内存页或菜单选择。这里没有做断电冷启动。

启动顺序为板上 U-Boot、Buildroot、Weston、本机菜单、隔离的单核 QEMU TCG 和 21G115 客体。板子上的 Linux 负责 eMMC 与显示硬件。客体使用 2 GiB 的 16 KiB 页内存、原始恢复盘与配套信任缓存。没有挂接完整系统盘，没有启动 WindowServer 或 Finder，也没有验证 macOS 图形交互。[完整系统卷另测](MONTEREY.md)仍无法通过根卷认证。

[本机记录](monterey-local.log) · [验收脚本](check_monterey_local.py) · [脚本与程序摘要](m12local.sha)

| 观察项 | 第一次 | 第二次 |
|---|---:|---:|
| 菜单默认项 | 启动恢复环境 | 恢复与 USB 检测 |
| 宿主进入菜单 / 开始试验 / 结束，开机后秒数 | 19 / 33 / 189 | 19 / 33 / 229 |
| 首次观察到用户态，观察器计时秒数 | 43 | 46 |
| 返回 EL0 / EL0 回到 EL1 | 22,578 / 22,578 | 29,974 / 29,974 |
| 来自 EL0 的 SVC | 9,566 | 11,130 |
| DSI-1 呈现 / 匹配 / 丢弃 | 26 / 26 / 0 | 22 / 22 / 0 |
| 新增虚拟 USB 设备 | 无 | 键盘和绝对指针各一 |
| 实验目录 | 保留，下一轮已安排 | 已移除，不再安排 |

两次均在 md0 挂载恢复盘，并进入请求挂载临时文件系统的阶段。观察时间分别为 150 和 190 秒，QEMU 由限时器终止，返回 124。试验成功要求串口、异常级别切换、服务启动、屏幕反馈及运行后核验同时满足。两次都未在时限内观察到 enable_usb。另一次更长的 [large](monterey.log) 记录有该标记，它只表示恢复程序走到相关阶段。

第二次中，xHCI 给端口 2、3 的设备分配了地址，只观察到各自的默认控制端点。没有启用中断输入端点，没有向客体注入按键或转发触摸。不能由此推断键鼠可用。屏幕呈现计数来自 Weston 的 presentation-time 反馈，约 16 秒内将客体启动日志的帧缓冲显示在 DSI-1。它不衡量桌面帧率或 GPU 加速。

下图来自第一次重启时本机菜单提交的第一帧。菜单由本项目绘制。首项文案的时间为粗略估计，实际用时见表。

![第一次自动启动的板载菜单](Recovery.png)

## 准备

先在工作机按 [Monterey 说明](MONTEREY.md)准备 21G115 私有输入和交叉构建环境，按 [屏幕说明](SCREEN.md)准备客户端库。只使用有权使用的系统素材。保持原版 6.1.75 Buildroot 的 rcS、rcK 与 179:8 的 ext4 /userdata 挂载。原有脚本与本轮测试共用启动项名称，不要并行安装。

```sh
make build/offline.elf build/monterey-view.elf build/monterey-ctx.bin build/m12menu.elf
python3 -B verify.py --build build
```

先备份必要的数据和 /tmp 下的实验文件。重启会清空内存盘。确认 COM8 和操作用的 ADB 传输指向同一板。按 [本机隔离说明](LOCAL.md)准备 root 所有的 0700 私有 tmpfs 目录，以下称为 stage。它包含 port、offline.elf 和 usb-run。创建空的 0700 子目录 m12。以下文件均以普通文件复制进去，保留 LF 换行。

| 来源 | m12 内的名称 |
|---|---|
| [启动模板](cycle-init.sh)、[核对脚本](cycle-check.sh)、[暂存脚本](monterey-stage.sh)、monterey.sha、m12local.sha | 保持原名 |
| [本机控制器](monterey-local.sh) | cycle-control.sh |
| [运行脚本](run-monterey.sh) | local-session.sh |
| build 下的 m12menu.elf、monterey-view.elf、monterey-ctx.bin | 前两项原名，最后一项改为 ctx.bin |
| 私有构建的 context-qemu、paired.so | 保持原名 |
| 私有输入的 KernelCache.raw、restore.img、large.adt、large.args、recovery.tc | 保持原名 |

在板上进入 m12，执行以下准备步骤。清单校验面向这里列出的文件名。先在独立空目录启动一次菜单的 fallback 选项，12 秒不操作应返回 12。保存标准输出 log、标准错误 err、返回值 rc。工作机的审计目录下用 fallback 保存它们。

```sh
umask 077
cd "$stage/m12"
sha256sum -c m12local.sha
chmod 700 m12menu.elf
mkdir -m 700 menu
(cd menu && export XDG_RUNTIME_DIR=/var/run WAYLAND_DISPLAY=wayland-0 && {
    rc=0
    ../m12menu.elf fallback >log 2>err || rc=$?
    echo "$rc" >rc
    test "$rc" = 12
})
sh cycle-check.sh before >before
localdir=$(sh monterey-stage.sh) || exit 1
tag=${localdir##*.}
```

暂存约 286 MiB，局限在 /userdata 下一个新建的 0700 目录。逐文件比较并检查 48 个文件，尚未创建开机项。板端不会连接网络服务或使用外部磁盘。把 before 的三行、目录位置和 tag 私下保存到工作机，供后续核对。不要上传它们。

## 启动和核对

工作机取当前 UTC 的 Unix 秒数赋给下方 epoch，板端取当前 uptime。该时间只供客体使用，后续由上次 uptime 向前推进，不校准板端系统时钟。串口会话记录可以包含标识符，必须只在本地保存。

```sh
up=$(cut -d. -f1 /proc/uptime)
(cd "$localdir" && sh cycle-control.sh install restore "$epoch" "$up") || exit 1
sh cycle-check.sh armed "$tag" >floor
```

1. 把 floor 的一行紧跟在工作机保存的 before 后面，得到四行 prev，使用 LF 换行。实际启动项是 /etc/init.d/S99rockintosh-cycle。它先移除自己并同步，再由后台核对主板、上次启动标识、时间和文件，等待 DSI 就绪。安装脚本不发起重启。
2. 通过已核实的串口执行 `sync && reboot`。默认倒计时 12 秒。第一次选择恢复，第二次选择恢复与 USB 检测。有效的手动操作会取消原倒计时，45 秒未确认将选择返回 Buildroot。返回时控制器清除暂存。自动验证只覆盖了无人操作的路径。
3. 等待串口的 A1-CYCLE-DISARMED 和对应的 A1-CYCLE-PASS。出错或超时时先保留现场，切勿再重启。仅第一次正常结束才会安排下一次。在 /tmp 下新建独立的私有目录，放入工作机的 prev 和核对过摘要的 cycle-check.sh，执行 `sh cycle-check.sh 1 "$tag" <prev`，将输出保存为工作机 1/check。通过后用 `sh cycle-check.sh id` 把一行追加到工作机的 prev。另检查 context-qemu、m12menu.elf 和 monterey-view.elf 均已退出。
4. 从板端 `/tmp/.a1-cycle.$tag` 只取回 log、err、rc、session、progress、launcher.png。放在工作机 1 子目录。以 session 第二行的相对目录定位 m12 下本轮结果，取回 serial、rc、counts、view、view-err、stdout 到 1/trial。不要复制客体 RAM。三轮各保存串口固定标记到 1/markers、2/markers、3/markers，格式见公开记录，勿保存多余内容到公开文件。
5. 第二次重启不再安装，重复核对动作，把参数 1 改为 2，追加新的启动标识。第二次结束必须没有启动项或 eMMC 暂存。第三次重启应只进原系统，待 uptime 大于 30 秒，执行 `sh cycle-check.sh 3 "$tag" <prev` 并保存 3/check。此时没有会话文件。工作机运行 `python3 -B check_monterey_local.py --collect "$root"`，root 指含 fallback、1、2、3 的私有记录目录。对照输出与本轮固定日志，数值会随运行变化。

验收只核对约定的原启动文件、主板、启动标识、进程、DSI 和实验目录，未逐块核对整块 eMMC。此次 /userdata 的 df 已用空间从 580 KiB 变成 628 KiB。复核时实验目录已不存在。

## 取消或恢复

* 安装前在本次已验证的暂存目录执行 `sh cycle-control.sh discard`。安装后或第一次通过后，在本轮目录中执行 `sh cycle-control.sh cancel`，它先检查启动项的归属。两个命令都不会主动重启。
* 若已在菜单，选择返回 Buildroot。若程序意外中断，先查启动项、挂载点、清单、实际运行进程和目录归属。已解除启动且无残留进程、文件齐全的目录可用 discard。断电、文件不全或摘要错误时按 [恢复步骤](CYCLE.md#取消与异常)人工核实，只清理本轮清单中的已知文件。不要删除其他文件或对整个分区执行清理。

旧版 [26B131 自检](CYCLE.md)保留了原菜单及运行脚本。两个版本使用的文件和结果定义不同。
