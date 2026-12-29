"""Correlate a direct-cable UDP test with private VirtIO receive completions."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

import check_network as net
from handoff import check

BASE=Path(__file__).resolve().parent
PEER='efa86f529d905a8c64d8d867b31cd592d1aad11b1e108640527bd32419298411'
INGRESS=['ready=eth0 transport=udp source=direct','rejected=60','accepted=60',
         'accepted=94','accepted=142','closed=udp']


def validate(record):
    check(set(record)=={'host','ingress','vm','signal_after_first'},'report format')
    lines=record['host']
    check(len(lines)==5 and lines[:3]==[
        'udp_sent=4 negative=1 test_frames=3 payload_bytes=356',
        'eth0 speed=1000 duplex=full IPv4=link-local',
        'echo bytes=1200 sent=4 received=4 neighbor_match=True'
        ] and lines[-1]=='cleanup IPv4_addresses=0 IPv4_routes=0','direct link and cleanup')
    stats=re.fullmatch(r'rx_delta=(\d+) tx_delta=(\d+) errors_delta=0',lines[3])
    check(stats and int(stats[1])>=8 and int(stats[2])>=4,'physical counters')
    check(record['ingress']==INGRESS and record['signal_after_first'] is True,'ingress and MSI')
    # The wired profile must also meet all requirements of the isolated three-frame control.
    controls=json.loads((BASE/'network.log').read_text())['runs']
    control=controls['three']
    vm=record['vm']
    check(vm['sha256']['local.pcap']!=control['sha256']['local.pcap'] and
          vm['sha256']['pci.api']!=control['sha256']['pci.api'],'reused control')
    controls['three']=vm
    net.validate(controls)


def collect(folder,host):
    check(all(not (folder/f).exists() for f in ['gpt.img','ram','link.addr','link.tmp']),'private files remain')
    trace=(folder/'disk.trace').read_text().splitlines()
    start=trace.index('virtqueue_fill vq <ptr> elem <ptr> len 72 idx 0')
    record=dict(host=host.read_text(encoding='utf-8-sig').splitlines(),
                ingress=(folder/'ingress').read_text(encoding='ascii').splitlines(),
                signal_after_first=trace[start+1:start+3]==[
                    'virtqueue_flush vq <ptr> count 1','memory_region_ops_write 0x8020040 0x50 4'],
                vm=net.collect(folder))
    validate(record)
    return record


def snapshot(text):
    rows=[json.loads(s) for s in text.splitlines() if s]
    stages=('before','after','late')
    ids=['caps']+[s+q for s in stages for q in ('dev','0','1')]
    check(rows[0]['QMP']['version']['qemu']==dict(major=11,minor=1,micro=4) and
          [r.get('id') for r in rows if 'id' in r]==ids and
          all('error' not in r for r in rows),'wire QMP')
    calls={r['id']:r['return'] for r in rows if 'id' in r}
    result={}
    for stage in stages:
        dev=calls[stage+'dev']
        check(dev['device-id']==1 and dev['name']=='virtio-net' and dev['num-vqs']==3 and
              dev['started'] and not dev['broken'] and
              {s.split(':')[0] for s in dev['status']['statuses']}==
              {'VIRTIO_CONFIG_S_'+k for k in ('ACKNOWLEDGE','DRIVER','FEATURES_OK','DRIVER_OK')},
              'wire device state')
        result[stage]={}
        for i,key in enumerate(('rx','tx')):
            q=calls[stage+str(i)]
            check(q['name']=='virtio-net' and q['queue-index']==i and
                  q['last-avail-idx']==q['signalled-used']==q['used-idx'] and
                  q['signalled-used-valid']==bool(q['used-idx']) and q['inuse']==0 and
                  q['vring-num-default']==q['vring-num']==256,'wire queue')
            result[stage][key]=dict(used=q['used-idx'],shadow=q['shadow-avail-idx'])
    return result


def validate_repeat(row):
    check(set(row)=={'wire','queues'},'repeat fields')
    validate(row['wire'])
    previous=json.loads((BASE/'wire.log').read_text())['vm']['sha256']
    hashes=row['wire']['vm']['sha256']
    check(all(previous[k]!=hashes[k] for k in ('pci.api','local.pcap')),'reused wire records')
    zero=dict(used=0,shadow=0)
    final=dict(rx=dict(used=3,shadow=9),tx=zero)
    check(row['queues']==dict(before=dict(rx=zero,tx=zero),after=final,late=final),
          'wire queue progress')


def repeat(folder,host):
    record=dict(wire=collect(folder,host),queues=snapshot((folder/'qmp').read_text()))
    validate_repeat(record)
    return record


def verify(build=None):
    validate(json.loads((BASE/'wire.log').read_text()))
    validate_repeat(json.loads((BASE/'wire-repeat.log').read_text()))
    if build: check(sha256((build/'wire-peer.elf').read_bytes()).hexdigest()==PEER,'wire peer binary')
    check(PEER in (BASE/'run-volume.sh').read_text(),'pinned wire receiver')
    print('A1 eth0 XNU: two direct cable tests, 3 RX each, repeat QMP shows no TX')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--collect',nargs=2,type=Path,metavar=('TRIAL','HOST'))
    p.add_argument('--repeat',nargs=2,type=Path,metavar=('TRIAL','HOST'))
    args=p.parse_args()
    if args.collect: print(json.dumps(collect(*args.collect),sort_keys=True,indent=2))
    elif args.repeat: print(json.dumps(repeat(*args.repeat),sort_keys=True,indent=2))
    else: verify()
