"""Correlate the A1 USB panel trials and private VirtIO network measurements."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import struct

import check_hidpath as hid
import check_network as net
import check_panel as panel
from check_wire import snapshot
from handoff import check

BASE=Path(__file__).resolve().parent
SOURCES=('api.net','local.pcap','peer','qmp.full')
NET_IDS=[stage+suffix for stage in ('before','after','late') for suffix in ('dev','0','1')]


def exchange(p):
    def rows(name):
        return [json.loads(s) for s in (p/name).read_text().splitlines() if s]
    all_rows=rows('qmp.full')
    event='NETDEV_STREAM_CONNECTED'
    connects=[r['data'] for r in all_rows if r.get('event')==event]
    check(len(connects)==1 and connects[0]['netdev-id']=='a1nic' and
          connects[0]['addr']['type']=='unix' and
          re.fullmatch(r'\./vol\.[A-Za-z0-9]{6}/wire',connects[0]['addr']['path']),'isolated transport')
    check([r for r in all_rows if r.get('id') not in NET_IDS and r.get('event')!=event]==rows('qmp'),
          'disk QMP split')
    check(all_rows[:2]+[r for r in all_rows if r.get('id') in NET_IDS]==rows('qmp.net'),'NIC QMP split')
    order=[r.get('id',r.get('event')) for r in all_rows]
    check(order[order.index('live'):order.index('device')]==
          ['live',event]+NET_IDS[:6]+['STOP','pause','stopped']+NET_IDS[6:],'NIC observation order')
    return snapshot((p/'qmp.net').read_text())


def capture(p,data,peer,trace):
    lines=(p/'capture').read_text(encoding='ascii').splitlines()
    check(len(lines)==3,'capture boundaries')
    states={}
    for name,line in zip(('running','paused','exited'),lines):
        label,size,digest=line.split()
        n=int(size)
        check(label==name and 24<=n<=len(data) and sha256(data[:n]).hexdigest()==digest,
              'capture prefix changed')
        _,frames,_=net.receive(data[:n],peer,trace)
        states[name]=[n,frames,digest]
    check(states['exited'][0]==len(data),'capture changed after exit')
    times=[]
    off=24
    while off<len(data):
        sec,usec,size,_=struct.unpack_from('<IIII',data,off)
        check(usec<1_000_000,'packet timestamp')
        off+=16+size
        times.append(sec*1_000_000+usec)
    check(len(times)>10 and times==sorted(times) and
          all(75_000<=b-a<=200_000 for a,b in zip(times[:9],times[1:10])) and
          len(set(times[10:]))==1,'capture timing')
    return dict(states=states,last_live_us=times[9]-times[0],tail_us=times[-1]-times[0])


def collect_one(p,mode):
    record=panel.collect_one(p,mode)
    trace=(p/'api.net').read_text(encoding='ascii')
    hits,done=net.network(trace,paired=False)
    raw=(p/'local.pcap').read_bytes()
    peer=(p/'peer').read_text(encoding='ascii')
    sent,captured,lengths=net.receive(raw,peer,trace)
    return dict(panel=record,queues=exchange(p),api_ms=hits,done_ms=done,
                boundaries=capture(p,raw,peer,trace),
                rx=(p/'rx').read_text().strip(),sent=sent,captured=captured,lengths=lengths,
                stalled=trace.count('A1RX no_buffers\n'),sources={k:hid.digest(p/k) for k in SOURCES})


def validate_one(r,mode):
    check(set(r)==set('panel queues api_ms done_ms rx sent captured lengths stalled sources boundaries'.split()),
          'fields')
    check(set(r['sources'])==set(SOURCES) and
          all(re.fullmatch('[0-9a-f]{64}',v) for v in r['sources'].values()),'raw file signatures')
    summary=panel.validate_mode(r['panel'],mode,network=True)
    check(r['panel']['viewer'] is not None,'missing viewer identity')
    hits=r['api_ms']
    check({k:len(v) for k,v in hits.items()}==net.API,'network observer coverage')
    check(all(times==sorted(times) and all(type(v)==int and 0<v<r['done_ms'] for v in times)
              for times in hits.values()),'network hit timing')
    check(max(hits['if_attach'])<min(hits['published']) and
          hits['ctrl_start'][0]<=hits['ctrl_attach'][0]<=hits['iface_init'][0]<=hits['published'][0]<80000,
          'interface timing')
    w=r['panel']['system']
    check(abs(w['stats']['end_ms']-r['done_ms'])<100 and
          abs(w['boot']['search_ms']-hits['root_search'][0])<100,'observer clocks')
    check(r['rx']=='cycle' and (r['sent'],r['captured'],r['stalled'])==(288,288,1)
          and r['lengths']==[72,106,154]*3,'stream or queue completion')
    cap=r['boundaries']
    states=cap['states']
    check(set(cap)=={'states','last_live_us','tail_us'} and
          750_000<=cap['last_live_us']<1_500_000 and 34_000_000<cap['tail_us']<38_000_000,
          'frame capture window')
    check(set(states)=={'running','paused','exited'} and
          states['paused']==states['exited'] and len(states['running'])==3 and
          states['running'][:2]==[1132,10] and re.fullmatch('[0-9a-f]{64}',states['running'][2]) and
          states['exited']==[33048,288,r['sources']['local.pcap']] and
          states['running'][2]!=states['exited'][2],'capture boundaries')
    empty=dict(used=0,shadow=0)
    filled=dict(rx=dict(used=9,shadow=9),tx=empty)
    check(r['queues']==dict(before=dict(rx=empty,tx=empty),after=filled,late=filled),
          'queue progress or transmission')
    return summary


def validate(data):
    check(set(data)=={'normal','ready'},'missing control')
    reports=[validate_one(data[k],k) for k in ('normal','ready')]
    a,b=data['normal'],data['ready']
    check(a['panel']['trace_sha']!=b['panel']['trace_sha'] and
          all(a['sources'][k]!=b['sources'][k] for k in ('api.net','qmp.full','local.pcap')),
          'duplicate observations')
    return reports


def collect(root):
    data={k:collect_one(root/k,k) for k in ('normal','ready')}
    validate(data)
    return data


def verify():
    checks=validate(json.loads((BASE/'panel-rx.log').read_text(encoding='ascii')))
    print('A1 isolated panel+network: both RX rings stopped at 9, no TX,',
          sum(v['submitted'] for v in checks),'frames, 0/5 USB dispatches')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--collect',type=Path)
    a=p.parse_args()
    if a.collect: print(panel.encode(collect(a.collect)),end='')
    else: verify()
