"""Generate the isolated PCIe probe profile for QEMU virt 7.2, highmem=off."""
import argparse
from pathlib import Path
import struct
from uuid import UUID
from zlib import crc32

import handoff as h
import pager
import virt_tree

EVENTS = """pci_cfg_read
pci_cfg_write
virtio_set_status
virtio_blk_handle_read
virtio_blk_handle_write
virtio_blk_req_complete
virtio_blk_rw_complete
"""

SECTOR = 512
COUNT = 65536
FIRST, LENGTH = 2048, 61440
DATA = b'DshanPi A1 disposable read-only PCIe probe.\r\n'


def probe():
    """32 MiB GPT disk. One 30 MiB FAT16 data partition and no boot files."""
    buf = bytearray(COUNT * SECTOR)
    struct.pack_into('<B3sB3sII', buf, 446, 0, b'\0\x02\0', 0xee, b'\xff'*3,
                     1, COUNT - 1)
    buf[510:512] = b'\x55\xaa'
    entries = bytearray(128 * 128)
    struct.pack_into('<16s16sQQQ72s', entries, 0,
                     UUID('ebd0a0a2-b9e5-4433-87c0-68b6b72699c7').bytes_le,
                     UUID('237f6680-f2e6-4355-b020-ec5c74a13576').bytes_le,
                     FIRST, FIRST+LENGTH-1, 0, 'A1PROBE'.encode('utf-16le'))
    last = COUNT - 1
    for current, other, table in [(1, last, 2), (last, 1, last-32)]:
        header = bytearray(struct.pack(
            '<8sIIIIQQQQ16sQIII', b'EFI PART', 0x10000, 92, 0, 0,
            current, other, 34, last-33,
            UUID('148c4133-36ba-42a4-8962-d416fe40a357').bytes_le,
            table, 128, 128, crc32(entries)))
        struct.pack_into('<I', header, 16, crc32(header))
        buf[current*SECTOR:current*SECTOR+92] = header
        buf[table*SECTOR:(table+32)*SECTOR] = entries
    offset = FIRST * SECTOR
    struct.pack_into('<3s8sHBHBHHBHHHII3BI11s8s', buf, offset,
                     b'\xeb\x3c\x90', b'A1PROBE ', SECTOR, 2, 1, 2, 512, LENGTH,
                     0xf8, 120, 63, 255, FIRST, 0, 0x80, 0, 0x29, 0x3576a101,
                     b'A1PROBE    ', b'FAT16   ')
    buf[offset+510:offset+512] = b'\x55\xaa'
    for fat in (1, 121):
        struct.pack_into('<3H', buf, offset+fat*SECTOR, 0xfff8, 0xffff, 0xffff)
    root = offset + 241*SECTOR
    for pos, name, attr, cluster, size in (
            (0, b'A1PROBE    ', 8, 0, 0), (32, b'A1PROBE TXT', 0x21, 2, len(DATA))):
        struct.pack_into('<11sB12xHHI', buf, root+pos, name, attr, 0x5821, cluster, size)
    start = root + 32*SECTOR
    buf[start:start+len(DATA)] = DATA
    h.check(len(buf) == COUNT*SECTOR, 'disk size')
    return buf


def make(raw):
    dt = h.DeviceTree(virt_tree.make(raw))
    original = h.DeviceTree(raw)
    pci = h.BUS + '/pcie'
    gic = h.BUS + '/gic'
    h.check(not original.children[pci] and pci not in dt.nodes, 'PCI subtree')
    dt.children[h.BUS].append(pci)
    dt.children[pci] = []
    dt.nodes[pci] = original.nodes[pci].copy()
    # virt maps an ITS, not a V2M MSI frame. Use INTx for the probe.
    del dt.nodes[pci]['msi-frame-index']
    dt.set(h.BUS, 'ranges', struct.pack('<3Q', 0, 0x08000000, 0x38000000))
    dt.set(pci, 'reg', struct.pack('<2Q', 0x37000000, 0x01000000))
    dt.set(pci, 'ranges', struct.pack('<IQQQ', 0x02000000, 0x10000000,
                                      0x08000000, 0x2eff0000))
    dt.set(pci, 'bus-range', struct.pack('<2I', 0, 15))
    dt.set_u32(pci, 'interrupt-base', 32 + 3)
    h.check(dt.get(pci, 'device-interrupt-parent') == dt.get(gic, 'AAPL,phandle'),
            'GIC reference')
    out = dt.serialize()
    h.check(len(out) == 166976 and h.DeviceTree(out).serialize() == out, 'PCI ADT')
    h.check(out[5236:5268] == b'random-seed'.ljust(32, b'\0') and
            out[5268:5528] == struct.pack('<I', 256) + bytes(256), 'entropy slot')
    return out


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('inputs', type=Path)
    p.add_argument('out', type=Path)
    args = p.parse_args()
    pager.Pages(args.inputs)
    tree = make((args.inputs / 'DeviceTree.raw').read_bytes())
    args.out.mkdir(parents=True, exist_ok=False)
    (args.out / 'pci.adt').write_bytes(tree)
    (args.out / 'pci.args').write_bytes(virt_tree.args_for_panel(len(tree)))
    (args.out / 'events').write_bytes(EVENTS.encode('ascii'))
    (args.out / 'probe.img').write_bytes(probe())
    print('PCI ADT', len(tree), 'bytes')
