"""Prepare an isolated md0 boot for the original VMA2 26B131 restore ramdisk."""
import argparse
import hashlib
from pathlib import Path
import struct

import handoff as h
import pager
import storage
import virt_tree

SIZE = 0x16400000
BASE = h.FIRST_FREE
LIMIT = BASE + SIZE
RAM = 0x60000000
RD_SHA384 = ('ad3618a9864d6370dd3beaba6ae93d2aba55a0fee3c362dd346e253407ae2e68'
             '5f33c368988663b59c5858af4ebff238')
IMG_SHA256 = '884bddbca14204ffdae145af2628dafdeb727f825c1e08baca1fba3e1e89c5cf'


def payload(path):
    h.check(path.is_file() and path.stat().st_size == SIZE+27, 'restore size')
    data = path.read_bytes()
    h.check(hashlib.sha384(data).hexdigest() == RD_SHA384, 'RestoreRamDisk digest')
    h.check(data[:27] == bytes.fromhex(
        '3084164000151604494d345016047264736b160130048416400000'), 'unexpected wrapper')
    image = memoryview(data)[27:]
    h.check(image[32:36] == b'NXSB' and struct.unpack_from('<IQ', image, 36) ==
            (4096, 91136), 'unexpected APFS container')
    h.check(hashlib.sha256(image).hexdigest() == IMG_SHA256, 'disk digest')
    return image


def prepare(raw):
    h.check(h.BA+4096 <= BASE and LIMIT < h.PA+RAM <= 0xd0000000
            and not (BASE | LIMIT) & 0x3fff, 'ramdisk outside VM')
    dt = h.DeviceTree(storage.make(raw))
    chosen = h.ROOT + '/chosen'
    maps = chosen + '/memory-map'
    slot = 'MemoryMapReserved-0'
    h.check(dt.get(maps, slot) == bytes(16) and 'RAMDisk' not in dt.nodes[maps],
            'no free memory map record')
    del dt.nodes[maps][slot]
    dt.set(maps, 'RAMDisk', struct.pack('<QQ', BASE, SIZE))
    dt.put_u64(chosen, 'dram-size', RAM)
    dt.set(h.ROOT + '/memory', 'reg', struct.pack('<QQ', h.PA, RAM))
    tree, index = dt.serialize_indexed()
    h.check(len(tree) == 166976 and index[chosen+'/random-seed'] == (5272, 256)
            and h.DeviceTree(tree).serialize() == tree, 'firmware ADT layout')
    args = bytearray(virt_tree.args_for_panel(len(tree)))
    struct.pack_into('<QQ', args, 0x18, RAM, LIMIT)
    struct.pack_into('<Q', args, 0x478, RAM)
    command = b'-v serial=3 rd=md0\0'
    args[0x6c:0x6c+len(command)] = command
    return tree, bytes(args)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('inputs', type=Path)
    parser.add_argument('out', type=Path)
    opts = parser.parse_args()
    pager.Pages(opts.inputs)
    tree, args = prepare((opts.inputs/'DeviceTree.raw').read_bytes())
    image = payload(opts.inputs/'RestoreRamDisk')
    opts.out.mkdir(mode=0o700, parents=True, exist_ok=False)
    for name, data in [('md.adt', tree), ('md.args', args), ('restore.img', image)]:
        (opts.out/name).write_bytes(data)
        print(hashlib.sha256(data).hexdigest(), ' recovery/'+name)
