"""Verify a private DshanPi A1 USB ECM trial at the Ethernet, USB and XNU layers."""
import argparse
import json
from pathlib import Path
import re
import struct

import check_arp as arp
from check_hotplug import events
from check_io import XFER
from handoff import check

BASE=Path(__file__).resolve().parent
CONFIG=(0,9,1,0,0)
ALT1=(1,11,1,1,0)
STATUS=bytes.fromhex('a100010001000000')
POINTER=[bytes.fromhex(x) for x in ['010020002400','010060005800','000060005800']]
SHIFT=bytes([2])+bytes(7)
DIRECT=('usb-wire','usb-hid')
INPUT=('usb-hid','usb-single')


def usb(data):
    """Decode QEMU's USB Linux mmapped PCAP. Polls may resubmit an IN transfer."""
    check(data[:24]==struct.pack('<IHHIIII',0xa1b2c3d4,2,4,0,0,4160,220),'USB header')
    pos=24
    last=0
    pending={}
    while pos<len(data):
        check(pos+16<=len(data),'record header')
        sec,usec,n,orig=struct.unpack_from('<4I',data,pos)
        pos+=16
        check(usec<1000000 and 64<=n<=4160 and pos+n<=len(data),'USB extent')
        stamp=sec*1000000+usec
        check(stamp>=last,'nonmonotonic capture')
        last=stamp
        packet=data[pos:pos+n]
        pos+=n
        tag,op,kind,ep=struct.unpack_from('<QBBB',packet)
        status,size,cap=struct.unpack_from('<iII',packet,28)
        check(kind in (1,2,3) and cap==n and orig==size+64 and not status,'transfer status')
        check(n-64==(min(size,256) if kind==3 else size),'unexpected truncation')
        if op==ord('S'):
            check(tag not in pending or (kind in (1,3) and ep&128 and
                  pending[tag]==(kind,ep)),'overlapping USB tag')
            pending[tag]=(kind,ep)
        else:
            check(op==ord('C') and pending.pop(tag,None)==(kind,ep),'USB completion')
        check(not size or ((op==ord('C'))==bool(ep&128)),'wrong data phase')
        yield stamp,op==ord('S'),kind,ep,size,packet[64:],struct.unpack_from('<BBHHH',packet,40)
    check(all(k in (1,3) and ep&128 for k,ep in pending.values()),'incomplete OUT or control')


def transfers(data,frames,mode):
    packets=[f for f,_ in arp.parse(frames)]
    expected=[]
    for f in packets:
        ep=2 if f[6:12]==arp.GUEST else 130
        expected.append((ep,len(f),f[:256]))
        if len(f)==1472:
            expected.append((ep,0,b''))
    payload=[]
    times=[]
    notices=0
    commands=[]
    for t,send,kind,ep,size,value,setup in usb(data):
        if kind==2:
            check(ep in (0,128),'control endpoint')
            if send and ep==0:
                commands.append(setup)
        elif kind==1:
            check(ep==129,'notification endpoint')
            if not send:
                check(value==STATUS,'network connection report')
                notices+=1
        else:
            check(ALT1 in commands and ep in (2,130),'inactive bulk endpoint')
            if send==(ep==2):
                payload.append((ep,size,value))
                if size:
                    times.append(t)
    if mode=='usb-disk':
        check(not commands and not payload and not notices,'deferred USB')
        return payload,times,notices
    check(commands.count(CONFIG)==1 and commands[0]==CONFIG,'USB configuration')
    if packets:
        check(commands[1:2]==[ALT1] and len(commands)>2 and
              all(x[:2]==(33,67) and x[2] in (28,30) and x[3:]==(0,0)
                  for x in commands[2:]),'ECM alternate setting and packet filter')
    else:
        check(commands==[CONFIG],'unexpected data interface')
    check(payload==expected,'USB and Ethernet disagree')
    return payload,times,notices


def xhci(trace,mode,payload,notices):
    ports={}
    enabled={2:[],3:[],4:[]}
    for line in trace.splitlines():
        if line.startswith('usb_xhci_slot_address '):
            m=re.fullmatch(r'usb_xhci_slot_address slotid (\d+), port ([234])',line)
            check(m and 0<int(m[1])<=64 and int(m[1]) not in ports and
                  int(m[2]) not in ports.values(),'xHCI slot')
            ports[int(m[1])]=int(m[2])
        if line.startswith('usb_xhci_ep_enable '):
            m=re.fullmatch(r'usb_xhci_ep_enable slotid (\d+), epid (\d+)',line)
            check(m and int(m[1]) in ports,'xHCI endpoint')
            enabled[ports[int(m[1])]].append(int(m[2]))
    active=mode!='usb-disk'
    control=[1,3] if active else [1]
    check(enabled=={2:control,3:control,4:control+([5,4] if payload else [])},'USB endpoints')
    bulk=[]
    count=0
    # HID and network callbacks can interleave between adjacent controller events.
    records='\n'.join(x for x in trace.splitlines() if x.startswith('usb_xhci_'))
    xfers=XFER.findall(records)
    check(len(xfers)==records.count('usb_xhci_xfer_success'),'unpaired xHCI transfer')
    for length,status,remain,ctrl in xfers:
        slot=int(ctrl,16)>>24
        check(slot in ports,'completion slot')
        if ports[slot]!=4:
            continue
        ep=(int(ctrl,16)>>16)&31
        residual=int(remain,16)&0xffffff
        size=int(length)
        if ep==1:
            continue
        if ep==3:
            check((size,status,residual)==(8,'CC_SHORT_PACKET',8),'ECM connection')
            count+=1
        elif ep==4:
            check(status=='CC_SUCCESS' and residual==0,'bulk OUT')
            bulk.append((2,size))
        else:
            check(ep==5 and status=='CC_SHORT_PACKET' and size+residual==2048,'bulk IN')
            bulk.append((130,size))
    check(count==notices and bool(count)==active,'notification count')
    check(bulk==[(ep,n) for ep,n,_ in payload],'xHCI and USB capture disagree')


def actions(keyboard,tablet,active):
    keys=[]
    moves=[]
    for buf,group in [(keyboard,keys),(tablet,moves)]:
        for t,send,kind,ep,size,value,setup in usb(buf):
            if kind==2:
                continue
            check(kind==1 and ep==129,'unexpected HID transfer')
            if not send:
                group.append((t,value))
    reduced=[]
    for t,report in keys:
        if not reduced or report!=reduced[-1][1]:
            reduced.append((t,report))
    if not active:
        check(all(value==bytes(8) for _,value in keys) and not moves,'unexpected input')
        return []
    check([v for _,v in reduced]==[bytes(8),SHIFT,bytes(8)],'Shift press and release')
    check([v for _,v in moves]==POINTER,'pointer sequence')
    stamps=[t for t,_ in reduced[1:]+moves]
    check(stamps==sorted(stamps),'HID transfer order')
    return stamps


def dispatch(trace,qmp):
    rows=[json.loads(v) for v in qmp.splitlines() if v.strip()]
    check('QMP' in rows[0] and all('error' not in row for row in rows) and
          [v for v in rows if 'id' in v]==[{'id':x,'return':{}} for x in
            ('caps','down','up','press','move','release')],'input commands')
    hits=re.findall(r'^A1HID \d+ \w+$',trace,re.M)
    check('A1HID init api=7 points=20' in trace and
          re.findall(r'^A1HID done count=(\d+)$',trace,re.M)==[str(len(hits))],'HID observer')
    steps=[s.rstrip() for s in trace.splitlines() if s.startswith('input_event_') or
           re.fullmatch(r'A1HID \d+ (send_key_full|send_absolute|dispatch_driver|dispatch_service)',s)]
    end=events(steps,0)
    check(not steps,'extra input')
    return end


def overlap(times,moves):
    # First three frames are ARP. Each subsequent pair is an echo request and reply.
    check(len(times)==643 and len(moves)==5 and times[3]<moves[0] and moves[-1]<times[-1],
          'HID outside network exchange')
    check(list(moves)==sorted(moves) and list(times)==sorted(times),'USB timeline order')
    counts=[sum(t<stamp for t in times[4::2]) for stamp in moves]
    check(0<counts[0]<counts[-1]<320,'no network progress across HID sequence')
    return counts


def collect(folder):
    mode,base=arp.collect(folder,usb=True)
    trace=(folder/'net').read_text()
    serial=(folder/'serial').read_text(errors='replace')
    moves=actions((folder/'kbd.pcap').read_bytes(),(folder/'tablet.pcap').read_bytes(),mode in INPUT)
    payload,times,notices=transfers((folder/'usb.pcap').read_bytes(),(folder/'frames').read_bytes(),mode)
    xhci(trace,mode,payload,notices)
    if mode in INPUT:
        dispatch(trace,(folder/'stdout').read_text())
    else:
        check('A1HID ' not in trace and 'input_event_' not in trace,'unexpected input observer')
    data=dict(guest=base,notices=notices,ecm=serial.count('AppleUSBECMControl::allocateResources: returning 1, INT EP 0x81'),
              opens=serial.count('open by IOHIDEventDriver'),actions=len(moves),
              prior_replies=overlap(times,moves) if mode=='usb-hid' else [],
              bulk_zlp=sum(n==0 for _,n,_ in payload),
              payloads=len(times),truncated=sum(n>len(v) for _,n,v in payload))
    validate(mode,data)
    return mode,data


def validate(mode,row):
    check(mode in arp.USB_MODES,'mode')
    arp.validate(mode,row['guest'])
    n=row['notices']
    active=mode!='usb-disk'
    check(type(n) is int and (1<=n<=10000 if active else n==0),'notification count')
    long=160 if mode in DIRECT else 0
    prior=row['prior_replies']
    if mode=='usb-hid':
        check(len(prior)==5 and all(type(i) is int for i in prior)
              and prior==sorted(prior) and 0<prior[0]<prior[-1]<320,'concurrency evidence')
    else:
        check(prior==[],'unexpected HID timestamps')
    ref=dict(guest=row['guest'],notices=n,ecm=int(active),opens=2 if active else 0,
             actions=5 if mode in INPUT else 0,prior_replies=prior,bulk_zlp=long,
             payloads=(643 if mode in DIRECT else 5 if mode=='usb-echo' else 0),truncated=long)
    check(json.dumps(row,sort_keys=True)==json.dumps(ref,sort_keys=True),'USB summary')


def verify():
    rows=json.loads((BASE/'ecm.log').read_text())
    check(set(rows)==set(arp.USB_MODES),'USB mode coverage')
    for mode,row in rows.items():
        validate(mode,row)
    digests={rows[m]['guest']['link']['responses'] for m in DIRECT}
    check(len(digests)==2,'identical USB reply streams')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--collect',nargs='+',type=Path)
    args=parser.parse_args()
    if args.collect:
        trials=dict(collect(p) for p in args.collect)
        check(len(trials)==len(args.collect),'duplicate USB mode')
        print(json.dumps(trials,sort_keys=True,indent=2))
    else:
        verify()
        print('A1 XNU USB ECM: 2 x 320 direct replies, one concurrent HID sequence, no EL0')
