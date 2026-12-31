"""Compare the official 21G115 mtree inventory with the independent ASR view."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from canonical_volume import TABLE,TABLE_LEN,BLOCK,START,COUNT
from check_canonical import HFS
import check_layout
import check_release
from handoff import check

LOG = Path(__file__).with_name('tree.log')


def census(disk):
    check(disk.stat().st_size==COUNT*BLOCK,'metadata disk size')
    data = disk.read_bytes()
    check(sha256(data).hexdigest()==HFS,'metadata disk')
    start = (START+2)*BLOCK
    table = data[start:start+TABLE_LEN]
    check(sha256(table).hexdigest()==TABLE,'original mtree')
    return totals(table)


def totals(table):
    # For this exact release only. Do not extract or interpret any member paths.
    nodes = list(map(int,re.findall(rb' inode=([0-9]+)',table)))
    siblings = list(map(int,re.findall(rb' siblingid=([0-9]+)',table)))
    check(len(nodes)==len(siblings)>0,'attribute pairs')
    counts = Counter(nodes)
    links = {v for v in siblings if v}
    check(counts[2]==1 and not counts.keys()&links,'root or sibling collision')
    check(len(links)==sum(bool(x) for x in siblings) and
          all((counts[node]>1)==bool(sib) for node,sib in zip(nodes,siblings)),'hard link sets')
    return dict(names=len(nodes),unique=len(counts),hardlinks=sum(n>1 for n in counts.values()),
                linked_names=len(links),repeated=len(nodes)-len(counts),dirs=table.count(b' type=dir'),
                symlinks=table.count(b' type=link'))


def collect_help(path):
    row,data = check_release.terminal(path,'tree-help')
    row.update(xml=bool(re.search(r'^usage: mtree .*?\[-m xml dictionary\]',data,re.M)),
               tmp=bool(re.search(r'^usage: mount_tmpfs .*\[-s max_mem_size\]',data,re.M)),
               plutil=bool(re.search(r'^/sbin/mount_tmpfs\s+/usr/bin/plutil\s+/usr/bin/wc$',data,re.M)),
               no_shasum='ls: /usr/bin/shasum: No such file or directory' in data)
    return row


def check_help(row):
    check(row['mode']=='tree-help' and row['events']==['darwin21','hfs','swap','init']
          and row['steps']==['A1GUARD-0-202','A1USAGE-1-303','A1TMP-0-404','A1LOC-1-505','A1END-707']
          and all(row[k] is True for k in ['xml','tmp','plutil','no_shasum','sip','single'])
          and row['root']=='md0' and row['rc']==row['rd']==row['wr']==row['bytes']==0
          and row['mount_changes']==1 and row['user']-row['back'] in (0,1)
          and row['back']>=row['svc']>0,'recovery usage')
    sent,taken,full = row['fifo']
    check(sent==taken>0 and full==0,'terminal')


def check_inventory(info):
    check(info==dict(names=572453,unique=502069,hardlinks=28988,linked_names=99372,
                     repeated=70384,dirs=128026,symlinks=6944),'21G115 table inventory')
    layout = json.loads(check_layout.LOG.read_text(encoding='ascii'))['view']
    check_layout.validate_view(layout)
    files,dirs,symlinks,special = layout['volumes'][1]['objects']
    check(info['unique']==files+dirs+symlinks+special+1 and info['dirs']==dirs+1 and
          info['symlinks']==symlinks and info['names']-info['repeated']==info['unique'] and
          info['linked_names']-info['hardlinks']==info['repeated'],'path totals vs restored volume')


def validate(data):
    check_inventory(data['inventory'])
    check_help(data['tools'])
    return data


def verify():
    data = validate(json.loads(LOG.read_text(encoding='ascii')))
    print('21G115 mtree counts including root',data['inventory'])


if __name__=='__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--collect',type=Path,nargs=2,help='metadata.hfs and private tree-help directory')
    args = parser.parse_args()
    if args.collect:
        disk,tools = args.collect
        data = dict(inventory=census(disk),tools=collect_help(tools))
        print(json.dumps(validate(data),separators=(',',':')))
    else:
        verify()
