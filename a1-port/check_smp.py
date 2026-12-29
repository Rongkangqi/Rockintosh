"""Validate the A1 SMP control and identify where this XNU run stops."""
import argparse
from hashlib import sha256
from pathlib import Path
import re

from handoff import check
import smp_tree

BASE = Path(__file__).resolve().parent
CONTROL = 'A1SMP el1=4 context=3 timer=3 invalid=2 duplicate=3 sgi=6 pass'
BOOT = ['Darwin Kernel Version 27.2.0', 'ApplePSCI - PSCI version 1.1',
        'ApplePSCI - started', 'PCI configuration end']
ROOT = ['BSD root: disk1s1', 'disk1s1 mount-complete volume ramdisk']
ORDER = [('control', 'single'), ('control', 'multi'), ('1', 'single'),
         ('2', 'single'), ('2', 'multi')]


def fields(row, names):
    parts = row.split(' ')
    check(len(parts) == len(names.split()), 'counter length')
    result = {}
    for name, part in zip(names.split(), parts):
        check(re.fullmatch(name+r'=[0-9]+', part), 'counter ' + name)
        result[name] = int(part.split('=')[1])
    return result


def validate(text):
    rows = text.splitlines()

    def take():
        check(rows, 'truncated measurement')
        return rows.pop(0)

    reports = []
    for count, tcg in ORDER:
        check(take() == f'cpus={count} tcg={tcg}' and take() == 'timeout=124',
              'test profile or exit')
        is_control = count == 'control'
        n = 4 if is_control else int(count)
        labels = [CONTROL] if is_control else BOOT + (ROOT if n == 1 else [])
        for label in labels:
            check(take() == label, 'unexpected startup progression')
        totals = fields(take(), 'sec el2 el1 el0 svc reads bytes done errors writes')
        cpu = [fields(take(), 'cpu irq hvc smc') for _ in range(n)]
        check(take() == 'errors=0', 'redistributor access')
        gic = [fields(take(), 'cpu generated pending raised ack eoi spurious fiq') for _ in range(n)]
        check(take() == 'end', 'test boundary')
        deadline = 5 if is_control else 135
        check(deadline <= totals['sec'] <= deadline+2, 'measurement duration')
        check(all(totals[k] == 0 for k in ('el0','svc','errors','writes')), 'EL0 or storage change')
        disk = (65,257024,65) if n == 1 else (0,0,0)
        check(tuple(totals[k] for k in ('reads','bytes','done')) == disk, 'read completions')
        for i, (core, intr) in enumerate(zip(cpu, gic)):
            check(core['cpu'] == intr['cpu'] == i, 'CPU identity')
            check(intr['eoi'] == intr['ack'], 'unpaired interrupt')
        if is_control:
            check((totals['el2'], totals['el1']) == (12,6), 'control returns')
            for i, (core, intr) in enumerate(zip(cpu, gic)):
                signals = 3 if i == 0 else 1
                check((core['hvc'], core['smc']) == ((8,3) if i == 0 else (0,0)), 'power calls')
                check(core['irq'] == signals and
                      all(intr[k] == signals for k in ('generated','pending','ack','eoi')),
                      'SGI round trip')
                check(not (intr['raised'] or intr['spurious'] or intr['fiq']), 'extra interrupt')
        else:
            check(totals['el1'] > 0 and totals['el2'] == n + sum(c['hvc'] for c in cpu),
                  'EL1 returns or CPU starts')
            check(cpu[0]['smc'] == n and cpu[0]['hvc'] >= 10 and gic[0]['ack'] > 0 and
                  gic[0]['fiq'] > 0, 'primary processor')
            if n == 2:
                check(cpu[1]['hvc'] > 0 and cpu[1]['smc'] == cpu[1]['irq'] == 0,
                      'secondary execution')
                check(gic[1]['raised'] > 0 and gic[1]['ack'] == gic[1]['fiq'] == 0,
                      'secondary interrupt evidence')
        reports.append((totals, cpu, gic))
    check(not rows, 'trailing material')
    return reports


def verify(build=None, inputs=None):
    validate((BASE/'smp.log').read_text(encoding='ascii'))
    hashes = {}
    for line in (BASE/'smp.sha').read_text(encoding='ascii').splitlines():
        digest, path = line.split('  ')
        check(path not in hashes and re.fullmatch('[0-9a-f]{64}', digest), 'manifest')
        hashes[path] = digest
    bins = {'smp2.bin','smp4.bin','smp-test.bin','smp-probe.bin'}
    other = {'volume/input-qemu','volume/msi.adt','volume/msi.args','volume/msi.bin',
             'volume/front-512','volume/back-512','guest/KernelCache.raw',
             'usb-run/libnettle.so.8','usb-run/libfdt.so.1','recovery/restore.img'}
    data = {f'smp{n}.{ext}' for n in smp_tree.SIZES for ext in ('adt','args')}
    check(set(hashes) == other | {'smp/'+name for name in bins | data}, 'SMP inputs')
    common = {s.split('  ')[1]:s.split('  ')[0] for s in (BASE/'local.sha').read_text().splitlines()}
    for path in other:
        if Path(path).name in common:
            check(hashes[path] == common[Path(path).name], 'baseline identity')
    if build:
        for name in bins:
            check(sha256((build/name).read_bytes()).hexdigest() == hashes['smp/'+name], name)
    if inputs:
        files = smp_tree.generate((inputs/'DeviceTree.raw').read_bytes())
        for name, content in files.items():
            check(sha256(content).hexdigest() == hashes['smp/'+name], name)
    print('A1 SMP: 4-core control, 6 SGIs per run. XNU: 1 CPU mounts, 2 CPUs stop before disk reads.')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--build', type=Path)
    p.add_argument('--inputs', type=Path)
    p.add_argument('--collect', type=Path)
    args = p.parse_args()
    if args.collect:
        raw = args.collect.read_text(encoding='ascii')
        validate(raw)
        print(raw, end='')
    else:
        verify(args.build, args.inputs)
