"""Verify 21G115 read-only mounts, process policy results and blank APFS media."""
import argparse
import json
import re
import plistlib
import struct
from pathlib import Path
import subprocess

from handoff import check
from check_a64 import aggregate
from monterey_report import summarize
from monterey_volumes import SOURCES, inspect, validate as validate_layout

MODES = ('os-read','os-tools','base-read','roles','role-store','role-small')
CORE = ('sbin/launchd','usr/lib/dyld','usr/libexec/configd')
DESKTOP = ('CoreServices/Finder.app/Contents/MacOS/Finder',
           'CoreServices/loginwindow.app/Contents/MacOS/loginwindow',
           'PrivateFrameworks/SkyLight.framework/Versions/A/Resources/WindowServer')
SIZES = {'os-read':[976336,2177216,1214560,22958944,2754560,221408],
         'base-read':[484816,735424,591968]}
TOOLS = ('usr/bin/uname','usr/bin/sw_vers')
CHECKSUMS = [[78922715,150480],[3098410067,150880]]
ROLES = [('Preboot',16),('Recovery',4),('VM',8)]
INSTALL = ('usr/sbin/diskutil','usr/sbin/asr','usr/libexec/diskarbitrationd',
           'System/Library/LaunchDaemons/com.apple.diskarbitrationd.plist')
INSTALL_SIZES = {'os':[1143776,999568,404752,732],'base':[553952,475280,191760,732]}
LOG = Path(__file__).with_name('m12-mount.log')


def driver_files(volume,name):
    specs = [('AppleVirtualGraphics','AppleBochVGAFB','IOPCIPrimaryMatch','0x11111234&0xFFFFFFFF'),
             ('AppleParavirtGPU','AppleParavirtGPUControl','IOPCIMatch','0xEEEE106B'),
             ('AppleVirtIO','AppleVirtIOPCITransport','IOPCIPrimaryMatch','0x00001af4&0x0000FFFF')]
    for bundle,key,prop,match in specs:
        prefix = 'System/Library/Extensions/'+bundle+'.kext/Contents/'
        meta = plistlib.loads(volume.get(prefix+'Info.plist').open().read())
        spec = meta['IOKitPersonalities'][key]
        check(meta['CFBundleExecutable']==bundle and spec['IOProviderClass']=='IOPCIDevice' and
              spec[prop]==match,'PCI match')
        try:
            node = volume.get(prefix+'MacOS/'+bundle)
        except FileNotFoundError:
            check(name=='base','missing system driver')
            continue
        check(name=='os','unexpected Base System driver executable')
        header = node.open().read(48)
        check(struct.unpack_from('>II',header)==(0xcafebabe,2) and
              [struct.unpack_from('>I',header,pos)[0] for pos in (8,28)]==[0x1000007,0x100000c],
              'universal driver architecture')


def offline(folder, cksum):
    """Optional independent read of two fixed, unencrypted installation images."""
    from dissect.apfs import APFS
    from dissect.util.stream import RangeStream
    validate_layout([inspect(folder/(name+'.raw'),name) for name in SOURCES])
    for name in SOURCES:
        _,_,first,last = SOURCES[name]
        with (folder/(name+'.raw')).open('rb') as fp:
            volume, = APFS(RangeStream(fp,first*512,(last-first+1)*512)).volumes
            check(int(volume.role)==1,'expected System')
            flags = int(volume.object.apfs_incompatible_features)
            check(flags==(0x21 if name=='base' else 1),'volume features')
            files = CORE
            if name=='os':
                files += tuple('System/Library/'+path for path in DESKTOP)
                for tool,expected in zip(TOOLS,CHECKSUMS):
                    node = volume.get(tool)
                    check(node.size==expected[1],'tool size')
                    data = node.open().read(node.size+1)
                    result = subprocess.check_output([cksum],input=data)
                    check(list(map(int,result.split()))==expected,'tool contents')
            check([volume.get(path).size for path in files]==SIZES[name+'-read'],'binary sizes')
            check([volume.get(path).size for path in INSTALL]==INSTALL_SIZES[name],'installer inventory')
            driver_files(volume,name)
            print(name,'offline contents match')


def inspect_roles(path,mode):
    from dissect.apfs import APFS
    size = (3 if mode=='roles' else 2)*(512<<20)
    check(path.is_file() and not path.is_symlink() and path.stat().st_size==size,'scratch size')
    with path.open('rb') as fp:
        header = fp.read(4096)
        check(header[32:36]==b'NXSB','scratch container')
        slots, = struct.unpack_from('<I',header,180)
        check(slots==size//(512<<20),'volume capacity')
        fp.seek(0)
        container = APFS(fp)
        check(container.block_size==4096 and container.block_count==size//4096,'geometry')
        pairs = [(v.name,int(v.role)) for v in container.volumes]
        check(pairs==ROLES[:1 if mode=='role-store' else slots],'unexpected scratch volumes')
        return slots,[role for _,role in pairs]


def transport(text):
    line, = re.findall(r'^reads=(\d+) bytes=(\d+) rejected=(\d+) disc=(\d+)$',text,re.M)
    return list(map(int,line))


def collect(path,mode):
    serial = (path/'serial').read_bytes().decode('utf8','replace').replace('\r','')
    row = summarize(path,'large')
    row['mode'] = mode
    row['samples'] = aggregate((path/'samples').read_text(encoding='ascii'))
    fifo, = re.findall(r'^fifo (\d+) (\d+) (\d+)$',(path/'counts').read_text(encoding='ascii'),re.M)
    row['fifo'] = list(map(int,fifo))
    row['sip'] = 'System Integrity Protection is engaged.' in serial
    row['single'] = '*** Single-user boot ***' in serial
    row['sequence'] = re.findall(r'^(A1[A-Z]+-(?:\d+-)?\d+)$',serial,re.M)
    if mode in ('roles','role-store','role-small'):
        row['limit_hit'] = 'no space for a new file system (slot 2, max 2)' in serial
        row['slots'],row['roles'] = inspect_roles(path/'roles.raw',mode)
        row['wrong_store'] = serial.count('newfs_apfs: /dev/disk0 is not an APFS container')
        checked = re.findall(r'^\*\* The (volume|container) /dev/rdisk([01](?:s[1-3])?) appears to be OK\.$',
                             serial,re.M)
        expected = [('volume','1s'+str(i+1)) for i in range(len(row['roles']))]
        check(checked==expected+[('container','0')],'checked volume and container devices')
        row['fsck'] = [kind for kind,_ in checked]
        return row
    row['nbd'] = transport((path/'nbd').read_text(encoding='ascii'))
    sealed, = re.findall(r'^/dev/disk1s1 on /mnt8 \(apfs, (sealed, )?local, read-only, journaled\)$',serial,re.M)
    row['readonly'] = True
    row['sealed'] = bool(sealed)
    row['unmounted'] = 'numMountedAPFSVolumes 0' in serial
    if mode=='os-tools':
        results = re.findall(r'^(\d+) (\d+) (usr/bin/(?:uname|sw_vers))$',serial,re.M)
        check(tuple(t for _,_,t in results)==TOOLS,'tool names')
        row['tools'] = [[int(c),int(n)] for c,n,_ in results]
        row['policy'] = ['hardened runtime not allowed in chroot' in serial,
                         'platform identifier not in trust cache' in serial and
                         bool(re.search(r'Security policy would not allow process: \d+, /mnt8/usr/bin/sw_vers',serial))]
        row['killed'] = serial.count('Killed: 9')
    else:
        items = re.findall(r'^A1STAT (\d+) (\S+)$',serial,re.M)
        check(tuple(t for _,t in items)==CORE+(DESKTOP if mode=='os-read' else ()),'paths')
        row['sizes'] = [int(n) for n,_ in items]
        row['version'] = all(re.search(r'<key>Product'+k+r'</key>\s*<string>'+re.escape(v)+r'</string>',serial)
                             for k,v in [('BuildVersion','21G115'),('Name','macOS'),('Version','12.6')])
        if mode=='base-read':
            row['apps'] = [('/mnt8/Applications/'+app+'.app') in serial for app in ('DiagsLoader','Safari')]
    return row


def validate(raw):
    rows = [json.loads(line) for line in raw.splitlines()]
    check([r['mode'] for r in rows]==list(MODES),'trial order')
    for row in rows:
        mode = row['mode']
        check(row['root']=='md0' and row['rc']==0 and row['pages']==131072 and
              row['events'][:4]==['darwin21','hfs','swap','init'] and
              'panic' not in row['events'] and row['launchd']>0,'recovery boot')
        check(row['single'] is True and row['sip'] is True,'single user with SIP')
        check(row['back']==row['user'] and row['user']>=row['svc']>0,'user activity')
        sent,taken,full = row['fifo']
        check(sent==taken>0 and full==0,'PL011 input')
        total,same,matched,longest = row['samples']
        check(0<=same<total and 0<=longest<=matched<=total,'register observations')
        if mode in ('roles','role-store','role-small'):
            control = mode=='role-store'
            small = mode=='role-small'
            count = 1 if control else (2 if small else 3)
            check(row['slots']==(3 if mode=='roles' else 2) and row['limit_hit'] is small,
                  'APFS volume limit')
            check(row['wrong_store']==(2 if control else 0),'store versus container')
            check(row['rd']>0 and row['wr']>0 and row['roles']==[n for _,n in ROLES[:count]],
                  'scratch APFS roles')
            steps = ['A1GUARD-0-451','A1PRE-0-403']
            if control:
                steps += ['A1REC-66-527','A1VM-66-589']
            else:
                steps += ['A1NX-0-533','A1REC-0-527','A1VM-73-589' if small else 'A1VM-0-589']
            check(row['sequence']==steps+['A1CHECK-0-713','A1END-899'],'scratch steps')
            check(row['fsck']==['volume']*count+['container'],'filesystem checks')
            continue
        check(row['readonly'] is True and row['unmounted'] is True and row['wr']==0 and
              row['mount_changes']==3 and row['rd']>0 and row['bytes']>=512*row['rd'],
              'read-only attachment')
        check(row['nbd']==[row['rd']+1,row['bytes']+512,0,1],'NBD/SCSI accounting')
        check(row['sealed'] is (mode=='base-read'),'APFS sealed mount flag')
        check('no_blob' in row['events'],'missing boot metadata')
        if mode!='base-read':
            check('system_mount' in row['events'] and 'no_group' in row['events'],'OS mount')
        if mode=='os-tools':
            check(row['tools']==CHECKSUMS,'cksum mismatch')
            check(row['killed']==2 and 'amfi' in row['events'] and
                  len(row['policy'])==2 and all(x is True for x in row['policy']),'policy rejection')
            middle = ['A1CRC-0-527','A1X-137-713','A1V-137-589']
        else:
            check(row['sizes']==SIZES[mode] and row['version'] is True,'release files')
            middle = ['A1L-0-253','A1PL-0-391','A1D-0-437' if mode=='os-read' else 'A1B-323']
            if mode=='base-read':
                check('base_mount' in row['events'] and row['apps']==[True,True],'Base System')
        check(row['sequence']==['A1M-0-221','A1CD-0-323']+middle+['A1U-0-377','A1END-889'],
              'command results')
    return rows


def verify():
    rows = validate(LOG.read_text(encoding='ascii'))
    print('A1 read-only mounts and temporary APFS volumes',
          [(row['mode'],row['rd'],row['wr']) for row in rows])


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--collect',type=Path,nargs=len(MODES),help=', '.join(MODES))
    group.add_argument('--offline',type=Path,help='private folder with os.raw and base.raw')
    parser.add_argument('--cksum',default='cksum',help='POSIX cksum executable for --offline')
    args = parser.parse_args()
    if args.collect:
        raw = ''.join(json.dumps(collect(path,mode),separators=(',',':'))+'\n'
                      for mode,path in zip(MODES,args.collect))
        validate(raw)
        print(raw,end='')
    elif args.offline:
        offline(args.offline,args.cksum)
    else:
        verify()
