"""Distill fixed milestones from 21G115 installation-media trials."""
from pathlib import Path
import argparse
import json
import re
import struct
import zlib

from handoff import check
from check_a64 import aggregate
from check_m12_mount import transport, CORE, DESKTOP, SIZES
from monterey_report import summarize
import install_carrier as carrier

LOG = Path(__file__).with_name('install.log')
MODES = ('install-info','install-target','install-volume','install-shadow','install-readback')


def inspect(ipsw):
    check(ipsw.is_file() and not ipsw.is_symlink(),'private IPSW')
    with ipsw.open('rb') as source:
        volume = carrier.prepare(source)
        volume.seek(carrier.DATA)
        crc = pos = 0
        while pos<carrier.LENGTH:
            chunk = volume.read(min(1<<20,carrier.LENGTH-pos))
            crc = zlib.crc32(chunk,crc)
            pos += len(chunk)
        check(crc==0xab6ff290 and volume.read(512)==bytes(512),'DMG content or padding')
        print('IPSW hash, UDIF metadata, in-volume file length and ZIP member CRC match',pos)


def collect(path,mode):
    serial = (path/'serial').read_bytes().decode('utf8','replace').replace('\r','')
    counts = (path/'counts').read_text(encoding='ascii')
    fifo, = re.findall(r'^fifo (\d+) (\d+) (\d+)$',counts,re.M)
    row = summarize(path,'large')
    row.update(mode=mode,fifo=list(map(int,fifo)),
               single='*** Single-user boot ***' in serial,
               sip='System Integrity Protection is engaged.' in serial,
               samples=aggregate((path/'samples').read_text(encoding='ascii')))
    row['sequence'] = re.findall(r'^(A1[A-Z]+-(?:\d+-){0,2}\d+)$',serial,re.M)
    if mode=='install-readback':
        readback(row,path,serial)
        return row
    row['nbd'] = transport((path/'nbd').read_text(encoding='ascii'))
    row['hfs'] = 'hfs: mounted A1Install on device disk' in serial
    mounted = re.findall(r'^/dev/disk([012]) on /mnt8 \(hfs, local, read-only\)$',serial,re.M)
    check(mounted and len(set(mounted))==1,'missing or conflicting source device')
    row['source'] = int(mounted[0])
    row['size'], = [int(n) for n in re.findall(r'^A1SIZE (\d+)$',serial,re.M)]
    row['disk_arbitration_failed'] = 'Could not initialize DiskArbitration' in serial
    row['sleep_warning'] = 'Unable to disable idle sleep' in serial
    if mode=='install-info':
        row['devices'] = ('A1DISKS /dev/disk0 /dev/disk1 /dev/disk1s1 /dev/disk1s2 '
                          '/dev/disk2 /dev/disk2s1') in serial.splitlines()
        row['inner'] = '/dev/disk2s1 on /mnt9 (apfs, local, read-only, journaled)' in serial.splitlines()
        row['version'] = all(re.search(r'<key>Product'+k+r'</key>\s*<string>'+re.escape(v)+r'</string>',serial)
                             for k,v in [('BuildVersion','21G115'),('Name','macOS'),('Version','12.6')])
        row['eject'] = '/dev/disk1 ejected successfully.' in serial
        result = serial.split('A1EJ-0-1927')[-1].split('A1INFO-0-2173')[0]
        row['info'] = 'Volume names and UUIDs:' in result and 'Macintosh HD' in result
        row['parts'] = [int(t) for t in re.findall(r'^part-num: (\d+)$',result,re.M)]
        row['digests'] = result.count('SHA-256-digest:')
    else:
        target(row,path,serial)
    return row


def info(row):
    check(row['sequence']==['A1HFS-0-697','A1SZ-0-779','A1HD-0-943','A1MAP-1189','A1AP-0-1271',
                            'A1VER-0-1517','A1UA-0-1763','A1EJ-0-1927','A1INFO-0-2173',
                            'A1UH-0-2419','A1END-889'],'nested image sequence')
    check(row['mount_changes']==5 and row['source']==0 and row['wr']==0,'read-only stack')
    check(all(row[k] is True for k in ('devices','inner','version','eject','info')),'image status')
    check(row['parts']==[0,1] and row['digests']==2,'ASR partition information')
    check('system_mount' in row['events'] and 'no_group' in row['events'],'unpaired system')
    check(row['disk_arbitration_failed'] is True and row['sleep_warning'] is True,'ASR warnings')
    reads,n,_,_ = row['nbd']
    check(n==row['bytes']+512 and reads>=row['rd']+1,'split NBD requests')


def target(row,path,serial):
    check((path/'medium').read_bytes()==b'179:8 ext4 25769803776 direct\n','target backing')
    magic,block,count = struct.unpack('<4sIQ',(path/'geometry').read_bytes())
    check(magic==b'NXSB','APFS container')
    row['geometry'] = [block,count]
    row['allocated'] = 512*int((path/'sectors').read_text(encoding='ascii'))
    shadow = row['mode']=='install-shadow'
    if shadow:
        tag, = re.findall(r'^A1TAG-([012])-([012])-473$',serial,re.M)
        row['target'],row['buffer'] = map(int,tag)
        shadow_info(row,path,serial)
    else:
        row['target'], = map(int,re.findall(r'^A1TAG-([01])-473$',serial,re.M))
    row['fsck'] = re.findall(r'^\*\* The (volume|container) /dev/rdisk[0123](?:s[1-9])? appears to be OK\.$',serial,re.M)
    row['asr'], = map(int,re.findall(r'^A1ASR-(\d+)-989$',serial,re.M))
    post, = re.findall(r'^A1POST (/dev/disk[0-9s /a-z]+)$',serial,re.M)
    container = 3 if shadow else 2
    row['volumes'] = [int(n) for n in re.findall(r'/dev/disk%ds(\d+)\b'%container,post)]
    row['valid_target'] = 'Validating target...done' in serial
    row['source_validated'] = 'Validating source...done' in serial
    row['source_attempted'] = 'Validating source...' in serial
    row['attach_error'] = "Couldn't attach source image" in serial and 'Could not validate source - Device not configured' in serial
    if shadow:
        row['eject'] = '/dev/disk4 ejected successfully.' in serial
        row['created'] = bool(re.search(r'^apfs_newfs:\d+: disk3s2 ',serial,re.M))
        row['readonly_error'] = 'Volume replication failed - Read-only file system' in serial
    if row['mode']=='install-volume':
        row['inner'] = '/dev/disk4s1 on /mnt9 (apfs, local, read-only, journaled)' in serial.splitlines()
        row['eject'] = '/dev/disk3 ejected successfully.' in serial
        row['created'] = bool(re.search(r'^apfs_newfs:\d+: disk2s2 ',serial,re.M))
        row['readonly_error'] = 'Volume replication failed - Read-only file system' in serial


def check_target(row):
    check({row['source'],row['target']}=={0,1},'source and destination must differ')
    check(row['geometry']==[4096,6291456] and 0<row['allocated']<=24<<30 and row['wr']>0,
          'target geometry')
    steps = ['A1TAG-%d-473'%row['target'],'A1SRC-0-559','A1SZ-0-779','A1DST-0-731','A1NX-0-817']
    if row['mode']=='install-volume':
        steps += ['A1HD-0-943','A1MAP-1189','A1AP-0-1271','A1RO-0-1591']
        check(row['inner'] is True and row['eject'] is True,'read-only source volume')
    steps += ['A1ASR-%d-989'%row['asr'],'A1LIST-0-1247']
    if row['mode']=='install-volume':
        steps += ['A1UA-0-1763','A1EJ-0-1927']
    check(row['sequence']==steps+['A1CHECK-0-1333','A1UH-0-2419','A1END-889'],'restore sequence')
    check(row['valid_target'] is True and row['source_attempted'] is True,'ASR validation not reached')
    if row['mode']=='install-target':
        check(row['asr']==1 and row['attach_error'] is True and row['source_validated'] is False and
              row['disk_arbitration_failed'] is True,
              'ASR image attachment failure')
        check(row['fsck']==['volume','container'] and row['volumes']==[1],'target after ASR')
    elif row['mode']=='install-volume':
        check(row['asr']==1 and row['source_validated'] is True and row['attach_error'] is False,
              'volume validation and exit status')
        check(row['created'] is True and row['readonly_error'] is True and row['volumes']==[1],
              'temporary volume and replication failure')
        check(row['fsck']==['volume','container'] and row['allocated']<128<<20,'after replication failure')


def shadow_info(row,path,serial):
    if row['rc']==124:
        check((path/'extra/clock').read_bytes()==b'bounded\n' and (path/'extra/wait').read_bytes()==b'0\n',
              'missing independent child exit')
        row['child_wait'] = 0
    row['transport_timeout'] = (path/'timeout').exists()
    if row['transport_timeout']:
        check((path/'timeout').read_bytes()==b'1\n','service timeout evidence')
    row['restored'] = 'Restored target device is /dev/disk3s2.' in serial
    row['snapshot_checked'] = bool(re.search(r'^\*\* Checking snapshot 1 of 1 \(com\.apple\.asr\.\d+\)',serial,re.M))
    row['verified_devices'] = re.findall(
        r'^\*\* The (?:volume|container) /dev/rdisk([0-3](?:s[12])?) appears to be OK\.$',serial,re.M)
    disk = row['buffer']
    lines = set(serial.splitlines())
    row['new_hfs'] = ('Initialized /dev/rdisk%d as a 512 MB case-insensitive HFS Plus volume'%disk in lines
                      and 'hfs: mounted A1Shadow on device disk%d'%disk in lines)
    row['ram_mount'] = '/dev/disk%d on /mnt7 (hfs, local)'%disk in lines
    row['low_space'] = 'hfs: set VeryLowDisk: vol:A1Shadow,' in serial
    row['replicating'] = 'Replicating ' in serial
    row['devices'] = ('A1DISKS /dev/disk0 /dev/disk1 /dev/disk2 /dev/disk3 /dev/disk3s1 '
                      '/dev/disk4 /dev/disk4s1 /dev/disk4s2 /dev/disk5 /dev/disk5s1' in lines)
    row['mounted'] = '/dev/disk5s1 on /mnt9 (apfs, local, journaled)' in lines
    row['shadow'] = []
    for marker in ('BEFORE','AFTER'):
        length, = re.findall(r'^A1%s (\d+)$'%marker,serial,re.M)
        row['shadow'].append(int(length))
    row['inventory'] = json.loads((path/'inspected.json').read_text(encoding='ascii'))


def check_shadow(row):
    if row['rc']==124:
        check(row['child_wait']==0,'QEMU exited abnormally')
    check({row['source'],row['target'],row['buffer']}=={0,1,2},'three distinct media')
    check(row['geometry']==[4096,6291456] and 0<row['allocated']<=24<<30 and row['wr']>0,
          'target geometry')
    steps = ['A1TAG-%d-%d-473'%(row['target'],row['buffer']),'A1SRC-0-559','A1SZ-0-779','A1DST-0-731',
             'A1NX-0-817','A1FMT-0-517','A1BUF-0-611','A1HD-0-943','A1MAP-1189','A1AP-0-1271',
             'A1VIEW-0-799','A1ASR-%d-989'%row['asr'],'A1LIST-0-1247','A1UA-0-1763','A1EJ-0-1927',
             'A1FILE-0-893','A1UB-0-1081','A1CHECK-0-1333','A1UH-0-2419','A1END-889']
    check(row['sequence']==steps,'shadow restore sequence')
    for k in ('new_hfs','ram_mount','replicating','devices','mounted','eject','valid_target','source_validated','source_attempted'):
        check(row[k] is True,k)
    check(row['attach_error'] is False,'source attach failure')
    before,after = row['shadow']
    check(0<before<after<=512<<20,'shadow length')
    check(row['restored'] is True and row['volumes']==[1,2] and row['asr']==0 and
          row['created'] is True and row['readonly_error'] is False,'ASR result')
    check(row['snapshot_checked'] is True and row['fsck']==['volume','volume','container'] and
          row['verified_devices']==['3s1','3s2',str(row['target'])],'restored APFS check')
    check(row['allocated']>13<<30,'insufficient target data')
    inventory = row['inventory']
    check(set(inventory)=={'volumes','reads','bytes','unchanged'} and inventory['unchanged'] is True,
          'target changed')
    check(1<=inventory['reads']<=512 and 4096*inventory['reads']<=inventory['bytes']<=32<<20
          and inventory['bytes']%4096==0,'offline read counts')
    first,system = inventory['volumes']
    check(first==dict(slot=0,role=0,group=False,snapshots=0,sealed=False,scratch=True,
                      objects=[0,0,0,0],allocated_blocks=5),'scratch volume')
    check(system==dict(slot=1,role=1,group=False,snapshots=1,sealed=False,scratch=False,
                       objects=[367099,128025,6944,0],allocated_blocks=3730606,
                       system_name=True,sizes=[976336,2177216,22958944],release=True),'unpaired system')
    check(system['group'] is False and system['sealed'] is False and
          system['release'] is True,'volume flags')


def readback(row,path,serial):
    row['same_disk'] = ((path/'before').read_bytes()==b'verified\n' and
                        (path/'checked').read_bytes()==b'identical\n')
    sealed, = re.findall(r'^/dev/disk1s2 on /mnt8 \(apfs, (sealed, )?local, read-only, journaled\)$',serial,re.M)
    row['sealed'] = bool(sealed)
    row['unmounted'] = 'numMountedAPFSVolumes 0' in serial
    items = re.findall(r'^A1STAT (\d+) (\S+)$',serial,re.M)
    check(tuple(t for _,t in items)==CORE+DESKTOP,'readback paths')
    row['sizes'] = [int(n) for n,_ in items]
    row['version'] = all(re.search(r'<key>Product'+k+r'</key>\s*<string>'+re.escape(v)+r'</string>',serial)
                         for k,v in [('BuildVersion','21G115'),('Name','macOS'),('Version','12.6')])


def check_readback(row,previous):
    check(row['same_disk'] is True and 'nbd' not in row and row['wr']==0,'read-only local disk')
    check(row['unmounted'] is True and row['mount_changes']==3 and row['rd']>0 and
          row['bytes']>=512*row['rd'],'local APFS session')
    check(row['version'] is True and row['sizes']==SIZES['os-read'],'version or files')
    volume = previous['inventory']['volumes'][1]
    check(volume['sealed'] is row['sealed'] and volume['sizes']==[row['sizes'][i] for i in (0,1,3)],
          'readback versus independent inventory')
    check(row['sequence']==['A1M-0-221','A1CD-0-323','A1L-0-253','A1PL-0-391','A1D-0-437',
                            'A1U-0-377','A1END-889'],'local commands')


def validate(raw,*,partial=False):
    rows = [json.loads(line) for line in raw.splitlines()]
    check(len(rows) in ((3,4,5) if partial else (5,)) and
          [r['mode'] for r in rows]==list(MODES[:len(rows)]),'trial order')
    for row in rows:
        extended = row['mode']=='install-shadow' and row['rc']==124 and row.get('child_wait')==0
        check((row['rc']==0 or extended) and row['root']=='md0' and row['single'] is True and row['sip'] is True,
              'guest launch')
        check(row['events'][:4]==['darwin21','hfs','swap','init'] and 'panic' not in row['events'] and
              row['pages']==131072 and row['launchd']>0 and row['back']==row['user']>=row['svc']>0,
              'guest state')
        sent,taken,dropped = row['fifo']
        check(sent==taken>0 and dropped==0,'input')
        total,same,matched,longest = row['samples']
        check(0<=same<total and 0<=longest<=matched<=total,'sampling')
        if row['mode']=='install-readback':
            continue
        reads,n,rejected,disconnect = row['nbd']
        timed_out = row['mode']=='install-shadow' and row['transport_timeout'] is True
        check(reads>0 and n>=512*reads and n%512==0 and rejected==0 and disconnect==int(not timed_out),
              'NBD session')
        check(row['size']==carrier.LENGTH and row['hfs'] is True,'original DMG file')
    info(rows[0])
    for target_row in rows[1:3]:
        check_target(target_row)
    if len(rows)>=4:
        check_shadow(rows[3])
    if len(rows)==5:
        check_readback(rows[4],rows[3])
    return rows



SAMPLE = re.compile(r'target_KiB=(\d+) overlay_disk_KiB=(\d+) free_KiB=(\d+) reads=(\d+) writes=(\d+)')


def shadow_progress(raw):
    """Check this four-point sample only. It contains no completion evidence."""
    rows = []
    for line in raw.splitlines():
        match = SAMPLE.fullmatch(line)
        check(match,'unexpected monitor output')
        target,cow,free,reads,writes = map(int,match.groups())
        check(0<target<=(24<<20) and 0<cow<=(512<<10) and free>0,'disk counters')
        check(reads>0 and writes>0,'SCSI totals')
        if rows:
            check(reads>=rows[-1][3] and writes>=rows[-1][4],'reversed SCSI totals')
        rows.append((target,cow,free,reads,writes))
    check(len(rows)==4 and all(rows[0][i]<rows[-1][i] for i in (0,1,3,4)),'no observed growth')
    return rows


def verify_shadow():
    root = LOG.parent
    rows = shadow_progress((root/'shadow-progress.log').read_text(encoding='ascii'))
    print('ASR allocation sample (KiB)',rows[0][:2],rows[-1][:2])
    from hashlib import sha256
    for name in ('install-shadow.sh','install-readback.sh'):
        binding = 'filecheck '+name+' '+sha256((root/name).read_bytes()).hexdigest()
        check(binding in (root/'run-a64.sh').read_text(encoding='ascii'),'helper binding')


def verify():
    verify_shadow()
    rows = validate(LOG.read_text(encoding='ascii'))
    print('Monterey installation media',[(r['mode'],r['rd'],r['wr']) for r in rows])


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group()
    group.add_argument('--collect',type=Path,nargs='+',help=', '.join(MODES))
    group.add_argument('--ipsw',type=Path,help='verify a private 21G115 IPSW and the whole virtual file')
    args = p.parse_args()
    if args.ipsw:
        inspect(args.ipsw)
    elif args.collect:
        check(3<=len(args.collect)<=len(MODES),'supply 3, 4 or 5 consecutive directories')
        raw = ''.join(json.dumps(collect(path,mode),separators=(',',':'))+'\n'
                      for mode,path in zip(MODES,args.collect))
        validate(raw,partial=True)
        print(raw,end='')
    else:
        verify()
