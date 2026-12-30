"""Distill fixed milestones from 21G115 installation-media trials."""
from pathlib import Path
import argparse
import json
import re
import struct
import zlib

from handoff import check
from check_a64 import aggregate
from check_m12_mount import transport
from monterey_report import summarize
import install_carrier as carrier

LOG = Path(__file__).with_name('install.log')
MODES = ('install-info','install-target','install-volume')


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
               nbd=transport((path/'nbd').read_text(encoding='ascii')),
               samples=aggregate((path/'samples').read_text(encoding='ascii')))
    row['sequence'] = re.findall(r'^(A1[A-Z]+-(?:\d+-)?\d+)$',serial,re.M)
    row['hfs'] = 'hfs: mounted A1Install on device disk' in serial
    mounted = re.findall(r'^/dev/disk([01]) on /mnt8 \(hfs, local, read-only\)$',serial,re.M)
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
    row['target'], = map(int,re.findall(r'^A1TAG-([01])-473$',serial,re.M))
    row['fsck'] = re.findall(r'^\*\* The (volume|container) /dev/rdisk[012](?:s[1-9])? appears to be OK\.$',serial,re.M)
    row['asr'], = map(int,re.findall(r'^A1ASR-(\d+)-989$',serial,re.M))
    post, = re.findall(r'^A1POST (/dev/disk[0-9s /a-z]+)$',serial,re.M)
    row['volumes'] = [int(n) for n in re.findall(r'/dev/disk2s(\d+)\b',post)]
    row['valid_target'] = 'Validating target...done' in serial
    row['source_validated'] = 'Validating source...done' in serial
    row['source_attempted'] = 'Validating source...' in serial
    row['attach_error'] = "Couldn't attach source image" in serial and 'Could not validate source - Device not configured' in serial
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


def validate(raw):
    rows = [json.loads(line) for line in raw.splitlines()]
    check([r['mode'] for r in rows]==list(MODES),'trial order')
    for row in rows:
        check(row['rc']==0 and row['root']=='md0' and row['single'] is True and row['sip'] is True,
              'guest launch')
        check(row['events'][:4]==['darwin21','hfs','swap','init'] and 'panic' not in row['events'] and
              row['pages']==131072 and row['launchd']>0 and row['back']==row['user']>=row['svc']>0,
              'guest state')
        sent,taken,dropped = row['fifo']
        check(sent==taken>0 and dropped==0,'input')
        total,same,matched,longest = row['samples']
        check(0<=same<total and 0<=longest<=matched<=total,'sampling')
        reads,n,rejected,disconnect = row['nbd']
        check(reads>0 and n>=512*reads and n%512==0 and rejected==0 and disconnect==1,'NBD session')
        check(row['size']==carrier.LENGTH and row['hfs'] is True,'original DMG file')
    info(rows[0])
    for target_row in rows[1:]:
        check_target(target_row)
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
    name = 'install-shadow.sh'
    binding = 'filecheck '+name+' '+sha256((root/name).read_bytes()).hexdigest()
    check(binding in (root/'run-a64.sh').read_text(encoding='ascii'),'shadow helper binding')


def verify():
    verify_shadow()
    rows = validate(LOG.read_text(encoding='ascii'))
    print('Monterey installation media',[(r['mode'],r['rd'],r['wr']) for r in rows])


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group()
    group.add_argument('--collect',type=Path,nargs=len(MODES),help=', '.join(MODES))
    group.add_argument('--ipsw',type=Path,help='verify a private 21G115 IPSW and the whole virtual file')
    args = p.parse_args()
    if args.ipsw:
        inspect(args.ipsw)
    elif args.collect:
        raw = ''.join(json.dumps(collect(path,mode),separators=(',',':'))+'\n'
                      for mode,path in zip(MODES,args.collect))
        validate(raw)
        print(raw,end='')
    else:
        verify()
