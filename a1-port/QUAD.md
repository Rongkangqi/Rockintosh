# 4 GiB 内存、eMMC、板载显示与 USB 联测

**实测可用的输入测试路径是单核 4 GiB。** 在 [eMMC 直接启动组](large.log)中，竖屏和横屏各运行 67 秒。[从菜单复测](large-menu.log)时分别运行 66 和 67 秒，菜单最后显示通过页。四次均挂载 APFS、打开两个 USB HID 接口并分发 5 个合成事件。各呈现 78 帧，合计 312 帧、119808000 个比对像素，未见丢帧或像素差异。四次均未观察到用户态执行。

| 模式 | 竖屏 | 横屏 | XNU 用户态 |
|---|---|---|---|
| 单核，原虚拟时钟 | 挂载并完成键鼠自检 | 挂载并完成键鼠自检 | 未见 |
| 四核，每指令 1 ns | 挂载成功，未等到 HID 就绪 | 首轮超时，未启动第二轮 | 未见 |

**四核没有通过输入测试。** [这次记录](quad.log)中，XNU 列出 255671 个空闲页和 6473 个常驻页，合计 4 GiB。三个副核都执行过高地址代码，只有主核记录到中断。恢复卷读取 65 次共 257024 字节，未发生写请求。已观察到首帧呈现确认，15 帧通过 GPU 像素检查。窗口超时前没有输出完整呈现计数，不能把 15 帧都算作屏幕确认。

四核串口报告延迟重匹配数为零，观察器没有记录到 HID 报告或事件分发。输入就绪条件未满足，未发出合成动作，不能解读成发送后丢包。210 秒窗口到期后脚本返回 124，临时目录已移除。早期在相同画幅和内存下试用 4 ns 时同样超时，缺少完整磁盘计数。无窗口的[计时对照](TIMING.md)使用不同的内存和 USB 配置，不能直接推断该组也能完成自检。

## 实验条件

* DshanPi A1 的原 Buildroot 6.1.75。沿用 [本机运行](LOCAL.md) 的私有 eMMC 普通文件、离线网络命名空间、只读磁盘和结束清理。只读限制针对客体，宿主确实往 eMMC 写入启动文件。不改分区或启动项。
* 使用 [高地址实验](HIGHMEM.md) 中同样大小的 4672 MiB 虚拟机，向 XNU 提供 4 GiB。按启动日志核对 262144 个 16 KiB 页。在 [参数生成器](quad_args.py) 中保留 USB 单用户诊断和两种画幅，按设备树实际大小填写参数长度。四核版复用 [PSCI 引导程序](SMP.md)。
* 临时 RAM 由 QEMU 创建匿名 memfd 并封闭大小。板端 `sh` 以 512 字节为单位设置文件上限，脚本另从进程限制核对 5 GiB。最初以 1024 字节估算时，实际限制只有 2.5 GiB，文件创建失败，未进入客体。窗口通过文件描述符 7 接收该进程 RAM 的只读副本，检查大小与封闭状态，只映射固定的帧缓冲区。
* [显示验证](GPU.md)由宿主 Mali-G52 完成，未测试客体 Metal。自检沿用[合成按键和指针回调](MENU.md)，需要挂载成功且两台 USB HID 都打开才发送。四核统计使用[分核修正版 QEMU](CORES.md)，HID 入口计数按 vCPU 分开累加，虚拟机结束后汇总。单核用原有的 input-qemu 和 hid.so。两条配置的计时和插件也不同，不能把差异全部归因于处理器数量。

## 准备和运行

软件输入及授权条件见 [BOOT.md](BOOT.md)。先按 [板载屏菜单](MENU.md)、[恢复卷与键鼠](PANEL.md)、[高地址内存](HIGHMEM.md) 准备私有目录。四核另需 [CORES.md](CORES.md) 的 index-qemu、core-watch.so 及 smp/smp4.bin。SDK 需要对应的 QEMU 插件头与 [HID 标签](INPUT.md)。使用全新的私有参数输出目录。

```sh
python3 -B quad_args.py "$inputs/DeviceTree.raw" "$out"
python3 -B hid_map.py "$inputs/KernelCache.raw" build/hid_labels.h
make build/quad-panel.elf build/quad-hid.so build/hid.so
cp "$out"/quad.adt "$out"/*.args "$stage/"
cp build/quad-panel.elf build/quad-hid.so large.sha quad.sha "$stage/"
cp run-local.sh local-session.sh local.sha menu.sha "$stage/"
```

工作目录须位于板上 tmpfs，属主 root，权限 0700。脚本要求 MemAvailable 大于 6 GiB，/userdata 有超过 2 GiB 可用空间。先核对 [large.sha](large.sha) 和 [quad.sha](quad.sha)，后者中的 smp4.bin 在准备前位于 smp 子目录，脚本复制到临时目录顶层再作校验。单核配置需要 high.adt 和 touch/hid.so。四核配置只用于诊断。

```sh
umask 077
out=$(mktemp -d ./check.XXXXXX)
rc=0
sh run-local.sh "$profile" "$utc" >"$out/log" 2>"$out/err" || rc=$?
echo "$rc" >"$out/rc"
```

`profile` 取 `large` 或 `quad`，一次只运行一组。`utc` 取工作机当前 UTC，格式 YYYY-MM-DDTHH:MM:SS。`large-focus` 和 `quad-focus` 仅供手动选择，不加载键鼠或分核观察插件，按返回键或 F12 退出。未做真人输入验证。默认启动菜单和原来的单次重启路径继续沿用原始内存布局。

核对 `cleanup=verified`，异常退出后先检查本次进程和临时目录，依 [LOCAL.md](LOCAL.md) 和 run-local.sh 的文件列表处理。不要批量删除其他目录，不要上传原始串口、输入、库或镜像。

## 从板上菜单进入

按 [MENU.md](MENU.md) 准备同版菜单与脚本。使用 `sh run-menu.sh demo-large "$utc"` 自动走完整个单核 4 GiB 自检，或 `sh run-menu.sh interactive-large "$utc"` 手动选择。内存不足时拒绝启动。请勿在同一时段运行多个脚本。未修改默认配置，普通 `interactive` 和 `demo` 仍按 1 GiB 启动。

## 证据复核

将每次的 log、err、rc 保存到工作机的私有目录。菜单组还要保存 ui、ui.err 和 launcher.png。早期的四核记录在测试中途另存了 5 行启动标签，当前脚本在窗口出错时直接将相同类型的标签汇总到 log。检查器将四核超时作为已知现象进行复核，若超过此前进度，需要重新审阅。

```sh
python3 -B check_quad.py large "$single"
python3 -B check_quad.py demo-large "$menu"
python3 -B check_quad.py quad "$four"
python3 -B check_quad.py
python3 -B test_quad.py
```
