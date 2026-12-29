#!/bin/bash
# SPDX-License-Identifier: MIT
# Isolated ARM64 Linux guest control. Never build in or modify the SDK source.
set -eu
set -o pipefail
umask 077
root=${SDK:-$HOME/100ask-rk3576_SDK}
cc=( "$root"/prebuilts/gcc/linux-x86/aarch64/*/bin/aarch64-none-linux-gnu-gcc )
test "${#cc[@]}" = 1 && test -x "${cc[0]}" || exit 2
test -f "$root/kernel/arch/arm64/Kconfig"
export ARCH=arm64 CROSS_COMPILE=${cc[0]%gcc}
export KBUILD_BUILD_USER=a1 KBUILD_BUILD_HOST=sdk KBUILD_BUILD_VERSION=1
export KBUILD_BUILD_TIMESTAMP='2026-01-01 00:00:00 UTC'
test "$#" = 1
case "${A1_GUEST:-loop}" in
    loop|sound) guest=${A1_GUEST:-loop} ;;
    *) exit 2 ;;
esac
mkdir -m 700 -- "$1"
out=$(realpath "$1")
src=$(realpath "$root/kernel")
case "$out/" in "$src/"*) exit 2 ;; esac
mkdir "$out/tree" "$out/obj"
tar -C "$src" --exclude='./arch/arm64/include/generated' --exclude='./include/generated' \
    --exclude='./include/config' --exclude='./.config' --exclude='./.git' \
    --exclude='./arch/arm64/boot/Image*' --exclude='./*.img' -cf - . | tar -C "$out/tree" -xf -
cat >"$out/base" <<'EOF'
CONFIG_64BIT=y
CONFIG_PRINTK=y
CONFIG_BUG=y
CONFIG_BLK_DEV_INITRD=y
CONFIG_BINFMT_ELF=y
CONFIG_FUTEX=y
CONFIG_MULTIUSER=y
CONFIG_POSIX_TIMERS=y
CONFIG_TTY=y
CONFIG_SERIAL_AMBA_PL011=y
CONFIG_SERIAL_AMBA_PL011_CONSOLE=y
CONFIG_PCI=y
CONFIG_PCI_MSI=y
CONFIG_PCI_HOST_GENERIC=y
CONFIG_VIRTIO_MENU=y
CONFIG_VIRTIO_PCI=y
CONFIG_NET=y
CONFIG_INET=y
CONFIG_NETDEVICES=y
CONFIG_NET_CORE=y
CONFIG_VIRTIO_NET=y
CONFIG_PROC_FS=y
CONFIG_SYSFS=y
CONFIG_SHMEM=y
CONFIG_DEVTMPFS=y
EOF
if [ "$guest" = sound ]; then
    cat >>"$out/base" <<'EOF'
CONFIG_USB_SUPPORT=y
CONFIG_USB=y
CONFIG_USB_PCI=y
CONFIG_USB_XHCI_HCD=y
CONFIG_USB_XHCI_PCI=y
CONFIG_SOUND=y
CONFIG_SND=y
CONFIG_SND_PROC_FS=y
CONFIG_SND_USB=y
CONFIG_SND_USB_AUDIO=y
CONFIG_HIGH_RES_TIMERS=y
EOF
fi
m=(make -C "$out/tree" O="$out/obj")
"${m[@]}" KCONFIG_ALLCONFIG="$out/base" allnoconfig
grep -Fvx -f "$out/obj/.config" "$out/base" && exit 2
grep -q '^CONFIG_IPV6=y' "$out/obj/.config" && exit 2
"${m[@]}" -j"${JOBS:-5}" Image
cp "$out/obj/arch/arm64/boot/Image" "$out/$guest.Image"
sha256sum "$out/$guest.Image"
