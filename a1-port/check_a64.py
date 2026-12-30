"""Distill only test results from local single-core TCG runs on the A1."""
from pathlib import Path
import argparse
import json
import re

from handoff import check
from a64_jobs import EXPECTED_BYTES
from check_cycle import digest
from check_panel import manifest
from check_recovery_tools import read_trial
from monterey_report import summarize

ROOT = Path(__file__).resolve().parent
PROBES = ('old-probe','new-probe','old-ctx','new-ctx')
MODES = PROBES+('a64','writer','reader','stock','terminal','survey')
SOURCE = ('a64_jobs.py','a64-clean.sh','a64-test.S','a64_profile.py','build-m12-a64.sh','build-m12-io.sh','run-a64.sh')
PROGRAMS = ('m12-io-qemu','m12-a64-qemu','a64-test.bin','context-test.bin','writer.cpio','reader.cpio')


def aggregate(raw):
    total = matched = run = longest = same = 0
    last = False
    for line in raw.splitlines():
        m = re.fullmatch(r'sample (\d+) ([012]) ([01]) ([01]) ([01])',line)
        check(m is not None, 'invalid sample')
        n,el,mask,equal,pattern = map(int,m.groups())
        total += 1
        check(n==total and (n!=1 or not equal), 'sample order')
        check(not pattern or el==mask==1, 'unexpected state')
        same += equal
        matched += pattern
        run = (run+1 if equal and last else 1) if pattern else 0
        longest = max(run,longest)
        last = bool(pattern)
    check(total>0, 'no samples')
    return [total,same,matched,longest]


def collect_one(path,mode):
    check(mode in MODES,'mode')
    serial = (path/'serial').read_bytes().decode('utf8','replace').replace('\r','')
    if mode in PROBES:
        if mode.endswith('ctx'):
            summarize(path,'context-check')
            return dict(mode=mode,roundtrip=True)
        pair, = re.findall(r'^A1SCTLR el012=([12]{3}) cases=([0123]{4}) other=same restored=yes$',serial,re.M)
        check('FAIL' not in serial,'probe failure')
        return dict(mode=mode,el012=pair[0],cases=pair[1],restored=True)
    if mode in ('terminal','survey'):
        row = summarize(path,'large')
        counts = (path/'counts').read_text(encoding='ascii')
        fifo, = re.findall(r'^fifo (\d+) (\d+) (\d+)$',counts,re.M)
        row['fifo'] = list(map(int,fifo))
        row['prompt'] = serial.count('localhost:/ root#')
        if mode=='survey':
            row['sequence'] = re.findall(r'^(A1ENV-406|A1ASR-\d+-648|A1NEW-\d+-403|A1END-731)$',serial,re.M)
            row['help'] = [bool(re.search(pattern,serial,re.I|re.M)) for pattern in
                           (r'\basr\s+restore\b',r'^newfs_apfs:\s+\[')]
        row['single'] = '*** Single-user boot ***' in serial
        row['sip'] = 'System Integrity Protection is engaged.' in serial
        row['answers'] = re.findall(r'^(A1SUM-419|Darwin 21\.6\.0 arm64|A1OK-55)$',serial,re.M)
    else:
        row = read_trial(path,'direct')
    if mode in ('writer','reader'):
        service = [s for s in serial.splitlines() if '(system/org.rockintosh.'+mode+' [' in s]
        check(any('Successfully spawned bash[' in x for x in service),'media job spawn')
        exitcode, = re.findall(r'exited due to exit\((\d+)\)', '\n'.join(service))
        row['exit'] = {mode:int(exitcode)}
        row['jobs'] = [mode]
        row['scheduled'] = any('(system/org.rockintosh.'+mode+')' in line and
                               'service state: spawn scheduled' in line for line in serial.splitlines())
        check((path/'medium').read_bytes()==b'179:8 ext4 direct\n','local medium')
        row['file'] = re.findall(r'^A1FILE-(mounted|wrote-\d+|readonly|match-\d+|unmounted)$',serial,re.M)
        if mode=='reader':
            check((path/'checked').read_bytes()==b'identical\n','image changed')
            row['identical'] = True
    if mode in ('a64','writer','reader','stock'):
        row['fsck'] = [p for p in ('volume','container') if re.search(
            r'^\*\* The '+p+r' /dev/rdisk[01](?:s1)? appears to be OK\.$',serial,re.M)]
    row['mode'] = mode
    row['samples'] = aggregate((path/'samples').read_text(encoding='ascii'))
    return row


def validate(raw):
    rows = [json.loads(line) for line in raw.splitlines()]
    check([r['mode'] for r in rows]==list(MODES),'mode order')
    for row,(el,values) in zip(rows[:2],[('222','0123'),('111','2222')]):
        check(row['el012']==el and row['cases']==values and row['restored'] is True,'CPU profile')
    check(all(r['roundtrip'] is True for r in rows[2:4]),'EL0 round trip')
    for r in rows[4:]:
        check(r['root']=='md0' and r['rc']==(0 if r['mode'] in ('reader','terminal','survey') else 124) and r['sip'] is True and r['pages']==131072,
              'recovery boot')
        check(r['events'][:4]==['darwin21','hfs','swap','init'] and
              not set(r['events']).intersection({'amfi','panic','root_rejected','pid1_killed'}),
              'recovery milestones')
        check(abs(r['user']-r['back'])<=1 and r['user']>r['svc']>2000, 'EL0')
        total,same,matched,longest = r['samples']
        check(0<=same<total and 0<=longest<=matched<=total and longest<=same+1,'sample totals')
        if r['mode']=='survey':
            check(r['single'] and r['prompt']==5 and r['rd']==r['wr']==0,'dialogue')
            check(r['sequence']==['A1ENV-406','A1ASR-0-648','A1NEW-64-403','A1END-731'] and
                  r['help']==[True,True] and r['answers']==['Darwin 21.6.0 arm64'] and
                  r['fifo']==[142,142,0], 'tool help responses')
        if r['mode']=='stock':
            check(longest>=6 and r['wr']==0 and r['geometry']==['tag'] and
                  r['tags']==[] and not r['exit'], 'stock control observation')
        if r['mode']=='terminal':
            check(r['single'] and r['prompt']>=2 and r['rd']==r['wr']==0,'shell prompt')
            check(r['fifo']==[57,57,0] and r['answers']==['A1SUM-419','Darwin 21.6.0 arm64','A1OK-55'],
                  'shell command results')
        if r['mode'] not in ('terminal','survey'):
            n,user,svc,rd,wr = r['last_progress']
            check(n%1000==0 and 0<=r['boot']+r['kernel']+r['user']-n<1000 and
                  user<=r['user'] and svc<=r['svc'] and rd<=r['rd'] and wr<=r['wr'], 'progress')
        if r['mode'] in ('a64','writer','reader'):
            mode = r['mode']
            job = 'scratch' if mode=='a64' else mode
            check(r['scheduled'] and r['jobs']==[job] and r['exit']=={job:0},'job exit')
            check(r['disk'] and r['geometry']==[4096,262144] and r['rd']>7 and r['bytes']>4608,
                  'APFS disk geometry and access')
            check(r['samples'][2:]==[0,0], 'control pattern observed')
            if mode=='reader':
                check(r['identical'] is True and r['wr']==0 and not r['tags'], 'reader changed disk')
                check(r['file']==['readonly','match-'+str(EXPECTED_BYTES),'unmounted'],'readback')
            else:
                check(r['wr']>0 and r['fsck']==['volume','container'] and
                      r['tags']==['tag','created','checked'], 'created and checked')
                if mode=='writer':
                    check(r['file']==['mounted','wrote-'+str(EXPECTED_BYTES),'unmounted'],'write and unmount')

    return rows


def verify(build=None):
    items = manifest('a64.sha')
    check(set(items)==set(SOURCE+PROGRAMS+('a64.log',)), 'emulator manifest')
    for n in SOURCE+('a64.log',):
        check(digest(ROOT/n)==items[n],n)
    runner = (ROOT/'run-a64.sh').read_text(encoding='ascii')
    for n in PROGRAMS:
        check(items[n] in runner,'program binding')
        if build and (n.endswith('.bin') or (build/n).exists()):
            check(digest(build/n)==items[n],n)
    rows = validate((ROOT/'a64.log').read_text(encoding='ascii'))
    print('A1 AArch64-only control probes and recovery disk tests',
          [(r['mode'],r['svc'],r['wr']) for r in rows[4:]])


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--collect',type=Path,nargs=len(MODES),help='folders in order '+', '.join(MODES))
    parser.add_argument('--build',type=Path)
    args = parser.parse_args()
    if args.collect:
        raw = ''.join(json.dumps(collect_one(path,mode),separators=(',',':'))+'\n'
                      for mode,path in zip(MODES,args.collect))
        validate(raw)
        print(raw,end='')
    else:
        verify(args.build)
