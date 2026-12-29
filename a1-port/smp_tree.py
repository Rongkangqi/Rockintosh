"""Restore only the matching waiting CPU nodes of a local VMA2 tree."""
from hashlib import sha256
import argparse
from pathlib import Path
import struct

import handoff as h
import volume

PARENT = h.ROOT + '/cpus'
SIZES = {2: 167912, 4: 169312}


def extend(base, original, count):
    h.check(count in SIZES and len(base) == 167212, 'CPU count or base')
    d = h.DeviceTree(base)
    o = h.DeviceTree(original)
    o.resolve_placeholders()
    h.check(d.children[PARENT] == [h.CPU] and d.get(h.CPU, 'state') == b'running\0',
            'single boot CPU')
    for i in range(1, count):
        name = 'cpu' + str(i)
        node = PARENT + '/' + name
        h.check(o.children[PARENT][i] == node and not o.children[node] and
                o.get(node, 'state') == b'waiting\0' and
                o.get(node, 'name') == name.encode() + b'\0', 'waiting secondary')
        for k in ('reg', 'cpu-id'):
            h.check(o.get(node, k) == struct.pack('<I', i), 'Aff0 and cpu-id')
        handle = o.get(node, 'AAPL,phandle')
        h.check(len(handle) == 4 and handle != bytes(4) and
                all(d.get(n, 'AAPL,phandle') != handle for n in d.nodes
                    if 'AAPL,phandle' in d.nodes[n]), 'duplicate phandle')
        d.nodes[node] = dict(o.nodes[node])
        d.children[node] = []
        d.children[PARENT].append(node)
        for k in ('clock-frequency', 'timebase-frequency', 'fixed-frequency'):
            d.put_u64(node, k, 62500000)
        exceptions = {'reg', 'cpu-id', 'name', 'state', 'AAPL,phandle'}
        # This template puts cpu-version only on the primary processor.
        h.check(d.nodes[node].keys() == d.nodes[h.CPU].keys() - {'cpu-version'} and
                all(d.get(node, k) == d.get(h.CPU, k) for k in d.nodes[node] if k not in exceptions),
                'inconsistent CPU properties')
    result, offsets = d.serialize_indexed()
    h.check(len(result) == SIZES[count] and offsets[h.ROOT+'/chosen/random-seed'] == (5272, 256),
            'unexpected handoff layout')
    rollback = h.DeviceTree(result)
    rollback.children[PARENT] = [h.CPU]
    h.check(rollback.serialize() == base, 'unexpected peripheral changes')
    return result


def generate(raw):
    base = volume.msi(raw)
    h.check(sha256(base['msi.adt']).hexdigest() ==
            'fc1e9171a6dfe1d7a3df879fd351a3e7a1aa54f26c9050e52aaf20f1b7241eae', 'base digest')
    out = {}
    for count in SIZES:
        tree = extend(base['msi.adt'], raw, count)
        args = volume.args('disk1s1', len(tree))
        ref = bytearray(base['msi.args'])
        struct.pack_into('<I', ref, 0x68, len(tree))
        h.check(args == ref, 'boot policy or layout changed')
        out[f'smp{count}.adt'] = tree
        out[f'smp{count}.args'] = args
    return out


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('tree', type=Path)
    p.add_argument('out', type=Path)
    a = p.parse_args()
    files = generate(a.tree.read_bytes())
    a.out.mkdir(exist_ok=False)
    for name, data in files.items():
        (a.out/name).write_bytes(data)
        print(sha256(data).hexdigest(), name)
