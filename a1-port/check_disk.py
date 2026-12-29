"""Cross-check RAM-backed XNU comparisons and the separate eMMC write witness."""
import argparse
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re

from handoff import check
import check_root
import volume

BASE = Path(__file__).resolve().parent
ARGS = '2354ba3e774a62b8a2d8b73ce01724100775e1c281e8e9abe976cec6508682c9'
CODE = '8aa13de4485c83591b722dc831dc6c9315e1b63c4e8ed0e7c1bd04050eab7761'
FS = {'apfs':(375390208,'disk1s1','ramdisk',65,257024),
      'hfs':(33554432,'disk0s1','A1EMPTY',20,65024)}
RUNS = [f'{fs}_{mode}' for fs in FS for mode in ('ro','rw')]
READS = {'apfs':'948961c65601081f7845149449ba0b91fe3180971ae706a024986866baa4586f',
         'hfs':'d4d12b1bee93672fcdfe1b9c8d66360a9260e977f11afbba87f93cabeb9e0038'}
DEVICE = '/machine/peripheral/a1disk/virtio-backend'
KEYS = 'rd_operations wr_operations flush_operations rd_bytes wr_bytes wr_highest_offset'.split()
ZERO = 'failed_rd_operations failed_wr_operations failed_flush_operations unmap_operations rd_merged wr_merged'.split()
FIRST = ('R 0 8','R 733176 8')
SITES = ('R 2048 8','R 733168 8')
REQUESTS = {'guard':FIRST, 'rw': FIRST+SITES+('W 2048 8','W 733168 8')+SITES+FIRST,
            'ro':FIRST+SITES+FIRST}


@lru_cache(maxsize=3)
def expected_image(stage):
    """Hash the entire sparse file independently, without saving a disk image."""
    check(stage in (0,1,2),'test phase')
    h = sha256()
    zero = bytes(1<<20)
    def block(site):
        if stage!=2:
            return bytes(4096)
        return bytes((i*37+(i//32)*13+91+site*113)%256 for i in range(4096))
    h.update(b'A1-BLOCK-BEGIN-v1\n'.ljust(1<<20,b'\0'))
    h.update(block(0).ljust(1<<20,b'\0'))
    for _ in range(355):
        h.update(zero)
    h.update(zero[:-8192])
    h.update(block(1))
    h.update((b'A1-BLOCK-END-v1\n' if stage else b'').ljust(4096,b'\0'))
    return h.hexdigest()


def features(info, key):
    return {v.split(':')[0] for v in info[key]['dev-features']}


def qmp(folder, size, direct):
    rows = [json.loads(s) for s in (folder/'qmp').read_text().splitlines() if s]
    order = (['caps','STOP','pause','disk','device','after','SHUTDOWN','quit'] if direct else
             ['caps','ready','disk','before','offered','RESUME','go','live','STOP',
              'pause','stopped','device','after','SHUTDOWN','quit'])
    check(rows[0]['QMP']['version']['qemu']=={'major':11,'minor':1,'micro':4} and
          [row.get('id',row.get('event')) for row in rows[1:]]==order and
          all('error' not in row for row in rows),'QMP exchange')
    r = {row['id']:row['return'] for row in rows if 'id' in row}
    events = {row['event']:row for row in rows if 'event' in row}
    check(events['SHUTDOWN']['data']=={'guest':False,'reason':'host-qmp-quit'}, 'guest shutdown')
    check(len(r['disk'])==len(r['after'])==1,'drive count')
    disk, after = r['disk'][0], r['after'][0]
    detail = disk['inserted']
    check(disk['device']==after['device']=='drive0' and disk['qdev']==after['qdev']==DEVICE and
          disk['io-status']=='ok' and detail['image']['virtual-size']==size and
          detail['drv']=='raw' and detail['active'] and detail['backing_file_depth']==0 and
          not detail['cache']['no-flush'] and detail['cache']['direct'] is direct and
          detail['node-name']==after['node-name'], 'backend')
    dev = r['device']
    accepted = features(dev,'guest-features')
    advertised = features(dev,'host-features')
    status = {v.split(':')[0] for v in dev['status']['statuses']}
    check(dev['started'] and not dev['broken'] and dev['name']=='virtio-blk' and
          dev['device-id']==2 and dev['num-vqs']==1 and accepted<=advertised and
          status=={'VIRTIO_CONFIG_S_'+s for s in ['ACKNOWLEDGE','DRIVER','FEATURES_OK','DRIVER_OK']},
          'device readiness')
    ms = 0
    if not direct:
        check([r[k]['status'] for k in ['ready','live','stopped']]==['prelaunch','running','paused'],
              'run state')
        check(len(r['before'])==1 and r['before'][0]['node-name']==after['node-name'] and
              all(r['before'][0]['stats'][key]==0 for key in KEYS+ZERO),'nonzero starting counters')
        check(not r['offered']['started'] and features(r['offered'],'host-features')==advertised,
              'startup features')
        def micros(name):
            stamp = events[name]['timestamp']
            return stamp['seconds']*1000000+stamp['microseconds']
        ms = (micros('STOP')-micros('RESUME'))//1000
    check(all(after['stats'][key]==0 for key in ZERO),'I/O failures or merged requests')
    return dict(read_only=detail['ro'],offered_ro='VIRTIO_BLK_F_RO' in advertised,
                accepted_ro='VIRTIO_BLK_F_RO' in accepted,flush='VIRTIO_BLK_F_FLUSH' in accepted,
                direct=direct,interval_ms=ms,stats={key:after['stats'][key] for key in KEYS})


def collect_xnu(path, name, *, cap=536870912):
    fs, mode = name.split('_')
    size, root, label, _, _ = FS[fs]
    report = (path/'report').read_text().splitlines()
    check(report == [f'fs={fs} mode={mode} size={size}', f'file_limit={cap}',
                     f'fd={0 if mode=="ro" else 2} tmpfs=1 isolated_copy=1',
                     'changed=0 original=verified removed=1',f'root={root} volume={label} panic=0'],
          'copy access, volume, integrity or cleanup')
    m = re.fullmatch(r'done=(\d+) errors=0 bad=0 boot=11 kern=(\d+) user=0 back=0 svc=0',
                     (path/'counts').read_text().strip())
    check(m,'error or change in EL0 counters')
    ops = (path/'io').read_text().splitlines()
    total = 0
    for line in ops:
        match = re.fullmatch(r'R (\d+) ([1-9]\d*)',line)
        check(match and (int(match[1])+int(match[2]))*512<=size,'out-of-bounds read or new write')
        total += int(match[2])*512
    record = check_root.parse((path/'api').read_text())
    samples=record['states']
    check(record['samples']>record['irq_samples']>500 and len(samples)>10 and
          record['calls']['IOFindBSDRoot']==[1,samples[0][0],samples[0][0]] and
          0<=record['elapsed_ms']-samples[-1][0]<7000 and
          samples[0][1]=='IOFindBSDRoot' and samples[0][3]==0 and
          all(s[4]==0 and s[5]==1 for s in samples),'root directory state')
    first = next((s[0] for s in samples if s[3]),None)
    check(first and all(s[3]==int(s[0]>=first) for s in samples) and
          all(0<=b[0]-a[0]<7000 for a,b in zip(samples,samples[1:])),'root device or sample gap')
    hits, start, end = record['calls']['vfs_init_io_attributes']
    check(hits==1 and start==end and first<=start<=samples[-1][0],'VFS entry')
    return dict(volume=label,root=root,unchanged=True,cap=cap,fd=0 if mode=='ro' else 2,
                io_sha=sha256(('\n'.join(ops)+'\n').encode()).hexdigest(),reads=len(ops),
                bytes=total,done=int(m[1]),kernel=int(m[2]),el0=0,samples=record['samples'],
                failed=record['failed'],block_ms=first,vfs_ms=start,final_ms=samples[-1][0],
                rootvnode=False,device=qmp(path,size,False))


def witness_lines(images):
    a,b,c=images
    return [f'size=375390208 mount=179:8 type=ext4 partial={a}',
            'A1BLK guard failed','mode=guard flags=02600002 mount=verified inode=verified',
            f'after={a}',f'first={b}','A1BLK rw reads=8 writes=2 flush=1 verified=8192',
            'mode=rw flags=02600002 mount=verified inode=verified',f'after={c}',
            'A1BLK ro reads=6 writes=0 flush=0 verified=8192',
            'mode=ro flags=02600000 mount=verified inode=verified',f'after={c}',
            'separate_processes=verified','cleanup=verified']


def collect(raw):
    xnu={k:collect_xnu(raw/k,k) for k in RUNS}
    p=raw/'witness'
    witness={'report':(p/'report').read_text().splitlines()}
    for mode in REQUESTS:
        witness[mode] = dict(io=(p/mode/'io').read_text().splitlines(),
                             device=qmp(p/mode,375390208,True))
    data = dict(xnu=xnu,witness=witness)
    validate(data)
    return data


def verify_device(d,mode,direct,reads,size):
    ro = mode=='ro'
    check(set(d)==set('read_only offered_ro accepted_ro flush direct interval_ms stats'.split()),
          'device fields')
    check(d['read_only'] is ro and d['offered_ro'] is ro and d['accepted_ro'] is ro and
          d['direct'] is direct and d['flush'] is True,'permission mismatch')
    check((d['interval_ms']==0 if direct else 119900<=d['interval_ms']<=123000),'window')
    writes=2 if direct and mode=='rw' else 0
    expected=(reads,writes,int(writes>0),size,writes*4096,375386112 if writes else 0)
    check(d['stats']==dict(zip(KEYS,expected)),'block accounting')


def validate(data):
    check(set(data)=={'xnu','witness'} and set(data['xnu'])==set(RUNS),'run set')
    xnu=data['xnu']
    for fs,(size,root,label,n,amount) in FS.items():
        for mode in ('ro','rw'):
            r=xnu[fs+'_'+mode]
            check(set(r)==set(('volume root unchanged cap fd io_sha reads bytes done kernel el0 '
                               'samples failed block_ms vfs_ms final_ms rootvnode device').split()),
                  'observation fields')
            check(r['root']==root and r['volume']==label and r['unchanged'] is True and
                  r['cap']>=size and r['fd']==(0 if mode=='ro' else 2),'storage record')
            check(r['reads']==r['done']==n and r['bytes']==amount and r['kernel']>1000 and
                  r['el0']==r['failed']==0 and r['samples']>500 and r['rootvnode'] is False and
                  0<r['block_ms']<=r['vfs_ms']<r['final_ms'] and
                  113000<=r['final_ms']<=123000,'boot or root evidence')
            verify_device(r['device'],mode,False,n,amount)
        a,b=xnu[fs+'_ro'],xnu[fs+'_rw']
        check(a['io_sha']==b['io_sha']==READS[fs] and
              (a['block_ms'],a['kernel'])!=(b['block_ms'],b['kernel']),'read sequence or duplicated run')
    w=data['witness']
    check(set(w)==set(REQUESTS)|{'report'},'witness set')
    for mode,ops in REQUESTS.items():
        check(set(w[mode])=={'io','device'},'witness fields')
        check(w[mode]['io']==[*ops,f'done={len(ops)+int(mode=="rw")} errors=0'],'test operations')
        n=sum(line.startswith('R ') for line in ops)
        verify_device(w[mode]['device'],mode,True,n,n*4096)
    check(w['report']==witness_lines([expected_image(i) for i in range(3)]),
          'independent full-file comparison or cleanup')


def verify(build=None):
    data=json.loads((BASE/'disk.log').read_text(encoding='ascii'))
    validate(data)
    check(sha256(volume.args('disk0s1',167212)).hexdigest()==ARGS,'HFS profile')
    def entries(name):
        return (BASE/name).read_text(encoding='ascii').splitlines()
    files=[row for row in entries('smp.sha') if not row.split('  ')[1].startswith('smp/')]
    check(entries('disk.sha')==files+[ARGS+'  hfs-msi.args',
          '54077f0fe90dbc1c81090b95adcc4fa78d67e1443188d20858decd338f1093f2  storage/empty.img',
          check_root.PLUGIN+'  root.so'],'disk manifest')
    check(entries('witness.sha')==[row for row in files if row.split('  ')[1] in
          {'volume/input-qemu','usb-run/libfdt.so.1','usb-run/libnettle.so.8'}]+[CODE+'  block-test.bin'],
          'witness manifest')
    if build:
        check(sha256((build/'block-test.bin').read_bytes()).hexdigest()==CODE,'witness code')
    print('A1 disk: 4 XNU mounts, no writes, 8192 test bytes flushed and reopened on eMMC')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--collect',type=Path)
    p.add_argument('--build',type=Path)
    p.add_argument('--hfs-args',type=Path)
    a=p.parse_args()
    if a.collect:
        print(json.dumps(collect(a.collect),sort_keys=True,indent=2))
    elif a.hfs_args:
        with a.hfs_args.open('xb') as f:
            f.write(volume.args('disk0s1',167212))
    else:
        verify(a.build)
