"""Check A1 PCI/USB traces. A disk read alone cannot establish a mounted root."""
import argparse
from hashlib import sha256
from pathlib import Path
import re
import struct
from zlib import crc32

from handoff import check
import storage
import virt_tree

BASE = Path(__file__).resolve().parent
FAT_SHA = '3b5eecb461a4110a5ea223b18d27634028fa9b14c0f46f238787c47a60c3b7bc'


def gpt(image):
    check(len(image) == 33554432 and image[450] == 238 and
          image[510:512] == b'\x55\xaa', 'protective MBR')
    tables = []
    for this, other, start in [(1, 65535, 2), (65535, 1, 65503)]:
        header = bytearray(image[this*512:this*512+92])
        check(header[:8] == b'EFI PART', 'GPT signature')
        header_crc, = struct.unpack_from('<I', header, 16)
        header[16:20] = bytes(4)
        check(crc32(header) == header_crc, 'GPT header CRC')
        check(struct.unpack_from('<4Q', header, 24) == (this, other, 34, 65502),
              'GPT bounds')
        check(struct.unpack_from('<QII', header, 72) == (start, 128, 128), 'GPT table')
        table = image[start*512:(start+32)*512]
        check(crc32(table) == struct.unpack_from('<I', header, 88)[0], 'table CRC')
        check(struct.unpack_from('<QQ', table, 32) == (2048, 63487), 'partition bounds')
        tables.append(table)
    check(tables[0] == tables[1], 'inconsistent primary and backup entries')


def completed(trace):
    """Match one outstanding USB Bulk-Only Transport command at a time."""
    check('scsi_disk_dma_command_WRITE' not in trace and
          'virtio_blk_handle_write' not in trace, 'unexpected write request')
    done = []
    op = None
    for line in trace.splitlines():
        if line.startswith('scsi_req_parsed_lba '):
            op = None
            m = re.search(r'tag (\d+) command 40 lba (\d+)$', line)
            if m:
                tag, lba = map(int, m.groups())
                op = 'read'
        elif line.startswith('scsi_disk_dma_command_READ '):
            m = re.fullmatch(r'scsi_disk_dma_command_READ Read \(sector (\d+), count (\d+)\)', line)
            check(op == 'read' and m and int(m[1]) == lba, 'read LBA')
            count = int(m[2])
            check(count > 0 and lba + count <= 65536, 'out of disk')
            op = 'dma'
        elif line.startswith('scsi_disk_read_complete '):
            check(op == 'dma' and line == f'scsi_disk_read_complete Data ready tag={tag:#x} len={count*512}',
                  'read tag or length')
            op = 'ready'
        elif line.startswith('usb_msd_cmd_complete '):
            if op:
                check(op == 'ready' and line == f'usb_msd_cmd_complete status 0, tag {tag:#x}',
                      'USB storage completion')
                done.append((lba, count))
            op = None
    check(done[:3] == [(0, 1), (1, 1), (2, 32)], 'incomplete GPT reads')
    return done


def inspect(serial, trace, hfs=False):
    for mark in ('Darwin Kernel Version 27.2.0:', 'RELEASE_ARM64_VMAPPLE',
                 'PCI configuration end, bridges 1, devices 2', 'apfs_module_start:'):
        check(mark in serial, mark)
    for mark in ('nec-usb-xhci 00:01.0 @0x3c <- 0x24',
                 'nec-usb-xhci 00:01.0 @0x4 <- 0x100006', 'usb_xhci_run',
                 'usb_msd_maxlun 0'):
        check(mark in trace, mark)
    slots = re.findall(r'usb_xhci_slot_address slotid (\d+), port (\d+)', trace)
    check({p for s, p in slots} == {'1', '2', '3'} and len(set(s for s, p in slots)) == 3,
          'USB ports')
    done = completed(trace)
    if hfs:
        root = 'BSD root: disk0s1, major 1, minor 1'
        mounted = 'hfs: mounted A1EMPTY on device b(1, 1)'
        check(root in serial and mounted in serial and serial.index(root) < serial.index(mounted),
              'missing root device or HFS+ mount')
        check((2050, 1) in done and any(2051 <= lba < 63488 for lba, _ in done),
              'no HFS+ partition reads')
    return done


def verify(folder=None, inputs=None):
    image = storage.probe()
    gpt(image)
    check(sha256(image).hexdigest() == FAT_SHA, 'FAT image hash')
    lock = (BASE/'storage.sha').read_text()
    files = {'storage/events': storage.EVENTS.encode('ascii')}
    if folder:
        files['storage/pci.bin'] = (folder/'pci.bin').read_bytes()
    if inputs:
        tree = storage.make((inputs/'DeviceTree.raw').read_bytes())
        files['storage/pci.adt'] = tree
        files['storage/pci.args'] = virt_tree.args_for_panel(len(tree))
        files['storage/hfs.args'] = storage.root_args(len(tree))
        files['guest/KernelCache.raw'] = (inputs/'KernelCache.raw').read_bytes()
    for path, data in files.items():
        check(sha256(data).hexdigest() + '  ' + path in lock.splitlines(), 'hash ' + path)
    log = (BASE/'storage.log').read_text(encoding='utf8')
    check('QEMU emulator version 11.1.4' in log and 'Rockchip RK3576 DshanPi A1 Board' in log,
          'test environment')
    check(FAT_SHA+'  storage/probe.img' in log, 'test disk')
    serial, trace = log.split('[QEMU trace]\n')
    done = inspect(serial, trace)
    print(f'A1 USB: {len(done)} completed READ(10) commands, MBR and GPT verified')
    for name in ('hfs-first.log', 'hfs.log'):
        log = (BASE/name).read_text(encoding='utf8')
        check('54077f0fe90dbc1c81090b95adcc4fa78d67e1443188d20858decd338f1093f2  storage/empty.img' in log,
              'recorded HFS+ disk hash')
        serial, trace = log.split('[QEMU trace]\n')
        done = inspect(serial, trace, True)
        print(f'{name}: {len(done)} reads, disk0s1 selected and empty HFS+ mounted')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trial', type=Path, nargs='?', help='directory created by run-storage.sh')
    parser.add_argument('--hfs', action='store_true', help='require A1EMPTY root mount')
    args = parser.parse_args()
    if args.trial:
        reads = inspect((args.trial/'guest.serial').read_text(encoding='utf8', errors='replace'),
                        (args.trial/'disk.trace').read_text(encoding='utf8', errors='replace'),
                        args.hfs)
        print('Completed READ(10) commands as (LBA, count)', reads)
    else:
        verify()
