#!/bin/sh
# Temporary A1 Buildroot radio test. No connection or credentials are used.
set -eu
umask 077
cd "$(dirname "$0")"
case "${1:-single}" in
    single) ;;
    wifi-first|bt-up)
        test "$#" = 1
        test "$(stat -c %u:%a:%F ..)" = 0:700:directory
        (cd .. && sha256sum -c combo.sha >/dev/null)
        ;;
    *) exit 2 ;;
esac
test "$(stat -f -c %T .)" = tmpfs
test "$(uname -rm)" = '6.1.75 aarch64'
test "$(id -u)" = 0
test "$(sha256sum /proc/config.gz | cut -d' ' -f1)" = 3a5c9214a7c2777b51822dcb215518c5d4f509f5f7c8363fa165c615ea91dbb2
dev=/sys/bus/pci/devices/0000:01:00.0
param=/sys/module/firmware_class/parameters/path
test "$(cat "$dev/vendor" "$dev/device" | tr '\n' ' ')" = '0x14c3 0x7961 '
test ! -L "$dev/driver"
test "$(wc -c <"$param")" -eq 1 && test -z "$(cat "$param")" || exit 1
test "$(cat /proc/sys/kernel/modules_disabled)" = 0
for name in mt76 mt76_connac_lib mt7921_common mt7921e; do
    test ! -d "/sys/module/$name"
done
for manager in wpa_supplicant iwd NetworkManager connmand; do
    if pidof "$manager" >/dev/null; then exit 1; fi
done
test "$(stat -f -c %T mediatek)" = tmpfs
test "$(sha256sum mediatek/wlan.sha | cut -d' ' -f1)" = 0566e300f4e224f445e932acc89f98614a018350db2c6d22d178639a70e5665c
(cd mediatek && sha256sum -c wlan.sha)
loaded=''
iface=''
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
    if [ -n "$iface" ]; then ip link set dev "$iface" down || rc=1; fi
    for name in $loaded; do rmmod "$name" || rc=1; done
    restore_path || rc=1
    test ! -L "$dev/driver" || rc=1
    echo "cleanup rc=$rc tainted=$(cat /proc/sys/kernel/tainted)"
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
for name in mt76 mt76-connac-lib mt7921-common mt7921e; do
    if [ "$name" = mt7921e ]; then
        changed=1
        printf '%s' "$PWD" >"$param"
    fi
    insmod "mediatek/$name.ko"
    loaded="$(echo "$name" | tr - _) $loaded"
    echo "loaded $name"
done
for i in $(seq 1 25); do
    if [ -d "$dev/net" ] && [ "$(ls "$dev/net" | wc -l)" -eq 1 ]; then break; fi
    sleep 1
done
test -L "$dev/driver"
test -d "$dev/net"
name=$(ls "$dev/net")
test -n "$name"
test "$(readlink -f "/sys/class/net/$name/device")" = "$(readlink -f "$dev")"
iface=$name
echo "driver=$(basename "$(readlink "$dev/driver")") interface=$iface"
ip link set dev "$iface" up
restore_path
iw dev "$iface" info | grep -E '^[[:space:]]+(wiphy|type|txpower) '
iw dev "$iface" link | grep '^Not connected\.'
case "${1:-single}" in
    wifi-first) sh ../bt/run-bt.sh wifi-up ;;
    bt-up) bash ../run-combo.sh observe ;;
esac
if [ "${1:-single}" != single ]; then
    iw dev "$iface" link | grep '^Not connected\.'
    echo 'wifi return=unassociated'
fi
# Count beacon records locally without saving any network identifiers.
scan=$(
    { timeout -k 2 32 iw dev "$iface" scan passive && echo SCAN_OK; } |
    awk '/^BSS / {n++} $1=="freq:" && $2 >= 2400 && $2 < 2500 {a++}
         $1=="freq:" && $2 >= 4900 && $2 < 5900 {b++}
         /^SCAN_OK$/ {ok=1}
         END {if (!ok) exit 1; printf "passive scan completed, BSS=%d 2GHz=%d 5GHz=%d",n,a,b}'
)
echo "$scan"
iw dev "$iface" link | grep '^Not connected\.'
