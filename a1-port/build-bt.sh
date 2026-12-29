#!/usr/bin/env bash
# Temporary USB 04ca:3802 driver from the board SDK, never a kernel install.
set -euo pipefail
umask 077
[[ $# == 2 ]] || { echo "usage: $0 a1-live.config.gz NEW_DIRECTORY" >&2; exit 2; }
sdk=${SDK:-"$HOME/100ask-rk3576_SDK"}
fw=${FW:-/lib/firmware/mediatek}
conf=$(realpath "$1")
assert_hash() { [[ "$(sha256sum "$1" | cut -d' ' -f1)" == "$2" ]]; }
assert_hash "$conf" 3a5c9214a7c2777b51822dcb215518c5d4f509f5f7c8363fa165c615ea91dbb2
assert_hash "$sdk/kernel-6.1/drivers/bluetooth/btusb.c" 6c906641f3e7d975c9adc922b4514c6a6f783d79663546622405f4a5edf32a94
assert_hash "$sdk/kernel-6.1/drivers/bluetooth/btmtk.c" 07e1772c99201ccc629b9ef0f523a2daaa788fa3675a4a05667c1ac90ba0d39e
blob=BT_RAM_CODE_MT7961_1_2_hdr.bin
assert_hash "$fw/$blob" 929723ad1b360e2a0c2c5de97a01c1b83da05f5b3b3cc8beab47a8819c084520
prefix=("$sdk"/prebuilts/gcc/linux-x86/aarch64/*/bin/aarch64-none-linux-gnu-gcc)
[[ ${#prefix[@]} == 1 && -x ${prefix[0]} && "$("${prefix[0]}" -dumpfullversion)" == 10.3.1 ]]
export ARCH=arm64 CROSS_COMPILE=${prefix[0]%gcc}
dir=$(dirname "$(realpath "$0")")
base=$(realpath -m "$2")
case "$base/" in "$(realpath "$sdk/kernel-6.1")/"*) exit 2 ;; esac
mkdir "$base"
src=$base/linux
out=$base/objects
target=drivers/bluetooth/a1
export KCFLAGS="-ffile-prefix-map=$src=/usr/src/a1-linux -ffile-prefix-map=$out=/usr/src/a1-obj"
dest=$base/bt/mediatek
mkdir -p "$src" "$out" "$dest"
tar -C "$sdk/kernel-6.1" --exclude='./.git' --exclude='./.config' \
    --exclude='./arch/arm64/include/generated' --exclude='./include/generated' \
    --exclude='./include/config' -cf - . | tar -C "$src" -xf -
gzip -cd "$conf" >"$out/.config"
"$src/scripts/config" --file "$out/.config" -e BT_HCIBTUSB_MTK
kmake() { make -s -C "$src" O="$out" -j6 "$@"; }
kmake olddefconfig
for name in BT_HCIBTUSB BT_HCIBTUSB_MTK BT_MTK; do
    grep -qx "CONFIG_$name=y" "$out/.config"
done
grep -qx '# CONFIG_MODVERSIONS is not set' "$out/.config"
kmake modules_prepare
[[ "$(cat "$out/include/config/kernel.release")" == 6.1.75 ]]
mkdir "$src/$target"
cp "$src"/drivers/bluetooth/{btmtk.c,btmtk.h,btintel.h,btbcm.h,btrtl.h} "$src/$target/"
# Only interface zero of this specific VID/PID can match. Keep SDK quirks,
# firmware download, power handling and the standard USB probe intact.
python3 - "$src/drivers/bluetooth/btusb.c" "$src/$target/usb.c" <<'PY'
from pathlib import Path
import sys,re
s = Path(sys.argv[1]).read_text()
start = s.index('static const struct usb_device_id btusb_table[] = {')
stop = s.index('MODULE_DEVICE_TABLE(usb, btusb_table);', start)
s = s[:start]+"""static const struct usb_device_id btusb_table[] = {
    { USB_DEVICE_INTERFACE_NUMBER(0x04ca, 0x3802, 0) },
    { }
};

"""+s[stop:]
s, n = re.subn(r'(\.name\s*=\s*)"btusb"', r'\1"a1btusb"', s)
assert n == 1 and 'USB_DEVICE(0x04ca, 0x3802)' in s
Path(sys.argv[2]).write_text(s)
PY
printf '%s\n' 'obj-m := a1btusb.o' 'a1btusb-y := usb.o btmtk.o' >"$src/$target/Makefile"
printf '\nobj-m += a1/\n' >> "$src/drivers/bluetooth/Makefile"
kmake "$target/"
kmake "$target/a1btusb.ko"
ko=$out/$target/a1btusb.ko
[[ "$(modinfo -F vermagic "$ko")" == '6.1.75 SMP mod_unload aarch64' ]]
modinfo -F alias "$ko" | grep -i '^usb:v04CAp3802.*in00\*$'
cp "$ko" "$fw/$blob" "$dest/"
cd "$dest"
sha256sum -c "$dir/bt.sha"
cp "$dir/bt.sha" files.sha
cp "$dir/run-bt.sh" "$base/bt/"
echo "Prepared $base/bt"
