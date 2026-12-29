# MT7921E 与蓝牙同时运行

板上的同一块无线模块分别通过 PCIe 和 USB 提供 Wi-Fi 与蓝牙。对 DshanPi A1 的原有 Buildroot 6.1.75，两个驱动加载顺序都完成了扫描期间的蓝牙控制器查询。**本轮只验证宿主驱动能并存。没有连接无线网络、发现或配对蓝牙设备，也没有向 macOS 客体提供无线设备。**

| [先蓝牙](combo-bt-first.log) / [先 Wi-Fi](combo-wifi-first.log) | 扫描时长 | 2.4 GHz 记录 | 5 GHz 记录 | 期间的蓝牙本机查询 |
|---|---:|---:|---:|---:|
| 先蓝牙，第 1 轮 | 2.122 秒 | 11 | 3 | 6 |
| 先蓝牙，第 2 轮 | 4.062 秒 | 19 | 9 | 6 |
| 先 Wi-Fi，第 1 轮 | 2.121 秒 | 6 | 3 | 6 |
| 先 Wi-Fi，第 2 轮 | 4.060 秒 | 13 | 10 | 6 |

[脚本](run-combo.sh)用 iw 监听本次无线接口的扫描开始与完成通知。发起清空扫描缓存的被动扫描后，读取三组本地版本和低功耗蓝牙特性，核对每次回复。每组实验中附带的最后一次普通扫描未计入表格。记录数量会随环境变化，不能当作不同网络的数量。仅保留统计，不留存周围的 SSID、BSSID 或原始无线事件。

两种加载顺序下蓝牙控制器的最终计数都是 89 个命令、89 个事件，接收和发送错误均为零。该计数包含控制器初始化。每轮 6 次查询的起止时间落在 iw 用户空间收到的开始与完成通知之间。这个时间关系无法证明射频在同一瞬间发送，不能据此判断同频吞吐、蓝牙音频连续性或实际通信距离。

## 复现

先在工作机执行 `python3 -B check_combo.py` 和 `python3 -B test_combo.py`。模块构建条件及临时加载风险见 [MT7921E](DEVICES.md) 和 [蓝牙控制器](SCREEN.md)。这里依赖实际板上的 Bash、iw 5.19、BlueZ 工具和 coreutils。仅在没有现用无线连接、已存蓝牙设备或无线管理进程，原始蓝牙接口为 DOWN、固件路径为空时运行。测试期间保持 eth0 有载波。两个旧脚本不传参数时仍执行原来的单项测试。

从这块板只读取得内核配置后，在 Ubuntu SDK 的 a1-port 目录中构建。下面的 combo-stage 使用全新目录。

```sh
umask 077
bash build-mt7921.sh a1-live.config.gz radio-build
bash build-bt.sh a1-live.config.gz bt-build
mkdir -m 700 combo-stage
cp -R radio-build/wlan bt-build/bt combo-stage/
cp run-combo.sh combo.sha combo-stage/
(cd combo-stage && sha256sum -c combo.sha)
```

将上述目录复制到 A1 私有 tmpfs，核对目录为 root 所有、权限 0700。板上从该目录运行下列命令，第一轮正常恢复后再开始第二轮。

```sh
chmod 700 . bt wlan bt/mediatek wlan/mediatek
bash run-combo.sh bt-first >combo-bt-first.log 2>&1
bash run-combo.sh wifi-first >combo-wifi-first.log 2>&1
```

将两个结果文件私下取回工作机的新目录，运行 `python3 -B check_combo.py --logs "$evidence"`。检查器会拒绝时序不符、HCI 回复不完整、缺少双频记录、恢复失败或未知附加行。无法用这些日志独立认证硬件来源。请勿上传固件、模块、原始设备配置或未经核对的日志。

## 恢复

每轮结束都按相反顺序释放新加载的模块，重新绑定原 btusb，核对蓝牙为 DOWN、Wi-Fi 无驱动绑定、固件查找路径恢复默认、内核 tainted 为 0 和 eth0 有载波。实测两轮均通过。原 btusb 在此板有已知初始化超时，恢复原绑定不等于原驱动已经修好。异常退出时先检查脚本和模块状态，避免强制卸载正在使用的驱动。必要时正常重启原系统，临时模块和 tmpfs 文件不会跨重启保留。此次没有安装开机服务或写入系统分区。
