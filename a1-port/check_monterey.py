"""Check the redacted A1 21G115 evidence, and optionally the local products."""
from pathlib import Path
from hashlib import sha256
import json
import re

from handoff import check
import monterey as mt
from monterey_report import MODES, EVENTS

ROOT = Path(__file__).resolve().parent
BUILDS = {'monterey-view.elf':'monterey-view.elf','boot.bin':'monterey.bin','vm.bin':'monterey-vm.bin','ctx.bin':'monterey-ctx.bin',
          'context-test.bin':'context-test.bin','os.bin':'monterey-os.bin'}


def observations(raw):
    rows=[json.loads(line) for line in raw.splitlines()]
    check(tuple(r['mode'] for r in rows)==MODES,'run order or missing run')
    check(rows[0]=={'mode':'context-check','events':['context_ok']},'context test')
    for row in rows[1:]:
        mode=row['mode']
        events=set(row['events'])
        check('darwin21' in events and events<=set(EVENTS),'build or events')
        fields='boot kernel user back svc clock rd bytes wr launchd root_node rc pages mount_changes'.split()
        check(all(type(row[k]) is int and row[k]>=0 for k in fields),'negative count')
        check(row['boot']>=4 and row['kernel']>100 and row['clock']>0 and row['wr']==0,
              'init, timer or disk write')
        check(row['svc']<=row['back']<=row['user'],'EL0 counts')
        apfs=mode in ('os','volume','object','mapped','base')
        disk=apfs or mode=='usb'
        root='disk1s1' if apfs else 'disk0' if disk else '-' if mode=='empty' else 'md0'
        check(row['root']==root and ('hfs' in events)==(root in ('disk0','md0')),'root')
        check((row['rd']>0)==disk and (row['bytes']>0)==disk and row['bytes']%512==0,
              'sector accounting')
        check(row['rc']==(0 if 'panic' in events else 124),'termination')
        check(('panic' in events)==(apfs or mode=='ctx-ram'),'guest panic')
        if mode=='ram-observe':
            check([p[1] for p in row['platform']]==['wait_match'],'baseline wait')
        if mode in ('vm-ram','ctx-ram','recovery','large','panel'):
            p=row['platform']
            check([v[1] for v in p]==['wait_match','returned'] and 0<p[0][0]<p[1][0],
                  'service return')
            check('swap' in events,'root progress')
        if mode=='vm-ram':
            check('hvc3' in events and 'init' not in events,'missing context control')
        if mode=='ctx-ram':
            check({'init','amfi','pid1_killed'}<=events,'missing cache control')
        if mode=='panel':
            check({'init','restore_running'}<=events and row['svc']>0 and row['launchd']>0,
                  'booted panel')
            check(row['pages']==131072 and 0<row['view_after_s']<=88 and
                  row['submitted']>=row['presented']==row['matched']>0 and
                  not row['contacts'] and not row['acknowledged'],'DSI presentation')
        elif mode in ('recovery','large'):
            check({'init','restore_running'}<=events and not events & {'amfi','pid1_killed','hvc3'},
                  'launchd evidence')
            check('tmpfs_request' in events and ('tmpfs_failed' in events)==(mode=='recovery'),
                  'tmpfs outcome')
            check(row['mount_changes']==(1 if mode=='recovery' else 2)
                  and row['pages']==(65536 if mode=='recovery' else 131072),'DRAM case')
            check(row['launchd']>0 and row['root_node']>0 and row['svc']>0,'user progress')
        else:
            check(row['user']==row['launchd']==0,'unexpected user run')
        if mode=='base':
            check({'base_name','nx_check','missing_snapshot_data'}<=events and
                  row['pages']==131072,'base container check')
        elif apfs:
            check({'root_rejected','system_mount','no_group'}<=events,'system volume result')
    return {r['mode']:r for r in rows}


def verify(build=None,inputs=None):
    checks={}
    for line in (ROOT/'monterey.sha').read_text().splitlines():
        digest,name=line.split('  ')
        check(re.fullmatch('[0-9a-f]{64}',digest) and name not in checks,'hash format')
        checks[name]=digest
    runs=observations((ROOT/'monterey.log').read_text(encoding='ascii'))
    if build:
        for key,file in BUILDS.items():
            check(sha256((build/file).read_bytes()).hexdigest()==checks[key],'build '+file)
    if inputs:
        images=mt.prepare(inputs)
        for name in checks:
            if name.startswith(('base.','mapped.')) and not (inputs/'base.adt').exists():
                continue
            if not name.endswith(('.raw','.img','.tc','.adt','.args','.payload')):
                continue
            file=inputs/name
            check(file.is_file() and not file.is_symlink(),'private file '+name)
            digest=sha256()
            with file.open('rb') as fp:
                for data in iter(lambda:fp.read(4<<20),b''):
                    digest.update(data)
            check(digest.hexdigest()==checks[name],'private hash '+name)
            if name in images:
                check(file.read_bytes()==images[name],'generator '+name)
    print('21G115: recovery launchd and restored_external, EL0 SVC',
          runs['recovery']['svc'],runs['large']['svc'],'- no authenticated system root')


if __name__=='__main__':
    verify()
