#!/bin/sh
# Read-only link and connector evidence. Optional silent PCM playback.
set -eu
umask 077
test "$(uname -rm)" = '6.1.75 aarch64'
test "$#" -le 1
case ${1:-links} in links|silence|graphics) ;; *) exit 2 ;; esac
for nic in eth0 eth1; do
    n=/sys/class/net/$nic
    d=$(basename "$(readlink "$n/device/driver")")
    state=$(cat "$n/operstate")
    carrier=$(cat "$n/carrier")
    echo "$nic driver=$d state=$state carrier=$carrier"
    if [ "$carrier" = 1 ]; then
        echo "$nic speed=$(cat "$n/speed") duplex=$(cat "$n/duplex")"
    fi
    s=$n/statistics
    echo "$nic rx=$(cat "$s/rx_packets") tx=$(cat "$s/tx_packets") rx_errors=$(cat "$s/rx_errors") tx_errors=$(cat "$s/tx_errors")"
done
for c in DSI-1 HDMI-A-1; do
    d=/sys/class/drm/card0-$c
    echo "$c status=$(cat "$d/status") enabled=$(cat "$d/enabled")"
done
sub=
for node in /sys/class/video4linux/v4l-subdev*; do
    case "$(cat "$node/name")" in
        *rk628-csi*) test -z "$sub"; sub=/dev/$(basename "$node") ;;
    esac
done
test -n "$sub"
echo "HDMI-IN rk628-csi $sub"
ctrl=$(v4l2-ctl -d "$sub" --get-ctrl=power_present,audio_present,audio_sampling_rate)
echo "$ctrl"
if echo "$ctrl" | grep -qx 'power_present: 1'; then
    echo '5V detected, timings are advisory until streaming is tested'
    v4l2-ctl -d "$sub" --query-dv-timings | grep -E 'Active width:|Active height:|Pixelclock:'
else
    echo "$ctrl" | grep -qx 'power_present: 0'
    echo 'no input power, ignore fallback timings'
fi
if [ "${1:-links}" = graphics ]; then
    test -c /dev/mali0
    ulimit -c 0
    gl=$(XDG_RUNTIME_DIR=/var/run WAYLAND_DISPLAY=wayland-0 timeout -k 2 20 \
         glmark2-es2-wayland --off-screen --validate -b build:use-vbo=true \
         -b texture:texture-filter=linear -b shading:shading=phong 2>&1)
    echo "$gl" | grep -E 'glmark2 |GL_VENDOR:|GL_RENDERER:|GL_VERSION:|Validation:'
    echo "$gl" | grep -q 'GL_RENDERER:.*Mali-G52'
    test "$(echo "$gl" | grep -c 'Validation: Success')" = 3
fi
if [ "${1:-links}" = silence ]; then
    card=/proc/asound/card0
    test "$(cat "$card/id")" = rockchipes8388
    sub=$card/pcm0p/sub0
    test "$(cat "$sub/status")" = closed
    test "$(cat "$card/pcm0c/sub0/status")" = closed
    echo 'rockchipes8388 playback only, source /dev/zero'
    aplay -q -D hw:0,0 -t raw -f S16_LE -r 48000 -c 2 -d 4 /dev/zero &
    player=$!
    trap 'kill -TERM "$player" 2>/dev/null || true; wait "$player" || true' EXIT
    trap 'exit 1' INT HUP TERM
    sleep 1
    grep -E '^(access|format|channels|rate|period_size|buffer_size):' "$sub/hw_params"
    for i in 1 2; do
        status=$(cat "$sub/status")
        echo "$status" | grep -q "^owner_pid[[:space:]]*:[[:space:]]*$player$"
        echo "$status" | grep -E '^(state:|[[:space:]]*hw_ptr[[:space:]]*:)'
        sleep 1
    done
    wait "$player"
    trap - EXIT HUP INT TERM
    test "$(cat "$sub/status")" = closed
    echo 'aplay exit=0 playback=closed'
fi
