"""Audit the two offline recovery starts and a third stock boot. No raw guest data in the public report."""
import argparse
import json
import re
from pathlib import Path

from check_cycle import MARKERS, POST, countdown, digest, display
from check_panel import manifest
from handoff import check
from monterey_report import summarize

ROOT = Path(__file__).resolve().parent
PREVIEW = '37effc983c78d1594056a132150ba09b0a08a10a65b0aa4124e41b9fa2872d03'
FILES = {'cycle-control.sh':'monterey-local.sh', 'local-session.sh':'run-monterey.sh',
         'cycle-init.sh':'cycle-init.sh', 'cycle-check.sh':'cycle-check.sh',
         'monterey.sha':'monterey.sha', 'monterey-stage.sh':'monterey-stage.sh'}
PRODUCTS = {'../offline.elf':'offline.elf', 'm12menu.elf':'m12menu.elf'}


def usb_state(raw):
    ports, endpoints = {}, {}
    for line in raw.splitlines():
        if not line.startswith('usb_xhci_'):
            continue
        m = re.fullmatch(r'usb_xhci_slot_disable slotid (\d+)', line)
        if m:
            slot = int(m[1])
            ports.pop(slot, None)
            endpoints.pop(slot, None)
            continue
        m = re.fullmatch(r'usb_xhci_slot_address slotid (\d+), port (\d+)', line)
        if m:
            slot, port = map(int, m.groups())
            ports[slot] = port
            endpoints[slot] = set()
            continue
        m = re.fullmatch(r'usb_xhci_ep_(enable|disable) slotid (\d+), epid (\d+)', line)
        check(m is not None, 'unknown endpoint event')
        slot, ep = int(m[2]), int(m[3])
        if m[1] == 'enable':
            check(slot in ports, 'endpoint before address')
            endpoints[slot].add(ep)
        elif slot in ports:
            endpoints[slot].discard(ep)
    check(len(set(ports.values())) == len(ports), 'duplicate port')
    return sorted([port, sorted(endpoints[s])] for s, port in ports.items())


def guest(data, usb, slot):
    events = data['events']
    need = ['darwin21','hfs','swap','init','restore_running']
    check(events in (need, need + ['tmpfs_request'], need + ['tmpfs_request','usb_stage']),
          'missing process or unexpected fault')
    check(data['mode'] == 'panel' and data['rc'] == 124 and data['root'] == 'md0' and
          data['pages'] == 131072 and data['mount_changes'] in (1, 2), 'recovery root')
    check(data['launchd'] > 0 and data['clock'] > 0 and data['kernel'] > 0 and data['boot'] > 0 and
          data['user'] == data['back'] >= data['svc'] > 0, 'EL0 round trip')
    check(data['rd'] == data['wr'] == data['bytes'] == 0, 'unexpected SCSI')
    check(0 < data['view_after_s'] <= 88 and
          data['submitted'] == data['presented'] == data['matched'] > 0 and
          data['discarded'] == data['contacts'] == data['acknowledged'] == 0, 'DSI')
    check(usb == ([] if slot == 1 else [[2,[1]], [3,[1]]]), 'observed xHCI endpoints')


def validate(raw):
    parts = raw.rstrip('\n').split('\n---\n')
    check(len(parts) == 4, 'fallback, two recovery trials and stock')
    countdown(parts[0].splitlines(), 'fallback')
    report = []
    for slot, route, profile, limit in [(1,'restore','panel-local',150),(2,'selftest','panel-usb',190)]:
        rows = parts[slot].splitlines()
        check(rows[:7] == MARKERS[:5] + [f'A1-CYCLE-DISARMED {slot}', f'A1-CYCLE-PASS {slot}'],
              'console milestones')
        data, usb = json.loads(rows[-2]), json.loads(rows[-1])
        guest(data, usb, slot)
        rows = rows[7:-2]
        meta = re.fullmatch(rf'slot={slot} route={route} entry=(\d+) boot=changed board=same hook=removed', rows[0])
        menu = re.fullmatch(r'menu_at=(\d+)', rows[2])
        check(meta and rows[1] == 'offline ok' and menu, 'local boot')
        entry, start = int(meta[1]), int(menu[1])
        check(0 <= entry < 120 and entry <= start <= entry+95, 'init timing')
        display(rows[3])
        delay = re.fullmatch(r'countdown=12 touched=0 expired=1 elapsed_ms=(\d+)',rows[4])
        check(delay and 12000 <= int(delay[1]) < 13000 and
              rows[5] == f'menu mode={route} shown=12 matched=12 dropped=0 action={slot-1}', 'menu')
        launch = re.fullmatch(rf'launch={profile} at=(\d+)', rows[6])
        check(launch and start+12 <= int(launch[1]) < start+45, 'launch')
        display(rows[7])
        check(rows[8] == 'menu mode=prepare shown=1 matched=1 dropped=0 action=-1', 'progress')
        finish = re.fullmatch(r'recovery=1 at=(\d+)', rows[9])
        check(finish and limit <= int(finish[1])-int(launch[1]) < limit+40, 'test duration')
        def fields(names, sep):
            return ' '.join(f'{key}{sep}{data[key]}' for key in names.split())
        check(rows[10] == f'slots {len(usb)} keyboard 0 tablet 0' and
              rows[11] == fields('boot kernel user back svc clock',' ') and
              rows[12] == fields('rd bytes wr',' '), 'transition and endpoint summaries')
        check(rows[13] == f"user_seen_s={data['view_after_s']}" and
              rows[14] == 'output=DSI-1 size=480x800 guest=480x800 area=0,0,480,800 mode=view seat_touch=1',
              'viewer geometry')
        display(rows[15])
        check(rows[16] == fields('submitted presented matched discarded contacts acknowledged','='),
              'viewer counts')
        check(rows[17] == 'integrity=verified', 'end integrity')
        display(rows[18])
        check(rows[19] == 'menu mode=passed shown=1 matched=1 dropped=0 action=-1', 'status')
        check(rows[20] == ('stage=retained next=2' if slot==1 else 'stage=removed'), 'staging')
        done = re.fullmatch(r'exit=0 end=(\d+)',rows[21])
        check(done and int(finish[1]) < int(done[1]) < int(finish[1])+45, 'end time')
        check(len(rows) == (24 if slot==1 else 23) and rows[-1] == POST+('2' if slot==1 else '0'),
              'same board, distinct boot, clean init and correct hook')
        if slot == 1:
            step = re.fullmatch(r'step=(\d+)',rows[22])
            check(step and int(finish[1]) < int(step[1]) <= int(done[1]), 'guest time floor')
        report.append((data['user'], data['matched'], int(done[1])))
    check(parts[3].splitlines() == MARKERS[:5]+[POST+'0'], 'stock control')
    return report


def collect(root):
    def read(name):
        return (d/name).read_text(encoding='ascii').rstrip('\n')
    d = root/'fallback'
    check(read('err') == '' and read('rc') == '12','fallback files')
    sections = [read('log')]
    for i in (1,2,3):
        d = root/str(i)
        group = [read('markers')]
        if i < 3:
            if i == 1:
                check(digest(d/'launcher.png') == PREVIEW, 'first menu preview')
            check(read('rc') == '0' and not read('err') and not read('trial/view-err'), 'worker')
            check(re.fullmatch(r'\./run\.[A-Za-z0-9]{6}\n\./test\.[A-Za-z0-9]{6}\nstatus=124',
                               read('session')), 'session')
            log = read('log')
            check(read('progress') in log and read('trial/view') in log, 'display records')
            counts = read('trial/counts')
            data = summarize(d/'trial','panel')
            usb = usb_state(counts)
            group.append(log)
        group.append(read('check'))
        if i < 3:
            group.extend(json.dumps(v,separators=(',',':')) for v in (data,usb))
        sections.append('\n'.join(group))
    raw = '\n---\n'.join(sections)+'\n'
    validate(raw)
    return raw


def verify(build=None):
    check(digest(ROOT/'Recovery.png') == PREVIEW, 'menu preview')
    files = manifest('m12local.sha')
    check(set(files) == FILES.keys() | PRODUCTS.keys(), 'staging names')
    for key, name in FILES.items():
        check(digest(ROOT/name) == files[key], 'changed '+name)
    if build:
        for key, name in PRODUCTS.items():
            if (build/name).exists():
                check(digest(build/name) == files[key], 'binary '+name)
    result = validate((ROOT/'monterey-local.log').read_text(encoding='ascii'))
    print('A1 eMMC recovery, EL0 returns, DSI presentations, end seconds',result)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--collect', type=Path)
    parser.add_argument('--build', type=Path)
    args = parser.parse_args()
    if args.collect:
        print(collect(args.collect),end='')
    else:
        verify(args.build)
