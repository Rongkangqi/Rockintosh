# DshanPi A1 上的 PSCI 副核启动和中断

[后续按指令计时的对照](TIMING.md)已在双核和四核配置下完成读盘和 APFS 挂载。下面的早期实验均未启用 icount。

后续的[分核执行与定时器检查](CORES.md)在单独构建的运行时下复核了副核启动、GIC 配置与定时器中断，并记录了双核 XNU 反复执行 WFE 的时间范围。

**结论**　保留单核本机启动。双核 XNU 可以在第二个虚拟处理器上发起 HVC。两种 TCG 调度方式下，副核都没有确认过一次中断，虚拟机在 135 秒窗口内没有向恢复卷发起读请求。单核对照完成 65 次读请求和 APFS 挂载。全部 XNU 组均未见 EL0。不能从这些结果推出增加 CPU 能解决[原单核的根目录交接问题](ROOT.md)。

## 证据

[按组过滤的记录](smp.log)来自板上 Buildroot，使用相同的 QEMU 程序和 1792 MiB 客体内存。测试运行在 tmpfs，不启动图形窗口，不连接网络或实体设备。测试有时间重叠，不以秒数衡量性能。CPU 编号为客体虚拟核编号，无法据此认定运行在哪颗 RK3576 物理核上。single 表示 QEMU 用一条执行线程轮流运行多个虚拟处理器，multi 表示为各处理器分别调度执行线程。

### 独立四核对照

[smp-probe.S](smp-probe.S) 不加载 Apple 镜像。主核用 PSCI CPU_ON 逐个启动三个副核。每个副核先校验当前为 EL1、MPIDR 与传入的独立上下文匹配、计数器频率为 62.5 MHz，再报告就绪。主核另测一次超出范围的 CPU 编号、一次非法入口和三次重复启动。

主核逐个发送 SGI 1，各副核在 EL1h 的 IRQ 异常向量中读取中断号并结束中断，返回后发 SGI 2 给主核。两种 TCG 模式各自观测到 6 次生成、6 次投递、6 次 IRQ、6 次确认和 6 次中断结束。三个副核分别应答一次，主核接收三次。对照涵盖处理器启动和 GICv3 核间通信，不涉及 XNU 调度器。

### XNU

| 135 秒观察窗口 | 主核确认中断 | 副核 HVC | 副核输入上升 / 确认 | 完成读盘 | 已见 APFS 挂载 |
|---|---:|---:|---:|---:|---|
| 单核 single | 6,766 | 无副核 | 无副核 | 65 | 是 |
| 双核 single | 726 | 1 | 1 / 0 | 0 | 否 |
| 双核 multi | 619 | 1 | 1 / 0 | 0 | 否 |

三次均出现 Darwin 27.2.0、ApplePSCI 1.1 和 PCI 配置结束标记。两次双核运行中，各有 14 次 EL2 返回 EL1，主核 11 次 HVC，副核 1 次 HVC，另有两个初始入口。主核的 SMC 数量从单核的 1 次增长至 2 次。每轮副核的 IRQ、FIQ 和 EOIR 均为零。主核观测到的中断主要是 FIQ。各组均未触发所监测的 GIC 再分发器读写错误。没有客体磁盘写请求。

HVC 由 QEMU 的 CPU 异常记录计数。raised 为再分发器输入线上升的事件计数，不等于处理器已经受理中断。ack 来自读取 GICv3 的 IAR0 或 IAR1，排除 1023。eoi 统计 EOIR 写入。FIQ 和 IRQ 分开计数。对照只证明虚拟平台可以接收并完成软件中断，不能说明 XNU 已将第二核纳入正常调度。没有定位到停滞的唯一原因。

## 启动实现和限制

板上采用 QEMU 11.1.4 的 virt 机型。启用 EL2 时，[QEMU 的 TCG PSCI](https://github.com/qemu/qemu/blob/master/target/arm/tcg/psci.c) 在模拟的 EL2 启动副核。因此新增 [PSCI 入口](smp-psci.h)，从 EL1 的 64 位 CPU_ON 保存入口和上下文，再交给 QEMU。副核从本项目的 EL2 入口开始，使用独立栈并完成本核设置，再以 EL1h 进入请求的地址。只验证同一簇内的 Aff0，单次启动，不支持热插拔或关闭后再启动。每个槽位只接受一次启动申请，底层拒绝后需重启虚拟机。

[设备树生成器](smp_tree.py)从本地模板恢复等待状态的 CPU 节点。它核对 CPU 编号、GIC 连接、时钟和节点引用，并验证移除新增节点后与单核基线逐字节一致。启动参数仅更新树长度。没有修改内核、恢复盘或认证策略。四核 XNU 未做启动验证。固件仍有原有的单上下文限制，不适用于多核生产运行。原来单核 msi.bin 的摘要保持不变。没有改动 [一次性启动](RESTART.md) 使用的配置。

## 复现和清理

可在没有 Apple 文件的机器上运行 `python3 -B verify.py`、`python3 -B test_smp.py`。Ubuntu SDK 上 `make smp` 生成四个二进制文件。单独复现四核对照只需相应的 QEMU 和两个自编程序，示例如下，在 A1 原有的私有测试目录中执行。程序成功后等待中断，timeout 到期是预期行为。

```sh
LD_LIBRARY_PATH=./usb-run timeout -k 2 5 ./volume/input-qemu \
  -machine virt,virtualization=on,gic-version=3,highmem=off,msi=gicv2m \
  -cpu max,pauth=on,pauth-impdef=off,pauth-qarma5=on,pauth-qarma3=off,cntfrq=62500000,sme=off \
  -accel tcg,thread=multi -m 1792M -smp 4 -nodefaults -nographic -no-reboot \
  -nic none -monitor none -serial stdio \
  -device loader,file=smp/smp-test.bin,addr=0x40200000,cpu-num=0,force-raw=on \
  -device loader,file=smp/smp-probe.bin,addr=0x63004000,force-raw=on </dev/null
```

复核整组实验须先阅读 [BOOT.md](BOOT.md) 的输入与授权限制。参考 [VOLUME.md](VOLUME.md) 和 [NETWORK.md](NETWORK.md) 准备清单中的原始运行环境。用 `python3 -B smp_tree.py inputs/DeviceTree.raw smp` 生成本地输入，将 build 下四个 smp 开头的 bin 复制进 smp 目录。核对 [smp.sha](smp.sha)。不要公开生成的设备树、输入、临时目录和原始串口。

分别在板上运行 `A1_SMP_GIC=1 sh run-smp.sh "$cores" "$tcg" "$utc"`，UTC 取工作机当时的时间，格式为 YYYY-MM-DDTHH:MM:SS。按 control single、control multi、1 single、2 single、2 multi 的顺序记录各自的 result 目录。若要复现双核读盘前停滞，脚本会因缺少挂载标记返回非零，不能当作成功启动。程序会删除临时只读镜像，主系统保持运行。

将这五个目录按上述顺序传给 `sh export-smp.sh`，把输出保存为本地 ASCII 文件，用 `python3 -B check_smp.py --collect "$summary"` 验证。整理后可按目录逐个清理本次创建的 counts、gic、events、serial、settings 和 status，再用 rmdir 删除空目录。若以后副核能受理中断或 XNU 开始读盘，应重新检查记录并更新回归预期。
