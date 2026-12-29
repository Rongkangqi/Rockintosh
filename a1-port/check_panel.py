"""Cross-check APFS root waits, synthetic USB input, and A1 Mali presentations."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

import check_hidpath as hid
import check_local
import check_mali
import check_sched
import gpu_args
from handoff import check
import panel_args

BASE=Path(__file__).resolve().parent
MODES=('normal','early','ready')
READY='root mounted, USB HID opened=2, monitor connected'
EARLY='root mounted, monitor connected'
ENDPOINTS=[[1,1],[2,1]]
DISPATCH='key=2 pointer=3 driver=5 service=5 finished=1'


def manifest(name):
    rows=(BASE/name).read_text(encoding='ascii').splitlines()
    pairs=[line.split('  ') for line in rows]
    check(all(len(p)==2 and re.fullmatch(r'[0-9a-f]{64}',p[0]) for p in pairs),'manifest syntax')
    files={k:v for v,k in pairs}
    check(len(files)==len(rows),'duplicate in manifest')
    return files


def arguments(mode):
    if mode=='normal':
        return gpu_args.BASE+'  volume/msi.args'
    return sha256(panel_args.profile()).hexdigest()+'  panel-test.args'


def viewer(mode):
    name='usb-panel.elf' if mode=='ready' else 'gpu.elf'
    return manifest('panel-test.sha')[name]+'  ./'+name


def collect_one(p,mode):
    def read(name):
        return (p/name).read_text(encoding='ascii')
    check(read('panel-mode').strip()==mode and read('view-status').strip()=='0','viewer exit or mode')
    serial=(p/'serial').read_text(errors='replace')
    matches=re.findall(r'matching deferred by IOUSBHostHIDDevice|deferred rematching count \d+|'
                       r'disk1s1 mount-complete volume ramdisk|open by IOHIDEventDriver:',serial)
    check(len(re.findall(r'IOUSBHostHIDDevice[^\n]*open by IOHIDEventDriver:',serial))==
          matches.count('open by IOHIDEventDriver:'),'unexpected open')
    t=read('api.hid')
    calls=hid.API.findall(t)
    check(t.count('A1HID init api=7 points=20')==1 and
          re.findall(r'^A1HID done count=(\d+)$',t,re.M)==[str(len(calls))] and
          t.count('A1HID ')==len(calls)+2 and 'scsi_disk_dma_command_WRITE' not in t,'HID trace coverage')
    def two(pattern):
        return [[int(a),int(b)] for a,b in re.findall(pattern,t,re.M)]
    slot=two(r'^usb_xhci_slot_address slotid (\d+), port (\d+)$')
    ep=two(r'^usb_xhci_ep_enable slotid (\d+), epid (\d+)$')
    actions=[s.strip() for s in t.splitlines() if s.startswith('input_event_')]
    check(actions.count('input_event_sync')==5,'sync markers')
    last=t.rindex('input_event_sync')
    first=next((int(x) for x,k in calls if k=='interrupt'),None)
    after=next(hid.API.finditer(t,last),None)
    return dict(system=check_sched.collect_one(p,'apfs'),matches=matches,
                args=read('args.sha').strip(),
                viewer=read('viewer.sha').strip() if (p/'viewer.sha').exists() else None,
                display=read('panel').splitlines(),trace_sha=hid.digest(p/'api.hid'),
                slot=slot,ep=sorted(ep),actions=actions,clock_reads=t.count('pl031_read addr '),
                counts=dict(Counter(k for x,k in calls)),first_interrupt=first,
                after_sync=int(after[1]) if after else None,
                delivery=hid.summarize_trace(t,'window',expected_ports='23') if mode=='ready' else None)


def validate_mode(r,mode,*,network=False):
    check(set(r)==set(('system matches args viewer display trace_sha slot ep actions clock_reads '
                       'counts first_interrupt after_sync delivery').split()),'panel fields')
    normal=mode=='normal'
    ready=mode=='ready'
    check(set(r['system'])=={'stats','wait','irq','boot','entries','counters'},'observer fields')
    check_sched.verify_boot(r['system'],'apfs',allow_irq_during_wait=True,
                            min_followup_ms=55000 if network else 60000)
    check(r['args']==arguments(mode) and (r['viewer']==viewer(mode) or
          (mode=='early' and r['viewer'] is None)),'argument or executable record')
    expected=['matching deferred by IOUSBHostHIDDevice']*2
    if not normal: expected.append('deferred rematching count 2')
    expected.append('disk1s1 mount-complete volume ramdisk')
    if not normal: expected.extend(['open by IOHIDEventDriver:']*2)
    check(r['matches']==expected,'guest matching order')
    lines=r['display']
    figures=check_mali.panel_figures(lines,480,800,121)
    check(re.fullmatch(r'output=DSI-1 size=480x800 guest=480x800 area=0,0,480,800 mode=scripted seat_touch=[01]',
                       lines[0]) and re.fullmatch(r'displayed=DSI-1 refresh_ns=16\d{6} flags=\d+ matched=1',lines[4])
          and lines[5]==(READY if ready else EARLY) and
          lines[8]=='keyboard mode=scripted acknowledged=2 active=0','monitor gate or presentation')
    check(re.fullmatch('[0-9a-f]{64}',r['trace_sha']) and r['clock_reads']==3,'trace identity or clock')
    check(r['slot']==[[1,2],[2,3]] and r['ep']==(ENDPOINTS if normal else [[1,1],[1,3],[2,1],[2,3]]),
          'xHCI ports or endpoint enable')
    check(r['actions']==sum((hid.expect('window',i) for i in range(5)),[]),'injected commands')
    c=r['counts']
    first,after=r['first_interrupt'],r['after_sync']
    d=r['delivery']
    check(ready==(d is not None),'delivery evidence')
    if normal:
        check(not c and first is None and after is None,'baseline HID activity')
    else:
        check(all(type(v)==int and 0<v<65536 for v in c.values()) and sum(c.values())<65536
              and set(k for k in c if k in hid.REPEATED)==hid.REPEATED,'HID method coverage')
        expected=Counter(k for i in range(5) for k in hid.branches('window',i)) if ready else {}
        check({k:v for k,v in c.items() if k not in hid.REPEATED}==expected,'dispatch totals')
        check(type(first)==type(after)==int and 0<min(first,after)<=max(first,after)<r['system']['stats']['end_ms'],
              'HID timing')
        if ready:
            check(set(d)=={'methods','clock_reads','slots','events'} and
                  d['slots']=={'2':1,'3':2} and d['clock_reads']==3 and d['methods']==sum(c.values()),
                  'delivery coverage')
            hid.validate_events(d,'window')
            times=[e['calls'][-1][0] for e in d['events']]
            check(first<=times[0]<after<=times[-1]<r['system']['stats']['end_ms'],'dispatch window')
        else:
            check(after<first,'early input control')
    return figures


def validate(rows):
    check(set(rows)==set(MODES) and len({r['trace_sha'] for r in rows.values()})==3,'experiment set')
    return [validate_mode(rows[m],m) for m in MODES]


def validate_local(text):
    rows=text.splitlines()
    check(len(rows)==41 and rows[:3]==check_local.HEADER+['geometry ok'] and
          rows[-2:]==check_local.FOOTER,'USB local run pair')
    common=rows[:2]
    report=[]
    for i,shape in enumerate(((480,800),(1280,720))):
        b=rows[3+i*18:21+i*18]
        check(b[15]==DISPATCH,'local USB service counters')
        report.append(check_mali.figures(b[:15]+b[16:],*shape))
        common.extend(b[:4]+b[7:9]+b[11:15]+b[16:])
    check_local.validate('\n'.join(common+rows[-2:]),second_wide=True,usb=True)
    return report


def collect_local(p):
    check((p/'rc').read_text().strip()=='0' and not (p/'err').read_bytes(),'local runner failed')
    lines=(p/'log').read_text(encoding='ascii').splitlines()
    check(len(lines)==42 and re.fullmatch(r'result=\./local\.[A-Za-z0-9]{6}',lines[3]),'result path')
    del lines[3]
    text='\n'.join(lines)+'\n'
    validate_local(text)
    return text


def collect(root):
    rows={mode:collect_one(root/mode,mode) for mode in MODES}
    validate(rows)
    return rows


def encode(rows):
    return re.sub(r'\[[^\[\]{}]*\]',lambda m: json.dumps(json.loads(m[0])),
                  json.dumps(rows,sort_keys=True,indent=2))+'\n'


def verify(build=None):
    records=validate(json.loads((BASE/'panel.log').read_text(encoding='ascii')))
    local=validate_local((BASE/'panel-local.log').read_text(encoding='ascii'))
    usb='00b806f0cfe2e931be6a444492dfc9b7003e2a269a537825c312a7fa0cffbbde'
    common={'usb-panel.elf':usb,'panel-test.args':sha256(panel_args.profile()).hexdigest()}
    check(manifest('usb-panel.sha')==common|{'usb-wide.args':sha256(panel_args.profile(True)).hexdigest()},
          'eMMC USB inputs')
    check(manifest('panel-test.sha')==common|{'gpu.elf':manifest('gpu.sha')['gpu.elf'],
          'touch/hid.so':manifest('local.sha')['hid.so']},'RAM USB inputs')
    if build and (build/'usb-panel.elf').exists():
        check(hid.digest(build/'usb-panel.elf')==usb,'USB viewer digest')
    print('APFS USB HID dispatch 0/0/5, eMMC portrait and wide 5/5,',
          sum(t['submitted'] for t in records+local),'presented frames across five sessions')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--ram',type=Path)
    p.add_argument('--local',type=Path)
    p.add_argument('--build',type=Path)
    a=p.parse_args()
    if a.ram:
        print(encode(collect(a.ram)),end='')
    elif a.local:
        print(collect_local(a.local),end='')
    else:
        verify(a.build)
