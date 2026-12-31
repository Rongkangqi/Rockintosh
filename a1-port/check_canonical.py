"""Check remapping trials separately from the unremapped release trial."""
from argparse import ArgumentParser
import json
from pathlib import Path
import re

from check_release import OPEN,MOUNT,CLOSE,opened,terminal
from handoff import check
from inspect_layout import digest

MODES = ('seal-meta','seal-apply')
LOG = Path(__file__).with_name('canonical.log')
HFS = '3088bd5d5d28888009c3c7acc9f3bf742f42826c6ba40ec7c76a03a3a11af136'
COMMON = OPEN+['A1LAY-0-1358']+MOUNT+['A1UM-0-970','A1META-0-1649']


def collect(path,writer,mode):
    row,data = terminal(path,mode)
    opened(row,data)
    row['table'], = map(int,re.findall(r'^A1TABLE ([0-9]+)$',data,re.M))
    row['source_ok'] = ((path/'before').read_bytes()==b'verified\n' and
                        (path/'checked').read_bytes()==b'identical\n' and
                        (path/'release-check').read_bytes()==b'identical\n' and
                        digest(path/'base-sha')==digest(writer/'base-sha') and
                        digest(path/'source-sha')==digest(writer/'layer-sha'))
    row['access'] = (path/'access').read_text(encoding='ascii').strip()
    row['same_copy'] = digest(path/'layer-sha')==digest(path/'source-sha')
    row['dry_reject'] = 'Remapping cannot be executed in dry run mode' in data
    row['unsealed'] = 'Cannot validate a seal on the unsealed volume' in data
    row['scan_started'] = 'Sealing fsroot tree with' in data
    if mode=='seal-apply':
        apply_observations(row,data)
    return row



def apply_observations(row,data):
    target = f"disk{row['apfs']}s2"
    row['wrong_format'] = len(re.findall(
        r'^create_plist_from_file:\d+: '+target+
        r' Cannot parse remapping dictionary from /mnt8/mtree\.txt: Unexpected character # at line 1$',
        data,re.M))==1
    row['parse_failed'] = len(re.findall(
        r'^apfs_remap_records_fsroot:\d+: '+target+' create_plist_from_file failed$',
        data,re.M))==1


def check_apply(row):
    check(row['steps']==COMMON+['A1APPLY-65-1746']+CLOSE and row['wrong_format'] is True
          and row['parse_failed'] is True and row['same_copy'] is True and row['wr']==0
          and row['unsealed'] is False and row['scan_started'] is False,'remap input refusal')


def validate(raw):
    rows = [json.loads(line) for line in raw.splitlines()]
    check([r['mode'] for r in rows]==list(MODES),'remapping sequence')
    for row in rows:
        check(row['events'][:4]==['darwin21','hfs','swap','init'] and
              {'system_mount','no_group'}<=set(row['events']) and 'panic' not in row['events'] and
              row['single'] is True and row['sip'] is True and row['root']=='md0' and row['rc']==0 and
              row['pages']==131072 and row['launchd']>0,'recovery')
        check(row['user']-row['back'] in (0,1) and row['back']>=row['svc']>0,'EL0 transitions')
        n,same,paired,longest = row['samples']
        check(0<=same<n and 0<=longest<=paired<=n,'samples')
        sent,taken,full = row['fifo']
        check(sent==taken>0 and full==0,'PL011 input')
        check(row['source_ok'] is True and row['version'] is True and row['mount_changes']==5
              and row['hfs'] in (0,1,2) and row['apfs'] in (1,2) and row['hfs']!=row['apfs']
              and row['slot']==2 and row['sealed'] is False and row['table']==88467854
              and row['access']=='base=ro delta_ro=off','source or table')
        check(row['rd']>0 and row['bytes']>=512*row['rd'],'guest read')
    dry,apply = rows
    check(dry['steps']==COMMON+['A1DRY-64-1455','A1AFTER-65-1552']+CLOSE and
          dry['dry_reject'] is True and dry['same_copy'] is True and dry['unsealed'] is True and
          dry['scan_started'] is False and dry['wr']==0,'dry-run refusal')
    check(apply['dry_reject'] is False,'commit mode')
    check_apply(apply)
    return rows


def verify():
    root = LOG.parent
    check(('release_hash='+HFS).encode() in (root/'release-test.sh').read_bytes(),'metadata medium binding')
    rows = validate(LOG.read_text(encoding='ascii'))
    print('APFS remapping results',[(r['mode'],r['rd'],r['wr']) for r in rows])


if __name__=='__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--collect',type=Path,nargs=3,help='original layout-write, seal-meta, seal-apply')
    args = parser.parse_args()
    if args.collect:
        writer,*paths = args.collect
        raw = ''.join(json.dumps(collect(p,writer,m),separators=(',',':'))+'\n'
                      for p,m in zip(paths,MODES))
        validate(raw)
        print(raw,end='')
    else:
        verify()
