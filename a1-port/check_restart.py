"""Check two distinct A1 warm starts and their independently collected GPU pairs."""
import argparse
from pathlib import Path
import re

import check_mali
from handoff import check

BASE = Path(__file__).resolve().parent
MARKERS = ['reboot: Restarting system', 'U-Boot 2017.09', 'Starting kernel',
           'Linux version 6.1.75', 'starting weston', 'A1-ONCE-DISARMED', 'A1-ONCE-PASS']
POST = 'same_board=1 distinct_boot=1 init_restored=1 stage_absent=1 idle=1'
CONTROL = 'same_board=1 distinct_boot=1 init_restored=1 idle=1 weston=1 dsi=1 clean=1 uptime='


def validate(text):
    rows = text.splitlines()
    size = len(MARKERS) + 42
    check(len(rows) == 2 * size + 6, 'require two full board starts and one control')
    check(rows[-6:-1] == MARKERS[:5], 'normal boot control')
    ctrl = re.fullmatch(CONTROL + r'(\d+)', rows[-1])
    check(ctrl and int(ctrl[1]) >= 30, 'check normal boot after at least 30 s')
    results = []
    for pos in (0, size):
        batch = rows[pos:pos+size]
        check(batch[:len(MARKERS)] == MARKERS and batch[-1] == POST, 'serial and post-boot checks')
        m = re.fullmatch(r'init=removed boot=changed entry=(\d+)', batch[len(MARKERS)])
        f = re.fullmatch(r'exit=0 end=(\d+)', batch[-2])
        check(m and f, 'start or finish')
        entry, end = int(m[1]), int(f[1])
        logs = batch[len(MARKERS)+1:-2]
        report = check_mali.validate('\n'.join(logs))
        offsets = [int(logs[n].split('=')[-1]) for n in (4, 21)]
        durations = [int(logs[n].split('=')[-1]) for n in (18, 35)]
        check(0 <= entry < 120 and entry <= offsets[0] < entry + 95 and
              offsets[1] + durations[1] <= end < entry + 500, 'uptime mismatch')
        results.append((entry, offsets, end, report))
    check(rows[len(MARKERS)+1:size-2] != rows[size+len(MARKERS)+1:2*size-2], 'duplicate log')
    return results


def collect(root):
    records = []
    for run in ('first', 'second'):
        path = root/run
        check((path/'rc').read_bytes() == b'0\n' and not (path/'err').read_bytes(), 'failed run')
        for name in ('markers', 'log', 'post'):
            records.extend((path/name).read_text(encoding='ascii').splitlines())
    for name in ('markers', 'post'):
        records.extend((root/'control'/name).read_text(encoding='ascii').splitlines())
    text = '\n'.join(records) + '\n'
    validate(text)
    return text


def verify():
    results = validate((BASE/'restart.log').read_text(encoding='ascii'))
    frames = sum(run['submitted'] for *_, pair in results for run in pair)
    print(f'2 A1 restarts, 4 local XNU boots, {frames} GPU frames, clean Buildroot restart OK')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--collect', type=Path)
    opt = p.parse_args()
    if opt.collect:
        print(collect(opt.collect), end='')
    else:
        verify()
