"""Add optional monotonic conventional PCI capability traversal to QEMU 11.1.4.
Motivation: https://github.com/steelbrain/reims-vgpu/blob/master/docs/qemu.md
The device's capability data, offsets and extended capabilities stay put.
"""
from pathlib import Path
from hashlib import sha256
import sys

SOURCE='affd3c3257c3b77350f7eba692d1fbe2a155d180f5a78b2e500a0c2256f10739'
HEADER='d19e16c0f69b2c4a121fe78a8034ab14c58c10563219e97fc1542c47fadd9cdc'

CODE = """
    if (proxy->flags & (1U << A1_ORDER_BIT)) {
        uint8_t *space = proxy->pci_dev.config;
        bool occupied[256] = { false };
        unsigned int link = PCI_CAPABILITY_LIST;
        unsigned int at = space[link];

        /* Only QEMU-created endpoints, before exposing the bus to the guest. */
        while (at) {
            if (at < 64 || (at & 3) || occupied[at]) {
                error_setg(errp, "Invalid conventional PCI capability list");
                return;
            }
            occupied[at] = true;
            at = space[at + PCI_CAP_LIST_NEXT];
        }
        for (at = 64; at < 256; at += 4) {
            if (occupied[at]) {
                space[link] = at;
                link = at + PCI_CAP_LIST_NEXT;
            }
        }
        space[link] = 0;
    }
"""


def adapt(source, header):
    if sha256(source).hexdigest()!=SOURCE or sha256(header).hexdigest()!=HEADER:
        raise ValueError('expected original QEMU 11.1.4 VirtIO PCI files')
    text=source.decode()
    entry='static void virtio_pci_device_plugged(DeviceState *d, Error **errp)'
    end='\n}\n\nstatic void virtio_pci_device_unplugged(DeviceState *d)'
    props='static const Property virtio_pci_properties[] = {'
    if any(text.count(item)!=1 for item in (entry,end,props)):
        raise ValueError('VirtIO PCI layout')
    text=text.replace(entry,'#define A1_ORDER_BIT 20\n\n'+entry)
    text=text.replace(end,CODE+end)
    text=text.replace(props,props+'\n    DEFINE_PROP_BIT("x-a1-order", VirtIOPCIProxy, flags, A1_ORDER_BIT, false),')
    data = text.encode()
    if sha256(data).hexdigest()!='0685393fdd1bce158907aa3a8c446678d23e55d5791edc547e8e6c6ca5940762':
        raise ValueError('unexpected VirtIO PCI output')
    return data


if __name__=='__main__':
    base=Path(sys.argv[1])
    path=base/'hw/virtio/virtio-pci.c'
    data=adapt(path.read_bytes(),(base/'include/hw/virtio/virtio-pci.h').read_bytes())
    path.write_bytes(data)
    print(sha256(data).hexdigest(),path.name)
