"""Collect only fixed guest markers, disk request statistics and public test metadata."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import plistlib
import re
import struct

import handoff as h
from handoff import check
from check_devices import ordered
import volume

BASE = Path(__file__).resolve().parent
GPT = {512:'4fbcfe0b8c4b556617eb7a573d3ec277f70ec4f6395e9cb06b78a7e2fe7b133b',
       4096:'46c3c38f5cbc26fdd067883dd803fa33472f4dd3716ccc825b58bb5ba0512c26'}
DEB = '09e5f72ac434eb3ec2da5d8e3b88a502a5f7afd5e769fcc6aceb60c2abbf56af'
BLOCK = '872fce4becb3379a8f85ef08a68d18e41d8fed3403c4ad9d7ec65a8bff445ac5'
FRAME = '79b02b0d8e7b910037e7eb0055592a13cf96688833c6e432f540b8cce4c15395'
ORDER = '76f2599cf938631c2b7985014f151b97f442084f9203458e09a754e0b5e1a8eb'
STABLE = '7783bb7d92f9da4f62e6b40cae6e62a713936ad9fe5516589530da27cf47ae57'
CONFIG_IDS = {'net':'0x10411af4','stock':'0x10421af4','apple':'0x1a00106b'}
BOOT = ['Darwin Kernel Version 27.2.0:', 'RELEASE_ARM64_VMAPPLE']
ROOT = ['disk0s1 device_handle block size 4096 block count 91136',
        'BSD root: disk1s1', 'disk1s1 Volume ramdisk role 0x0 is not a System or Data volume',
        'disk1s1 mount-complete volume ramdisk']
ASSERTION = 'AppleVirtualPlatformPCIEMSIController.cpp:64 Assertion failed: type & kTypeRegisterValidMask'
COUNT = 'elapsed boot kernel user back svc reads writes'.split()
HEX = r'[0-9a-f]{64}'
FILES = 'settings runtime.sha integrity status counts guest.serial disk.trace'.split()


def read_counts(text):
    events = []
    for line in text.splitlines():
        match = re.fullmatch(' '.join(k+r'=(\d+)' for k in COUNT), line)
        check(match, 'count format')
        events.append(dict(zip(COUNT, map(int,match.groups()))))
    check(events, 'empty samples')
    for a,b in zip(events, events[1:]):
        check(all(b[k]>=a[k] for k in COUNT),'nonmonotonic counters')
    return events[-1]


def partition(folder):
    m = re.fullmatch(r'fd=matched part=179:8 fs=ext4 flags=(0[0-7]+)\n', (folder/'fd').read_text())
    check(m,'file, partition or flags')
    mask = ' rd_ios=(\\d+) rd_sectors=(\\d+) wr_ios=(\\d+) wr_sectors=(\\d+)\n'
    match = re.fullmatch('before'+mask+'after'+mask, (folder/'io').read_text())
    check(match, 'partition stats')
    v = list(map(int,match.groups()))
    delta = [b-a for a,b in zip(v,v[4:])]
    check(min(delta)>=0,'partition counters decreased')
    return dict(flags=m[1],rd_ios=delta[0],rd_sectors=delta[1],wr_ios=delta[2],wr_sectors=delta[3])


def usb_reads(trace, sector):
    ops = [(int(a),int(b)) for a,b in re.findall(
        r'^scsi_disk_dma_command_READ Read \(sector (\d+), count (\d+)\)$',trace,re.M)]
    done = list(map(int,re.findall(
        r'^scsi_disk_read_complete Data ready tag=0x[0-9a-fA-F]+ len=(\d+)$',trace,re.M)))
    check(len(ops)==trace.count('scsi_disk_dma_command_READ') and
          len(done)==trace.count('scsi_disk_read_complete'),'malformed SCSI trace')
    check([n*sector for _,n in ops]==done,'SCSI read length or completion mismatch')
    if ops:
        check(ops[:3]==[(0,1),(1,1),(2,16384//sector)],'missing protective MBR or primary GPT')
        check(any(lba*sector==volume.ALIGN for lba,n in ops),'APFS partition never read')
        check(all(n>0 and (lba+n)*sector<=volume.BYTES for lba,n in ops),'read outside disk')
    return ops


def ethernet(data,peer,trace):
    check(peer=='connected=unix\nsent=60\nsent=94\nsent=142\n','isolated peer')
    off=24
    steps=[]
    sizes=[]
    for seq,n in enumerate((60,94,142),1):
        check(len(data)>=off+16+n,'short capture')
        check(struct.unpack_from('<II',data,off+8)==(n,n),'Ethernet record size')
        off+=16
        expected=bytes.fromhex('02357600000102357600000288b5')+bytes((i+31*seq)&255 for i in range(14,n))
        check(data[off:off+n]==expected,'unexpected Ethernet traffic')
        off+=n
        sizes.append(n+12)
        steps.extend(['virtqueue_pop vq <ptr> elem <ptr> in_num 2 out_num 0',
                      f'virtqueue_fill vq <ptr> elem <ptr> len {n+12} idx 0',
                      'virtqueue_flush vq <ptr> count 1'])
    ordered(trace,steps)
    check(off==len(data),'trailing packets')
    return sizes


def collect(folder,peer_parser=ethernet):
    def read(name):
        return (folder/name).read_text(errors='replace')
    match = re.fullmatch(r'kind=([a-z-]+) sector=(512|4096) root=disk1s1 disk=('+HEX+r')\n',read('settings'))
    check(match and read('integrity')=='verified\n','runtime settings or integrity')
    mode,sector = match[1], int(match[2])
    check(match[3]==GPT[sector],'disk digest')
    serial,trace = read('guest.serial'),read('disk.trace')
    ordered(serial,BOOT)
    hits = [serial.count(key) for key in ROOT]
    if any(hits):
        check(hits==[1]*len(ROOT),'partial or duplicate root milestones')
        ordered(serial,BOOT+ROOT)
    check(serial.count('BSD root:')==hits[1],'unexpected root')
    panic = 'panic(' in serial
    check(panic==(ASSERTION in serial),'unexpected panic')
    counts = read_counts(read('counts'))
    items = FILES.copy()
    host = None
    access = None
    order = None
    if (folder/'order').is_file():
        items.append('order')
        order=read('order').strip()
        check(order in ('on','off'),'capability order setting')
    if (folder/'pci').is_file():
        items.append('pci')
        m = re.fullmatch(r'id=(0x[0-9a-f]+) cfg=(\d+) xhci=(\d+) mmio_r=(\d+) mmio_w=(\d+)\n',read('pci'))
        check(m,'invalid PCI observation')
        access = dict(pci_id=m[1],cfg=int(m[2]),xhci=int(m[3]),mmio_r=int(m[4]),mmio_w=int(m[5]))
    if mode=='emmc':
        host = partition(folder)
        items.extend(['io','fd'])
    pcap = None
    rx=[]
    hot=[]
    if (folder/'pci.hot').is_file():
        items.append('pci.hot')
        for line in read('pci.hot').splitlines():
            count,addr,val=line.split()
            if addr in ('@0x34','@0x98','@0x84','@0x70') and int(val,16)>0x10:
                hot.append([int(addr[1:],16),int(val,16),int(count)])
        hot.sort()
    if mode=='net-frame':
        items.append('local.pcap')
        data = (folder/'local.pcap').read_bytes()
        check(data[:24]==bytes.fromhex('d4c3b2a10200040000000000000000000000010001000000'),'pcap header')
        pcap = len(data)-24
        if (folder/'peer').is_file():
            items.append('peer')
            rx=peer_parser(data,read('peer'),trace)
    ops = usb_reads(trace,sector)
    blocks = [(int(lba),int(count)) for lba,count in re.findall(
        r'^virtio_blk_handle_read vdev <ptr> req <ptr> sector (\d+) nsectors (\d+)$',trace,re.M)]
    check(len(blocks)==trace.count('virtio_blk_handle_read '),'VirtIO block trace')
    check(all(n>0 and (lba+n)*512<=volume.BYTES for lba,n in blocks),'VirtIO read outside disk')
    completions=list(map(int,re.findall(r'^virtio_blk_req_complete .* status (\d+)$',trace,re.M)))
    check(len(completions)==trace.count('virtio_blk_req_complete '),'VirtIO request completion')
    check(trace.count('virtio_blk_rw_complete ')==len(blocks)==
          trace.count('virtio_blk_rw_complete vdev <ptr> req <ptr> ret 0\n'),'VirtIO read completions')
    if blocks:
        check(blocks[:3]==[(0,1),(1,1),(2,32)] and any(lba==2048 for lba,_ in blocks),'VirtIO GPT and APFS')
    check(trace.count('virtio_blk_handle_write')+trace.count('scsi_disk_dma_command_WRITE')
          ==counts['writes']==0,'disk write')
    status = list(map(int,re.findall(r'^virtio_set_status vdev <ptr> val (\d+)$',trace,re.M)))
    check(trace.count('virtio_set_status')==len(status),'unknown status')
    pci = re.findall(r'^pci_cfg_write ([\w-]+) 00:0[23]\.0 @0x20 <- 0x100[0-9a-f]{5}$',trace,re.M)
    frames = re.findall(r'^memory_region_ops_read 0x8020008 (0x[0-9a-f]+) 4$',trace,re.M)
    return dict(mode=mode,sector=sector,disk=match[3],runtime=read('runtime.sha').split()[0],
                sha256={name:sha256((folder/name).read_bytes()).hexdigest() for name in items},
                rc=int(read('status')),counts=counts,partition=host,root=hits,frame=frames,access=access,
                controller_assert=panic,pci=pci,status=status,local_bytes=pcap,
                notifications=trace.count('virtio_queue_notify '),rx_lengths=rx,hot=hot,
                msix_enabled='pci_cfg_write nec-usb-xhci 00:01.0 @0x92 <- 0x800e' in trace,
                spi80=trace.count('memory_region_ops_write 0x8020040 0x50 4\n'),
                spi_writes=trace.count('memory_region_ops_write 0x8020040 '),
                usb_reads=len(ops),usb_bytes=sum(n*sector for _,n in ops),
                usb_sequence=sha256(str(ops).encode()).hexdigest(),
                order=order,virtio_reads=len(blocks),virtio_bytes=sum(512*n for _,n in blocks),
                virtio_completed=len(completions),virtio_errors=sum(x!=0 for x in completions),
                virtio_sequence=sha256(str(blocks).encode()).hexdigest())


PROFILES = {mode:(mode,512) for mode in (
    'apple','stock','apple-msi','stock-msi','usb-msi','apple-ref','apple-frame',
    'stock-frame','usb-frame','net-frame','xhci-frame')}
PROFILES.update(usb512=('usb',512),usb4096=('usb',4096),emmc1=('emmc',512),emmc2=('emmc',512))
PROFILES.update({k+'-observe':(k+'-frame',512) for k in ('apple','stock','net')})
PROFILES.update({k+'-order':(k+'-frame',512) for k in ('apple','stock','net')})
PROFILES.update({k:('net-frame',512) for k in ('net-reverse','net-peer','pair1','pair2')})
USB = {512:(66,261120,'3703123d454917214eb47aea70635d794fede455ce9bc7dba0afe1d11a33bc8d'),
       4096:(65,290816,'1b26ade2b70e324161fbbdf069dc327c92a7e4d887c7f9ae364c73b3efc40605')}
BARS = {'apple':'vmapple-virtio-blk-pci','stock':'virtio-blk-pci-non-transitional',
        'net':'virtio-net-pci-non-transitional'}


def validate(rows):
    # Regression assertions for this particular published run, not success criteria for future ports.
    check(set(rows)==set(PROFILES),'missing trial')
    for key,(mode,sector) in PROFILES.items():
        r=rows[key]
        check((r['mode'],r['sector'],r['disk'])==(mode,sector,GPT[sector]),'profile or sector')
        base=mode.split('-')[0]
        panic=mode.endswith(('-msi','-ref'))
        fixed=mode.endswith('-frame')
        pair=key in ('pair1','pair2')
        peer=pair or key=='net-peer'
        enabled=key.endswith('-order') or peer
        control=key=='net-reverse'
        disk=enabled and (pair or base in ('apple','stock'))
        usb=base in ('usb','emmc','net','xhci') and not panic and not pair
        rt=FRAME if fixed or mode.endswith('-ref') else DEB if base in ('usb','emmc') and not panic else BLOCK
        if enabled or control:
            rt=STABLE if pair else ORDER
        check(r['order']==('on' if enabled else 'off' if control else None),'order switch')
        check(r['runtime']==rt,'runtime')
        files=FILES+(['fd','io'] if base=='emmc' else ['local.pcap'] if base=='net' else [])
        if peer:
            files.append('peer')
        if enabled or control:
            files.append('order')
        if control:
            files.append('pci.hot')
            check([(a,b) for a,b,_ in r['hot']]==[(52,152),(112,0x2146009),(132,0x5147009),(152,0x38411)]
                  and all(n>50000 for _,_,n in r['hot']),'repeated PCI capability walk')
        else:
            check(not r['hot'],'unexpected repeated PCI reads')
        if key.endswith('-observe') or enabled or control:
            files.append('pci')
            access=r['access']
            check(access and access['pci_id']==CONFIG_IDS[base] and access['xhci']>0,'PCI or xHCI observation')
            if enabled:
                check(0<access['cfg']<1000 and min(access['mmio_r'],access['mmio_w'])>0,'no VirtIO MMIO')
            else:
                check(access['cfg']>2000000 and access['mmio_r']==access['mmio_w']==0,'no repeated config reads')
        else:
            check(r['access'] is None,'unexpected PCI observation')
        check(set(r['sha256'])==set(files) and all(re.fullmatch(HEX,x) for x in r['sha256'].values()),
              'source digests')
        check(r['rc']==(0 if panic else 124) and r['controller_assert'] is panic,'controller outcome')
        check(r['frame']==(['0x80500040'] if fixed else ['0x500040'] if mode=='apple-ref' else []),'frame')
        bars=[BARS[base]] if not panic and base in BARS else []
        if pair:
            bars.append(BARS['apple'])
        check(sorted(r['pci'])==sorted(bars),'PCI BAR')
        c=r['counts']
        check(set(c)==set(COUNT) and c['boot']==11 and c['kernel']>100 and
              c['user']==c['back']==c['svc']==c['writes']==0,'exception or write counts')
        check((25<=c['elapsed']<=60) if panic else (179<=c['elapsed']<=182),'duration')
        check(c['reads']==r['usb_reads']+r['virtio_reads'],'read counters')
        check(r['root']==[int(usb or disk)]*len(ROOT),'root markers')
        check((r['usb_reads'],r['usb_bytes'],r['usb_sequence'])==
              (USB[sector] if usb else (0,0,sha256(b'[]').hexdigest())),'disk transactions')
        check(r['virtio_errors']==0 and r['virtio_completed']==(65+int(base=='stock') if disk else 0),
              'VirtIO completions')
        actual=(r['virtio_reads'],r['virtio_bytes'],r['virtio_sequence'])
        check(actual==((65,257024,'cd53360791b99ba1452a5d36f830a44decc60641ca9017abadf3cb98f1479ca4')
                       if disk else (0,0,sha256(b'[]').hexdigest())),'VirtIO reads')
        if enabled:
            status=[x for x in r['status'] if x]
            check(sorted(status)==sorted([1,1,3,11,15,15]*(2 if pair else 1)) and
                  status[-1]==15,'VirtIO DRIVER_OK')
            check(r['notifications']==(69 if pair else {'stock':67,'apple':66,'net':3}[base]),'queue notifications')
            check(r['spi_writes']>0 and r['spi_writes']>=r['virtio_reads'],'VirtIO interrupts')
        else:
            nstatus = 3 if panic else 9 if fixed else 7
            check(r['status']==([0]*nstatus if base in BARS else []),'VirtIO state')
            check(r['notifications']==0 and r['spi_writes']==r['spi80'] and
                  bool(r['spi80'])==(base=='xhci'),'interrupt traffic')
        check(r['msix_enabled']==(base=='xhci'),'MSI-X control')
        check(r['local_bytes']==(344 if peer else 0 if base=='net' else None) and
              r['rx_lengths']==([72,106,154] if peer else []),'Ethernet capture and queue')
        if base=='emmc':
            host=r['partition']
            check(host and re.fullmatch('0[0-7]+',host['flags']) and
                  int(host['flags'],8)&0o200003==0o200000,'expected arm64 read-only direct I/O')
            check(host['rd_ios']>0 and host['rd_sectors']*512>=r['usb_bytes'] and
                  host['wr_ios']>=0 and host['wr_sectors']>=0,'partition counters')
        else:
            check(r['partition'] is None,'unexpected backend')
    for k in ('counts','disk.trace','guest.serial'):
        check(rows['emmc1']['sha256'][k]!=rows['emmc2']['sha256'][k],'duplicate run')
        check(rows['pair1']['sha256'][k]!=rows['pair2']['sha256'][k],'duplicate paired run')


def check_matching(path):
    # Public IOKit matching properties only. Presence does not prove a driver attached.
    data=path.read_bytes()
    check(sha256(data).hexdigest()=='b9dd1cdf46a499b43fbd2a304ee0da2a2311bfbde5f7bc7bd1cf1e3b9c4b8142',
          'unexpected kernel input')
    marker=data.index(b'<key>_PrelinkInfoDictionary</key>')
    xml=data[data.rindex(b'<plist',0,marker):data.index(b'</plist>',marker)+8]
    wanted={
        'AppleVirtIOPCITransport':('IOPCIDevice','IOPCIPrimaryMatch','0x00001af4&0x0000FFFF'),
        'AppleVirtIOUtilPCITransport':('IOPCIDevice','IOPCIPrimaryMatch','0x1a00106b&0xFFFFFFFF'),
        'AppleVirtIOBlock':('AppleVirtIOTransport','IOVirtIOPrimaryMatch','0x00021af4'),
        'AppleVirtIOStorageDevice':('AppleVirtIOTransport','IOVirtIOPrimaryMatch','0x1a00106b'),
        'AppleVirtIONetwork':('AppleVirtIOTransport','IOVirtIOPrimaryMatch','0x00011af4')}
    found=set()
    for extension in plistlib.loads(xml)['_PrelinkInfoDictionary']:
        if extension.get('CFBundleIdentifier') not in ('com.apple.driver.AppleVirtIO','com.apple.iokit.AppleVirtIOStorage'):
            continue
        for name,group in extension.get('IOKitPersonalities',{}).items():
            if name in wanted:
                provider,key,value=wanted[name]
                check(group['IOProviderClass']==provider and group[key]==value,'driver match')
                found.add(name)
    check(found==set(wanted),'missing VirtIO personality')


def verify(build=None, inputs=None):
    items = volume.prepare()
    if inputs:
        check_matching(inputs/'KernelCache.raw')
        raw = (inputs/'DeviceTree.raw').read_bytes()
        items.update(volume.msi(raw))
        for tree in [items['msi.adt'],volume.rtc.prepare(raw,empty=True)['io.adt']]:
            check('RAMDisk' not in h.DeviceTree(tree).nodes[h.ROOT+'/chosen/memory-map'],'memory disk still present')
        image = inputs/'restore.img'
        if image.exists():
            for sector,value in GPT.items():
                check(volume.digest(image,sector)==value,'GPT image')
    if build:
        items['msi.bin']=(build/'msi.bin').read_bytes()
        peer=sha256((build/'frame-peer.elf').read_bytes()).hexdigest()
        check((BASE/'peer.sha').read_text().strip()==peer+'  volume/frame-peer.elf','peer executable')
    hashes={}
    for manifest in ['volume.sha','msi.sha']:
        for line in (BASE/manifest).read_text().splitlines():
            digest,name=line.split('  volume/')
            check(name not in hashes and re.fullmatch(HEX,digest),'manifest entry')
            hashes[name]=digest
    check(set(hashes)==set(volume.prepare())|{'msi.bin','msi.adt','msi.args'},'volume inputs')
    for name,data in items.items():
        check(sha256(data).hexdigest()==hashes[name],name)
    rows=json.loads((BASE/'volume.log').read_text())
    validate(rows)
    print('A1 disk checks OK: GPT 512/4096, APFS, 2 eMMC file runs, PCI interrupts and EL0 counters')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--collect',type=Path,help='private parent with vol-* evidence directories')
    params=parser.parse_args()
    if params.collect:
        rows={key:collect(params.collect/('vol-'+key)) for key in PROFILES}
        validate(rows)
        print(json.dumps(rows,sort_keys=True,indent=2))
    else:
        verify()
