# Rockintosh

在百问网 DshanPi A1（RK3576，8 GiB）上验证 ARM64 XNU 启动和外设适配。项目处于内核实验阶段，**尚未进入 macOS 用户空间或桌面，没有可刷写系统镜像**。

| 路径 | 实机进度 |
|---|---|
| U-Boot + 自编 EL2 程序 | 在 Cortex-A53 上验证异常、中断、页表和自编 Mach-O。XNU 原生路径停在首次指针认证请求 |
| Buildroot + QEMU TCG | 板上单核模拟，Darwin 27.2.0 启动至 IOKit。启动帧经 Weston 提交到 DSI-1 |
| 存储 | 板上 QEMU 11.1.4 两次挂载只读 HFS+ 空卷，另两次挂载 md0s1 APFS 恢复卷。未见系统卷或用户空间启动 |
| USB 输入与网卡 | 两个 HID 接口被打开，虚拟 Shift 键和指针完成传输。USB 网卡仅确认控制端点 |
| 板上 Wi-Fi | 临时构建的 MT7921E 驱动在原 Buildroot 下完成两次双频被动扫描。客体联网尚未验证 |

## 从源码开始

* [硬件测试、源码构建与恢复](a1-port/README.md)
* [XNU 启动、输入要求和显示实测](a1-port/BOOT.md)
* [USB 存储与 HFS+ 根卷测试](a1-port/STORAGE.md)
* [恢复盘、虚拟键盘与指针、无线网卡测试](a1-port/DEVICES.md)

在仓库根目录执行以下命令即可离线核验实验记录，无需连接开发板。

```sh
cd a1-port
python3 -B verify.py
python3 -B test_storage.py
python3 -B test_devices.py
```

仓库只提供源码、依赖清单、实验记录和校验工具。文档中提及的预编译文件需要自行构建。请勿提交私有系统材料、固件、密钥或原始设备转储。实验使用者需自行确认授权范围，参见 [Apple macOS 许可协议](https://www.apple.com/legal/sla/)。技术验证不代表具备部署许可。
