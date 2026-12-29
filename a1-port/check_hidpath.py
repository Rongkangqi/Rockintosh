"""Reduce and verify board-local FTS, xHCI, HID and presentation observations."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from handoff import check
from check_devices import ordered
from hid_map import APIS, generate

BASE = Path(__file__).resolve().parent
NAMES = ('tablet','mouse','window')
STEPS = ['down','up','press','move','release']
COMMON = ['Darwin Kernel Version 27.2.0:', 'RELEASE_ARM64_VMAPPLE',
          'deferred rematching count 2', 'hfs: mounted A1EMPTY']
READ = re.compile(r'usb_xhci_xfer_success \S+: len (\d+)\nusb_xhci_queue_event [^\n]+, '
                  r'ER_TRANSFER, (CC_\w+), p \S+, s (0x\w+), c (0x\w+)')
API = re.compile(r'^A1HID (\d+) (\w+)$',re.M)
REPEATED = {'report','interrupt','relative_handler','digitizer_handler','scroll_handler'}


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def guard(folder,name):
    path = folder/('fts-'+name+'.log')
    raw = path.read_text(encoding='utf8')
    ordered(raw,['before seconds=', 'detached fts=absent',
                 'chip_id read=1 status=ENXIO','chip_id read=2 status=ENXIO',
                 'guard probe=ENXIO input=absent','guard duration=2 fts=absent i2c=0',
                 'restored driver=fts_ts input=fts_ts tainted=0','after seconds='])
    rows = [line for line in raw.splitlines() if line.startswith(
        ('before seconds=','detached ','chip_id ','guard probe=','guard duration=','restored ','after seconds='))]
    if name in ('mouse','tablet'):
        check('guest='+name+' exit=0 disk=unchanged' in raw,'cleanup')
    if name=='window':
        check('Viewer exit 0' in raw,'viewer exit')
    return {'source':digest(path),'lines':rows}


def guard_check(record):
    lines = record['lines']
    check(re.fullmatch('[0-9a-f]{64}',record['source']),'source hash')
    check(len(lines)==8 and lines[1:5]==['detached fts=absent','chip_id read=1 status=ENXIO',
          'chip_id read=2 status=ENXIO','guard probe=ENXIO input=absent'],'initial checks')
    check(re.fullmatch(r'guard duration=2 fts=absent i2c=0 idle_ticks=\d+ dsi=enabled',lines[5]),
          'guard behavior')
    check(lines[6]=='restored driver=fts_ts input=fts_ts tainted=0','driver restoration')
    for name,line in [('before',lines[0]),('after',lines[-1])]:
        m = re.fullmatch(name+r' seconds=(\d+\.\d\d) fts=(\d+) i2c=0 irq_per_sec=(\d+)',line)
        check(m and 1.95<=float(m[1])<=3 and int(m[3])>10000 and
              abs(int(m[2])/float(m[1])-int(m[3]))<=1, 'incorrect IRQ sample')


def expect(name,index):
    if index<2:
        return ['input_event_key_qcode con -1, key qcode shift, down '+str(1-index),'input_event_sync']
    if name=='mouse':
        x,y = [('32','36'),('96','88'),('96','88')][index-2]
        axes = 'rel'
    else:
        axes = 'abs'
        if name=='tablet':
            x,y = [('0x2000','0x2400'),('0x6000','0x5800'),('0x6000','0x5800')][index-2]
        else:
            k=1 if index==2 else 3
            x,y = (hex(((k*n//4)*32767+(n-1)//2)//(n-1)) for n in (480,800))
    rows = [f'input_event_{axes} con -1, axis {a}, value {v}' for a,v in [('x',x),('y',y)]]
    if index==4 and name!='window':
        rows=[]
    if index!=3:
        rows.append('input_event_btn con -1, button left, down '+str(int(index==2)))
    return rows+['input_event_sync']


def branches(name,index):
    prefix = (['send_key_full','new_key_full','new_key'] if index<2 else
              ['send_relative','new_relative_fixed'] if name=='mouse' else
              ['send_absolute','new_absolute'])
    return prefix+['dispatch_driver','dispatch_service']


def summarize_trace(text,name,*,expected_ports='123'):
    check('A1HID init api=7 points=20' in text and 'scsi_disk_dma_command_WRITE' not in text,'trace')
    labels = {v for by_class in APIS.values() for v in by_class.values()}
    methods = API.findall(text)
    count = re.findall(r'^A1HID done count=(\d+)$',text,re.M)
    check(count==[str(len(methods))] and 0<len(methods)<65536,'observer incomplete')
    check(all(label in labels for t,label in methods),'unexpected method')
    check([label for t,label in methods if label not in REPEATED]==
          sum([branches(name,i) for i in range(5)],[]),'extra or missing dispatches')
    ports = re.findall(r'^usb_xhci_slot_address slotid (\d+), port (\d+)$',text,re.M)
    slots = {port:int(slot) for slot,port in ports}
    check(len(ports)==len(expected_ports) and set(slots)==set(expected_ports) and
          sorted(slots.values())==list(range(1,len(expected_ports)+1)),'USB enumeration')
    sync = list(re.finditer(r'^input_event_sync *$',text,re.M))
    check(len(sync)==5,'sync count')
    starts = [text.index('input_event_',0 if i==0 else sync[i-1].end()) for i in range(5)]
    check('input_event_' not in text[sync[-1].end():],'trailing input')
    for port in ('2','3'):
        check(f'usb_xhci_ep_enable slotid {slots[port]}, epid 3' in text[:starts[0]],'HID endpoint')
    events=[]
    for i,(begin,end) in enumerate(zip(starts,starts[1:]+[len(text)])):
        group=text[begin:end]
        source = [x.strip() for x in group.splitlines() if x.startswith('input_event_')]
        check(source==expect(name,i),'unexpected synthetic input')
        where = group.index(' dispatch_service')
        transfers = []
        for x in READ.finditer(group,0,where):
            amount,kind,status,control = x.groups()
            ctl = int(control,16)
            if ctl>>24==slots['2' if i<2 else '3'] and ((ctl>>16)&31)==3:
                transfers.append((x.end(),int(amount),kind,int(status,16)&0xffffff))
        check(transfers,'missing transfer')
        pos,size,kind,residual=transfers[0]
        chain = [[int(m[1]),m[2]] for m in API.finditer(group,pos)
                 if m[2] not in {'relative_handler','digitizer_handler','scroll_handler'}]
        stop = next(j for j,(_,f) in enumerate(chain) if f=='dispatch_service')
        events.append({'name':STEPS[i],'input':source,'slot':slots['2' if i<2 else '3'],
                       'ep':3,'size':size,'status':kind,'residual':residual,'calls':chain[:stop+1]})
    return {'slots':slots,'events':events,'methods':len(methods),'clock_reads':text.count('pl031_read addr ')}


def collect(folder,name):
    path=folder/('hid-'+name)
    window=name=='window'
    trace='vm.log' if window else 'device.trace'
    extra='panel.log' if window else 'commands.qmp'
    files=[trace,'guest.serial',extra,'status']
    result = summarize_trace((path/trace).read_text(),name)
    result['files']={fn:digest(path/fn) for fn in files}
    result['exit']=int((path/'status').read_text())
    serial=(path/'guest.serial').read_text(errors='replace')
    ordered(serial,COMMON)
    check('panic(' not in serial,'guest panic')
    result['matches']={k:serial.count(k) for k in COMMON+['open by IOHIDEventDriver:']}
    if window:
        result['panel']=(path/'panel.log').read_text().splitlines()
    else:
        replies=[json.loads(x) for x in (path/'commands.qmp').read_text().splitlines()]
        check(all('error' not in r for r in replies),'QMP command error')
        result['acks']=[r['id'] for r in replies if r.get('return')=={}]
    return result


def validate(data,name):
    slots=data['slots']
    check(set(slots)==set('123') and sorted(slots.values())==[1,2,3],'slot map')
    check(data['clock_reads']==3 and 20<data['methods']<65536 and data['exit']==0,'run coverage')
    check(len(data['files'])==4 and all(re.fullmatch('[0-9a-f]{64}',h)
                                        for h in data['files'].values()),'hashes')
    check(data['matches']==dict.fromkeys(COMMON,1)|{'open by IOHIDEventDriver:':2},'guest milestones')
    if name=='window':
        panel=data['panel']
        check(len(panel)==5 and panel[0]=='output=DSI-1 size=480x800 guest=480x800 area=0,0,480,800 mode=scripted seat_touch=0',
              'viewer configuration')
        check(re.fullmatch(r'displayed=DSI-1 refresh_ns=[1-9]\d* flags=\d+ matched=1',panel[1])
              and panel[2:4]==['tablet ready','keyboard mode=scripted acknowledged=2 active=0'],
              'focus change')
        m=re.fullmatch(r'submitted=(\d+) presented=(\d+) matched=(\d+) discarded=(\d+) contacts=1 acknowledged=3',panel[4])
        check(m and int(m[1])==int(m[2])+int(m[4]) and int(m[2])==int(m[3])>1,'presentation')
    else:
        check(data['acks']==['ready']+STEPS+['quit'],'QMP acknowledgements')
    validate_events(data,name)


def validate_events(data,name):
    slots=data['slots']
    check(len(data['events'])==5,'event count')
    last=-1
    for i,event in enumerate(data['events']):
        check(event['name']==STEPS[i] and event['input']==expect(name,i),'input sequence')
        check(event['slot']==slots['2' if i<2 else '3'] and event['ep']==3,'USB route')
        expected=((8,'CC_SUCCESS',0) if i<2 else (4,'CC_SUCCESS',0) if name=='mouse' else
                  (6,'CC_SHORT_PACKET',2))
        check((event['size'],event['status'],event['residual'])==expected,'USB transaction')
        seq=event['calls']
        calls=[label for t,label in seq]
        check(len(calls)>2 and calls[:2]==['report','interrupt'] and
              [c for c in calls if c not in ('report','interrupt')]==branches(name,i),'guest HID dispatch')
        for t,label in seq:
            check(type(t)==int and last<=t<190000,'event timing')
            last=t


def verify(build=None,inputs=None,folder=None):
    if folder:
        rows={'guard':{name:guard(folder,name) for name in ('guard',)+NAMES}}
        for name in NAMES:
            rows[name]=collect(folder,name)
    else:
        rows=json.loads((BASE/'input.log').read_text())
    for name in ('guard',)+NAMES:
        guard_check(rows['guard'][name])
    for name in NAMES:
        validate(rows[name],name)
    check(len({rows[n]['files']['guest.serial'] for n in NAMES})==3,'duplicate runs')
    if inputs:
        generate((inputs/'KernelCache.raw').read_bytes())
    if build and (build/'focus.elf').is_file():
        check(digest(build/'focus.elf')=='4ef5e69a6ec9bd0f38480b28362dee95bc2a1266b04c4364cd1b70aa331ab3de','focus executable')
    print('FTS no-ACK guard and recovery, 15 synthetic events through IOHIDEventService. No physical input claimed.')
    return rows


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--reduce',type=Path)
    p.add_argument('--output',type=Path)
    a=p.parse_args()
    if a.reduce and not a.output:
        p.error('choose a new --output path')
    rows=verify(folder=a.reduce)
    if a.reduce:
        with a.output.open('xb') as fp:
            fp.write((json.dumps(rows,indent=2)+'\n').encode('ascii'))
