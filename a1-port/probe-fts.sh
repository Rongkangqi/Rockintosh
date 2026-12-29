#!/bin/sh
# DshanPi A1, factory 6.1.75 only. Never force I2C while a driver is attached.
set -eu
umask 077
ulimit -c 0
export LC_ALL=C
cd "$(dirname "$0")"
test "$#" = 1
case "$1" in count|identify|trial|guest) mode=$1 ;; *) exit 2 ;; esac
test "$(uname -rm)" = '6.1.75 aarch64'
test "$(sha256sum /proc/config.gz | cut -d' ' -f1)" = 3a5c9214a7c2777b51822dcb215518c5d4f509f5f7c8363fa165c615ea91dbb2
test "$(tr -d '\000' </proc/device-tree/model)" = 'Rockchip RK3576 DshanPi A1 Board'
test "$(cat /sys/bus/i2c/devices/i2c-4/name)" = rk3x-i2c
dev=4-0038
node=/sys/bus/i2c/devices/$dev
driver=/sys/bus/i2c/drivers/fts_ts
test "$(tr -d '\000' <"$node/of_node/compatible")" = focaltech,fts
test "$(od -An -tx1 "$node/of_node/interrupts" | tr -d ' \n')" = 0000001600000008
test "$(od -An -tx1 "$node/of_node/focaltech,display-coords" | tr -d ' \n')" = 0000000000000000000001e000000320
test "$(readlink -f "$node/driver")" = "$driver"
test "$(cat "$node"/input/input*/name)" = fts_ts
test "$(cat /sys/class/drm/card0-DSI-1/enabled)" = enabled
test "$(cat /proc/sys/kernel/tainted)" = 0

# 8 IRQ counters, a fixed FTS interrupt line and a separate bus interrupt.
snapshot() {
    awk -v t="$(cut -d' ' -f1 /proc/uptime)" '
    $NF=="fts" && $(NF-1)=="Level" && $(NF-2)==22 { line=$1; for(i=2;i<=9;i++) f+=$i; nf++ }
    $NF=="2ac70000.i2c" { for(i=2;i<=9;i++) b+=$i; nb++ }
    END { if (nf!=1 || nb!=1) exit 1; printf "%s %s %.0f %.0f\n",t,line,f,b }' /proc/interrupts
}
sample() {
    a=$(snapshot)
    sleep 2
    b=$(snapshot)
    awk -v a="$a" -v b="$b" -v label="$1" -v mode="$mode" 'BEGIN {
        split(a,x); split(b,y); elapsed=y[1]-x[1]; f=y[3]-x[3]; bus=y[4]-x[4]
        if (elapsed<1.95 || elapsed>3 || f<0 || bus<0 || x[2]!=y[2]) exit 2
        printf "%s seconds=%.2f fts=%d i2c=%d irq_per_sec=%.0f\n",label,elapsed,f,bus,f/elapsed
        if (mode!="count" && label=="before" && (f/elapsed<10000 || bus!=0)) exit 3
    }'
}
idle() { awk '$1~/^cpu[0-7]$/ {s+=$5} END {print s}' /proc/stat; }
start=$(idle)
sample before
echo "before idle_ticks=$(($(idle)-start))"
test "$mode" != count || exit 0
test "$(id -u)" = 0
test -c /dev/i2c-4
command -v i2ctransfer >/dev/null
command -v timeout >/dev/null
test -w "$driver/bind" && test -w "$driver/unbind" || exit 2
test "$(readlink -f "$node/driver")" = "$driver"
if [ "$mode" != identify ]; then
    test "$(stat -f -c %T .)" = tmpfs
    test "$(stat -f -c %T touch)" = tmpfs
    test -f touch/a1fts.ko && test ! -L touch/a1fts.ko || exit 2
    test "$(sha256sum touch/a1fts.ko | cut -d' ' -f1)" = f7c51fad13a0db6d6776bbc0329c3bc9205d5956182a424bea6432f6a982220f
    test ! -d /sys/module/a1fts
    test ! -d /sys/bus/i2c/drivers/a1fts
    test "$(cat /proc/sys/kernel/modules_disabled)" = 0
    command -v insmod >/dev/null
    command -v rmmod >/dev/null
fi
loaded=0
restore() {
    rc=$?
    trap - EXIT
    trap '' INT TERM HUP
    if [ "$loaded" = 1 ] && [ -d /sys/module/a1fts ]; then
        rmmod a1fts || rc=1
    fi
    if [ ! -L "$node/driver" ]; then
        printf '%s' "$dev" > "$driver/bind" || rc=1
    fi
    test "$(readlink -f "$node/driver")" = "$driver" || exit 1
    test "$(cat "$node"/input/input*/name)" = fts_ts || exit 1
    test "$(cat /proc/sys/kernel/tainted)" = 0 || exit 1
    echo 'restored driver=fts_ts input=fts_ts tainted=0'
    sample after || rc=1
    exit "$rc"
}
trap restore EXIT
trap 'exit 130' INT TERM HUP
printf '%s' "$dev" > "$driver/unbind"
test ! -L "$node/driver"
if grep -q ' fts$' /proc/interrupts; then exit 4; fi
echo 'detached fts=absent'
for i in 1 2; do
    test ! -L "$node/driver"
    rc=0
    response=$(timeout 3 i2ctransfer -y 4 w1@0x38 0xa3 r1 2>&1) || rc=$?
    case "$rc:$response" in
        0:0x[0-9a-fA-F][0-9a-fA-F]) result=reply ;;
        1:*'No such device or address'*) result=ENXIO ;;
        *) echo "unexpected I2C status rc=$rc" >&2; exit 5 ;;
    esac
    echo "chip_id read=$i status=$result"
    if [ "$mode" != identify ] && [ "$result" != ENXIO ]; then exit 6; fi
    sleep 1
done
test "$mode" != identify || exit 0
loaded=1
insmod touch/a1fts.ko
test "$(cat /sys/module/a1fts/parameters/detection)" = -6
test ! -L "$node/driver"
test ! -d "$node/input"
test "$(cat /proc/sys/kernel/tainted)" = 0
echo 'guard probe=ENXIO input=absent'
quiet() {
    test "$(cat /sys/module/a1fts/parameters/detection)" = -6
    if grep -q ' fts$' /proc/interrupts; then exit 7; fi
    test ! -d "$node/input"
    test "$(cat /sys/class/drm/card0-DSI-1/enabled)" = enabled
    awk '$NF=="2ac70000.i2c" { for(i=2;i<=9;i++) s+=$i; n++ }
         END { if (n!=1) exit 1; printf "%.0f\n",s }' /proc/interrupts
}
bus=$(quiet)
start=$(idle)
sleep 2
ticks=$(($(idle)-start))
end=$(quiet)
echo "guard duration=2 fts=absent i2c=$((end-bus)) idle_ticks=$ticks dsi=enabled"
test "$bus" = "$end"
if [ "$mode" = guest ]; then
    if [ "$A1_POINTER" = window ]; then
        sh run-screen.sh scripted DSI-1
    else
        sh run-hidpath.sh
    fi
    quiet >/dev/null
fi
