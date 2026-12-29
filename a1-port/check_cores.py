"""Validate fixed-index CPU measurements against independent GIC and timer data."""
import argparse
from hashlib import sha256
from pathlib import Path
import re

from handoff import check
from check_smp import BOOT, ROOT, fields
from core_points import CALLS, generate

BASE = Path(__file__).resolve().parent
TIMER = 'A1TIMER el1=4 cntv=32 cntp=32 fiq=64 sgi=6 early=0 pass'
ORDER = [('timers','single',1), ('timers','single',2), ('timers','multi',2),
         ('1','single',2), ('2','single',2), ('2','multi',2)]
ARCH = 'low high sctlr ttbr1 vbar unmask vctl pctl vcval pcval wfe wfi sev idle resume'.split()
EVENTS = set(ARCH) | set(CALLS)
HEADER = 'fc6d25c3c7899d34fe059820c5e0defd7f4e25a3ac6105bb4890e60a71c206f9'
PROBE = '0b19dc365e51bd3e46801b6c1dae882ef679e34089251ae3c3b2b315885bfd28'


def validate(text):
    lines = iter(text.splitlines())

    def take():
        line = next(lines, None)
        check(line is not None, 'truncated record')
        return line

    result = []
    for number, mode, index in ORDER:
        control = number == 'timers'
        n = 4 if control else int(number)
        stop = 5 if control else 135
        labels = [TIMER] if control else BOOT + (ROOT if n == 1 else [])
        for expected in [f'cpus={number} tcg={mode}', f'index={index}', 'timeout=124'] + labels:
            check(take() == expected, 'runtime order or boot labels')
        totals = fields(take(), 'sec el2 el1 el0 svc reads bytes done errors writes')
        check(stop <= totals['sec'] <= stop+2 and
              not any(totals[k] for k in ('el0','svc','errors','writes')), 'duration, EL0, storage')
        check(tuple(totals[k] for k in ('reads','bytes','done')) ==
              ((65,257024,65) if n == 1 else (0,0,0)), 'storage progression')
        cpu = [fields(take(),'cpu irq hvc smc') for i in range(n)]
        check(take() == 'errors=0','GIC access')
        gic = [fields(take(),'cpu generated pending raised ack eoi spurious fiq') for i in range(n)]
        stats = []
        times = []
        for i in range(n):
            counts, stamps = {}, {}
            for _ in EVENTS:
                m = re.fullmatch(r'A1CORE ([0-3]) ([a-zA-Z0-9_]+) (\d+) (\d+) (\d+)',take())
                check(m and int(m[1]) == i and m[2] in EVENTS and m[2] not in counts,
                      'invalid CPU event')
                count, first, last = map(int, m.groups()[2:])
                check(first <= last and (count or last == 0), 'event time')
                counts[m[2]] = count
                stamps[m[2]] = (first,last)
            stats.append(counts)
            times.append(stamps)
        end = re.fullmatch(fr'A1CORE end {n} {len(EVENTS)} (\d+)',take())
        check(end and (stop-1)*1000 < int(end[1]) <= (stop+2)*1000 and
              all(t[1] <= int(end[1]) for stamps in times for t in stamps.values()), 'observer duration')
        for i in range(n):
            row = take()
            check(row.startswith('GIC '), 'missing GIC counters')
            local = fields(row[4:], 'cpu rd wr wake enable group pmr ppi27 ppi30 others')
            c, g, s = cpu[i], gic[i], stats[i]
            check(c['cpu'] == g['cpu'] == local['cpu'] == i and
                  local['ppi27'] + local['ppi30'] + local['others'] == g['raised'] and
                  min(local[k] for k in ('rd','wr','wake','enable','group','pmr')) > 0 and
                  g['ack'] == g['eoi'], 'per-CPU GIC setup or delivery')
            if control:
                irq = 3 if i == 0 else 1
                check(c['irq'] == g['generated'] == g['pending'] == irq and not g['spurious']
                      and g['fiq'] == 16 and g['ack'] == 16 + irq and local['ppi27'] ==
                      local['ppi30'] == 8 and not local['others'], 'timer and SGI cross-check')
                check((c['hvc'],c['smc']) == ((8,3) if i == 0 else (0,0)), 'PSCI control')
                # The first run deliberately reproduces the translator index error.
                factor = 1 if index == 2 else (4 if i == 0 else 0)
                check(s['vbar'] == s['unmask'] == factor and s['vcval'] == s['pcval'] == 8*factor
                      and s['vctl'] == s['pctl'] == 16*factor, 'vCPU attribution')
                check(not s['high'] and not any(s[k] for k in CALLS), 'unexpected kernel entry')
            else:
                check(min(s[k] for k in ('low','high','sctlr','ttbr1','vbar','vctl','pctl')) > 0 and
                      times[i]['low'][0] <= times[i]['high'][0] and local['ppi27'] > 0,
                      'low and high virtual execution or timer')
                if i == 0:
                    check(s['ml_processor_register'] == n and s['PE_cpu_machine_init'] > 0 and
                          s['unmask'] > 0 and c['smc'] == n and g['fiq'] > 0, 'primary setup')
                    check((s['IOFindBSDRoot'],s['vfs_init_io_attributes']) ==
                          ((1,1) if n == 1 else (0,0)), 'root selection')
                else:
                    check(c['hvc'] > 0 and not any((c['irq'],g['fiq'],g['ack'],s['unmask'],
                                                    s['PE_cpu_machine_init'],s['IOFindBSDRoot'])),
                          'secondary made further progress')
                    first, last = times[i]['wfe']
                    check(s['wfe'] > 1024 and last - first >= 30000, 'secondary wait interval')
            g.update(local)
        check(totals['el2'] == n + sum(c['hvc'] for c in cpu) and
              (totals['el1']==70 if control else totals['el1']>0), 'exception returns')
        check(take() == 'end', 'group boundary')
        result.append((totals, cpu, gic, stats, times))
    check(next(lines,None) is None,'extra data')
    return result


def verify(build=None,inputs=None):
    records = validate((BASE/'cores.log').read_text(encoding='ascii'))
    reference = {line.split('  ')[1]:line[:64] for line in (BASE/'smp.sha').read_text().splitlines()}
    expected = [reference[name]+'  '+name for name in (
        'smp/smp-test.bin','volume/input-qemu','usb-run/libnettle.so.8','usb-run/libfdt.so.1')]
    check((BASE/'timers.sha').read_text().splitlines()==expected+[PROBE+'  smp/smp-timers.bin'],
          'standalone control manifest')
    if build:
        check(sha256((build/'smp-timers.bin').read_bytes()).hexdigest()==PROBE,'timer probe')
    if inputs:
        check(sha256(generate((inputs/'KernelCache.raw').read_bytes())).hexdigest()==HEADER,
              'local label table')
    print(f'A1 CPU observer: {len(records)} runs, index control and 64 timer FIQs per control verified')


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--build',type=Path)
    p.add_argument('--inputs',type=Path)
    p.add_argument('--collect',type=Path)
    a = p.parse_args()
    if a.collect:
        text = a.collect.read_text(encoding='ascii')
        validate(text)
        print(text,end='')
    else:
        verify(a.build,a.inputs)
