"""Read private diagnostics. Export only fixed fields, counts and synthetic digests."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import struct

from appledt import DeviceTree
from check_devices import ordered
import check_loop as loop
from check_network import network
from check_panel import manifest
from handoff import check
from loop_echo import checksum
import volume

BASE=Path(__file__).resolve().parent
MODES=('disk','bare','quiet','echo','wire')
USB_MODES={'usb-echo':'echo','usb-disk':'disk','usb-single':'disk',
           'usb-wire':'wire','usb-hid':'wire'}
GUEST=bytes.fromhex('023576000001')
OTHER=bytes.fromhex('023576000002')
A=bytes([192,0,2,1])
B=bytes([192,0,2,2])
ARP=bytes.fromhex('080600010800060400')
ANNOUNCE=b'\xff'*6+GUEST+ARP+b'\1'+GUEST+A+bytes(6)+A
ASK=b'\xff'*6+OTHER+ARP+b'\1'+OTHER+B+bytes(6)+A+bytes(18)
REPLY=OTHER+GUEST+ARP+b'\2'+GUEST+A+OTHER+B
PROFILES={'disk':(0,0,0),'bare':(0,0,22),'quiet':(0,1,45),
          'echo':(2,3,45),'wire':(321,322,45)}
HOOKS='published register attach_bsd eth_dl iface_dl eth_enable packet_in mbuf_rcvif if_input_ext eth_demux arp_in if_output_raw'.split()


def boot(tree,args):
    dt=DeviceTree(tree)
    prop=dt.nodes['/device-tree/chosen']['bootp-response']
    check(prop.value==bytes(300) and not prop.placeholder,'original BOOTP')
    check(args==volume.args('disk1s1',len(tree)) and len(tree)==167212,'original arguments')
    buf=bytearray(300)
    buf[:8]=bytes.fromhex('0201060035760001')
    buf[16:24]=A+B
    buf[28:34]=GUEST
    options=bytes.fromhex('638253630104ffffff000304')+B+b'\xff'
    buf[236:236+len(options)]=options
    prop.value=bytes(buf)
    out=dt.serialize()
    prop.value=bytes(300)
    check(dt.serialize()==tree and len(out)==len(tree),'other ADT fields')
    return {'ip.adt':out,'en.args':args.replace(b'rd=disk1s1',b'rd=en0'+bytes(4))}


def prepare(inputs):
    files=volume.msi((inputs/'DeviceTree.raw').read_bytes())
    result=boot(files['msi.adt'],files['msi.args'])
    digests=manifest('arp.sha')
    for folder,items in [('volume',files),('ipboot',result)]:
        for k,v in items.items():
            check(sha256(v).hexdigest()==digests[folder+'/'+k],'private input '+k)
    return result


def parse(buf):
    check(buf[:24]==bytes.fromhex('d4c3b2a10200040000000000000000000000010001000000'),'pcap')
    off=24
    while off<len(buf):
        check(off+16<=len(buf),'record header')
        _,us,n,whole=struct.unpack_from('<IIII',buf,off)
        off+=16
        check(us<1000000 and 14<=n<=1472 and n==whole and off+n<=len(buf),'record size')
        yield buf[off:off+n],off+n
        off+=n


def echo(pkt,reply):
    a,b,ip1,ip2=(OTHER,GUEST,A,B) if reply else (GUEST,OTHER,B,A)
    check(len(pkt)==(58 if reply else 60) and pkt[:18]==a+b+bytes.fromhex('08004500002c')
          and (reply or pkt[18:20]==b'5v') and pkt[20:24]==bytes([0,0,64,1])
          and checksum(pkt[14:34])==0 and pkt[26:34]==ip1+ip2 and
          pkt[34:36]==bytes((0 if reply else 8,0)) and checksum(pkt[34:58])==0 and
          pkt[38:]==b'5v\0\1RK3576-ECHO-0001'+bytes(0 if reply else 2),'ICMP echo')


def capture(buf,mode):
    rows=list(parse(buf))
    rx,tx,_=PROFILES[mode]
    check(len(rows)==rx+tx,'capture count')
    if tx:
        check(rows[0][0]==ANNOUNCE,'gratuitous ARP')
    if rx:
        check(rows[1][0]==ASK and rows[2][0]==REPLY,'ARP exchange')
    if mode=='echo':
        echo(rows[3][0],False)
        echo(rows[4][0],True)
    if mode=='wire':
        return loop.capture(buf[:24]+buf[rows[2][1]:])
    return None


def queue_counts(text,mode):
    ops=[s for s in text.splitlines() if s.startswith('virtqueue_')]
    directions=[]
    reads=0
    for i in range(0,len(ops),3):
        check(i+3<=len(ops) and ops[i+2]=='virtqueue_flush vq <ptr> count 1','flush')
        pop=re.fullmatch(r'virtqueue_pop vq <ptr> elem <ptr> in_num (\d+) out_num (\d+)',ops[i])
        fill=re.fullmatch(r'virtqueue_fill vq <ptr> elem <ptr> len (\d+) idx 0',ops[i+1])
        check(pop and fill,'queue event')
        pair=pop.groups()
        size=int(fill[1])
        if pair==('2','0'):
            directions.append(size-12)
        elif pair==('0','2'):
            check(size==0,'TX completion')
            directions.append(0)
        elif pair==('2','1'):
            check(size>1 and size%512==1,'disk read')
            reads+=1
        else:
            check(pair in (('1','2'),('1','3')) and size==1,'control queue')
    expected=[0] if mode in ('quiet','echo','wire') else []
    if mode in ('echo','wire'):
        expected.extend((60,0))
        for size in (loop.SIZES if mode=='wire' else (60,)):
            expected.extend((size,0))
    check(directions==expected,'RX/TX order and size')
    return reads


def collect(path,*,usb=False):
    def read(name):
        return (path/name).read_text(encoding='utf-8-sig',errors='replace')
    profile,utc=read('control').split()
    if usb:
        check(profile in USB_MODES,'expected USB profile')
    mode=USB_MODES[profile] if usb else profile
    check(mode in MODES and re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d',utc),'run mode')
    qmp=profile in ('usb-single','usb-hid')
    check(read('rc').strip()=='124' and not read('err') and bool(read('stdout'))==qmp,
          'expected timeout')
    serial=read('serial')
    check('Darwin Kernel Version 27.2.0' in serial and 'RELEASE_ARM64_VMAPPLE' in serial
          and not re.search(r'panic\(|^Linux version ',serial,re.M),'kernel')
    is_disk=mode=='disk'
    rx,tx,error=PROFILES[mode]
    if is_disk:
        ordered(serial,['BSD root: disk1s1','disk1s1 mount-complete volume ramdisk'])
        check('netboot:' not in serial,'disk mode')
    else:
        ordered(serial,['BSD root: en0',"netboot: using network interface 'en0'",
            'netboot: retrieving IP information from BOOTP response',
            'netboot: IP address '+('0.0.0.0' if mode=='bare' else
                                    '192.0.2.1 netmask 255.255.255.0 router 192.0.2.2'),
            'netboot: inet_aifaddr failed, 22' if mode=='bare' else
            'netboot: adding default route 192.0.2.2',
            f'failed to mount network root, error {error}, -v serial=3 rd=en0',
            'We are hanging here...'])
        check('mount-complete' not in serial,'unexpected mount')
    peer=['connected=unix']
    if mode=='wire':
        peer+=['arp=ok']
    else:
        if tx:
            peer+=['guest=42']
        if mode=='echo':
            peer+=['ask=60','guest=42','echo=60','guest=58']
        peer+=['closed=unix']
    check(read('peer').splitlines()==peer,'peer messages')
    pair=capture((path/'frames').read_bytes(),mode)
    api=read('net')
    # With USB Ethernet only the disk is allowed to use virtqueues.
    reads=queue_counts(api,'disk' if usb else mode)
    check(api.splitlines()[-1]==f'reads {reads} writes 0 el0 0 back 0','disk and EL0')
    hits,elapsed=network(api,paired=False,capped=True)
    totals={k:int(n) for k,n in re.findall(r'^A1NET count (\w+) (\d+) ',api,re.M)}
    required=('root_search',) if profile=='usb-disk' else ('ctrl_start','ctrl_attach','root_search','published')
    check(all(hits.get(k) for k in required) and
          all(ts==sorted(ts) and ts[-1]<=elapsed for ts in hits.values()),'device and timing')
    if not is_disk:
        ordered(api,['A1NET hit '+k+' 1 ' for k in ['published','register','attach_bsd','eth_dl',
            'iface_dl','eth_enable']])
    if rx:
        ordered(api,['A1NET hit '+k+' ' for k in ['if_output_raw 1','packet_in 1',
            'if_input_ext 1','eth_demux 1','arp_in 1','if_output_raw 2','packet_in 2']])
    row=dict(reads=reads,writes=0,el0=0,apfs=is_disk,error=error,ms=elapsed,rx=rx,tx=tx,
             hooks={k:totals[k] for k in HOOKS})
    if pair:
        phys=loop.direct(read('ingress'),read('host'),*pair)
        row['link']=dict(requests=pair[0],responses=pair[1],physical_packets=phys,
                         replies=loop.COUNT,bytes_each=loop.TOTAL,rejected=1,
                         errors=0,addresses_after=0,routes_after=0)
    validate(profile,row)
    return profile,row


def validate(profile,row):
    mode=USB_MODES.get(profile,profile)
    check(mode in MODES,'profile')
    rx,tx,error=PROFILES[mode]
    disk=mode=='disk'
    expected=dict.fromkeys(HOOKS,0 if disk else 1)
    expected['published']=0 if profile=='usb-disk' else (1 if disk else 2)
    for k in ('packet_in','mbuf_rcvif','if_input_ext','eth_demux'):
        expected[k]=rx
    expected.update(arp_in=int(rx>0),if_output_raw=min(2,tx))
    check(isinstance(row,dict) and 'ms' in row and ('link' in row)==(mode=='wire'),
          'trial fields or link profile')
    ms=row['ms']
    check(type(ms) is int and 101000<=ms<=109000,'duration')
    result=dict(reads=65 if disk else 37,writes=0,el0=0,apfs=disk,error=error,
                ms=ms,rx=rx,tx=tx,hooks=expected)
    if mode=='wire':
        link=row['link']
        phys=link['physical_packets']
        check(len(phys)==2 and all(type(v) is int and 324<=v<10000 for v in phys),'link counters')
        resp=link['responses']
        check(re.fullmatch(r'[0-9a-f]{64}',resp) and resp!=loop.OUTGOING,'response digest')
        result['link']=dict(requests=loop.OUTGOING,responses=resp,physical_packets=phys,
            replies=320,bytes_each=141520,rejected=1,errors=0,addresses_after=0,routes_after=0)
    check(json.dumps(row,sort_keys=True)==json.dumps(result,sort_keys=True),'trial evidence: '+mode)


def verify(build=None,inputs=None):
    rows=json.loads((BASE/'arp.log').read_text())
    check(set(rows)==set(MODES),'missing control')
    for mode,row in rows.items():
        validate(mode,row)
    repeat=json.loads((BASE/'arp-repeat.log').read_text())
    check(set(repeat)=={'wire'},'second direct exchange')
    validate('wire',repeat['wire'])
    check(repeat['wire']['link']['responses']!=rows['wire']['link']['responses'],
          'identical reply streams')
    files=manifest('arp.sha')
    if build:
        for name in ('offline.elf','volume/msi.bin','ipboot/arp-peer.elf','ipboot/arp-wire.elf'):
            check(sha256((build/Path(name).name).read_bytes()).hexdigest()==files[name],name)
    if inputs:
        prepare(inputs)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--prepare',type=Path,metavar='PRIVATE_INPUTS')
    p.add_argument('--out',type=Path,metavar='NEW_PRIVATE_DIR')
    p.add_argument('--collect',nargs='+',type=Path)
    args=p.parse_args()
    if args.prepare and args.out and not args.collect:
        files=prepare(args.prepare)
        args.out.mkdir(mode=0o700)
        for k,v in files.items():
            (args.out/k).write_bytes(v)
    elif args.collect and not (args.prepare or args.out):
        rows=dict(collect(path) for path in args.collect)
        check(len(rows)==len(args.collect),'duplicate mode')
        print(json.dumps(rows,sort_keys=True,indent=2))
    elif any(vars(args).values()):
        p.error('use --prepare with --out, or --collect')
    else:
        verify()
        print('XNU en0: 2 x 320 direct echo replies, network root still unavailable')
