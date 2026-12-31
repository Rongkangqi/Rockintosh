"""Validate actual Monterey release verification sessions without sharing private inputs."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import re

from check_a64 import aggregate
from handoff import check
from monterey_report import summarize

ROOT = Path(__file__).parent
LOG = ROOT/'release.log'
CARRIER = '7d404aca2c937e1d013475c78fa66ae27cfa6ed1a9aaaa75ba3c7f9a4cc771cd'
MODES = ('apfs-help','release-check','seal-dry')


def inventory(data):
    check(data==dict(identity_digests=12,images=2,unchanged=True,metadata_bytes=100765854,
                     base_root_matches=True,os_integrity_object=False,carrier_bytes=33554432,
                     carrier_hash=CARRIER),'expected 21G115 inputs')


def opened(row,serial):
    # Count attached media and verify HFS paths with exact file sizes.
    files = re.findall(r'^A1FILE ([0-9]+) (/mnt8/[^\s]+\.img4)$',serial,re.M)
    check(files==[('4319','/mnt8/Base.img4'),('4319','/mnt8/System.img4')],'HFS image files')
    nodes, = re.findall(r'^A1NODES ([a-z0-9/ ]+)$',serial,re.M)
    check(set('/dev/disk%d'%i for i in range(3)).issubset(nodes.split()),'disk set')
    media = set(re.findall(r'^/dev/disk([012]) on /mnt8 \(hfs, local, read-only\)$',serial,re.M))
    carrier, = media
    (device,slot,seal), = re.findall(
        r'^/dev/disk([12])s([12]) on /mnt9 \(apfs, (sealed, )?local, read-only, journaled\)$',
        serial,re.M)
    check(device!=carrier,'overlapping media')
    row.update(hfs=int(carrier),apfs=int(device),slot=int(slot),sealed=bool(seal),
               version='<string>21G115</string>' in serial and '<string>12.6</string>' in serial)


def terminal(folder,mode):
    serial = (folder/'serial').read_bytes().decode('utf8','replace').replace('\r','')
    row = summarize(folder,'large')
    row.update(mode=mode,sip='System Integrity Protection is engaged.' in serial,
               single='*** Single-user boot ***' in serial,
               samples=aggregate((folder/'samples').read_text(encoding='ascii')))
    lines = (folder/'counts').read_text(encoding='ascii')
    fifo, = re.findall(r'^fifo (\d+) (\d+) (\d+)$',lines,re.M)
    row['fifo'] = list(map(int,fifo))
    check((folder/'sent').read_bytes()==b'sent\n','sender did not finish')
    row['steps'] = re.findall(r'^(A1[A-Z]+-(?:\d+-)?\d+)$',serial,re.M)
    return row,serial


def collect(folder,mode):
    row,serial = terminal(folder,mode)
    if mode=='apfs-help':
        row.update(dry_option='perform a dry run' in serial,
                   expected_image=serial.count('expected root hash wrapped in')==2,
                   file_digest='file on a sealed volume' in serial,
                   phase='Unrecognized mount phase: 0' in serial)
        return row
    opened(row,serial)
    row['carrier_ok'] = (folder/'release-check').read_bytes()==b'identical\n'
    if mode=='release-check':
        reads,size,rejected,disc = re.fullmatch(
            r'reads=(\d+) bytes=(\d+) rejected=(\d+) disc=(\d+)\n',
            (folder/'nbd').read_text(encoding='ascii')).groups()
        row['nbd'] = list(map(int,(reads,size,rejected,disc)))
        start, = re.finditer('^A1UM-0-970$',serial,re.M)
        end, = re.finditer('^A1SIGNED-[0-9]+-1067$',serial,re.M)
        message = serial[start.end():end.start()]
        row['type_error'] = 'unexpected payload type: csys' in message
        row['extract_error'] = 'Cannot extract root node digest out of /mnt8/Base.img4' in message
    else:
        dry_outcome(row,serial,folder)
    return row


def check_help(row):
    check(row['steps']==['A1TOOLS-0-178','A1DIGEST-0-267','A1MAKE-0-356','A1SEAL-0-445',
                         'A1BOOT-74-534','A1END-623'],'tool outcomes')
    check(all(row[k] is True for k in ['dry_option','expected_image','file_digest','phase']),'tool output')
    check(row['rd']==row['bytes']==row['wr']==0 and row['mount_changes']==1,'no auxiliary disks')


OPEN = ['A1DEV-0-194','A1HFS-0-291','A1FILES-0-388']
MOUNT = ['A1M-0-582','A1VERS-0-679']
CLOSE = ['A1CLOSE-0-1261','A1END-889']


def check_base(row):
    check(row['steps']==OPEN+['A1BASE-0-485']+MOUNT+['A1INIT-0-776','A1NET-0-873','A1UM-0-970',
          'A1SIGNED-65-1067','A1LOCAL-0-1164']+CLOSE,'Base System check sequence')
    check(row['type_error'] is True and row['extract_error'] is True,'expected payload type error')
    check(row['sealed'] is True and row['slot']==1 and 'base_mount' in row['events'],'sealed source')
    reads,size,rejected,disc = row['nbd']
    check(reads>0 and size>=512*reads and size<=row['bytes'] and reads<=row['rd']+1 and
          rejected==0 and disc==1 and row['wr']==0,'read-only NBD')


def diff_blocks(src,dst):
    from inspect_layout import BLOCK,CLUSTER
    check(len(src.buf)==len(dst.buf) and src.map==dst.map and src.base_hash==dst.base_hash,
          'unexpected allocation changes')
    changed = [off for off in range(0,len(src.buf),BLOCK)
               if src.buf[off:off+BLOCK]!=dst.buf[off:off+BLOCK]]
    check(len(changed)==1,'one changed block')
    off, = changed
    check(sum(loc<=off<loc+CLUSTER for loc in src.map.values() if loc)==1,'data extent')
    return [int.from_bytes(obj.buf[off+24:off+26],'little') for obj in (src,dst)]


def dry_outcome(row,serial,folder):
    row['access'] = (folder/'access').read_text(encoding='ascii').strip()
    row['disk_ok'] = ((folder/'before').read_bytes()==b'verified\n' and
                      (folder/'checked').read_bytes()==b'identical\n')
    row['initial'], = map(int,re.findall(r'^Sealing fsroot tree with (\d+) records',serial,re.M))
    row['final'], = map(int,re.findall(r'^Sealed fsroot tree has (\d+) records',serial,re.M))
    progress = [(int(x),int(y)) for x,y in re.findall(
        r'Sealing volume disk[12]s2: (\d+) hash records added, done (\d+)% of the fs blocks',serial)]
    check([percent for _,percent in progress]==list(range(1,101)) and
          all(a[0]<=b[0] for a,b in zip(progress,progress[1:])),'seal progress')
    row['progress'] = [len(progress),progress[-1][0]]
    (computed,expected), = re.findall(
        r'Invalid root hash: ([0-9A-Fa-f]{64}) \(expected: ([0-9A-Fa-f]{64})\)',serial)
    row['mismatch'] = bytes.fromhex(computed)!=bytes.fromhex(expected)
    row['still_unsealed'] = 'Cannot validate a seal on the unsealed volume /dev/rdisk' in serial


def compare(folder,writer,private):
    from check_layout import validate_view
    from inspect_layout import digest,from_folder
    from release_volumes import INPUTS
    source,copy = from_folder(writer),from_folder(folder)
    check(digest(writer/'layer-sha')==digest(folder/'source-sha'),'wrong source layer')
    types = diff_blocks(source,copy)
    before,after = [json.loads((p/'inspected.json').read_bytes()) for p in (writer,folder)]
    validate_view(before)
    validate_view(after)
    serial = (folder/'serial').read_bytes()
    value, = re.findall(rb'Invalid root hash: [0-9a-fA-F]{64} \(expected: ([0-9a-fA-F]{64})\)',serial)
    image = (private/'release.hfs').read_bytes()
    check(sha256(image).hexdigest()==CARRIER,'wrong local release disk')
    from asn1crypto import core
    from release_volumes import START,LENGTH,BLOCK
    off = (START+2)*BLOCK
    blob = image[off:off+LENGTH]
    check(sha256(blob).hexdigest()==INPUTS[1][-1],'SystemVolume envelope')
    component = core.Sequence.load(blob,strict=True)[1]
    check(sha256(component.dump()).hexdigest()==INPUTS[1][-2] and component[1].native=='isys',
          'SystemVolume identity')
    payload = component[3].native
    return dict(block_types=types,volume_inventory_equal=before['volumes']==after['volumes'],
                expected_is_system=bytes.fromhex(value.decode())==payload[16:48])


def check_dry(row):
    check(row['steps']==OPEN+['A1LAY-0-1358']+MOUNT+
          ['A1UM-0-970','A1DRY-65-1455','A1AFTER-65-1552']+CLOSE,'dry run sequence')
    check(row['disk_ok'] is True and row['access']=='base=ro delta_ro=off' and
          row['sealed'] is False and row['slot']==2 and row['wr']==1,'restored disk and delta')
    check('system_mount' in row['events'] and 'no_group' in row['events'],'System presentation')
    check(row['initial']==2321561 and row['final']==3822201 and row['progress']==[100,1956896],
          'complete hash calculation')
    check(row['mismatch'] is True and row['still_unsealed'] is True,'negative result')


def validate(record):
    inventory(record['inputs'])
    diff = record['comparison']
    check(diff['block_types']==[2,2] and diff['volume_inventory_equal'] is True and
          diff['expected_is_system'] is True,'post-run comparison')
    rows = record['sessions']
    check([r['mode'] for r in rows]==list(MODES),'session order')
    for row in rows:
        check(row['events'][:4]==['darwin21','hfs','swap','init'] and 'panic' not in row['events']
              and row['single'] is True and row['sip'] is True and row['root']=='md0'
              and row['rc']==0 and row['pages']==131072 and row['launchd']>0,'recovery')
        check(row['user']-row['back'] in (0,1) and row['back']>=row['svc']>0,'EL0 transitions')
        n,same,paired,longest = row['samples']
        check(0<=same<n and 0<=longest<=paired<=n,'samples')
        sent,taken,full = row['fifo']
        check(sent==taken>0 and full==0,'PL011 loss')
        if row['mode']=='apfs-help':
            check_help(row)
            continue
        check(row['carrier_ok'] is True and row['version'] is True and row['mount_changes']==5
              and row['hfs'] in (0,1,2) and row['apfs'] in (1,2) and row['hfs']!=row['apfs'],
              'release disk identity')
        check(row['rd']>0 and row['bytes']>=512*row['rd'],'media I/O')
        if row['mode']=='release-check':
            check_base(row)
        else:
            check_dry(row)
    return record


def verify():
    helper = (ROOT/'release-test.sh').read_bytes()
    binding = 'filecheck release-test.sh '+sha256(helper).hexdigest()
    check(binding in (ROOT/'run-a64.sh').read_text(encoding='ascii'),'release helper binding')
    check(('release_hash='+CARRIER).encode() in helper,'carrier binding')
    rows = validate(json.loads(LOG.read_text(encoding='ascii')))['sessions']
    print('Apple APFS checks',[(row['mode'],row['rd'],row['wr']) for row in rows])


if __name__=='__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--collect',type=Path,nargs=2+len(MODES),help='private input directory, layout writer, '+', '.join(MODES))
    args = parser.parse_args()
    if args.collect:
        private,writer,*folders = args.collect
        report = private/'release-check.json'
        result = dict(comparison=compare(folders[-1],writer,private),inputs=json.loads(report.read_text(encoding='ascii')),
                      sessions=[collect(path,mode) for mode,path in zip(MODES,folders)])
        print(json.dumps(validate(result),separators=(',',':')))
    else:
        verify()
