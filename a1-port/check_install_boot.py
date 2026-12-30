"""Offline evidence of a root selection attempt, independent from the recovery readback."""
import argparse
import json
from pathlib import Path
import re

from check_a64 import aggregate
from handoff import check
from install_args import AFTER
from monterey_report import summarize

LOG = Path(__file__).with_name('install-boot.log')


def collect(path):
    row = summarize(path,'mapped')
    row['mode'] = 'install-boot'
    serial = (path/'serial').read_bytes().decode('utf8','replace').replace('\r','')
    roots = re.findall(r'BSD root: ([^,\s]+),',serial)
    check(roots==['disk1s2'],'unexpected BSD root')
    row['root'] = 'disk1s2'
    row['same_disk'] = ((path/'before').read_bytes()==b'verified\n' and
                        (path/'checked').read_bytes()==b'identical\n')
    row['samples'] = aggregate((path/'samples').read_text(encoding='ascii'))
    return row


def validate(row):
    check(row['mode']=='install-boot' and row['root']=='disk1s2' and row['pages']==131072,'direct root')
    check(row['same_disk'] is True and row['rd']>0 and row['bytes']>=512*row['rd'] and
          row['wr']==0,'restored disk reads')
    samples,same,matched,longest = row['samples']
    check(0<=same<samples and 0<=longest<=matched<=samples,'CPU sample counts')
    check(row['rc']==0 and row['boot']>0 and row['kernel']>0 and
          row['user']==row['back']==row['svc']==row['launchd']==0,'no verified userspace')
    check(row['events']==['darwin21','system_mount','no_group','missing_snapshot_data',
                          'nx_check','no_blob','root_rejected','panic'],'root authentication evidence')


def verify():
    runner = (LOG.parent/'run-a64.sh').read_text(encoding='ascii')
    check('filecheck "$args" '+AFTER in runner,'selected root argument digest')
    row = json.loads(LOG.read_text(encoding='ascii'))
    validate(row)
    print('Local ASR root probe',row['root'],row['events'][-2:])


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--collect',type=Path)
    args = p.parse_args()
    if args.collect:
        row = collect(args.collect)
        validate(row)
        print(json.dumps(row,separators=(',',':')))
    else:
        verify()
