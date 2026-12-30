"""Check only fixed milestones, counters and diagnostics from private recovery runs."""
from pathlib import Path
import json
import re
import struct
import argparse

from check_cycle import digest
from check_panel import manifest
from handoff import check
from monterey import RAM_SHA
from monterey_report import summarize
from prepare_console import arguments, PAGES

ROOT = Path(__file__).resolve().parent
MODES = ('single','tty','console','inventory','blank','scratch','direct','icount')
SOURCES = ('hfs-init.c','build-hfs.sh','build-loop.sh','run-single.sh',
           'run-recovery-tools.sh','prepare_console.py','recovery_catalog.py','scratch-geometry.sh')
BINARIES = ('hfs.Image','hfs.cpio','scratch.cpio','direct.cpio')
CHAIN = ('IOBlockStorageDriver','IOSCSIPeripheralDeviceType00','IOUSBMassStorageDriver',
         'IOUSBHostInterface','AppleUSB30XHCIPort','AppleUSBXHCIPCI')


def geometry(data):
    check(len(data)==16, 'geometry length')
    magic,block,count = struct.unpack('<4sIQ', data)
    if data==b'\n'*16:
        return ['tag']
    if data==b'\0'*16:
        return [0,0]
    check(magic==b'NXSB' and block==4096 and block*count==1<<30, 'scratch geometry')
    return [block,count]


def disk_path(serial):
    # Only accept the ordered device ancestry belonging to disk0, never a path in ls output.
    section = re.search(r'^entering show_service_nodes\ndisk0\n(.*?)^----$', serial, re.M|re.S)
    if not section:
        return False
    matches = re.findall(r'^(\w+) RegistryID ',section[1],re.M)
    return tuple(x for x in matches if x in CHAIN)==CHAIN


def read_trial(path, mode):
    check(mode in MODES,'trial mode')
    row = summarize(path,'large')
    serial = (path/'serial').read_bytes().decode('utf8','replace').replace('\r','')
    counts = (path/'counts').read_text(encoding='ascii')
    row.update(mode=mode, sip='System Integrity Protection is engaged.' in serial,
               single='*** Single-user boot ***' in serial,
               shell=bool(re.search(r'\[\d+\(sh\)\]',serial)),
               echo='echo $((9*9))' in serial, disk=disk_path(serial),
               result=bool(re.search(r'(^|\n)(?:A1LOCAL-30|81)\s*(?:\n|$)',serial)),
               version=bool(re.search(r'^Darwin 21\.6\.0 arm64$',serial,re.M)),
               nodes=sorted(re.findall(r'^[bc][-rwx]{9} .*/dev/(console|disk0|md0)$',serial,re.M)),
               no_disk1='ls: /dev/disk1: No such file or directory' in serial,
               tags=re.findall(r'^A1SCRATCH-(tag|created|checked)$',serial,re.M))
    if mode in ('blank','scratch','direct','icount'):
        row['geometry'] = geometry((path/'geometry').read_bytes())
    if mode in ('direct','icount'):
        progress = [list(map(int,z)) for z in re.findall(
            r'^progress (\d+) (\d+) (\d+) (\d+) (\d+)$',counts,re.M)]
        check(progress and all(line[0]==1000*(i+1) for i,line in enumerate(progress)), 'progress')
        row['last_progress'] = progress[-1]
    row['early'] = 'Early boot complete. Continuing system boot.' in serial
    row['scheduled'] = any('(system/org.rockintosh.scratch)' in line and
                           'service state: spawn scheduled' in line for line in serial.splitlines())
    row['jobs'] = []
    row['exit'] = {}
    for label,program in (('devices','ls'),('version','uname'),('scratch','bash' if mode in ('direct','icount') else 'sh')):
        service = [s for s in serial.splitlines() if '(system/org.rockintosh.'+label+' [' in s]
        if any('Successfully spawned '+program+'[' in x for x in service):
            row['jobs'].append(label)
        exits = re.findall(r'exited due to exit\((\d+)\)', '\n'.join(service))
        if exits:
            value, = exits
            row['exit'][label] = int(value)
    row['fifo'] = []
    if mode in ('tty','console'):
        record, = re.findall(r'^pushed (\d+) read (\d+) full (\d+)$',counts,re.M)
        row['fifo'] = list(map(int,record))+[len(re.findall('^pop ',counts,re.M))]
    return row


def validate(raw):
    rows = [json.loads(line) for line in raw.splitlines()]
    check([r['mode'] for r in rows]==list(MODES),'run order')
    for r in rows:
        mode = r['mode']
        single = mode in ('single','tty','console')
        disk = mode in ('blank','scratch','direct','icount')
        check(r['rc']==124 and r['root']=='md0' and r['pages']==131072 and r['sip'] is True,
              'boot configuration')
        check(r['events'][:4]==['darwin21','hfs','swap','init'] and r['launchd']>0 and
              not set(r['events']).intersection({'amfi','panic','root_rejected','pid1_killed'}),
              'boot milestones')
        check(r['user']>=5000 and abs(r['user']-r['back'])<=1 and 2500<r['svc']<r['back'],
              'user execution')
        check(r['single'] is single and r['echo'] is (mode=='console') and not r['result'],
              'single-user result')
        if single:
            check(r['shell'] and not r['events'][4:], 'single-user startup')
        if mode in ('direct','icount'):
            n,user,svc,rd,wr = r['last_progress']
            total = r['boot']+r['kernel']+r['user']
            check(n%1000==0 and 0<=total-n<1000 and user<=r['user'] and svc<=r['svc']
                  and rd<=r['rd'] and wr<=r['wr'], 'progress vs counters')
        scheduled = mode in ('scratch','icount')
        check(r['scheduled'] is scheduled, 'scratch job scheduling')
        if mode=='icount':
            check(r['early'] and not r['events'][4:] and
                  r['last_progress']==[9000,5970,3654,7,0], 'instruction clock startup limit')
        if mode=='direct':
            check(r['early'] and not r['events'][4:] and
                  r['last_progress']==[15000,6496,3271,7,0], 'direct startup limit')
        if mode in ('inventory','blank','scratch'):
            check('restore_running' in r['events'] and 'tmpfs_request' in r['events'], 'restore jobs')
        check(r['fifo']=={'tty':[16,0,1,0],'console':[16,15,0,3]}.get(mode,[]), 'input counters')
        jobs = {'inventory':['devices','version'],'blank':['devices','version'],
                'scratch':['scratch']}
        check(r['jobs']==jobs.get(mode,[]),'diagnostic jobs')
        blank = mode=='blank'
        check(r['version'] is blank and r['no_disk1'] is blank, 'utility output')
        check(r['nodes']==(['console','disk0','md0'] if blank else []), 'device listing')
        check(r['disk'] is (mode in ('blank','scratch')), 'USB storage ancestry')
        check(r['exit']==({'devices':1,'version':0} if blank else {}) and not r['tags'],
              'command status')
        check((r['rd'],r['bytes'],r['wr'])==((7,4608,0) if disk else (0,0,0)), 'storage counts')
        if disk:
            check(r['geometry']==([0,0] if blank else ['tag']), 'disk marker')
    return rows


def verify(build=None,inputs=None):
    items = manifest('recovery-tools.sha')
    check(set(items)==set(SOURCES+BINARIES+('recovery-tools.log',)), 'recovery manifest')
    for name in SOURCES+('recovery-tools.log',):
        check(digest(ROOT/name)==items[name], name)
    script = (ROOT/'run-recovery-tools.sh').read_text(encoding='ascii')
    check(RAM_SHA in script,'private restore disk binding')
    for name in BINARIES:
        check(items[name] in script,'preparation binding')
        if build and (build/name).exists():
            check(digest(build/name)==items[name], name)
    for mode,(_,val) in PAGES.items():
        check(val in (ROOT/'run-single.sh').read_text(encoding='ascii'), 'console binding')
        if inputs:
            arguments((inputs/'large.args').read_bytes(),mode)
    rows = validate((ROOT/'recovery-tools.log').read_text(encoding='ascii'))
    print('21G115 recovery tool runs',len(rows),'USB block paths',sum(r['disk'] for r in rows))


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--collect',type=Path,nargs=len(MODES),help='folders in order '+', '.join(MODES))
    p.add_argument('--inputs',type=Path)
    p.add_argument('--build',type=Path)
    a = p.parse_args()
    if a.collect:
        rows = [read_trial(path,mode) for path,mode in zip(a.collect,MODES)]
        raw = ''.join(json.dumps(r,separators=(',',':'))+'\n' for r in rows)
        validate(raw)
        print(raw,end='')
    else:
        verify(a.build,a.inputs)
