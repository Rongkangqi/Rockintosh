#!/bin/sh
# Two independent TCG processes share one fresh read-only file, never a raw device.
set -eu
umask 077
cd "$(dirname "$0")"
test "$#" = 1
echo "$1" | grep -Eq '^20[0-9]{2}-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]$'
base=$(date -u -d "$1Z" +%s)
start=$(cut -d. -f1 /proc/uptime)
test "$(id -u)" = 0
test "$(uname -rm)" = '6.1.75 aarch64'
test "$(tr -d '\000' </proc/device-tree/model)" = 'Rockchip RK3576 DshanPi A1 Board'
test "$(stat -f -c %T .)" = tmpfs
test "$(stat -c %u:%a:%F /userdata)" = 0:755:directory
test "$(cat /sys/block/mmcblk0/device/type)" = MMC
test "$(cat /sys/class/block/mmcblk0p8/dev)" = '179:8'
test "$(cat /sys/class/block/mmcblk0p8/partition)" = 8
awk '$5=="/userdata" {n++; if ($3=="179:8" && $4=="/" && $6~/^rw,/ &&
    $7=="-" && $8=="ext4" && $9=="/dev/mmcblk0p8") ok++}
    END {exit !(ok==1 && n==1)}' /proc/self/mountinfo
test "$(df -k /userdata | awk 'END{print $4}')" -gt 2097152
for manifest in recovery.sha volume.sha; do sha256sum -c "$manifest" >/dev/null; done
for f in recovery/restore.img volume/front-512 volume/back-512; do
    test -f "$f" && test ! -L "$f" || exit 2
done
scratch=$(mktemp -d /userdata/.a1-volume.XXXXXX)
A1_EMMC=$scratch/gpt.img
export A1_EMMC
cleanup() {
    rm -f "$A1_EMMC"
    rmdir "$scratch"
    test ! -e "$scratch"
    echo cleanup=verified
}
trap cleanup EXIT
trap 'exit 130' HUP INT TERM
test "$(stat -c %u:%a:%F "$scratch")" = 0:700:directory
test "$(readlink -f "$scratch")" = "$scratch"
cat volume/front-512 recovery/restore.img volume/back-512 >"$A1_EMMC"
chmod 400 "$A1_EMMC"
sync "$A1_EMMC"
for run in 1 2; do
    now=$(cut -d. -f1 /proc/uptime)
    utc=$(date -u -d "@$((base+now-start))" +%Y-%m-%dT%H:%M:%S)
    echo "run=$run"
    sh run-volume.sh emmc 512 disk1s1 "$utc"
done
