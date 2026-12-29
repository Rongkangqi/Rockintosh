#!/usr/bin/env bash
# A1 factory 6.1.75 only. Create a new private tree, never install or flash.
set -euo pipefail
umask 077
[[ $# == 2 ]] || { echo "usage: $0 a1-live.config.gz NEW_DIRECTORY" >&2; exit 2; }
sdk=${SDK:-"$HOME/100ask-rk3576_SDK"}

conf=$(realpath "$1")
assert_hash() { [[ "$(sha256sum "$1" | cut -d' ' -f1)" == "$2" ]]; }
assert_hash "$conf" 3a5c9214a7c2777b51822dcb215518c5d4f509f5f7c8363fa165c615ea91dbb2
prefix=("$sdk"/prebuilts/gcc/linux-x86/aarch64/*/bin/aarch64-none-linux-gnu-gcc)
[[ ${#prefix[@]} == 1 && -x ${prefix[0]} && "$("${prefix[0]}" -dumpfullversion)" == 10.3.1 ]]
export ARCH=arm64 CROSS_COMPILE=${prefix[0]%gcc}
dir=$(dirname "$(realpath "$0")")
base=$(realpath -m "$2")
case "$base/" in "$(realpath "$sdk/kernel-6.1")/"*) exit 2 ;; esac
mkdir "$base"
src=$base/linux
out=$base/objects
target=drivers/input/touchscreen/a1
export KCFLAGS="-ffile-prefix-map=$src=/usr/src/a1-linux -ffile-prefix-map=$out=/usr/src/a1-obj"
dest=$base/fts
mkdir -p "$src" "$out" "$dest"
tar -C "$sdk/kernel-6.1" --exclude='./.git' --exclude='./.config' \
    --exclude='./arch/arm64/include/generated' --exclude='./include/generated' \
    --exclude='./include/config' -cf - . | tar -C "$src" -xf -
gzip -cd "$conf" >"$out/.config"
kmake() { make -s -C "$src" O="$out" -j6 "$@"; }
kmake olddefconfig
for k in TOUCHSCREEN_FTS I2C_RK3X INPUT_TOUCHSCREEN; do grep -qx "CONFIG_$k=y" "$out/.config"; done
for k in FB MODVERSIONS; do grep -qx "# CONFIG_$k is not set" "$out/.config"; done
kmake modules_prepare
[[ "$(cat "$out/include/config/kernel.release")" == 6.1.75 ]]
stock=$src/drivers/input/touchscreen/focaltech_touch
python3 -B "$dir/fix_fts.py" "$stock" "$src/$target" --module
python3 -B "$dir/fix_fts.py" "$stock" "$base/builtin"
python3 -B "$dir/simulate_fts.py" "$base/builtin"
printf '\nobj-m += a1/\n' >> "$src/drivers/input/touchscreen/Makefile"
cp "$base/builtin"/focaltech* "$stock/"
kmake drivers/input/touchscreen/focaltech_touch/
kmake "$target/"
kmake "$target/a1fts.ko"
ko=$out/$target/a1fts.ko
[[ "$(modinfo -F vermagic "$ko")" == '6.1.75 SMP mod_unload aarch64' ]]
modinfo -F parm "$ko" | grep -q '^detection:'
cp "$ko" "$dest/"
cd "$dest"
sha256sum a1fts.ko
printf '%s\n' 'f7c51fad13a0db6d6776bbc0329c3bc9205d5956182a424bea6432f6a982220f  a1fts.ko' | sha256sum -c -
