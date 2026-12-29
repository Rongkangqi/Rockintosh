"""Verify USB hotplug through XNU's event service on the A1."""
import argparse
import re
from pathlib import Path

from check_hidpath import STEPS, expect
from check_panel import manifest
from check_smp import fields
from handoff import check

BASE=Path(__file__).resolve().parent
MODES=('cold','late','normal')


def devices(rows, ready):
    """Reset events on unused slots have already been filtered on the board."""
    slots={}
    endpoints=set()
    while rows and rows[0].startswith(('usb_xhci_slot_address ','usb_xhci_ep_enable ')):
        row=rows.pop(0)
        m=re.fullmatch(r'usb_xhci_slot_address slotid ([1-9][0-9]?), port ([23])',row)
        if m:
            slot,port=map(int,m.groups())
            check(slot<=64 and slot not in slots and port not in slots.values(),'slot mapping')
            slots[slot]=port
        else:
            m=re.fullmatch(r'usb_xhci_ep_enable slotid ([1-9][0-9]?), epid ([13])',row)
            check(m,'bad endpoint')
            slot,ep=map(int,m.groups())
            check(slot in slots and (slot,ep) not in endpoints and
                  (ep==1 or (slot,1) in endpoints),'unexpected endpoint')
            endpoints.add((slot,ep))
    check(set(slots.values())=={2,3} and len(endpoints)==(4 if ready else 2),'USB pair')
    return slots


def consume(rows,expected):
    check(rows[:len(expected)]==expected,'expected '+expected[0])
    del rows[:len(expected)]


def events(rows,last):
    for i in range(len(STEPS)):
        consume(rows,expect('tablet',i))
        branch='send_key_full' if i<2 else 'send_absolute'
        for label in [branch,'dispatch_driver','dispatch_service']:
            check(rows,'missing HID sequence')
            m=re.fullmatch(r'A1HID ([0-9]+) '+label,rows.pop(0))
            check(m and int(m[1])>=last,'HID clock or order')
            last=int(m[1])
    return last

def validate(raw,mode):
    check(mode in MODES,'hotplug profile')
    rows=raw.splitlines()
    ready=mode!='normal'
    cold=mode=='cold'
    consume(rows,[f'mode={mode}','ok=caps',f'mounted=1 starts={2 if cold else 0}'])
    if not cold:
        consume(rows,['ok=add-k1','ok=add-t1'])
    if ready:
        for trial in [1,2]:
            if trial==2:
                consume(rows,['ok=gone-k1','ok=gone-t1','detached=2','ok=add-t2','ok=add-k2'])
            consume(rows,[f'round={trial} opens={trial*2}']+[f'ok={trial}-{s}' for s in STEPS])
    else:
        consume(rows,['timeout=1 opens=0'])
    consume(rows,['ok=quit'])
    deferred=2 if cold or not ready else 0
    consume(rows,[f'darwin=1 pages=262144 media=1 property=1 roots=1 mounts=1 panic=0 deferred={deferred} opens={4 if ready else 0}',
                  f'sent={10 if ready else 0} exit=0 inputs=verified','cleanup=removed'])
    slots=devices(rows,ready)
    if ready:
        last=events(rows,0)
        check(sorted(rows[:2])==sorted(f'usb_xhci_slot_disable slotid {s}' for s in slots),
              'must release both assigned slots')
        del rows[:2]
        slots=devices(rows,True)
        events(rows,last)

    consume(rows,['reads=65 bytes=257024 writes=0 rw=65 errors=0'])
    check(len(rows)==2,'trace trailer')
    cpu=fields(rows[0],'boot kernel user back svc')
    check(cpu['boot'] and cpu['kernel'] and not (cpu['user'] or cpu['back'] or cpu['svc']),
          'XNU execution level')
    plugin=fields(rows[1],'init hits end counted unused')
    check(plugin['init']==plugin['end']==1 and plugin['hits']==plugin['counted']<65536 and
          (plugin['hits']>=30 if ready else plugin['hits']==0) and
          plugin['unused']>=64,'HID monitor')
    return 10 if ready else 0


def collect(folder,mode):
    data=''.join((folder/name).read_text(encoding='ascii') for name in ('report','trace'))
    # QEMU's zero-argument sync trace has a single trailing space.
    data=data.replace('input_event_sync \n','input_event_sync\n')
    validate(data,mode)
    return data


def verify():
    expected={}
    for name,keys in [
        ('select.sha','volume/input-qemu guest/KernelCache.raw recovery/restore.img '
         'usb-run/libfdt.so.1 usb-run/libnettle.so.8 select.bin select/match.adt select/match.args'),
        ('volume.sha','volume/front-512 volume/back-512'),('panel-test.sha','touch/hid.so')]:
        values=manifest(name)
        expected.update({k:values[k] for k in keys.split()})
    expected['select/panel.args']=manifest('select-panel.sha')['panel.args']
    check(manifest('hotplug.sha')==expected,'runtime inputs')
    counts=[validate((BASE/f'plug-{m}.log').read_text(encoding='ascii'),m) for m in MODES]
    print('A1 virtual USB hotplug, cold / late / normal dispatches',*counts)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--collect',choices=MODES)
    p.add_argument('--folder',type=Path)
    args=p.parse_args()
    if args.collect and args.folder:
        print(collect(args.folder,args.collect),end='')
    elif args.collect or args.folder:
        p.error('need both mode and folder')
    else:
        verify()
