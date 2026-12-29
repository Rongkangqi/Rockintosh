# 用 RK3576 的 Mali-G52 显示 XNU 启动画面

[实机记录](mali.log)来自同一块 DshanPi A1 的两次独立启动。Buildroot 6.1.75 运行 QEMU TCG 及 Weston，Mali-G52 在 Linux 中执行帧缓冲的上传、颜色通道转换和缩放。客体不持有 GPU，也没有 Metal 驱动。屏幕内容仍是启动画面，尚未出现 macOS 桌面。

## 板上结果

| 客体画面 | DSI-1 呈现区域 | 已呈现 / 已提交 | 完整比较的输出像素 | 上传纹理数据 | 每次全帧上传的合计 |
|---|---|---:|---:|---:|---:|
| 480×800 | 480×800，原尺寸 | 75 / 75 | 28,800,000 | 1,537,776 B | 115,200,000 B |
| 1280×720 | 480×270，居中 | 75 / 75 | 28,800,000 | 3,688,176 B | 276,480,000 B |

两次渲染进程均验证了打开的 /dev/mali0 描述符和 Mali-G52 渲染器，现场 EGL 1.4 和 OpenGL ES 3.2。每组在绘制第一张客体画面前，先在未提交的缓冲区绘制一张 37×29 的不对称 RGB 渐变图，读回并核对，再用客体帧覆盖。颜色测试图没有送到屏幕。

脚本测试对每一帧调用 glReadPixels，与 CPU 对原始 XRGB 快照计算的预期输出逐像素比较，包括方向、通道、黑边和不透明度。两轮均无差异。核对发生在 EGL 交换缓冲区之前。Weston 的 wp_presentation 反馈另行确认帧被呈现到了指定的 DSI-1。没有拍摄屏幕、截取其他窗口或保存原始帧。读回检查不能替代对面板实际色彩的光学测量。

两轮均在隔离的板端进程中从 eMMC 临时文件只读启动，挂载 disk1s1 恢复卷，完成 65 次设备读取，零写入。每次收到合成键盘 2 次、指针 3 次 QMP 确认。第一轮的观测插件记录到 5 次 IOHIDDevice 报告，第二轮未加载该插件。没有转发真实键盘输入，未观察到 EL0。在 HDMI-A-1 未接线时，gpu-hdmi 返回 3，输出 unavailable=HDMI-A-1，未为该请求创建虚拟机。

## 像素和输入如何对应

本轮还在 Ubuntu SDK 的空构建目录中重新生成 Wayland 协议文件，重建 screen、focus、bootview、local 和 gpu 五个程序。产物分别与实测文件逐字节一致。更新共同启动脚本之后，另用 repeat 模式完成[两轮 CPU 版回归](cpu-recheck.log)。它们使用原有的共享内存呈现路径与 480×800 帧缓冲，没有执行 GPU 版本的像素读回。两者核对范围不同，不能用帧数差计算加速倍数。

* [窗口程序](screen.c)仍只读映射本次客体帧缓冲区。进入可见状态前每 100 毫秒检查一次，之后最快每 16 毫秒检查一次。上一帧仍等待呈现反馈时不再提交新帧。实际提交取决于画面是否变化，不能把轮询周期换算成桌面帧率。
* [GLES 实现](mali.h)首帧上传完整纹理。之后对相邻快照求包围所有变化像素的矩形，通过 GL_UNPACK_ROW_LENGTH 沿用源图的行跨度，glTexSubImage2D 只上传该矩形。GPU 使用整数坐标采样与 CPU 版一致的位置，完成上下方向转换和 BGR 到 RGB 的通道调整。仍然需要 CPU 读取、比较快照和驱动内部拷贝。表中的字节数只统计应用提交的纹理数据，不包含显存内部操作、显示扫描、校验读回和 CPU 内存访问。本次启动画面只发生小范围变化，不能将节省比例推广到全屏视频或游戏。
* [宽屏参数生成器](gpu_args.py)固定检查原始 VMApple 参数，仅修改行跨度、宽度和高度。物理帧地址、内核、设备树、引导字符串与恢复盘未变动。1280×720 在 480×800 面板上的显示区域为 480×270，上下分别留 265 行。沿用原有 [指针坐标换算](screen_io.h)和[失焦释放](focus.h)。黑边不能发起点击。真实触控芯片的问题见 [INPUT.md](INPUT.md)。
* 原有 CPU 版保留，运行模式和编译产物不变。显式选用 GPU 模式时，缺少所需驱动或目标显示器会返回错误，不会将软件渲染计作 GPU 成功。

## 构建和复测

主机准备和软件授权要求沿用 [BOOT.md](BOOT.md) 与 [LOCAL.md](LOCAL.md)。使用 SDK 中的 AArch64 libmali-bifrost-g52-g13p0-wayland-gbm.so 链接，板端动态加载 /usr/lib/libmali.so.1。SDK 库和板上运行库文件摘要不同。仅在本机这对库上验证了 ABI 兼容性。构建主机需具备 EGL、GLES3、KHR、wayland-egl 开发头文件以及已有 Wayland 生成工具。没有打包厂商库或 Apple 输入。

```sh
make build/gpu.elf build/offline.elf build/local.elf
python3 -B gpu_args.py "$stage/volume/wide-msi.args"
cp build/gpu.elf gpu.sha local.sha run-local.sh local-session.sh "$stage/"
```

生成器使用新文件，不覆盖旧参数。将完整的私有 stage 放到板端 tmpfs。与上轮相同，保持 /userdata 至少 2 GiB 可用空间，/tmp 至少 2.5 GiB。更新两份脚本和校验清单后一起运行，不能混用旧版。utc 取工作机当前 UTC，格式 YYYY-MM-DDTHH:MM:SS。

```sh
umask 077
out=$(mktemp -d ./gproof.XXXXXX)
setsid sh -c 'sh ./run-local.sh gpu "$1" >"$2/log" 2>"$2/err"; echo $? >"$2/rc"' \
    sh "$utc" "$out" </dev/null >/dev/null 2>&1 &
```

等待 rc 出现并确认退出码为 0。按 [板端清理说明](LOCAL.md)核对目录已移除。只需将本次 gproof 目录复制到工作机，执行 `python3 -B check_mali.py --collect "$evidence"`。检查器会去掉临时目录名称，校验显示目标、两组不同的画幅、所有像素与帧计数、上传字节数和原有的磁盘、输入与退出条件。历史日志可运行 `python3 -B check_mali.py` 复核。

`gpu-focus` 是显式选择的板载屏交互模式，`gpu-hdmi` 是 HDMI-A-1 宽屏交互模式。这两种模式仅转发本窗口范围内的本地输入，不做合成输入和逐帧像素读回，可按 F12 退出。两种真人输入模式均未实测，HDMI-OUT 的实际视频信号、热插拔、外接显示器缩放和音频仍需接线验证。
