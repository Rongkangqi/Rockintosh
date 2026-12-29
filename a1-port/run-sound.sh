#!/bin/bash
# SPDX-License-Identifier: MIT
# Linux guest, USB output only. Optional ES8388 playback of verified zeros.
set -euo pipefail
umask 077
ulimit -c 0
ulimit -f 16384
cd "$(dirname "$0")"
test "$#" = 1
case "$1" in
    file|codec) ;;
    *) exit 2 ;;
esac
test "$(uname -rm)" = '6.1.75 aarch64'
test "$(tr -d '\000' </proc/device-tree/model)" = 'Rockchip RK3576 DshanPi A1 Board'
test "$(stat -c %u:%a:%F .)" = 0:700:directory
for f in . usb-run usb-run/qemu-system-aarch64 sound.Image sound.cpio sound-relay.elf; do
    test ! -L "$f"
    test "$(stat -f -c %T "$f")" = tmpfs
done
test "$(df -k . | awk 'END {print $4}')" -gt 65536
test "$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)" -gt 786432
sha256sum -c sound.sha >/dev/null
(cd usb-run && sha256sum -c SHA256SUMS >/dev/null)
pcm=/proc/asound/card0/pcm0p/sub0
idle() {
    test "$(cat /proc/asound/card0/id)" = rockchipes8388
    grep -qx closed "$pcm/status"
    grep -qx closed /proc/asound/card0/pcm0c/sub0/status
}
if [ "$1" = codec ]; then idle; fi
out=$(mktemp -d ./sound.XXXXXX)
echo "result=$out"
echo "$1" >"$out/mode"
export HOME="$PWD/$out" TMPDIR="$PWD/$out"
vm=
player=
cleanup() {
    for p in "$player" "$vm"; do
        if [ -n "$p" ]; then
            kill -TERM "$p" 2>/dev/null || :
            wait "$p" || :
        fi
    done
}
trap cleanup EXIT
trap 'exit 130' HUP INT TERM
LD_LIBRARY_PATH=./usb-run timeout -k 3 45 ./usb-run/qemu-system-aarch64 \
    -machine virt,gic-version=3,msi=its,virtualization=on,highmem=off \
    -cpu cortex-a53 -m 256M -smp 1 -accel tcg,thread=single -nodefaults \
    -nographic -no-reboot -nic none -monitor none -serial "file:$out/serial" \
    -kernel sound.Image -initrd sound.cpio -append "console=ttyAMA0 rdinit=/init" \
    -device nec-usb-xhci,id=xhci,bus=pcie.0,addr=1,p2=6,p3=4,conditional-intr-mapping=on,msi=off,msix=off \
    -audiodev "wav,id=silent,path=$out/stream.wav,out.frequency=48000,out.channels=2,out.format=s16" \
    -device "usb-audio,bus=xhci.0,port=5,audiodev=silent,pcap=$out/usb.pcap" \
    </dev/null >"$out/qemu" 2>&1 &
vm=$!
if [ "$1" = codec ]; then
    for ((i=0;i<400;i++)); do
        kill -0 "$vm"
        if [ -f "$out/stream.wav" ] && [ "$(stat -c %s "$out/stream.wav")" -ge 144044 ]; then break; fi
        sleep .05
    done
    test "$(stat -c %s "$out/stream.wav")" -ge 144044
    grep -q '^A1SOUND running=48000' "$out/serial"
    idle
    # Pipefail applies to the background subshell, capturing both exit statuses.
    (
        timeout -k 1 10 ./sound-relay.elf "$out/stream.wav" 2>"$out/relay" |
            timeout -k 1 11 aplay -q --fatal-errors -D hw:0,0 -t raw -r 48000 -c 2 -f S16_LE \
                --period-size=2400 --buffer-size=9600 -s 192000 2>"$out/aplay"
    ) &
    player=$!
    for n in 1 2 3; do
        sleep 1
        kill -0 "$vm"
        kill -0 "$player"
        grep -Eq '^state:[[:space:]]*RUNNING$' "$pcm/status"
        awk '$1=="hw_ptr" {print $3}' "$pcm/status" >>"$out/pointers"
        if [ "$n" = 1 ]; then cat "$pcm/hw_params" >"$out/hw"; fi
    done
    wait "$player"
    player=
    idle
    test ! -s "$out/aplay"
    grep -qx 'A1RELAY frames=192000 bytes=768000 nonzero=0' "$out/relay"
    echo closed >"$out/codec"
fi
wait "$vm"
vm=
grep -q '^A1SOUND drained=288000' "$out/serial"
sha256sum -c sound.sha >/dev/null
echo verified >"$out/status"
grep '^A1SOUND ' "$out/serial"
wc -c "$out/usb.pcap" "$out/stream.wav"
