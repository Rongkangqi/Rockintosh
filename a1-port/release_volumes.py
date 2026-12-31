"""Private 21G115 Apple Image4 inputs for native APFS verification. No signing or network."""
from argparse import ArgumentParser
from hashlib import sha256, sha384
from pathlib import Path
import json
import plistlib
import struct
import zipfile

from handoff import check
from install_carrier import BLOCK, STAMP, fork, key, pack, text_field, tree
from monterey_media import checked_input

TICKET = 'Firmware/Manifests/restore/macOS Customer/apticket.vma2macosap.im4m'
TICKET_HASH = '5ff275aaa13a0ece2359e0a53693f2faaab94b12d29295e717c84aedb9a072fc'
META = 'Ap,SystemVolumeCanonicalMetadata'
META_HASH = 'b2e8e053811e887c8324fc6980f438ec160a56292708134aef8e4b1de8838a0b'
INPUTS = (
    ('BaseSystemVolume','Base.img4','csys',
     'b81fe7757df1b6871f6b1d3722706752d230d540259c36bff5b50c1b24093b70',
     'a96ee0cb38beb1649b4b79fc6e74e09aac517549d53029d8c0e634b82b83f542'),
    ('SystemVolume','System.img4','isys',
     'c902333cdd00850438111561be07388d33d7fc86cfbc90c9238fb6aad6859dee',
     '57c28290b2c223574d5d99838d7155a23ba65ddc458441f541e8cc0729e7180c'),
)
LENGTH = 4319
BLOCKS = 8192
START = 33
LABEL = 'A1Verify'


def member(z,manifest,k,size,digest):
    item = manifest[k]
    info = z.getinfo(item['Info']['Path'])
    check(info.file_size==size and item['Trusted'] is True,'unexpected inventory')
    raw = z.read(info)
    check(sha256(raw).hexdigest()==digest and sha384(raw).digest()==item['Digest'],'component digest')
    return raw


def envelopes(z):
    from asn1crypto import core

    class Image(core.Sequence):
        _fields = [('magic',core.IA5String),('component',core.Sequence),
                   ('ticket',core.Sequence,{'explicit':0})]

    catalog = plistlib.loads(z.read('BuildManifest.plist'))
    identity, = [i for i in catalog['BuildIdentities'] if i['Info']['DeviceClass']=='vma2macosap'
                 and i['Info']['Variant']=='macOS Customer']
    manifest = identity['Manifest']
    ticket = z.read(TICKET)
    check(len(ticket)==4076 and sha256(ticket).hexdigest()==TICKET_HASH,'ticket identity')
    im4m = core.Sequence.load(ticket,strict=True)
    check(im4m[0].native=='IM4M' and im4m.dump()==ticket,'ticket format')
    refs = {r['Digest'] for r in manifest.values()}
    check(len(refs)==len(manifest)==12 and all(len(d)==48 and ticket.count(d)==1 for d in refs),
          'identity digest inventory')
    member(z,manifest,META,100765854,META_HASH)
    images = []
    expected = []
    for k,name,kind,original,result in INPUTS:
        raw = member(z,manifest,k,229,original)
        im4p = core.Sequence.load(raw,strict=True)
        check(len(im4p)==4 and im4p[0].native=='IM4P' and im4p[1].native==kind,'payload type')
        payload = im4p[3].native
        check(len(payload)==208 and struct.unpack_from('<4I',payload)==(2,0,1,32),'release payload layout')
        expected.append(payload[16:48])
        # Only the outer DER container is new. Both signed release inputs are byte-for-byte originals.
        blob = Image({'magic':'IMG4','component':im4p,'ticket':im4m}).dump()
        item = Image.load(blob,strict=True)
        check(item['magic'].native=='IMG4' and item['component'].dump()==raw and
              item['ticket'].untag().dump()==ticket and len(blob)==LENGTH and
              sha256(blob).hexdigest()==result,'release bytes changed')
        images.append((name,blob))
    return images,expected


def inspect_release(folder,expected):
    from dissect.apfs import APFS
    from dissect.apfs.objects import IntegrityMeta
    from dissect.util.stream import RangeStream
    from monterey_volumes import SOURCES, inspect, validate

    validate([inspect(folder/(name+'.raw'),name) for name in SOURCES])
    check(len(expected)==2 and expected[0]!=expected[1],'distinct volume hashes')
    for name,(_,_,first,last) in SOURCES.items():
        with (folder/(name+'.raw')).open('rb') as source:
            v, = APFS(RangeStream(source,first*512,(last-first+1)*512)).volumes
            oid = v.object.apfs_integrity_meta_oid
            if name=='os':
                check(not v.is_sealed and not oid,'unexpected OS seal')
                continue
            check(name=='base' and v.is_sealed and oid,'Base System integrity object')
            meta = IntegrityMeta.from_address(v.container,v.omap.lookup(oid,v.xid))
            check(meta.is_valid() and meta.oid==oid,'integrity metadata object')
            info = meta.object
            offset = info.im_root_hash_offset
            check((info.im_version,info.im_flags,int(info.im_hash_type),offset)==(2,0,1,128),
                  'integrity metadata fields')
            check(bytes(meta.block[offset:offset+32])==expected[0],'Base System root mismatch')
    return dict(identity_digests=12,images=2,unchanged=True,metadata_bytes=100765854,
                base_root_matches=True,os_integrity_object=False)


def record(number,start):
    directory = number==2
    data = pack('HHII5I',1 if directory else 2,0 if directory else 2,2 if directory else 0,
                number,STAMP,STAMP,STAMP,STAMP,0)
    data += pack('IIBBHI',0,0,0,0,0o40555 if directory else 0o100444,0)+bytes(40)
    if not directory:
        data += fork(start,LENGTH)+bytes(80)
    return data


def carrier(files):
    """A 32 MiB read-only HFS+ view. No signing keys or other IPSW members."""
    check(len(files)==2,'file count')
    catalog = [key(1,LABEL)+record(2,0),key(2,'')+pack('HHI',3,0,1)+text_field(LABEL)]
    threads = []
    body = b''
    for i,((name,data),(_,filename,_,_,digest)) in enumerate(zip(files,INPUTS)):
        check(name==filename and len(data)==LENGTH and sha256(data).hexdigest()==digest,'file identity')
        catalog.append(key(2,name)+record(16+i,START+2*i))
        threads.append(key(16+i,'')+pack('HHI',4,0,2)+text_field(name))
        body += data.ljust(2*BLOCK,b'\0')
    end = START+4
    bitmap = bytearray(BLOCKS//8)
    for n in [*range(end),BLOCKS-1]:
        bitmap[n//8] |= 1<<(7-n%8)
    head = pack('HHI4sI',0x482b,4,0x100,b'10.0',0)
    head += pack('14IQ',STAMP,STAMP,0,0,2,0,BLOCK,BLOCKS,BLOCKS-end-1,end,BLOCK,BLOCK,18,1,1)+bytes(32)
    head += fork(1,len(bitmap),BLOCK)+fork(2,15*BLOCK,15*BLOCK)+fork(17,16*BLOCK,16*BLOCK)+bytes(160)
    prefix = bytes(1024)+head+bytes(BLOCK-1536)+bytes(bitmap).ljust(BLOCK,b'\0')
    prefix += tree(15,[])+tree(16,catalog+threads)
    check(len(prefix)==START*BLOCK and len(head)==512,'carrier structure')
    return (prefix+body).ljust(BLOCKS*BLOCK-1024,b'\0')+head+bytes(512)


def prepare(ipsw,folder):
    with ipsw.open('rb') as source:
        checked_input(source)
        with zipfile.ZipFile(source) as z:
            files,expected = envelopes(z)
    report = inspect_release(folder,expected)
    disk = carrier(files)
    report.update(carrier_bytes=len(disk),carrier_hash=sha256(disk).hexdigest())
    return disk,report


if __name__=='__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('ipsw',type=Path)
    parser.add_argument('private',type=Path)
    parser.add_argument('--output',type=Path)
    args = parser.parse_args()
    disk,report = prepare(args.ipsw,args.private)
    if args.output:
        with args.output.open('xb') as f:
            f.write(disk)
    print(json.dumps(report,separators=(',',':')))
