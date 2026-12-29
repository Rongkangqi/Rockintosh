# 在 DshanPi A1 板载屏上选择启动实验

[开机倒计时菜单](CYCLE.md)可在一次准备后连续两次从 eMMC 进入菜单，使用专用的 cycle.elf。本文的手动菜单不改启动项。

增加磁盘时可选择[按卷 UUID 选择启动盘](SELECT.md)的 `demo-select` 或 `interactive-select`。前者测试单盘和双盘两种枚举顺序，后者为手动入口，原有启动选项保持不变。

需要更大内存时，可选择 [4 GiB 版本](QUAD.md)。额外准备 high.adt、large.args、large-wide.args、quad-panel.elf 和 large.sha，把命令中的 `demo` 或 `interactive` 换为 `demo-large` 或 `interactive-large`。普通模式仍为单核 1 GiB。四核诊断仅从独立脚本运行。

原 Buildroot 运行 Weston，菜单由宿主绘制。实测选择自检后，板端 QEMU 依次启动两次 XNU，完成自检后显示结果，随后关闭窗口。**两轮都停留在内核阶段**，没有观察到 EL0、launchd 或桌面。当前工作目录在 tmpfs 中，重启后需要重新准备。启动脚本没有安装常驻服务。

![板端菜单首帧](Launcher.png)

图片来自 Cairo 写入本程序的首个显示缓冲区，未读取桌面、摄像头或其他窗口。实际呈现另由 Weston 的 wp_presentation 回报。只在 DSI-1 为 480×800 时运行。

## 实测范围

[菜单记录](menu.log)中，`tour` 连续显示三种选择状态并退出。`demo` 显示两种选择状态，确认自检，再显示准备页与通过页。7 次提交均获目标输出确认。两种模式仅在程序内部调用输入回调，不订阅真实键鼠或触摸事件。检查了错误窗口、失焦、松键、划出按钮、触摸取消与按钮间隙。

[两轮启动记录](menu-boot.log)使用单核 TCG、1792 MiB 内存、Darwin 27.2.0 和只读 APFS 恢复卷。两轮均通过 Mali-G52 显示，客体分辨率与板上窗口分别如下。

| 指标 | 第一轮 | 第二轮 |
|---|---:|---:|
| 客体画幅 | 480×800 | 1280×720 |
| 板载屏内容区域 | 480×800 | 480×270，距顶部 265 像素 |
| 耗时 | 66 秒 | 66 秒 |
| Weston 呈现帧数 | 78 | 78 |
| 逐像素比对数 | 29,952,000 | 29,952,000 |
| 差异像素、丢帧 | 0、0 | 0、0 |
| 已完成读取、字节数 | 65、257024 | 65、257024 |
| 客体磁盘写请求 | 0 | 0 |
| 键盘、指针分发计数 | 2、3 | 2、3 |
| EL1 返回 EL0 | 0 | 0 |

两次都等到 APFS 挂载且两个 USB HID 接口打开后才发送合成动作。`key-panel.elf` 在临时目录内以 `usb-panel.elf` 文件名运行，使用独立摘要。模拟音量加映射成上方向键，失焦时发出释放，再模拟指针按下、移动、释放。每次两个分发入口的计数各为 5。程序核对按键映射及 QMP 确认，XNU 观察器只计入口次数，不能证明应用程序收到了特定字符。两轮均使用合成输入，第二轮的 `plain` 是沿用的会话名称，也启用 HID 观察器。

## 手动操作

板上设备树与 Linux 输入能力列出了四个 ADC 键。真人操作、Weston 能否转发所有板载键、物理 USB 键鼠和触摸按压仍待验证。触摸芯片的既有问题见 [INPUT.md](INPUT.md)。

| 操作 | 板上键 | USB 键盘 |
|---|---|---|
| 上一项或下一项 | 音量加或减 | 上或下 |
| 确认当前项 | 菜单 | 回车 |
| 退出菜单 | 返回 | Esc |
| 退出手动客体窗口 | 返回 | F12 |

菜单也接受同一按钮内完成的单击或触摸。手动会话只向有焦点的客体窗口转发按键，音量加减和菜单映射到上、下、回车。返回和 F12 保留给宿主。菜单未收到操作时不会自动选择，手动客体窗口限时 600 秒。若在挂载前退出，脚本会将该次实验标为未完成。自检模式不需要人工输入。

## 构建和运行

先阅读 [BOOT.md](BOOT.md) 的输入与授权条件。按 [LOCAL.md](LOCAL.md)、[GPU.md](GPU.md) 和 [PANEL.md](PANEL.md) 准备 eMMC 自检所需文件、两个画幅的参数与运行库。SDK 另需 Cairo 开发头文件。链接板上对应的 AArch64 libcairo.so.2，实测摘要为 `22fb6b2735b822f8a53d567d44c1773fa311637b603777834ebc82148f2ea94c`。板上应能找到 Source Han Sans CN 和 DejaVu Sans。未打包这些库或字体。

在 SDK 工作目录放入板端对应的 libcairo.so.2 和 libwayland-client.so.0，再构建。`stage` 指配套的私有测试目录。

```sh
make build/menu.elf build/key-panel.elf build/offline.elf build/local.elf
cp build/menu.elf build/key-panel.elf build/offline.elf build/local.elf "$stage/"
cp menu.sha key-panel.sha run-menu.sh run-local.sh local-session.sh local.sha "$stage/"
(cd "$stage" && sha256sum -c menu.sha)
```

将配套目录放到 A1 的私有 tmpfs，属主为 root，权限为 0700。按 [LOCAL.md](LOCAL.md) 检查 /userdata 和 /tmp 剩余空间。每次取工作机当前 UTC，格式 YYYY-MM-DDTHH:MM:SS。下列命令每次只运行一条，不要同时运行其他启动脚本。

```sh
sh run-menu.sh tour "$utc"
sh run-menu.sh demo "$utc"
sh run-menu.sh interactive "$utc"
```

`tour` 只检查菜单，`demo` 自动执行完整自检，`interactive` 等待本地操作。手动选择启动或自检，以及 `demo` 都会在 eMMC 创建临时目录并写入启动文件。**只读限制针对虚拟磁盘**。程序不会安装到启动分区。结束后检查进程退出和 `cleanup=verified`，中途断电依 [LOCAL.md](LOCAL.md) 核对本次临时目录。确认没有菜单和测试进程后，遗留的空锁目录可用 `rmdir .menu-lock` 移除。

## 复核

分别保存 `tour` 和 `demo` 打印的 out 目录到工作机。两者均需 ui、ui.err、launcher.png，自检另需 log、err、rc。检查器按实测的库、字体、菜单和启动配置精确匹配。其他字体或版本应另行检查差异。

```sh
python3 -B check_menu.py --collect "$tour" "$demo"
python3 -B check_menu.py --build build
python3 -B test_menu.py
```

第一条检查新记录，另两条检查仓库证据及异常样本。程序会拒绝旧的 USB 自检记录、次序错误、非目标输出、丢帧、像素差异、漏报、写请求或清理未完成等情况。记录里不包含用户输入内容。
