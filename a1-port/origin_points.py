"""Build a private table of text intervals from local Mach-O metadata only."""
import argparse
from hashlib import sha256
from pathlib import Path
import re
import struct

from handoff import check, inspect_kernel
from sched_points import METHODS, NAMES
from startup_map import commands, DIGEST, PUBLIC


IMAGES=('com.apple.kernel','com.apple.filesystems.apfs','com.apple.filesystems.hfs.kext',
        'com.apple.iokit.IOStorageFamily','com.apple.driver.AppleFileSystemDriver',
        'com.apple.iokit.AppleVirtIOStorage','com.apple.driver.AppleBSDKextStarter',
        'com.apple.driver.AppleARMPlatform')
BANDS=('unclassified','kernel','apfs','hfs','storage','filesystem_driver','virtio_storage','bsd_starter',
       'IOService','IOLock','vfs','vnode','thread','mutex','test_outer','test_inner',
       'ARMPlatform','AppleARMPE','AppleARMRTC','AppleARMIO','AppleARMCPU','AppleARMNORNVRAM')
EXTRA={s:v for s,v in PUBLIC.items() if v in
       {'service','service_ptr','resource','resource_ptr','publish'}}
EXTRA.update({
    '__ZN9IOService15publishResourceEPK8OSSymbolP8OSObject':'publish_symbol',
    '__ZN9IOService19copyMatchingServiceEP12OSDictionary':'copyMatchingService',
    '__ZN9IOService19getMatchingServicesEP12OSDictionary':'getMatchingServices',
    '__ZN9IOService15registerServiceEj':'registerService',
    '__ZN9IOService13startMatchingEj':'startMatching',
    '__ZN9IOService23addMatchingNotificationEPK8OSSymbolP12OSDictionaryPFbPvS5_PS_P10IONotifierES5_S5_i':'notify',
    '__ZN9IOService23addMatchingNotificationEPK8OSSymbolP12OSDictionaryiU13block_pointerFbPS_P10IONotifierE':'notify_block',
    '_IOLockAlloc':'IOLockAlloc','_IOLockFree':'IOLockFree',
    '_IOBSDNameMatching':'IOBSDNameMatching',
})
PLATFORM={
    '__ZN10AppleARMPE15getUTCTimeOfDayEPmPj':'platformReadUTC',
    '__ZN10AppleARMPE15setUTCTimeOfDayEmj':'platformWriteUTC',
    '__ZN11AppleARMRTC15getUTCTimeOfDayEPmPj':'rtcReadUTC',
    '__ZN11AppleARMRTC15setUTCTimeOfDayEmj':'rtcWriteUTC',
    '__ZN10AppleARMPE20callPlatformFunctionEPK8OSSymbolbPvS3_S3_S3_':'platformFunction',
}
LABELS=NAMES+tuple(EXTRA.values())+tuple(PLATFORM.values())
ROW=struct.Struct('<QQII')
CLASSES=('unknown','AppleAPFSContainer','IOMedia','IOResources','AppleFileSystemDriver',
         'IOAESAccelerator','IORTC','IOPlatformExpertDevice','IOPlatformExpert','IODTNVRAM',
         'IONVRAM','IONVRAMController','IOBlockStorageDriver','IOPMrootDomain','IOService',
         'IOHIDInterface','IONetworkInterface','IOUSBHostDevice','AppleARMRTC','AppleARMPE')


def images(kc):
    return {v[32:].split(b'\0')[0].decode():struct.unpack_from('<Q',v,16)[0]
            for t,v in commands(kc,0) if t==0x80000035}


def context(kc):
    # Only segment bounds and a small public service-name allowlist.
    records=[]
    for i,offset in enumerate(images(kc).values()):
        (a,m),=[struct.unpack_from('<QQ',v,24) for t,v in commands(kc,offset)
                if t==0x19 and v[8:24].rstrip(b'\0')==b'__TEXT_EXEC']
        records.append((a,a+m,i+1,0))
    records.sort()
    check(len(records)==216 and all(x[1]<=y[0] for x,y in zip(records,records[1:])),
          'image layout')
    for t,v in commands(kc,0):
        if t!=0x19 or v[8:24].rstrip(b'\0') not in (b'__TEXT',b'__PRELINK_TEXT'): continue
        base,span,off,size=struct.unpack_from('<4Q',v,24)
        check(size<=span and off+size<=len(kc),'image bounds')
        for s in re.finditer(rb'(?<=\0)(?:IO|Apple)[A-Za-z0-9_]{2,52}(?=\0)',kc[off:off+size]):
            label=s[0].decode()
            if label in CLASSES:
                records.append((base+s.start(),0,0,CLASSES.index(label)))
    check(len(records)==303,'service labels')
    return b''.join(ROW.pack(*r) for r in records)


def starts(data,base):
    # LC_FUNCTION_STARTS holds unsigned LEB128 deltas, terminated by zero.
    bits=delta=0
    for i,b in enumerate(data):
        check(bits<64,'oversize function delta')
        delta|=(b&127)<<bits
        if b&128:
            bits+=7
            continue
        if not delta:
            check(not bits and not any(data[i:]),'invalid padding')
            return
        base+=delta
        check(base<1<<64 and not base%4,'bad function boundary')
        yield base
        bits=delta=0
    raise ValueError('missing terminator')


def band(s):
    for prefix,code in (('__ZN9IOService','IOService'),('__ZNK9IOService','IOService'),
                        ('_IOLock','IOLock'),('_vfs_','vfs'),('_vnode_','vnode'),
                        ('_thread_','thread'),('_lck_mtx_','mutex')):
        if s.startswith(prefix): return BANDS.index(code)
    return 1


def generate(kc):
    check(len(kc)==81674240 and sha256(kc).hexdigest()==DIGEST,'unknown kernel')
    inspect_kernel(kc)
    entries=images(kc)
    rows=[]
    hooks=set()
    for number,name in enumerate(IMAGES,1):
        cmds=list(commands(kc,entries[name]))
        segments={v[8:24].rstrip(b'\0'):v for t,v in cmds if t==0x19}
        text=segments[b'__TEXT_EXEC']
        n=struct.unpack_from('<I',text,64)[0]
        check(len(text)==72+n*80,'section table')
        a,size=next(struct.unpack_from('<QQ',text,104+80*i) for i in range(n)
                    if text[72+80*i:88+80*i].rstrip(b'\0')==b'__text')
        base=struct.unpack_from('<Q',segments[b'__TEXT'],24)[0]
        (off,length),=[struct.unpack_from('<II',v,8) for t,v in cmds if t==0x26]
        check(length>0 and off+length<=len(kc),'start table')
        begin=[v for v in starts(kc[off:off+length],base) if a<=v<a+size]
        check(begin and begin==sorted(set(begin)),'function order')
        classes={}
        extras={}
        platform=name==IMAGES[-1]
        if number==1 or platform:
            (off,n,st,m),=[struct.unpack_from('<IIII',v,8) for t,v in cmds if t==2]
            check(off+16*n<=len(kc) and st+m<=len(kc),'symbols')
            strings=kc[st:st+m]
            targets={'_'+METHODS.get(k,k):i for i,k in enumerate(NAMES)}
            seen=set()
            for i,ty,sec,desc,va in struct.iter_unpack('<IBBHQ',kc[off:off+16*n]):
                if ty!=15 or not a<=va<a+size: continue
                s=strings[i:strings.index(0,i)].decode()
                if platform:
                    classes[va]=next((i for i,n in enumerate(BANDS) if i>16 and
                                      s.startswith('__ZN'+str(len(n))+n)),16)
                else:
                    classes[va]=band(s)
                if s in targets: seen.add(s)
                active=PLATFORM if platform else EXTRA
                if s not in active: continue
                key=LABELS.index(active[s])
                check(key not in hooks and va not in extras,'duplicate extra hook')
                extras[va]=key
                hooks.add(key)
            check(classes.keys()<=set(begin) and (platform or seen==targets.keys()),'export boundaries')
        rows.extend((x,y,classes.get(x,16 if platform else number),extras.get(x,0))
                    for x,y in zip(begin,begin[1:]+[a+size]))
    rows.sort()
    check(hooks==set(range(64,len(LABELS))) and len(LABELS)==84,'observer set')
    check(all(x[1]<=y[0] for x,y in zip(rows,rows[1:])),'overlap')
    return b''.join(ROW.pack(*r) for r in rows)+context(kc)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('kernel',type=Path)
    p.add_argument('output',type=Path)
    a=p.parse_args()
    data=generate(a.kernel.read_bytes())
    with a.output.open('xb') as f:
        f.write(data)
    print('records',len(data)//ROW.size,'sha256',sha256(data).hexdigest())
