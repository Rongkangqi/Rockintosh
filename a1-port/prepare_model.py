# SPDX-License-Identifier: GPL-2.0-or-later
"""Prepare one fresh QEMU 11.1.4 source copy for the isolated A1 device test."""
from pathlib import Path
import argparse
import hashlib

FILES={
    'hw/arm/virt.c':'d6073388bed5bfc2b20f9d8928d0715d524db835a0f5a7f533eb690dda4068a4',
    'hw/vmapple/aes.c':'e66ebd40cde0eef3b98e15deecd46de00aa6043cb0e15af383949e9d82303845',
    'configs/devices/aarch64-softmmu/default.mak':'16c4a9e12081911634685f48eb23a65844c3398e55968ed6d4ec9bd1cb030461',
}

DEVICE = '''
    /* A1 laboratory build, ARM virt only. No host passthrough. */
    if (g_strcmp0(g_getenv("A1_LAB_DEVICE"), "pl031-plus") == 0) {
        SysBusDevice *unit = SYS_BUS_DEVICE(qdev_new("apple-aes"));
        sysbus_mmio_map(unit, 0, 0x0a100000);
        sysbus_mmio_map(unit, 1, 0x0a110000);
        sysbus_connect_irq(unit, 0, qdev_get_gpio_in(vms->gic, 11));
        sysbus_realize_and_unref(unit, &error_fatal);
        fprintf(stderr, "A1MODEL ready spi=11\\n");
    }
'''

# Hardware-bound keys are unavailable in this lab. Stop the VM instead of
# allowing any use of the built-in example identities in the upstream model.
BOUNDARY = '''
        fprintf(stderr, "A1MODEL unavailable hardware identity, stopping\\n");
        exit(86);
'''


def prepare(src):
    files={}
    for name,digest in FILES.items():
        path=src/name
        if path.is_symlink() or not path.resolve().is_relative_to(src.resolve()):
            raise ValueError('unexpected path')
        data=path.read_bytes()
        if hashlib.sha256(data).hexdigest()!=digest:
            raise ValueError('expected pristine QEMU 11.1.4 '+name)
        files[name]=data.decode('utf8')
    for name,anchor,insert in [('hw/arm/virt.c','    create_rtc(vms);\n',DEVICE),
                                ('hw/vmapple/aes.c','    if (key_select) {\n',BOUNDARY)]:
        if files[name].count(anchor)!=1:
            raise ValueError('unexpected source structure')
        files[name]=files[name].replace(anchor,anchor+insert)
    files['configs/devices/aarch64-softmmu/default.mak']=''.join(
        f'CONFIG_{item}=y\n' for item in (
            'ARM_VIRT','GENERIC_LOADER','VMAPPLE_AES','USB_XHCI_NEC','USB_HID','USB_STORAGE_CLASSIC'))
    for name,text in files.items():
        (src/name).write_bytes(text.encode('utf8'))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('src',type=Path)
    prepare(p.parse_args().src)
