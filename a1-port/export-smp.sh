#!/bin/sh
# SPDX-License-Identifier: MIT
# Produce only fixed labels and counters. Never copy the guest serial stream.
set -eu
umask 077
cd "$(dirname "$0")"
test "$#" = 5
for d in "$@"; do
    echo "$d" | grep -Eq '^(\./)?cpu\.[a-zA-Z0-9]{6}$'
    test ! -L "$d"
    test "$(stat -c %u:%a:%F "$d")" = 0:700:directory
    test ! -e "$d/root.img"
    test "$(cat "$d/status")" = 124
    grep -Fxq gicv3_redist_send_sgi "$d/events"
    case "$(cat "$d/settings")" in
        'cpus=control tcg=single'|'cpus=control tcg=multi') n=4 ;;
        'cpus=1 tcg=single') n=1 ;;
        'cpus=2 tcg=single'|'cpus=2 tcg=multi') n=2 ;;
        *) exit 2 ;;
    esac
    cat "$d/settings"
    echo "timeout=124"
    if [ "$n" = 4 ]; then
        grep -Fx 'A1SMP el1=4 context=3 timer=3 invalid=2 duplicate=3 sgi=6 pass' "$d/serial"
    else
        if grep -Eq 'panic\(|^\[VIRT\] (stop|unsupported|entropy source failed)' "$d/serial"; then exit 1; fi
        grep -aoE 'ApplePSCI - (PSCI version 1\.1|started)|PCI configuration end|disk1s1 mount-complete volume ramdisk|Darwin Kernel Version 27\.2\.0|BSD root: disk1s1' "$d/serial"
    fi
    for f in counts gic; do
        tail -n "$((n+1))" "$d/$f" | grep -E '^[a-z0-9= ]+$'
    done
    echo end
done
