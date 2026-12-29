#!/bin/sh
# Temporary MT7961 controller test. No discovery, pairing or HCI packet capture.
set -eu
umask 077
ulimit -c 0
cd "$(dirname "$0")"
case "${1:-single}" in
    single) ;;
    bt-first|wifi-up)
        test "$#" = 1
        test "$(stat -c %u:%a:%F ..)" = 0:700:directory
        (cd .. && sha256sum -c combo.sha >/dev/null)
        ;;
    *) exit 2 ;;
esac
test "$(stat -f -c %T .)" = tmpfs
test "$(stat -f -c %T mediatek)" = tmpfs
test "$(uname -rm)" = '6.1.75 aarch64'
test "$(id -u)" = 0
test "$(sha256sum /proc/config.gz | cut -d' ' -f1)" = 3a5c9214a7c2777b51822dcb215518c5d4f509f5f7c8363fa165c615ea91dbb2
test "$(sha256sum mediatek/files.sha | cut -d' ' -f1)" = 567a3f36a754a8b47ad164ecf5582663143ca986bb32d760e5c238c844a93ceb
(cd mediatek && sha256sum -c files.sha)
param=/sys/module/firmware_class/parameters/path
test "$(wc -c <"$param")" -eq 1 && test -z "$(cat "$param")" || exit 1
test "$(cat /proc/sys/kernel/modules_disabled)" = 0
test "$(cat /proc/sys/kernel/tainted)" = 0
test ! -d /sys/module/a1btusb
test ! -d /sys/module/btmtk
test ! -d /sys/bus/usb/drivers/a1btusb
wifi=/sys/bus/pci/devices/0000:01:00.0
if [ "${1:-single}" = wifi-up ]; then
    test "$(readlink -f "$wifi/driver")" = /sys/bus/pci/drivers/mt7921e
    test "$(ls "$wifi/net")" = wlp1s0
    iw dev wlp1s0 link | grep -q '^Not connected\.'
else
    test ! -L "$wifi/driver"
fi
test "$(ls /sys/class/bluetooth)" = hci0
test "$(cat /sys/class/bluetooth/hci0/rfkill*/soft)" = 0
test "$(cat /sys/class/bluetooth/hci0/rfkill*/hard)" = 0
test ! -d /var/lib/bluetooth || test -z "$(find /var/lib/bluetooth -type f -print -quit)"
command -v hcitool >/dev/null
hciconfig hci0 | grep -q '^[[:space:]]*DOWN'
root=/sys/bus/usb
port=1-1.3
dev=$root/devices/$port
intf=$port:1.0
usb=$root/devices/$intf
test "$(cat "$dev/idVendor" "$dev/idProduct" | tr '\n' ' ')" = '04ca 3802 '
test "$(cat "$usb/bInterfaceClass")" = e0
test "$(readlink -f /sys/class/bluetooth/hci0/device)" = "$(readlink -f "$usb")"
test "$(readlink -f "$usb/driver")" = "$root/drivers/btusb"
for d in "$root"/devices/*; do
    if [ -f "$d/idProduct" ] && [ "$(cat "$d/idVendor" "$d/idProduct" | tr '\n' ' ')" = '04ca 3802 ' ]; then
        test "$d" = "$dev"
    fi
done
echo 'before usb=04ca:3802 driver=btusb hci0=DOWN'
loaded=0
detached=0
changed=0
restore_path() {
    if [ "$changed" = 1 ]; then
        printf '\000' >"$param" || return 1
        test "$(wc -c <"$param")" -eq 1 || return 1
        changed=0
    fi
}
cleanup() {
    rc=$?
    trap - EXIT HUP INT TERM
    restore_path || rc=1
    if [ "$loaded" = 1 ]; then
        if [ "$(readlink -f "$usb/driver")" = "$root/drivers/a1btusb" ]; then
            if hciconfig hci0 2>/dev/null | grep -q 'UP RUNNING'; then hciconfig hci0 down || rc=1; fi
        fi
        rmmod a1btusb || rc=1
    fi
    if [ "$detached" = 1 ] && [ ! -L "$usb/driver" ]; then
        printf '%s' "$intf" > "$root/drivers/btusb/bind" || rc=1
    fi
    sleep 5
    test "$(readlink -f "$usb/driver")" = "$root/drivers/btusb" || rc=1
    test "$(readlink -f /sys/class/bluetooth/hci0/device)" = "$(readlink -f "$usb")" || rc=1
    if [ "$detached" = 1 ] && [ "$rc" = 0 ] && hciconfig hci0 | grep -q 'UP RUNNING'; then
        hciconfig hci0 down || rc=1
    fi
    hciconfig hci0 | grep -q '^[[:space:]]*DOWN' || rc=1
    test ! -d /sys/module/a1btusb || rc=1
    echo "cleanup rc=$rc driver=$(basename "$(readlink "$usb/driver")") tainted=$(cat /proc/sys/kernel/tainted)"
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
# Resolve symbols while the board's original driver is still bound.
insmod mediatek/a1btusb.ko
loaded=1
hciconfig hci0 | grep -q '^[[:space:]]*DOWN'
changed=1
printf '%s' "$PWD" >"$param"
detached=1
printf '%s' "$intf" >"$root/drivers/btusb/unbind"
printf '%s' "$intf" >"$root/drivers/a1btusb/bind"
test "$(readlink -f "$usb/driver")" = "$root/drivers/a1btusb"
sleep 5
test "$(readlink -f /sys/class/bluetooth/hci0/device)" = "$(readlink -f "$usb")"
if ! hciconfig hci0 | grep -q 'UP RUNNING'; then
    timeout -k 2 15 hciconfig hci0 up
fi
restore_path
hciconfig hci0 | grep -q 'UP RUNNING'
echo 'bound usb=04ca:3802 driver=a1btusb hci0=UP'
# Only Read Local Version Information and LE Read Local Supported Features.
read_local() {
    reply=$(timeout -k 2 5 hcitool -i hci0 cmd "$1" "$2")
    printf '%s\n' "$reply" | grep -q 'Event: 0x0e plen 12'
    data=$(printf '%s\n' "$reply" | awk '/^[[:space:]]+[0-9A-Fa-f][0-9A-Fa-f] / && NF==12 { $1=$1; print toupper($0) }')
    case "$data" in "01 $3 00 "*) echo "$data" ;; *) exit 1 ;; esac
}
read_local 0x04 0x0001 '01 10'
read_local 0x08 0x0003 '03 20'
case "${1:-single}" in
    bt-first) sh ../wlan/run-mt7921.sh bt-up ;;
    wifi-up) bash ../run-combo.sh observe ;;
esac
if [ "${1:-single}" != single ]; then
    hciconfig hci0 | grep -q 'UP RUNNING'
    read_local 0x04 0x0001 '01 10'
    read_local 0x08 0x0003 '03 20'
fi
hciconfig hci0 | grep -E '^[[:space:]]*(RX|TX) bytes:'
