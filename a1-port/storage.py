"""Generate the isolated PCIe probe profile for QEMU virt 7.2, highmem=off."""
import argparse
from hashlib import sha256
from pathlib import Path
import struct
from uuid import UUID
from zlib import crc32

import handoff as h
import pager
import virt_tree

EVENTS = """pci_cfg_write
virtio_set_status
virtio_blk_handle_read
virtio_blk_handle_write
virtio_blk_req_complete
virtio_blk_rw_complete
usb_xhci_reset
usb_xhci_run
usb_xhci_xfer_success
usb_msd_maxlun
usb_msd_cmd_complete
scsi_req_parsed_lba
scsi_disk_dma_command_READ
scsi_disk_dma_command_WRITE
scsi_disk_read_complete
usb_xhci_slot_enable
usb_xhci_slot_address
usb_xhci_slot_configure
usb_xhci_ep_enable
usb_xhci_queue_event
usb_xhci_port_reset
"""

INPUT_EVENTS = EVENTS + """usb_set_addr
usb_set_config
usb_set_interface
usb_desc_config
usb_desc_device
usb_desc_string
input_event_key_qcode
input_event_abs
input_event_sync
usb_xhci_xfer_nak
"""

SECTOR = 512
COUNT = 65536
FIRST, LENGTH = 2048, 61440
DATA = b'DshanPi A1 disposable read-only PCIe probe.\r\n'


def probe(empty_hfs=None):
    """32 MiB GPT disk with a FAT16 probe or an empty, freshly formatted HFS+."""
    buf = bytearray(COUNT * SECTOR)
    struct.pack_into('<B3sB3sII', buf, 446, 0, b'\0\x02\0', 0xee, b'\xff'*3,
                     1, COUNT - 1)
    buf[510:512] = b'\x55\xaa'
    entries = bytearray(128 * 128)
    type_id = ('48465300-0000-11aa-aa11-00306543ecac' if empty_hfs is not None
               else 'ebd0a0a2-b9e5-4433-87c0-68b6b72699c7')
    struct.pack_into('<16s16sQQQ72s', entries, 0, UUID(type_id).bytes_le,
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
    if empty_hfs is not None:
        h.check(len(empty_hfs) == LENGTH*SECTOR, 'HFS+ probe length')
        for pos in (1024, len(empty_hfs)-1024):
            h.check(empty_hfs[pos:pos+4] == b'H+\x00\x04', 'HFS+ signature')
            files, dirs, block, blocks = struct.unpack_from('>4I', empty_hfs, pos+32)
            h.check(files == dirs == 0 and block * blocks == len(empty_hfs),
                    'expected a new empty test volume')
        buf[offset:offset+len(empty_hfs)] = empty_hfs
        return buf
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


def root_args(size):
    args = bytearray(virt_tree.args_for_panel(size))
    command = b'-v serial=3 rd=disk0s1\0'
    args[0x6c:0x6c+len(command)] = command
    return bytes(args)


def input_args(size, wide=False):
    # Single-user boot on the empty HFS+ test disk starts deferred matching.
    args = bytearray(virt_tree.args_for_panel(size))
    if wide:
        base = virt_tree.FRAMEBUFFER
        h.check(0x40300000 <= base and base + 1280*720*4 < h.PA, 'wide framebuffer')
        struct.pack_into('<6Q', args, 0x28, base, 1, 1280*4, 1280, 720, 32)
    command = b'-v -s serial=3 rd=disk0s1\0'
    args[0x6c:0x6c+len(command)] = command
    return bytes(args)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('inputs', type=Path)
    p.add_argument('out', type=Path)
    p.add_argument('--empty-hfs', type=Path, help='30 MiB empty HFS+ probe volume')
    args = p.parse_args()
    pager.Pages(args.inputs)
    tree = make((args.inputs / 'DeviceTree.raw').read_bytes())
    if args.empty_hfs:
        h.check(args.empty_hfs.is_file() and not args.empty_hfs.is_symlink()
                and args.empty_hfs.stat().st_size == LENGTH*SECTOR,
                'expected a 30 MiB regular file')
    disk = probe(args.empty_hfs.read_bytes() if args.empty_hfs else None)
    args.out.mkdir(parents=True, exist_ok=False)
    (args.out / 'pci.adt').write_bytes(tree)
    (args.out / 'pci.args').write_bytes(virt_tree.args_for_panel(len(tree)))
    (args.out / 'hfs.args').write_bytes(root_args(len(tree)))
    (args.out / 'io.args').write_bytes(input_args(len(tree)))
    (args.out / 'wide.args').write_bytes(input_args(len(tree), wide=True))
    (args.out / 'events.ctl').write_bytes(INPUT_EVENTS.encode('ascii'))
    (args.out / 'events').write_bytes(EVENTS.encode('ascii'))
    name = 'empty' if args.empty_hfs else 'probe'
    (args.out / (name+'.img')).write_bytes(disk)
    (args.out / (name+'.sha')).write_bytes((sha256(disk).hexdigest() +
                                           '  '+name+'.img\n').encode('ascii'))
    print('PCI ADT', len(tree), 'bytes')
