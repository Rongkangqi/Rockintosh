#!/usr/bin/env bash
# Rebuild the four Wi-Fi modules from the Rockchip SDK in a fresh workspace.
set -euo pipefail
umask 077
if [[ $# != 2 ]]; then echo "usage: $0 a1-live.config.gz NEW_DIRECTORY" >&2; exit 2; fi
sdk=${SDK:-"$HOME/100ask-rk3576_SDK"}
fw=${FW:-/lib/firmware/mediatek}
conf=$(realpath "$1")
[[ "$(sha256sum "$conf" | cut -d' ' -f1)" == 3a5c9214a7c2777b51822dcb215518c5d4f509f5f7c8363fa165c615ea91dbb2 ]]
prefix=("$sdk"/prebuilts/gcc/linux-x86/aarch64/*/bin/aarch64-none-linux-gnu-gcc)
[[ ${#prefix[@]} == 1 && -x ${prefix[0]} && "$("${prefix[0]}" -dumpfullversion)" == 10.3.1 ]]
export ARCH=arm64 CROSS_COMPILE=${prefix[0]%gcc}
dir=$(dirname "$(realpath "$0")")
target=drivers/net/wireless/mediatek/mt76
[[ "$(sha256sum "$sdk/kernel-6.1/$target/mt7921/pci.c" | cut -d' ' -f1)" == 8af259e4c60c6147d4ad904f6f42162d9e062e5d9d3df80d2c44340b951e29bd ]]
mkdir "$2"
base=$(realpath "$2")
case "$base/" in "$(realpath "$sdk/kernel-6.1")/"*) echo 'pick a directory outside the kernel tree' >&2; exit 2 ;; esac
src=$base/linux
out=$base/objects
export KCFLAGS="-ffile-prefix-map=$src=/usr/src/a1-linux -ffile-prefix-map=$out=/usr/src/a1-obj"
dest=$base/wlan/mediatek
mkdir -p "$src" "$out" "$dest"
# The supplied tree includes generated headers. Leave it untouched.
tar -C "$sdk/kernel-6.1" --exclude='./.git' --exclude='./.config' \
    --exclude='./arch/arm64/include/generated' --exclude='./include/generated' \
    --exclude='./include/config' -cf - . | tar -C "$src" -xf -
gzip -cd "$conf" >"$out/.config"
"$src/scripts/config" --file "$out/.config" -m MT7921E
kmake() { make -s -C "$src" O="$out" -j6 "$@"; }
kmake olddefconfig
for name in MT76_CORE MT76_CONNAC_LIB MT7921_COMMON MT7921E; do
    grep -qx "CONFIG_$name=m" "$out/.config"
done
grep -qx '# CONFIG_MODVERSIONS is not set' "$out/.config"
kmake modules_prepare
[[ "$(cat "$out/include/config/kernel.release")" == 6.1.75 ]]
kmake "$target/"
mapfile -t objects <"$out/$target/modules.order"
[[ ${#objects[@]} == 4 ]]
# The original SDK has no vmlinux.o. Keep the normal modpost diagnostics.
kmake "${objects[@]}"
for file in "${objects[@]}"; do
    [[ "$file" == "$target/"*.ko ]]
    [[ "$(modinfo -F vermagic "$out/$file")" == '6.1.75 SMP mod_unload aarch64' ]]
    cp "$out/$file" "$dest/"
done
cp "$dir/run-mt7921.sh" "$base/wlan/"
cp "$fw/WIFI_MT7961_patch_mcu_1_2_hdr.bin" "$fw/WIFI_RAM_CODE_MT7961_1.bin" "$dest/"
cd "$dest"
sha256sum -c "$dir/mt7921.sha"
cp "$dir/mt7921.sha" wlan.sha
echo "Prepared $base/wlan"
