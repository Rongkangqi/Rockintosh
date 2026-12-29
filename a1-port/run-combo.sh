#!/bin/bash
# SPDX-License-Identifier: MIT
# Passive Wi-Fi and local-only HCI. Do not pair, discover or join networks.
set -euo pipefail
umask 077
ulimit -c 0
cd "$(dirname "$0")"
test "$#" = 1
test "$(uname -rm)" = '6.1.75 aarch64'
test "$(tr -d '\000' </proc/device-tree/model)" = 'Rockchip RK3576 DshanPi A1 Board'
test "$(id -u)" = 0
for d in . bt wlan bt/mediatek wlan/mediatek; do
    test ! -L "$d"
    test "$(stat -c %u:%a:%F "$d")" = 0:700:directory
    test "$(stat -f -c %T "$d")" = tmpfs
done
sha256sum -c combo.sha >/dev/null
wifi=/sys/bus/pci/devices/0000:01:00.0
bt=/sys/bus/usb/devices/1-1.3:1.0
param=/sys/module/firmware_class/parameters/path
clean() {
    test ! -L "$wifi/driver"
    test ! -e /sys/class/net/wlp1s0
    test "$(readlink -f "$bt/driver")" = /sys/bus/usb/drivers/btusb
    hciconfig hci0 | grep -q '^[[:space:]]*DOWN'
    for name in mt76 mt76_connac_lib mt7921_common mt7921e a1btusb; do
        test ! -d "/sys/module/$name"
    done
    test "$(wc -c <"$param")" -eq 1 && test -z "$(cat "$param")" || return 1
    test "$(cat /proc/sys/kernel/tainted)" = 0
    test "$(cat /sys/class/net/eth0/carrier)" = 1
}
case "$1" in
    wifi-first|bt-first)
        clean
        echo "order=$1"
        if [ "$1" = wifi-first ]; then
            sh wlan/run-mt7921.sh wifi-first
        else
            sh bt/run-bt.sh bt-first
        fi
        clean
        sha256sum -c combo.sha >/dev/null
        echo 'restored wlan=unbound bt=btusb-down firmware=default tainted=0 eth0=carrier'
        exit 0
        ;;
    observe) ;;
    *) exit 2 ;;
esac
check_pair() {
    test "$(readlink -f "$wifi/driver")" = /sys/bus/pci/drivers/mt7921e
    test "$(readlink -f /sys/class/net/wlp1s0/device)" = "$(readlink -f "$wifi")"
    test "$(readlink -f "$bt/driver")" = /sys/bus/usb/drivers/a1btusb
    test "$(readlink -f /sys/class/bluetooth/hci0/device)" = "$(readlink -f "$bt")"
    hciconfig hci0 | grep -q 'UP RUNNING'
    hciconfig hci0 | grep -Eq 'PSCAN|ISCAN' && return 1
    iw dev wlp1s0 link | grep -q '^Not connected\.'
    test "$(wc -c <"$param")" -eq 1
    test "$(cat /proc/sys/kernel/tainted)" = 0
}
check_pair
echo 'both wifi=mt7921e bt=a1btusb'
# No raw event log. The only retained event values are scan timestamps.
exec 8< <(exec stdbuf -oL iw event -t 2>/dev/null)
monitor=$!
stop_events() {
    kill "$monitor" 2>/dev/null || :
    wait "$monitor" 2>/dev/null || :
    exec 8<&-
}
trap stop_events EXIT
trap 'exit 1' HUP INT TERM
sleep .3
kill -0 "$monitor"
next_event() {
    local stamp device line
    local limit=$((SECONDS+25))
    while (( SECONDS<limit )) && read -r -t 25 stamp device line <&8; do
        [[ "$device" == wlp1s0* ]] || continue
        [[ "$line" != *'scan aborted'* ]] || return 1
        [[ "$line" == *"scan $1"* ]] || continue
        [[ "$stamp" =~ ^([0-9]+)\.([0-9]{6}):$ ]] || return 1
        usec=$((10#${BASH_REMATCH[1]}*1000000+10#${BASH_REMATCH[2]}))
        return 0
    done
    return 1
}
local_info() {
    local line
    line=$(timeout -k 1 3 hcitool -i hci0 cmd "$1" "$2" |
        awk '/^[[:space:]]+[0-9A-Fa-f][0-9A-Fa-f] / && NF==12 { $1=$1; print toupper($0) }')
    test "$line" = "$3"
}
for round in 1 2; do
    iw dev wlp1s0 scan trigger flush passive
    next_event started
    start=$usec
    before=$(($(date +%s%N)/1000))
    for i in 1 2 3; do
        local_info 0x04 0x0001 '01 01 10 00 0B 19 09 0B 46 00 11 23'
        local_info 0x08 0x0003 '01 03 20 00 FD FD 01 FF 0F 00 00 00'
        sleep .05
    done
    after=$(($(date +%s%N)/1000))
    next_event finished
    end=$usec
    (( start<=before && before<after && after<end ))
    check_pair
    echo "round=$round duration_us=$((end-start)) begin_us=$((before-start)) end_us=$((after-start)) hci=6"
    iw dev wlp1s0 scan dump | awk '
        /^BSS / {n++}
        $1=="freq:" && $2>=2400 && $2<2500 {a++}
        $1=="freq:" && $2>=4900 && $2<5900 {b++}
        END {printf "scan bss=%d low=%d high=%d\n",n,a,b; if(!a || !b) exit 1}'
done
echo 'radio queries=12 paired=0 joined=0'
