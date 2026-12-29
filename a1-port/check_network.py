"""Check isolated RX, HID and startup observations on the same APFS guest."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import struct

import check_volume as cv
import net_points
from check_devices import ordered
from handoff import check

BASE=Path(__file__).resolve().parent
INPUT='32094b40d9559af33f78990099960d3958917a3e6f84895cc89f1d01ec5458e0'
TRIALS={'quiet':('quiet','none'),'three':('three','none'),'cycle':('cycle','none'),
        'diag':('cycle','diag'),'usb':('three','usb'),'mouse':('three','mouse'),
        'tablet':('three','tablet'),'display':('three','tablet')}
COUNTS={'quiet':0,'three':3,'cycle':288}
SIZES=(60,94,142)
LABELS=set(net_points.KERNEL.values())|set(net_points.NETWORK.values())
API={'ctrl_start':1,'stack_start':1,'ctrl_attach':1,'iface_init':1,'link':1,'published':1,
     'if_flags':5,'if_allocate_ext':3,'if_attach':3,'root_search':1}
IDS=['ready','down','up','press','move','release']


def receive(data,peer,trace):
    lines=peer.splitlines()
    check(lines and lines[0]=='connected=unix','local transport')
    sent=len(lines)-1
    check(sent in COUNTS.values() and lines[1:]==['sent='+str(SIZES[i%3]) for i in range(sent)],
          'peer writes')
    check(data[:24]==bytes.fromhex('d4c3b2a10200040000000000000000000000010001000000'),'capture format')
    off=24
    seen=[]
    while off<len(data):
        n=SIZES[len(seen)%3]
        check(off+16+n<=len(data) and struct.unpack_from('<II',data,off+8)==(n,n),'packet lengths')
        off+=16
        expected=bytes.fromhex('02357600000102357600000288b5')+bytes(
            (i+31*(len(seen)+1))&255 for i in range(14,n))
        check(data[off:off+n]==expected,'unrecognized packet or sequence')
        seen.append(n)
        off+=n
    lengths=[]
    steps=[]
    for line in trace.splitlines():
        if not line.startswith('virtqueue_'): continue
        steps.append(line)
        if line.startswith('virtqueue_flush '):
            if len(steps)==3 and steps[0]=='virtqueue_pop vq <ptr> elem <ptr> in_num 2 out_num 0':
                m=re.fullmatch(r'virtqueue_fill vq <ptr> elem <ptr> len (72|106|154) idx 0',steps[1])
                if m:
                    check(line=='virtqueue_flush vq <ptr> count 1','RX flush')
                    lengths.append(int(m[1]))
            steps=[]
    check(not steps and len(lengths)==len(re.findall(r'^virtqueue_fill .* len (?:72|106|154) ',trace,re.M)),
          'incomplete RX transaction')
    check(sent>=len(seen)>=len(lengths) and lengths==[n+12 for n in seen[:len(lengths)]],
          'queue length and capture correlation')
    return sent,len(seen),lengths


def network(api,*,paired=True,capped=False):
    markers=['A1NET begin 42 7','A1NET done ']
    if paired:
        markers.insert(1,'A1API init api=7 x0=1 points=19')
    ordered(api,markers)
    check(api.count('A1NET begin ')==api.count('A1NET done ')==1,'observer lifecycle')
    entries=re.findall(r'^A1NET count (\w+) (\d+) (\d+) (\d+)$',api,re.M)
    check(len(entries)==len(LABELS) and set(a for a,*_ in entries)==LABELS,'missing or duplicate counters')
    result={}
    for name,n,first,last in entries:
        hits=[(int(i),int(t)) for i,t in re.findall(r'^A1NET hit '+name+r' (\d+) (\d+)$',api,re.M)]
        expected=min(12,int(n)) if capped else int(n)
        check(expected==len(hits) and [i for i,_ in hits]==list(range(1,len(hits)+1)),'hit count')
        if capped and int(n)>12:  # net_trace.c logs only the first twelve calls individually.
            check(int(first)==hits[0][1] and int(last)>=hits[-1][1],'capped timing')
        else:
            check((int(first),int(last))==((hits[0][1],hits[-1][1]) if hits else (0,0)),'hit timing')
        if n!='0':
            result[name]=[int(t) for i,t in hits]
    check(api.count('A1NET hit ')==sum(map(len,result.values())),'unknown entry')
    completion=int(re.search(r'^A1NET done (\d+)$',api,re.M)[1])
    return result,completion


def services(api):
    # Passive records from the previous startup observer. Never enable an identity model.
    ready={}
    waits={}
    for line in api.splitlines():
        if not line.startswith('A1PAIR '): continue
        _,ms,num,name,action,kind=line.split()
        check(name in ('IORTC','IODTNVRAM','AppleUSBHostResources','IOAESAccelerator'),'service')
        if action=='returned':
            check(num in waits and name==waits[num][0] and kind=='object','paired result')
            del waits[num]
            ready[name]=ready.get(name,0)+1
        else:
            check(num not in waits and action in ('wait_match','wait_service'),'pair key')
            waits[num]=(name,action,kind,int(ms))
    check(all(row[:3]==('IOAESAccelerator','wait_match','unbounded') for row in waits.values()),
          'unexpected open pair')
    marker=re.findall(r'^A1API (\d+) service(?:_ptr)? AppleAPFSContainer$',api,re.M)
    check(len(marker)==1 and re.search(r'^A1API done records=\d+$',api,re.M),'startup markers')
    return dict(ready=ready,container_ms=int(marker[0]),wait_ms=sorted(x[3] for x in waits.values()))


def synthetic_commands(endpoint):
    abs_mode=endpoint!='mouse'
    axis='abs' if abs_mode else 'rel'
    x,y,a,b=('0x2000','0x2400','0x6000','0x5800') if abs_mode else ('32','36','96','88')
    sync='input_event_sync'
    button='input_event_btn con -1, button left, down '
    key='input_event_key_qcode con -1, key qcode shift, down '
    pos='input_event_'+axis+' con -1, axis '
    return [key+'1',sync,key+'0',sync,pos+'x, value '+x,pos+'y, value '+y,button+'1',sync,
            pos+'x, value '+a,pos+'y, value '+b,sync,button+'0',sync]


def controls(folder,endpoint,api,trace):
    if endpoint=='none':
        check('A1HID ' not in api,'unexpected input observer')
        return None
    reports=[int(t) for t in re.findall(r'^A1HID (\d+) report$',api,re.M)]
    check(api.count('A1HID ')==len(reports)+2 and 'A1HID init api=7 points=20\n' in api and
          ('A1HID done count='+str(len(reports))+'\n') in api,'HID event type or termination')
    qmp=[json.loads(x) for x in (folder/'qmp').read_text().splitlines()]
    check(all('error' not in r for r in qmp),'input command failed')
    acks=[r['id'] for r in qmp if r.get('return')=={}]
    commands=[s.strip() for s in trace.splitlines() if s.startswith('input_event_')]
    check(commands==([] if endpoint=='diag' else synthetic_commands(endpoint)),'synthetic commands')
    lengths=trace.count('virtqueue_fill vq <ptr> elem <ptr> len 8 idx 0')
    return dict(acks=acks,reports_ms=reports,eight_bytes=lengths,
                backpressure=api.count('A1RX no_buffers\n'),commands=len(commands))

def panel(log):
    first=re.search(r'^mount_seen_s=(\d+)$',log,re.M)
    shown=re.search(r'^displayed=DSI-1 refresh_ns=(\d+) flags=(\d+) matched=1$',log,re.M)
    counts=re.search(r'^submitted=(\d+) presented=(\d+) matched=(\d+) discarded=(\d+) contacts=0 acknowledged=0$',log,re.M)
    check(first and shown and counts and 'output=DSI-1 size=480x800 guest=480x800 area=0,0,480,800 mode=view' in log,
          'DSI feedback')
    return dict(mount_seen_s=int(first[1]),refresh_ns=int(shown[1]),flags=int(shown[2]),
                totals=list(map(int,counts.groups())))


def collect(folder):
    row=cv.collect(folder,peer_parser=receive)
    api=(folder/'pci.api').read_text()
    trace=(folder/'disk.trace').read_text()
    endpoint='none'
    extra=['pci.api','rx']
    if (folder/'endpoint').is_file():
        extra+=['endpoint','qmp']
        endpoint=(folder/'endpoint').read_text().strip()
    output=None
    if (folder/'panel.log').is_file():
        extra.append('panel.log')
        output=panel((folder/'panel.log').read_text())
    hits,duration=network(api)
    sent,captured,sizes=row.pop('rx_lengths')
    row['sha256'].update({name:sha256((folder/name).read_bytes()).hexdigest() for name in extra})
    row.update(endpoint=endpoint,rx=(folder/'rx').read_text().strip(),sent=sent,captured=captured,
               rx_lengths=sizes,api_ms=hits,done_ms=duration,services=services(api),
               controls=controls(folder,endpoint,api,trace),display=output)
    return row


def validate(rows):
    check(set(rows)==set(TRIALS),'trial inventory')
    check(len({row['sha256']['pci.api'] for row in rows.values()})==len(rows),'duplicate trial')
    for name,(rx,endpoint) in TRIALS.items():
        r=rows[name]
        virt=endpoint in ('tablet','mouse')
        with_probe=endpoint!='none'
        check((r['endpoint'],r['rx'])==(endpoint,rx),'profile')
        check(r['runtime']==(INPUT if with_probe else cv.STABLE),'program')
        check(r['mode']=='net-frame' and r['order']=='on' and r['sector']==512 and
              r['disk']==cv.GPT[512] and r['partition'] is None,'disk profile')
        sources=set(cv.FILES)|{'pci','order','local.pcap','peer','pci.api','rx'}
        if with_probe: sources.update(['endpoint','qmp'])
        if name=='display': sources.add('panel.log')
        check(set(r['sha256'])==sources and all(re.fullmatch(cv.HEX,v) for v in r['sha256'].values()),'digests')
        c=r['counts']
        check(r['rc']==124 and not r['controller_assert'] and 179<=c['elapsed']<=182 and
              c['boot']==11 and c['kernel']>500 and 178000<=r['done_ms']<=182000,'duration or exception counts')
        check(c['user']==c['back']==c['svc']==c['writes']==0,'EL0 or guest writes')
        check(r['root']==[1]*4 and c['reads']==r['virtio_reads']==r['virtio_completed']==65 and
              r['virtio_bytes']==257024 and r['virtio_errors']==r['usb_reads']==r['usb_bytes']==0 and
              r['virtio_sequence']=='cd53360791b99ba1452a5d36f830a44decc60641ca9017abadf3cb98f1479ca4',
              'APFS progress or disk requests')
        check(sorted(r['pci'])==sorted([cv.BARS['apple'],cv.BARS['net']]) and
              r['access']['pci_id']==cv.CONFIG_IDS['net'] and r['access']['mmio_r']>0 and
              r['access']['mmio_w']>0 and r['frame']==['0x80500040'],'PCI endpoints')
        check(sorted(x for x in r['status'] if x)==sorted([1,1,3,11,15,15]*(4 if virt else 2)),
              'DRIVER_OK counts')
        check({label:len(times) for label,times in r['api_ms'].items()}==API,'network API coverage')
        hits=r['api_ms']
        check(max(hits['if_attach'])<min(hits['published']) and
              hits['ctrl_start'][0]<=hits['ctrl_attach'][0]<=hits['iface_init'][0]<=hits['published'][0]<85000,
              'interface timing')
        pairs=r['services']
        check(set(pairs['ready'])=={'AppleUSBHostResources','IORTC','IODTNVRAM'} and
              all(n>0 for n in pairs['ready'].values()) and len(pairs['wait_ms'])==2 and
              0<pairs['wait_ms'][0]<pairs['container_ms']<=pairs['wait_ms'][1]<r['done_ms'],'service sequence')
        n=COUNTS[rx]
        check(r['sent']==n and r['captured']==min(n,10) and
              r['local_bytes']==sum(16+SIZES[i%3] for i in range(min(n,10))) and
              r['rx_lengths']==[12+SIZES[i%3] for i in range(min(n,9))],'capture and RX completions')
        h=r['controls']
        if with_probe:
            check(h['backpressure']==int(endpoint=='diag'),'buffer diagnostic')
            check(h['acks']==([] if endpoint=='diag' else IDS) and
                  h['commands']==(0 if endpoint=='diag' else 13),'input delivery')
            check(h['eight_bytes']==(13 if virt else 0) and len(h['reports_ms'])==(5 if virt else 0),'input reports')
            if virt:
                t=h['reports_ms']
                check(pairs['container_ms']<t[0] and t[-1]<r['done_ms'] and
                      all(abs(a-b)<480 for a,b in zip([v-t[0] for v in t],[0,1000,3000,5000,7000])),
                      'input timing')
        else:
            check(h is None,'unexpected HID probe')
        if name=='display':
            display=r['display']
            a,b,c,d=display['totals']
            check(0<display['mount_seen_s']<125 and 16000000<display['refresh_ns']<17500000 and
                  b==c and b>0 and a==b+d,'panel totals')
        else:
            check(r['display'] is None,'unexpected screen record')

def verify(build=None,inputs=None):
    data=json.loads((BASE/'network.log').read_text())
    validate(data['runs'])
    check(data['points']==sorted(LABELS) and len(LABELS)==42,'observed API inventory')
    if inputs:
        labels=net_points.generate((inputs/'KernelCache.raw').read_bytes())
        check(sha256(labels).hexdigest()=='b9e7fafd2d101153f8a5ba5d29b7f779e933abd2b91f2d56bbff8051ef7cb765',
              'private API labels')
    checks={}
    for file in ('net.sha','endpoint.sha'):
        for line in (BASE/file).read_text().splitlines():
            digest,name=line.split('  ')
            check(re.fullmatch(cv.HEX,digest) and name not in checks,'input hashes')
            checks[name]=digest
    check(set(checks)=={'volume/net.so','rtc/paired.so','volume/net-peer.elf','touch/hid.so','apfs-input.sh'},
          'manifest coverage')
    check(sha256((BASE/'apfs-input.sh').read_bytes()).hexdigest()==checks['apfs-input.sh'],'QMP source')
    if build:
        check(sha256((build/'net-peer.elf').read_bytes()).hexdigest()==checks['volume/net-peer.elf'],
              'isolated peer')
        if (build/'bootview.elf').is_file():
            check(sha256((build/'bootview.elf').read_bytes()).hexdigest()==
                  '0644843ca0334dd7ddaae60e483c082eb926b8fc6f12adcbd1f61a630f3aa955','DSI viewer')
    print('XNU APFS and networking: interface publication, RX limits, 42 counters, VirtIO HID and DSI verified')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--collect',type=Path)
    args=p.parse_args()
    if args.collect:
        rows={name:collect(args.collect/('rx-'+name)) for name in TRIALS}
        validate(rows)
        print(json.dumps(dict(points=sorted(LABELS),runs=rows),indent=2,sort_keys=True))
    else:
        verify()
