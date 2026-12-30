"""Recover fixed APFS role, grouping and Apple tool outcomes without publishing identifiers."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import re
import struct

from check_a64 import aggregate
from handoff import check
from monterey_report import summarize

LOG = Path(__file__).with_name('groups.log')
MODES = ('role-pair','role-case','group-tools')
SIZE = 1536<<20


def describe(volumes):
    # Group identifiers are compared locally, never serialized.
    table = []
    groups = []
    for v in volumes:
        ob = v.object
        check(v.name in ('Preboot','A1System','A1Data'),'unknown name')
        group = bytes(ob.apfs_volume_group_id)
        check(len(group)==16,'group length')
        groups.append(group)
        table.append([int(ob.apfs_fs_index),v.name,int(v.role),any(group),int(ob.apfs_num_snapshots)])
    paired = (len(groups)==3 and any(groups[1]) and groups[1]==groups[2] and
              table[1][2]==1 and table[2][2]==64)
    return table,paired


def inventory(folder):
    from dissect.apfs import APFS
    p = folder/'roles.raw'
    check(p.is_file() and not p.is_symlink() and p.stat().st_size==SIZE,'test image')
    digest = sha256()
    with p.open('rb') as f:
        for chunk in iter(lambda:f.read(8<<20),b''):
            digest.update(chunk)
        check((folder/'disk-sha').read_bytes()==(digest.hexdigest()+'\n').encode(),'board hash')
        f.seek(0)
        nx = f.read(4096)
        check(nx[32:36]==b'NXSB' and struct.unpack_from('<I',nx,180)==(3,),'container slots')
        f.seek(0)
        apfs = APFS(f)
        check(apfs.block_size==4096 and apfs.block_count==SIZE//4096,'container geometry')
        return describe(apfs.volumes)


def collect(folder,mode):
    serial = (folder/'serial').read_bytes().decode('utf8','replace').replace('\r','')
    row = summarize(folder,'large')
    row.update(mode=mode,sip='System Integrity Protection is engaged.' in serial,
               single='*** Single-user boot ***' in serial,
               samples=aggregate((folder/'samples').read_text(encoding='ascii')))
    lines = (folder/'counts').read_text(encoding='ascii')
    fifo, = re.findall(r'^fifo (\d+) (\d+) (\d+)$',lines,re.M)
    row['fifo'] = list(map(int,fifo))
    row['sequence'] = re.findall(r'^(A1[A-Z]+-(?:\d+-)?\d+)$',serial,re.M)
    if mode=='group-tools':
        tools(row,serial,folder)
        return row
    row['volumes'],row['paired'] = inventory(folder)
    names, = re.findall(r'^A1DISKS ([a-z0-9/ ]+)$',serial,re.M)
    check(names.split()==['/dev/disk0','/dev/disk1']+
          ['/dev/disk1s%d'%(i+1) for i in range(len(row['volumes']))],'volume nodes')
    row['fsck'] = re.findall(r'^\*\* The (?:volume|container) /dev/rdisk(0|1s[1-3]) appears to be OK\.$',
                             serial,re.M)
    return row


def check_pair(row):
    check(row['sequence']==['A1GUARD-0-451','A1PRE-0-403','A1NX-0-533','A1SYS-0-583','A1DATA-0-689',
                            'A1MAP-901','A1CHECK-0-713','A1END-899'],'role probe sequence')
    check(row['fsck']==['1s1','1s2','1s3','0'],'volume checks')
    system,data = (448,640) if row['mode']=='role-pair' else (1,64)
    expected = [[0,'Preboot',16,False,0],[1,'A1System',system,False,0],[2,'A1Data',data,False,0]]
    check(row['volumes']==expected and row['paired'] is False,'role or group status')
    check(all(item[3] is False for item in row['volumes']),'group flags')
    check(row['rd']>0 and row['bytes']>=512*row['rd'] and row['wr']>0,'scratch I/O')


def tools(row,serial,folder):
    row['same_disk'] = ((folder/'before').read_bytes()==b'verified\n' and
                        (folder/'checked').read_bytes()==b'identical\n')
    row['mounted'] = '/dev/disk1s2 on /mnt8 (apfs, local, read-only, journaled)' in serial.splitlines()
    row['unmounted'] = 'numMountedAPFSVolumes 0' in serial
    row['executable'], = map(int,re.findall(r'^A1TOOL (\d+)$',serial,re.M))
    beginning, = re.finditer('^A1PATH-0-649$',serial,re.M)
    result, = re.finditer(r'^A1GROUP-(\d+)-767$',serial,re.M)
    message = serial[beginning.end():result.start()]
    row['invocation'] = '/mnt8/usr/sbin/diskutil apfs listVolumeGroups' in message
    row['access'] = 'Security policy would not allow process:' in message
    row['untrusted'] = 'platform identifier not in trust cache' in message
    row['arbitration'] = 'DiskArbitration' in message or 'Disk Arbitration' in message
    probe, = re.finditer(r'^A1PROBE-\d+-1003$',serial,re.M)
    row['name_read'] = 'Macintosh HD' in serial[result.end():probe.start()].splitlines()
    row['killed'] = 'Killed: 9' in message
    row['unsealed'] = 'Cannot validate a seal on the unsealed volume /dev/rdisk1s2' in serial
    row['group_code'] = int(result[1])
    row['probe_code'], = map(int,re.findall(r'^A1PROBE-(\d+)-1003$',serial,re.M))
    row['check_code'], = map(int,re.findall(r'^A1SEAL-(\d+)-1121$',serial,re.M))


def check_tools(row):
    check(row['sequence']==['A1M-0-221','A1CD-0-323','A1PATH-0-649','A1GROUP-137-767',
                            'A1PROBE-255-1003','A1U-0-377','A1SEAL-65-1121','A1END-889'],'tools sequence')
    for k in ('same_disk','mounted','unmounted','invocation','access','untrusted','killed','name_read','unsealed'):
        check(row[k] is True,k)
    check(row['rd']>0 and row['bytes']>=512*row['rd'] and row['wr']==0 and row['mount_changes']==3,
          'read-only run')
    check(row['arbitration'] is False and row['executable']==1143776 and
          (row['group_code'],row['probe_code'],row['check_code'])==(137,255,65),'tool outcomes')
    check({'amfi','system_mount','no_group'}<=set(row['events']),'APFS or policy evidence')


def validate(raw):
    rows = [json.loads(line) for line in raw.splitlines()]
    check([r['mode'] for r in rows]==list(MODES),'trial order')
    for row in rows:
        check(row['root']=='md0' and row['rc']==0 and row['pages']==131072 and
              row['events'][:4]==['darwin21','hfs','swap','init'] and 'panic' not in row['events'] and
              row['launchd']>0 and row['single'] is True and row['sip'] is True,'recovery session')
        check(row['back']==row['user']>=row['svc']>0,'guest activity')
        sent,taken,full = row['fifo']
        check(sent==taken>0 and full==0,'PL011 input loss')
        total,same,matched,longest = row['samples']
        check(0<=same<total and 0<=longest<=matched<=total,'sampling')
        if row['mode']=='group-tools':
            check_tools(row)
        else:
            check_pair(row)
    return rows


def verify():
    rows = validate(LOG.read_text(encoding='ascii'))
    print('APFS role probes',[(r['mode'],r['rd'],r['wr']) for r in rows])


if __name__=='__main__':
    p = ArgumentParser(description=__doc__)
    p.add_argument('--collect',type=Path,nargs=len(MODES),help=', '.join(MODES))
    args = p.parse_args()
    if args.collect:
        raw = ''.join(json.dumps(collect(folder,mode),separators=(',',':'))+'\n'
                      for mode,folder in zip(MODES,args.collect))
        validate(raw)
        print(raw,end='')
    else:
        verify()
