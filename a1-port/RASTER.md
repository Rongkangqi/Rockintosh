# 用 RK3576 的 RGA 处理 XNU 启动画面与 NV12 视频

在 DshanPi A1 的 Buildroot 6.1.75 上，RGA 两次处理了板端 QEMU 的启动画面，Weston 向 DSI-1 确认呈现 153 帧。独立视频预览程序又显示了 16 帧自编测试图。**没有 HDMI 线，未采到真实 HDMI 视频。XNU 仍停在内核阶段。**

## 4 GiB XNU 与板载屏

[实测汇总](raster.log)下半段记录同一台板上两次独立运行。用[原单核 4 GiB 配置](QUAD.md)、26B131 VMA2 内核、只读 eMMC 临时文件和 USB 输入自检。首版程序沿用了只允许竖屏的检查，第一轮通过后第二轮在读盘前退出。为 RGA 单独允许 DSI-1 上两种客体尺寸，修正后从头复测。表中只列复测结果。

| 指标 | 480×800 | 1280×720 |
|---|---:|---:|
| 目标区域 | 480×800 | 480×270，上下各留 265 行 |
| 同步 RGA 操作成功数 | 76 | 77 |
| DSI-1 呈现 / 丢弃 | 76 / 0 | 77 / 0 |
| 对照源图检查 RGB 的像素 | 29,184,000 | 9,944,550 |
| 另外核对的黑边像素 | 0 | 19,588,800 |
| 未逐点比较的滤波边缘像素 | 0 | 34,650 |
| 完成读请求 / 写请求 | 65 / 0 | 65 / 0 |
| 合成键盘 / 指针分发 | 2 / 3 | 2 / 3 |
| EL1 返回 EL0 | 0 | 0 |

两轮均读 257,024 字节，挂载 disk1s1 恢复卷，分别历时 66 和 68 秒。输入要求同时看到挂载和两个 HID 接口打开。分发计数不能证明应用程序响应。挂载后[平台等待](WAIT.md)和[完整桌面系统卷缺失](USERSPACE.md)的问题仍未解决。

[显示端](raster-panel.h)只读映射虚拟机帧缓冲。将发生变化的 XRGB 快照复制到独立的系统堆 DMA 缓冲区，经 [RGA](raster.h) 同步搬运或缩放到第二个缓冲区，再复制到 Wayland 共享内存。程序检查 /dev/rga 描述符。CPU 仍参与复制和检查，未向客体开放设备节点或宿主内存。没有测量加速比，也未实现 macOS 图形驱动或 Metal。此前的 [Mali-G52 路径](GPU.md)继续可用。

竖屏比较每个 RGB 值。缩小宽屏时只比较源图采样点附近颜色一致的区域，邻域从左上 3 像素延伸到右下 5 像素，在边界处截断。非均匀区域单列。所有被比较的值相符。呈现反馈和像素检查分开记录，未做屏幕光学测量。

## 无线缆的 HDMI-IN 准备

[测试程序](raster-test.c)用八种颜色构造上下不同、逐帧移动的图块。独立运行两轮，每轮 4 组，每组 8 帧。通过 strace 对本进程的 /dev/rga 请求实时计数，每轮核实 32 次成功的 RGA_BLIT_SYNC。命令号参照 SDK 内核 drivers/video/rockchip/rga/rga.h。此跟踪只用于独立色块测试，XNU 显示端统计的是成功的同步 API 调用。

| 输入 | 行跨度，像素 | 输出 | 每轮检查像素 | RGB 单通道最大绝对误差 |
|---|---:|---|---:|---:|
| XRGB 480×800 | 480 | 480×800 | 2,747,520 | 0 |
| XRGB 1280×720 | 1280 | 480×270 | 915,840 | 0 |
| NV12 1280×720 | 1344 | 480×270 | 915,840 | 2 |
| NV12 1920×1080 | 1920 | 480×270 | 915,840 | 2 |

色块内部按 8 位 RGB 比较，不计接缝附近的滤波区域。NV12 使用 BT.709 限幅，误差上限设为 4。额外的 [rx-view](rx-view.h) 在 DSI-1 上分别呈现两组 NV12 测试图，每组 8 帧全部匹配输出，检查色块内部和黑边。该程序的 check 模式另测 7 种格式判定与 8 种缓冲区判定，包括短帧、错误帧、越界偏移和不支持的颜色编码。生成图模式不打开采集节点。

接收器检查返回 `input=absent power=0 stream=0`，退出码 3。另用[预检程序](SCREEN.md)确认 RK628 此时报告 640×480 的回退时序。HDMI-A-1 同时为 disconnected。未声明 HDMI-IN、HDMI-OUT、声音同步或热插拔通过。

## 构建和复现

使用 [QUAD.md](QUAD.md) 的 SDK 和板端私有目录。在已核对的板上读取 /usr/lib/librga.so.2.1.0 的副本，只在 SDK 工作目录以 librga.so.2 文件名链接。该文件 SHA-256 为 `8b8e08c123accbeaf0039d716e903e4cd70398a309d1263261fa19d4a2b7ff7f`，API 版本 1.10.1。SDK 头文件取自 external/linux-rga 和 kernel/include/uapi。Wayland 的构建准备见 [LOCAL.md](LOCAL.md)。库、内核和恢复盘均不随本项目提供。

```sh
make build/raster-test.elf build/rx-view.elf build/raster-panel.elf build/hdmi-input.elf
python3 -B check_raster.py
python3 -B test_raster.py
```

把前三个可执行文件、run-raster.sh、raster.sha、run-local.sh、local-session.sh、local.sha 和 menu.sha 放入对应的板端私有目录。目录位于 tmpfs，属主为 root，权限 0700。独立色块测试只需要前两个可执行文件和 run-raster.sh。后续两次 XNU 运行还需 QUAD.md 中单核 4 GiB 所需的原版输入、运行时、观察器及其余受校验文件。保持 DSI-1 空闲，Weston 运行。utc 取工作机当时的 UTC，格式 YYYY-MM-DDTHH:MM:SS。

```sh
set -eu
umask 077
chmod 500 raster-test.elf rx-view.elf
out=$(mktemp -d ./rcheck.XXXXXX)
bash run-raster.sh >"$out/standalone"
sha256sum -c raster.sha
rc=0
sh run-local.sh raster "$utc" >"$out/log" 2>"$out/err" || rc=$?
echo "$rc" >"$out/rc"
```

在工作机用 `python3 -B check_raster.py --collect "$out"` 校验取回的四个文件，去除本次临时目录名。记录格式要求当前的无信号状态。如果接线状态或启动阶段变化，应另行分析。`raster-focus` 供手动竖屏使用，未实测真人输入。默认菜单未改用 RGA。

## 有信号时的手动预览

只在已获准查看的自有信号源、接收器空闲且 DSI-1 可用时使用。`probe` 只检查连接，`live` 才会开启视频队列。未在本次板测中启动 live。

```sh
export XDG_RUNTIME_DIR=/var/run WAYLAND_DISPLAY=wayland-0
./rx-view.elf probe && timeout -k 2 15 ./rx-view.elf live
```

要求两次时序一致、5V 有效、逐行 720p 或 1080p，以及 video0 **当前已经配置**为同尺寸单平面 NV12。不会设置采集格式或 EDID。颜色编码默认时仅允许默认或 REC709 色彩空间，按 BT.709 限幅解释，仍需用实物色条确认。若驱动保留 64×64 等格式会退出。采集分支使用 V4L2 多平面 MMAP，检查帧长度、数据偏移、状态和信号后才复制，最多预览 300 帧或约 10 秒。未设置音频、录制或向客体转发。该分支已编译，未验证真实帧的队列和显示。

关闭进程后由内核释放缓冲区。核对日志中的 volatile=removed、integrity=verified 和 cleanup=verified，按 [LOCAL.md](LOCAL.md) 清理本次私有目录。未修改开机服务或系统分区。可恢复使用 large 模式。

相关接口见 [Rockchip im2d](https://github.com/airockchip/librga/blob/main/include/im2d_single.h)、[Linux DMA 缓冲区同步](https://www.kernel.org/doc/html/latest/driver-api/dma-buf.html)、[V4L2 流式内存映射](https://www.kernel.org/doc/html/latest/userspace-api/media/v4l/mmap.html)和[视频队列](https://www.kernel.org/doc/html/latest/userspace-api/media/v4l/vidioc-qbuf.html)。
