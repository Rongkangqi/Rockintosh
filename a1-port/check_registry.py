"""Check whitelisted IOKit paths and network properties from private recovery sessions."""
from argparse import ArgumentParser
import json
from pathlib import Path
import plistlib
import re

from check_a64 import aggregate
from handoff import check
from monterey_report import summarize

MODES = ('registry','registry-audio','registry-link','registry-repeat')
LOG = Path(__file__).with_name('registry.log')
BUS = 'AppleVirtIOPCITransport'
KEY = 'AppleVirtIOInputKeyboard'
PTR = 'AppleVirtIOInputMouse'
ETH = 'IOEthernetInterface'
IP = 'IONetworkStack'
HID = 'IOHIDInterface'
PATHS = {
    'keyboard':[BUS,'AppleVirtIOInput',KEY,HID],
    'mouse':[BUS,'AppleVirtIOInput',PTR,HID],
    'ethernet':[BUS,'AppleVirtIONetwork',ETH,IP],
    'usb2':['AppleUSBXHCIPCI','AppleUSB20XHCIPort'],
    'usb3':['AppleUSBXHCIPCI','AppleUSB30XHCIPort'],
}


def tree(text):
    stack = []
    nodes = []
    for indent,kind,info in re.findall(r'^([ |]*)\+-o [^\n]*?<class ([a-zA-Z0-9_]+), ([^\n]*)$',text,re.M):
        depth = len(indent)//2
        check(depth<=len(stack) and len(indent)%2==0,'registry indentation')
        active = ', registered, matched, active,' in ', '+info
        stack[depth:] = [(kind,active)]
        nodes.append(tuple(stack))
    return nodes


def paths(nodes,classes):
    tail = tuple((k,True) for k in classes)
    return sum(n[-len(tail):]==tail for n in nodes)


def prop(text,key,pattern=r'[0-9]+',required=True):
    start = '"'+re.escape(key)+'" = '
    count = len(re.findall(start,text))
    if count==0 and not required:
        return None
    check(count==1,'missing or duplicate property '+key)
    values = re.findall(start+'('+pattern+')$',text,re.M)
    check(len(values)==1,'unexpected property '+key)
    return values[0] if pattern!=r'[0-9]+' else int(values[0])


def network(text):
    nodes = tree(text)
    check(paths(nodes,[ETH])==1,'interface object')
    return dict(prefix=prop(text,'IOInterfaceNamePrefix',r'"en"')=='"en"',
                mtu=prop(text,'IOMaxTransferUnit'),state=prop(text,'IOInterfaceState'),
                flags=prop(text,'IOInterfaceFlags'),kind=prop(text,'IOInterfaceType'),
                unit=prop(text,'IOInterfaceUnit',required=False),
                bsd='"BSD Name" =' in text or re.search(r'^\+-o en[0-9]+ ',text,re.M) is not None)


def hid(text):
    devices = []
    for kind in (KEY,PTR):
        parts = re.findall(r'^\+-o '+kind+r'  <class [\s\S]*?(?=^\+-o |\Z)',text,re.M)
        check(len(parts)==1 and paths(tree(parts[0]),[kind,HID])==1,'HID device branch')
        devices.append([prop(parts[0],'PrimaryUsagePage'),prop(parts[0],'PrimaryUsage')])
    return devices


HEADERS = ['A1GUARD-0-166','A1TREE-0-249','A1NET-0-332','A1HID-0-415','A1SND-0-498']
EXTRA = ['A1ATTR-0-664','A1LINK-0-747']


LATE = ['A1LATE-0-830','A1ENGINE-0-913','A1CARD-0-996']


def parts(serial,more,late=False):
    sequence = HEADERS+(EXTRA if more else [])+(LATE if late else [])+['A1END-581']
    tokens = list(re.finditer(r'^(A1[A-Z]+-(?:\d+-)?\d+)$',serial,re.M))
    check([t[1] for t in tokens]==sequence,'guest response order')
    return [serial[left.end():right.start()] for left,right in zip(tokens,tokens[1:])]


def snapshot(data):
    row = {}
    nodes = tree(data)
    check(nodes and nodes[0][0][0]=='IORegistryEntry','registry root')
    row['nodes'] = len(nodes)
    buses = re.findall(r'<class AppleVirtIOPCITransport, [^\n]*?, (!?registered), (!?matched), (active|inactive),',data)
    check(len(buses)==sum(n[-1][0]==BUS for n in nodes),'PCI transport states')
    row['matched'] = paths(nodes,[BUS])
    row['buses'] = [list(state) for state in buses]
    row['branches'] = {key:paths(nodes,target) for key,target in PATHS.items()}
    sound = re.findall(r'<class AppleVirtIOSound, [^\n]*?, (!?registered), (!?matched), (active|inactive),',data)
    sounds = [n for n in nodes if n[-1][0]=='AppleVirtIOSound']
    check(all(len(n)>1 and n[-2][0]==BUS for n in sounds) and len(sounds)==len(sound),'sound transport')
    row['sound'] = [list(obj) for obj in sound]
    row['sound_parent_matched'] = [n[-2][1] for n in sounds]
    return row


def collect(path,mode):
    more = mode!=MODES[0]
    serial = (path/'serial').read_bytes().decode('utf8','replace').replace('\r','')
    row = summarize(path,'large')
    row.update(mode=mode,sip='System Integrity Protection is engaged.' in serial,
               single='*** Single-user boot ***' in serial,
               samples=aggregate((path/'samples').read_text(encoding='ascii')))
    lines = (path/'counts').read_text(encoding='ascii')
    fifo, = re.findall(r'^fifo (\d+) (\d+) (\d+)$',lines,re.M)
    row['fifo'] = list(map(int,fifo))
    check((path/'sent').read_bytes()==b'sent\n','sender')
    chunks = parts(serial,more,mode==MODES[-1])
    row.update(snapshot(chunks[0]))
    row['network'] = network(chunks[1])
    check(paths(tree(chunks[1]),[ETH,IP])==1,'stack not attached')
    row['hid'] = hid(chunks[2])
    row['engines'] = len(tree(chunks[3]))
    if more:
        check(paths(tree(chunks[5]),['AppleVirtIONetwork'])==1,'link driver')
        check(network(chunks[4])==row['network'],'network attributes changed')
        row['status'] = prop(chunks[5],'IOLinkStatus',required=False)
        row['speed'] = prop(chunks[5],'IOLinkSpeed',required=False)
    if mode==MODES[-1]:
        row['late'] = snapshot(chunks[6])
        row['late']['engines'] = len(tree(chunks[7]))
        card = re.findall(r'<class AppleVirtIOSound, [^\n]*?, (!?registered), (!?matched), (active|inactive),',chunks[8])
        row['card'] = [list(obj) for obj in card]
    return row


FILES = ('usr/libexec/configd',
         'System/Library/SystemConfiguration/InterfaceNamer.bundle/Contents/Info.plist',
         'System/Library/LaunchDaemons/com.apple.configd.plist','sbin/ifconfig','sbin/ping','usr/sbin/ipconfig')
MEDIA = {'os':[1214560,1451,1217,269232,202944,280704],'base':[591968,1451,1217,121776,88256,133248]}


def offline(folder):
    from dissect.apfs import APFS
    from dissect.util.stream import RangeStream
    from monterey_volumes import SOURCES, inspect, validate
    from recovery_catalog import Catalog
    from monterey import RAM_SHA
    from hashlib import sha256

    ram = (folder/'restore.img').read_bytes()
    check(sha256(ram).hexdigest()==RAM_SHA,'recovery image')
    catalog = Catalog(ram)
    check('/usr/sbin/ioreg' in catalog.files and all('/'+name not in catalog.files for name in FILES),
          'recovery user tools')
    validate([inspect(folder/(name+'.raw'),name) for name in SOURCES])
    for name,(_,_,first,last) in SOURCES.items():
        with (folder/(name+'.raw')).open('rb') as fp:
            volume, = APFS(RangeStream(fp,first*512,(last-first+1)*512)).volumes
            check([volume.get(item).size for item in FILES]==MEDIA[name],'network tools')
            info = plistlib.loads(volume.get(FILES[1]).open().read())
            check(info.get('CFBundleIdentifier')=='com.apple.SystemConfiguration.InterfaceNamer',
                  'bundle identifier')
    print('Recovery, OS and Base System network file inventory verified')


def validate_tree(data,sound):
    check(data['nodes']>80 and data['branches']==dict(keyboard=1,mouse=1,ethernet=1,usb2=4,usb3=4),
          'active service paths')
    good = ['registered','matched','active']
    buses = [good]*3
    observed = []
    parent = []
    if sound is not None:
        parent = [sound]
        buses.append(good if sound else ['registered','!matched','active'])
        observed.append(good if sound else ['!registered','!matched','active'])
    check(data['matched']==buses.count(good) and sorted(data['buses'])==sorted(buses),'PCI transports')
    check(data['sound']==observed and data['sound_parent_matched']==parent,'observed sound state')
    check(data['engines']==0,'audio engine query')


def validate(raw):
    rows = [json.loads(s) for s in raw.splitlines()]
    check([item['mode'] for item in rows]==list(MODES),'registry trials')
    for i,row in enumerate(rows):
        check(row['events']==['darwin21','hfs','swap','init'] and row['single'] is True and
              row['sip'] is True and row['root']=='md0' and row['rc']==0 and row['pages']==131072 and
              row['launchd']>0 and row['mount_changes']==1,'guest')
        check(row['rd']==row['bytes']==row['wr']==0 and row['user']-row['back'] in (0,1) and
              row['back']>=row['svc']>0,'activity or disk attachment')
        n,same,paired,longest = row['samples']
        check(0<=same<n and 0<=longest<=paired<=n,'samples')
        sent,taken,full = row['fifo']
        check(sent==taken==(373,531,531,735)[i] and full==0,'serial transport')
        validate_tree(row,(None,False,True,True)[i])
        check(row['hid']==[[1,6],[1,2]],'HID usages')
        check(row['network']==dict(prefix=True,mtu=1500,state=0,flags=2082,kind=6,unit=None,bsd=False),
              'network interface evidence')
        if i:
            check(row['status']==3 and row['speed']==10000000000,'controller properties')
        else:
            check('speed' not in row and 'status' not in row,'unmeasured controller')
        if i==3:
            validate_tree(row['late'],True)
            check(row['card']==row['late']['sound'],'final sound query')
        else:
            check('late' not in row and 'card' not in row,'unexpected second measurement')
    return rows


def verify():
    rows = validate(LOG.read_text(encoding='ascii'))
    print('Monterey IOKit service counts',[(r['mode'],r['nodes']) for r in rows])


if __name__=='__main__':
    parser = ArgumentParser(description=__doc__)
    command = parser.add_mutually_exclusive_group()
    command.add_argument('--collect',type=Path,nargs=len(MODES),help=', '.join(MODES))
    command.add_argument('--offline',type=Path,help='private restore.img, os.raw and base.raw directory')
    args = parser.parse_args()
    if args.collect:
        data = ''.join(json.dumps(collect(path,mode),separators=(',',':'))+'\n'
                       for mode,path in zip(MODES,args.collect))
        validate(data)
        print(data,end='')
    elif args.offline:
        offline(args.offline)
    else:
        verify()
