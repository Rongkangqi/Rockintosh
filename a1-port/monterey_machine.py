"""Wire one upstream QEMU VMApple peripheral to virt for a fresh 21G115 test VM.

Only for public release media and a volatile guest. Do not use this test machine
for personal data, credentials, encrypted images or persistent installations.
"""
from pathlib import Path
import sys

from prepare_model import FILES
from hashlib import sha256

WIRING = """
    /* VMApple peripheral on a free virt system-bus range, GIC SPI 11. */
    {
        SysBusDevice *device = SYS_BUS_DEVICE(qdev_new("apple-aes"));
        sysbus_mmio_map(device, 0, 0x0a100000);
        sysbus_mmio_map(device, 1, 0x0a110000);
        sysbus_connect_irq(device, 0, qdev_get_gpio_in(vms->gic, 11));
        sysbus_realize_and_unref(device, &error_fatal);
    }
"""


def prepare(src):
    for name, digest in FILES.items():
        p = src/name
        if p.is_symlink() or not p.resolve().is_relative_to(src.resolve()) or \
                sha256(p.read_bytes()).hexdigest() != digest:
            raise ValueError('expected a new QEMU 11.1.4 source tree')
    machine = src/'hw/arm/virt.c'
    code = machine.read_text()
    marker = '    create_rtc(vms);\n'
    if code.count(marker) != 1:
        raise ValueError('unexpected virt board')
    machine.write_text(code.replace(marker, marker+WIRING))
    config = src/'configs/devices/aarch64-softmmu/default.mak'
    config.write_text(''.join('CONFIG_'+feature+'=y\n' for feature in (
        'ARM_VIRT','GENERIC_LOADER','VMAPPLE_AES','USB_XHCI_NEC',
        'USB_HID','USB_STORAGE_CLASSIC')))


if __name__ == '__main__':
    prepare(Path(sys.argv[1]))
