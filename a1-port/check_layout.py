"""Reconcile guest mounts and USB I/O with an independently read APFS view."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import re

from check_a64 import aggregate
import check_install_boot
from handoff import check
from inspect_layout import BLOCK, MARKER, digest, from_folder
from monterey_report import summarize

LOG = Path(__file__).with_name('layout.log')
MODES = ('layout-write','layout-read','layout-boot')


def nodes(last):
    return ['/dev/disk0','/dev/disk1']+['/dev/disk1s%d'%i for i in range(1,last+1)]


def recovery(folder,writing):
    row = summarize(folder,'large')
    serial = (folder/'serial').read_bytes().decode('utf8','replace').replace('\r','')
    lines = serial.splitlines()
    row.update(sip='System Integrity Protection is engaged.' in serial,
               single='*** Single-user boot ***' in serial,
               samples=aggregate((folder/'samples').read_text(encoding='ascii')))
    counts = (folder/'counts').read_text(encoding='ascii')
    fifo, = re.findall(r'^fifo (\d+) (\d+) (\d+)$',counts,re.M)
    row['fifo'] = list(map(int,fifo))
    row['sequence'] = re.findall(r'^(A1[A-Z]+-(?:\d+-)?\d+)$',serial,re.M)
    for name,last in [('DEV',2 if writing else 6),('POST',6)]:
        listing, = re.findall('^A1'+name+' ([a-z0-9/ ]+)$',serial,re.M)
        check(listing.split()==nodes(last),'unexpected disk set')
        row[name.lower()] = last
    row['sys_ro'] = '/dev/disk1s2 on /mnt8 (apfs, local, read-only, journaled)' in lines
    row['release'] = '<string>21G115</string>' in serial and '<string>12.6</string>' in serial
    data, = [line for line in lines if line.startswith('/dev/disk1s3 on /mnt8 ')]
    check(data in ('/dev/disk1s3 on /mnt8 (apfs, local, journaled)',
                   '/dev/disk1s3 on /mnt8 (apfs, local, read-only, journaled)'),'data mount')
    row['data_ro'] = 'read-only' in data
    row['fsck'] = re.findall(r'^\*\* The (?:volume|container) /dev/rdisk(0|1s[1-6]) appears to be OK\.$',
                             serial,re.M)
    return row


def collect(writer,reader,boot):
    layer = from_folder(writer)
    report = json.loads((writer/'inspected.json').read_text(encoding='ascii'))
    check(len(layer.map)==report['mapped_clusters'] and len(layer.buf)==report['delta_bytes'],'map')
    rows = []
    for mode,path in zip(MODES,(writer,reader,boot)):
        row = check_install_boot.collect(path) if mode==MODES[2] else recovery(path,mode==MODES[0])
        row['mode'] = mode
        row['access'] = (path/'access').read_text(encoding='ascii').strip()
        row['same_disk'] = ((path/'before').read_bytes()==b'verified\n' and
                            (path/'checked').read_bytes()==b'identical\n' and
                            digest(path/'base-sha')==layer.base_hash)
        row['same_layer'] = digest(path/'layer-sha')==digest(writer/'layer-sha')
        rows.append(row)
    return dict(trials=rows,view=report)


def validate_recovery(row,writing):
    check(row['root']=='md0' and row['rc']==0 and row['pages']==131072 and
          row['events'][:4]==['darwin21','hfs','swap','init'] and 'panic' not in row['events'] and
          row['launchd']>0 and row['single'] is True and row['sip'] is True,'recovery session')
    # QMP may stop the vCPU at EL0 after the final response.
    check(row['user']-row['back'] in (0,1) and row['back']>=row['svc']>0,'guest activity')
    sent,taken,full = row['fifo']
    check(sent==taken>0 and full==0,'PL011 input loss')
    total,same,matched,longest = row['samples']
    check(0<=same<total and 0<=longest<=matched<=total,'sampling')
    check(row['dev']==(2 if writing else 6) and row['post']==6,'devices')
    check(row['sys_ro'] is True and row['release'] is True and row['data_ro'] is (not writing),
          'mount flags or version')
    steps = ['A1DEVOK-0-158','A1SYSRO-0-237','A1VERS-0-316','A1SYSU-0-395']
    if writing:
        steps += ['A1DATA-0-474','A1PRE-0-553','A1REC-0-632','A1VM-0-711']
    steps += ['A1MAP-0-790','A1DATAM-0-869','A1PROOF-0-948']
    if writing:
        steps += ['A1PUT-0-1027']
    steps += ['A1GET-0-1106','A1DATAU-0-1185']
    if writing:
        steps += ['A1CHECK-0-1343']
    check(row['sequence']==steps+['A1END-889'],'sequence')
    check(row['fsck']==(['1s%d'%n for n in range(1,7)]+['0'] if writing else []),'APFS checks')
    check(row['rd']>0 and row['bytes']>=512*row['rd'] and
          (row['wr']>0 if writing else row['wr']==0),'USB I/O')


def validate_view(view):
    check(view['unchanged'] is True and 196992<view['delta_bytes']<256<<20 and
          0<view['mapped_clusters']<=393216,'offline image')
    raw,delta,zero = view['source_blocks']
    check(raw>0 and delta>0 and zero>=0 and (raw+delta+zero)*BLOCK==view['bytes'] and
          0<view['reads']<=512 and view['bytes']<=32<<20,'metadata reads')
    items = view['volumes']
    check([v['slot'] for v in items]==list(range(6)) and
          [v['role'] for v in items]==[0,1,64,16,4,8],'APFS layout')
    check(items[0]['scratch'] is True and all(v['scratch'] is False for v in items[1:]),'initial volume')
    check(all(v['group'] is False and v['sealed'] is False for v in items),'group and seal fields')
    check([v['snapshots'] for v in items]==[0,1,0,0,0,0],'snapshots')
    system,data = items[1:3]
    check(system['system_name'] is True and system['release'] is True and
          system['sizes']==[976336,2177216,22958944] and
          system['objects']==[367099,128025,6944,0],'System inventory')
    check(data['marker'] is True and data['objects'][0]>=1,'Data marker')
    check(all(v['allocated_blocks']>0 for v in items),'volume allocation')


def validate(record):
    rows = record['trials']
    check([r['mode'] for r in rows]==list(MODES),'trial order')
    for i,row in enumerate(rows):
        check(row['access']==('base=ro delta_ro=off' if i==0 else 'base=ro delta_ro=on'),'host flags')
        check(row['same_disk'] is True and row['same_layer'] is True,'base or delta changed')
        if i==2:
            check_install_boot.validate(dict(row,mode='install-boot'))
        else:
            validate_recovery(row,i==0)
    validate_view(record['view'])
    return record


def verify():
    root = LOG.parent
    binding = 'filecheck layout.sh '+sha256((root/'layout.sh').read_bytes()).hexdigest()
    check(binding in (root/'install-readback.sh').read_text(encoding='ascii'),'helper digest')
    check(MARKER.strip() in (root/'layout.sh').read_bytes(),'marker binding')
    rows = validate(json.loads(LOG.read_text(encoding='ascii')))['trials']
    print('Layered APFS I/O',[(row['mode'],row['rd'],row['wr']) for row in rows])


if __name__=='__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--collect',type=Path,nargs=3,help=', '.join(MODES))
    args = parser.parse_args()
    if args.collect:
        print(json.dumps(validate(collect(*args.collect)),separators=(',',':')))
    else:
        verify()
