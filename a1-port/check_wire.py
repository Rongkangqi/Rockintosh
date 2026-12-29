"""Correlate a direct-cable UDP test with private VirtIO receive completions."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

import check_network as net
from handoff import check

BASE=Path(__file__).resolve().parent
PEER='6293da646ac8cf51f552bc307d319ea95d709f8fd842cbf35a81b92032b8ffeb'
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


def verify(build=None):
    validate(json.loads((BASE/'wire.log').read_text()))
    if build: check(sha256((build/'wire-peer.elf').read_bytes()).hexdigest()==PEER,'wire peer binary')
    check(PEER in (BASE/'run-volume.sh').read_text(),'pinned wire receiver')
    print('A1 eth0 direct link: rejected control, 3 UDP payloads and 3 VirtIO RX completions OK')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--collect',nargs=2,type=Path,metavar=('TRIAL','HOST'))
    args=p.parse_args()
    if args.collect: print(json.dumps(collect(*args.collect),sort_keys=True,indent=2))
    else: verify()
