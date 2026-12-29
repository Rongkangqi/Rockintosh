"""Compare private A1 guest traffic and Windows digests. Never export packet captures."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import struct

from handoff import check
from loop_echo import SIZES, frame, verify_reply

BASE=Path(__file__).resolve().parent
IMAGES={
    'loop.Image':'1935f090b0a0633efef3057e498eec20b1521d46f71d61de74260fcc0a385054',
    'loop.cpio':'1672266db1f04b6115963825828c90e673804851ebd904863b84e5c0f8794759',
    'loop-peer.elf':'b14f4ddda051bd2db09db1b05d184d19f1115e8ef15039931002dadfb1b2d85f'}
PROFILES={'its':'ITS [mem ', 'v2m':'GICv2m: range[mem '}
COUNT=len(SIZES)
TOTAL=sum(SIZES)
OUTGOING=sha256(b''.join(frame(i) for i in range(1,COUNT+1))).hexdigest()


def capture(buf):
    check(len(buf)>=24 and struct.unpack_from('<IHHIIII',buf)==(0xa1b2c3d4,2,4,0,0,65536,1),
          'pcap header')
    off=24
    req,resp=sha256(),sha256()
    for seq,size in enumerate(SIZES,1):
        for reply in (False,True):
            check(off+16+size<=len(buf),'truncated capture')
            _,usec,cap,full=struct.unpack_from('<IIII',buf,off)
            check(usec<1000000 and cap==full==size,'record size')
            pkt=buf[off+16:off+16+size]
            if reply:
                verify_reply(seq,pkt)
                resp.update(pkt)
            else:
                check(pkt==frame(seq),'unexpected request')
                req.update(pkt)
            off+=16+size
    check(off==len(buf),'trailing traffic')
    return req.hexdigest(),resp.hexdigest()


def queues(text):
    rows=[json.loads(s) for s in text.splitlines() if s]
    check(rows and rows[0]['QMP']['version']['qemu']==dict(major=11,minor=1,micro=4) and
          all('error' not in row for row in rows) and
          [v.get('id',v.get('event')) for v in rows[1:]]==
          ['caps','STOP','stop','disk','device','q0','q1','SHUTDOWN','quit'],'QMP sequence')
    r={row['id']:row['return'] for row in rows if 'id' in row}
    check(not r['disk'] and rows[-2]['data']=={'guest':False,'reason':'host-qmp-quit'},
          'disk or shutdown')
    dev=r['device']
    check(dev['name']=='virtio-net' and dev['device-id']==1 and dev['num-vqs']==3 and
          dev['started'] and not dev['broken'] and
          {x.split(':')[0] for x in dev['status']['statuses']}==
          {'VIRTIO_CONFIG_S_'+k for k in ('ACKNOWLEDGE','DRIVER','FEATURES_OK','DRIVER_OK')},
          'network status')
    result=[]
    for index in (0,1):
        q=r['q'+str(index)]
        check(q['name']=='virtio-net' and q['queue-index']==index and not q['inuse'] and
              q['vring-num']==q['vring-num-default']==256 and
              q['last-avail-idx']==q['used-idx']==q['signalled-used']==COUNT and
              q['signalled-used-valid'],'queue completion')
        result.append([q['vring-num'],q['last-avail-idx'],q['used-idx']])
    return result


def collect_one(p,mode):
    def read(name):
        return (p/name).read_text(encoding='utf-8-sig')
    check(not any((p/f).exists() for f in ['wire','loop.ready','link.addr','link.tmp','cmd']),
          'private files remain')
    check(read('profile').strip()==mode and not read('errors') and
          read('peer').splitlines()==['connected=unix'],'private run')
    serial=read('serial')
    check('Linux version 6.1.75 (a1@sdk)' in serial and 'Machine model: linux,dummy-virt' in serial
          and all((s in serial)==(k==mode) for k,s in PROFILES.items())
          and not re.search('WARNING:|Kernel panic|Call trace:|BUG:',serial),'kernel or interrupt mode')
    guest=[s for s in serial.splitlines() if s.startswith('A1LOOP ')]
    check(len(guest)==3 and guest[0]=='A1LOOP ready=virtio_net rx=0 tx=0' and
          guest[2]==f'A1LOOP rx={COUNT} tx={COUNT} rxbytes={TOTAL} txbytes={TOTAL} errors=0 dropped=0',
          'guest RX and TX')
    irq=re.fullmatch(r'A1LOOP rx_irq=(\d+) tx_irq=(\d+)',guest[1])
    check(irq,'interrupt counters')
    request,response=capture((p/'local.pcap').read_bytes())
    physical=direct(read('ingress'),read('host.txt'),request,response)
    return dict(requests=request,responses=response,host_echo=4,rejected=1,queues=queues(read('qmp')),
                interrupts=list(map(int,irq.groups())),packets=[COUNT,COUNT],bytes=[TOTAL,TOTAL],
                dropped=0,errors=0,physical_packets=physical,restored=True)


def direct(relay,windows,request,response):
    """Compare one fixed stream across the board relay, capture and Windows."""
    ingress=['ready=eth0 transport=udp source=direct','rejected=60']
    for seq,size in enumerate(SIZES,1):
        ingress.extend([f'request={seq} bytes={size}',f'response={seq} bytes={size}'])
    check(relay.splitlines()==ingress+['closed=udp'],'link exchange')
    host=windows.splitlines()
    check(len(host)==7 and host[:5]==[
          f'echo sent={COUNT} replies={COUNT} rejected_control=1 bytes_each={TOTAL}',
          'requests='+request,'responses='+response,
          'eth0 speed=1000 duplex=full IPv4=link-local',
          'echo bytes=1200 sent=4 received=4 neighbor_match=True'] and
          host[-1]=='cleanup IPv4_addresses=0 IPv4_routes=0','host versus guest or cleanup')
    deltas=re.fullmatch(r'rx_delta=(\d+) tx_delta=(\d+) errors_delta=0',host[5])
    check(deltas,'board link counters')
    return list(map(int,deltas.groups()))


def validate(data):
    check(set(data)==set(PROFILES) and COUNT==320 and TOTAL==141520,'two control boots')
    for r in data.values():
        check(set(r)==set(('requests responses host_echo rejected queues interrupts packets bytes '
                           'dropped errors physical_packets restored').split()),'sanitized fields')
        check(r['requests']==OUTGOING and re.fullmatch('[0-9a-f]{64}',r['responses']),'payload hash')
        check(r['host_echo']==4 and r['rejected']==1 and r['restored'] is True and
              r['errors']==r['dropped']==0,'direct peer and cleanup')
        rx,tx=r['physical_packets']
        check(rx>=COUNT+5 and tx>=COUNT+4,'physical traffic')
        check(r['packets']==[COUNT]*2 and r['bytes']==[TOTAL]*2 and
              r['queues']==[[256,COUNT,COUNT]]*2 and r['interrupts']==[COUNT,COUNT],'network counts')
    check(data['its']['responses']!=data['v2m']['responses'],'duplicated trace')


def collect(root):
    data={mode:collect_one(root/mode,mode) for mode in PROFILES}
    validate(data)
    return data


def verify(build=None):
    validate(json.loads((BASE/'loop.log').read_text(encoding='ascii')))
    manifest=(BASE/'witness.sha').read_text().splitlines()[:3]+[v+'  '+k for k,v in IMAGES.items()]
    check((BASE/'loop.sha').read_text().splitlines()==manifest,'guest inputs')
    if build:
        check(sha256((build/'loop-peer.elf').read_bytes()).hexdigest()==IMAGES['loop-peer.elf'],
              'physical test peer')
        for name in ('loop.Image','loop.cpio'):
            if (build/name).exists():
                check(sha256((build/name).read_bytes()).hexdigest()==IMAGES[name],name)
    print('A1 eth0: Linux guest controls only, 2 x 320 replies, both queues crossed 256')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--collect',type=Path)
    p.add_argument('--build',type=Path)
    a=p.parse_args()
    if a.collect:
        print(json.dumps(collect(a.collect),sort_keys=True,indent=2))
    else:
        verify(a.build)
