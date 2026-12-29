# DshanPi A1 连续两次从 eMMC 启动 XNU 实验

**本次只准备一次文件。两次整板热重启后，A1 均自行显示菜单、启动 XNU、挂载恢复卷并完成输入自检。第三次正常重启只进入原 Buildroot。** 从每次发出重启命令到板端发出结束标记，工作机只监听串口，没有发送启动页或菜单选择。两次之间读取结果、核对现场并发起下一次重启，没有重新安装或补传客体文件。

![板端第一次启动时保存的菜单首帧](Startup.png)

菜单是 Buildroot 上的本地程序，输出到 480×800 的 DSI-1。此图来自该程序的首帧缓冲，屏幕呈现另有 Weston 回报。没有拍摄实物屏幕。USB 和以太网线在实测中保持连接，未实测拔线或断电冷启动。XNU 使用板上的 QEMU TCG、一个模拟 CPU 和 4 GiB 客体内存。复现范围仅限内核与恢复卷，没有进入用户空间或 macOS 桌面。

## 实测记录

[记录](cycle.log)开头是一轮独立的菜单超时测试。随后依次是两次用户选择窗口无人操作的整板启动和最后一次对照。时间以 Linux 启动为零点，整数秒取自 /proc/uptime，不包含之前的固件加载耗时。

| 实测项目 | 第一次 | 第二次 |
|---|---:|---:|
| 启动脚本进入 | 4 秒 | 4 秒 |
| 请求显示菜单 | 19 秒 | 19 秒 |
| 菜单自动选择 | 12,023 毫秒 | 12,006 毫秒 |
| 开始运行客体 | 34 秒 | 34 秒 |
| 自检结束 | 105 秒 | 108 秒 |
| 客体画幅 | 480×800 | 1280×720 |
| [按 UUID 选择的根卷](SELECT.md) | disk1s1 | disk2s1 |
| 只读磁盘请求 | 65 | 72 |
| 客体写请求与读写错误 | 0 | 0 |
| 画面呈现 / 丢帧 | 78 / 0 | 78 / 0 |
| 像素比较 / 差异 | 29,952,000 / 0 | 29,952,000 / 0 |
| 合成键盘 / 指针分发 | 2 / 3 | 2 / 3 |
| EL1 返回 EL0 | 0 | 0 |

两次均加载同一份单卷 APFS 恢复盘。第二次另加 64 MiB 空白虚拟盘，主盘盘号变化。画面由 Mali-G52 和 Weston 输出。每次 78 帧只计客体画面，未计倒计时和状态页。自检等到两个 USB HID 接口打开才注入动作，仅观测内核输入分发。详情见 [USB 键鼠](PANEL.md)。没有测试真人操作、应用程序收件或原生 GPU 驱动。

原系统本次重启后时间从 1970 年开始，未见可用 RTC。首次准备时记录工作机的 UTC，随后每轮给客体使用上次记录的时间加上开机运行秒数。第一次完成后，下一轮时间基准增加 105 秒。没有改动宿主时钟。关机过程、两次实验之间等待和断电期间的时间未计入，不能用作准确授时。

## 菜单操作和退出

* `cycle-menu` 的倒计时默认选择返回 Buildroot。独立实测在 12,006 毫秒后返回，12 次画面更新全部呈现，没有启动虚拟机。
* `cycle-test` 的倒计时默认选择键鼠与显示自检。这是连续两次热重启实测使用的配置。首次竖屏，第二次宽屏。每次开机只运行一个客体会话。
* 音量键或方向键改变选择，菜单键或回车确认，返回键或 Esc 退出。也可在菜单上点击或轻触。收到有效操作后取消自动自检，45 秒内未确认则返回 Buildroot。选择启动 XNU 进入竖屏交互实验，不启用合成输入插件。上限 10 分钟，F12 或返回键结束。手动操作路径尚未实测。
* 返回 Buildroot 会清理本轮暂存并取消后续实验。脚本没有自行重启、关机、修改引导环境或刷写系统分区。两次重启都由操作者通过串口执行。

## 安装与回退机制

[run-local.sh](run-local.sh)把文件复制到 /userdata 下独立的 root 私有目录。仅使用本板 179:8 的 ext4 挂载。输入通过 [local.sha](local.sha)、[select-panel.sha](select-panel.sha) 和 [cycle.sha](cycle.sha) 校验。启动文件固定板卡和 eMMC 的组合摘要、目录、上次启动标识、当前次数、时间基准和合并清单的摘要。实际名称含本轮随机后缀，不公开。

[启动模板](cycle-init.sh)只响应 start。启动时先同步移除本次启动项，再在后台检查挂载、板卡、开机标识、程序和显示。原 rcS 无须等待客体。控制器在独立网络命名空间启动模拟器，标准输入为 /dev/null。单次启动不会主动重试。只有第一次会话正常结束且清单复核通过，[控制脚本](cycle-control.sh)才会重新创建一次启动项。使用硬链接进行排他创建，已存在的文件或符号链接不能被替换。第二次完成后清理同一目录内已知文件。遇到错误时目录可能保留供检查。

### 复测

先看 [BOOT.md 的适用范围](BOOT.md) 和 [一次启动的风险与恢复](RESTART.md)。正常重启也会清空 tmpfs，应先备份私有文件，逐个核对摘要。实测曾因临时归档留在板端、可用内存不足 6 GiB 而被预检挡下。确认工作机副本完整并清理本次冗余归档后才继续。需要超过 2 GiB 空闲 /userdata 和 /tmp 空间。只有同一块板、内核、rcS、rcK 及依赖均匹配才适用。

按 [SELECT.md](SELECT.md) 和 [MENU.md](MENU.md) 准备板上私有 tmpfs 目录及输入，另在 SDK 编译 cycle.elf。携带本版 run-local.sh 和 menu.sha，将 cycle.elf、cycle.sha、cycle-control.sh、cycle-init.sh、cycle-check.sh 放入该目录，脚本须使用 LF 换行。目录权限 0700。独立核对脚本可从工作机重新送入 tmpfs，仅在各轮结束后运行。

```sh
make build/cycle.elf build/select.bin build/select-panel.elf build/offline.elf build/local.elf
python3 -B check_cycle.py --build build
python3 -B test_cycle.py
```

1. 在板上工作目录校验 `sha256sum -c cycle.sha`。执行 `sh cycle-check.sh before`，把输出的三行私下保存在工作机。用当次工作机 UTC 调用 `sh run-local.sh cycle-test "$utc"`，格式 YYYY-MM-DDTHH:MM:SS。记录本次 armed 输出完整目录名，把其末尾的 6 个字符作为 tag。运行 `sh cycle-check.sh armed "$tag"`，将时间基准输出追加为第 4 行。
2. 执行 `sync && reboot`。通过 1500000 8N1 串口等候 A1-CYCLE-DISARMED 1 和 A1-CYCLE-PASS 1。失败或超时时先检查 log 和 err，不要连续重启。核对同一块板后，取回 /tmp/.a1-cycle. 加 tag 目录里的 log、err、rc、progress、session、launcher.png，私下保存在工作机 1 目录。执行 `sh cycle-check.sh 1 "$tag"`，将前 4 行私有记录从标准输入传入，输出存为 post。再执行 `sh cycle-check.sh id`，把输出追加到私有记录。
3. 第二次重启前无须重新部署。重复上一步，结束标记中的次数变为 2，收集到工作机 2 目录。执行 `sh cycle-check.sh 2 "$tag"` 时传入 5 行私有记录，另把此次 id 输出追加为第 6 行。
4. 第三次正常重启，Linux 启动超过 30 秒后运行 `sh cycle-check.sh 3 "$tag"`，传入 6 行私有记录，输出存到 3 目录的 post。实测第三次共监听 38 秒，未观察到自检启动标记。检查了启动目录普通文件的路径与内容、Weston、DSI、进程和实验目录，没有逐字节比对整个根文件系统或 eMMC。
5. 三个子目录各放一份 markers，按串口顺序仅保留与 [cycle.log](cycle.log) 相同的固定标记，每行一个。另在独立 tmpfs 空目录执行 `cycle.elf fallback`，使用 DSI-1 所在的 Weston 会话，标准输出与错误分别保存为 ui、err，预期返回码 12。将两项与首帧 launcher.png 放入工作机 fallback 目录。执行 `python3 -B check_cycle.py --collect "$root"` 按上述四组验证。实测采用等价的分步命令做开机后审计，后续整理为 [cycle-check.sh](cycle-check.sh)，在第三次启动的现场又复测了核对流程及重复启动标识的拒绝路径。不要公开私有记录或完整串口日志。

### 取消与异常

未重启时或首次结束并已安排下一次时，在核实过的本轮 armed 目录中执行 `sh cycle-control.sh cancel`。脚本核对启动项归属、清单和进程状态。本板实测在首次准备后调用 stop 不消耗启动项，随后 cancel 移除本次启动文件和目录，原启动文件摘要恢复。若启动项移除失败、断电或摘要不符，不要依赖自动清理。先核查 /etc/init.d/S99rockintosh-cycle、板卡、目录、挂载点和运行进程。仅在确认属于本次实验后移除该启动项并同步，在正确的 /userdata 上按控制脚本中 names 列表和 release 函数逐项清理。保留任何未知文件。不要删除整个分区或使用通配符清理其他会话。
