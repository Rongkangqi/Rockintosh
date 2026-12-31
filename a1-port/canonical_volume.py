"""Extract only the original mtree.txt from 21G115 canonical volume metadata for a private trial."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import plistlib
import struct
import zipfile

from handoff import check
from monterey_media import checked_input
from install_carrier import BLOCK, STAMP, fork, key, pack, text_field, tree
from release_volumes import META, META_HASH, INPUTS, LENGTH, member

ARCHIVE = '7b0aae54a31e5cc06faed497b3b49de0510811068419fc89dc2a24199fb8160a'
TABLE = '6e0a0775e5aa3a48daefe1e7e0948d66e662419275e6ca4fa18abd5b50016cec'
DB = '0da186276f172da65176b9c3b8e3c52f9ef70e0f4040000187bdf2c362389940'
TABLE_LEN = 88467854
LABEL = 'A1Metadata'
COUNT = 32768
START = 33
ORIGINAL = '7d404aca2c937e1d013475c78fa66ae27cfa6ed1a9aaaa75ba3c7f9a4cc771cd'


def extract(data):
    import lzfse
    check(len(data)==100765854 and sha256(data).hexdigest()==META_HASH,'21G115 metadata')
    src = memoryview(data)[27:]
    check(src[:4]==b'pbze' and struct.unpack_from('>Q',src,4)==(4194304,),'PBZE header')
    body = bytearray()
    pos = 12
    for i in range(63):
        check(pos+16<=len(src),'truncated chunk')
        plain,stored = struct.unpack_from('>QQ',src,pos)
        pos += 16
        check(0<stored<=plain and plain==(4194304 if i<62 else 2255490) and
              pos+stored<=len(src),'PBZE bounds')
        chunk = bytes(src[pos:pos+stored])
        raw = lzfse.decompress(chunk) if stored<plain else chunk
        check(len(raw)==plain,'PBZE data')
        body.extend(raw)
        pos += stored
    check(pos==len(src) and len(body)==262302338 and sha256(body).hexdigest()==ARCHIVE,'Apple Archive')
    return members(memoryview(body))


def members(data):
    # Fixed AA01 release profile only. Never create files named by the archive.
    check(bytes(data[:6])==b'AA01F\x00' and data[6:17]==b'TYP1DPATP\x00\x00','directory')
    pos = 70
    result = None
    for name,length,digest in [(b'digest.db',173834240,DB),(b'mtree.txt',TABLE_LEN,TABLE)]:
        head = bytes(data[pos:pos+87])
        check(head[:17]==b'AA01W\x00TYP1FPATP\x09\x00' and head[17:26]==name and
              head[-8:-4]==b'DATB' and struct.unpack_from('<I',head,83)==(length,),'member layout')
        pos += 87
        part = data[pos:pos+length]
        check(len(part)==length and sha256(part).hexdigest()==digest,'member data')
        if name==b'mtree.txt':
            result = bytes(part)
        pos += length
    check(pos==len(data),'archive trailer')
    return result


def entry(number,first=0,length=0):
    folder = number==2
    data = pack('HHII5I',1 if folder else 2,0 if folder else 2,3 if folder else 0,
                number,STAMP,STAMP,STAMP,STAMP,0)
    data += pack('IIBBHI',0,0,0,0,0o40555 if folder else 0o100444,0)+bytes(40)
    return data if folder else data+fork(first,length)+bytes(80)


def build(table,volume):
    check(len(table)==TABLE_LEN and sha256(table).hexdigest()==TABLE,'unmodified table')
    check(len(volume)==33554432 and sha256(volume).hexdigest()==ORIGINAL,'original release medium')
    blobs = []
    for i,(_,name,_,_,digest) in enumerate(INPUTS):
        pos = (START+2*i)*BLOCK
        payload = volume[pos:pos+LENGTH]
        check(sha256(payload).hexdigest()==digest,'release envelope')
        blobs.append((name,payload))
    # HFS+ catalog uses case-insensitive order.
    blobs.insert(1,('mtree.txt',table))
    records = [key(1,LABEL)+entry(2),key(2,'')+pack('HHI',3,0,1)+text_field(LABEL)]
    threads = []
    disk = bytearray(COUNT*BLOCK)
    end = START
    for i,(name,blob) in enumerate(blobs):
        records.append(key(2,name)+entry(16+i,end,len(blob)))
        threads.append(key(16+i,'')+pack('HHI',4,0,2)+text_field(name))
        check(end*BLOCK+len(blob)<len(disk)-BLOCK,'data fork')
        disk[end*BLOCK:end*BLOCK+len(blob)] = blob
        end += (len(blob)+BLOCK-1)//BLOCK
    head = pack('HHI4sI',0x482b,4,0x100,b'10.0',0)
    head += pack('14IQ',STAMP,STAMP,0,0,3,0,BLOCK,COUNT,COUNT-end-1,end,BLOCK,BLOCK,19,1,1)+bytes(32)
    head += fork(1,BLOCK,BLOCK)+fork(2,15*BLOCK,15*BLOCK)+fork(17,16*BLOCK,16*BLOCK)+bytes(160)
    check(len(head)==512,'header')
    disk[1024:1536] = disk[-1024:-512] = head
    for block in range(end):
        disk[BLOCK+block//8] |= 1<<(7-block%8)
    disk[2*BLOCK-1] |= 1
    disk[2*BLOCK:START*BLOCK] = tree(15,[])+tree(16,records+threads)
    return disk


def prepare(ipsw,original):
    with ipsw.open('rb') as fp:
        checked_input(fp)
        with zipfile.ZipFile(fp) as z:
            metadata = plistlib.loads(z.read('BuildManifest.plist'))
            identity, = [i for i in metadata['BuildIdentities'] if i['Info']['DeviceClass']=='vma2macosap'
                         and i['Info']['Variant']=='macOS Customer']
            table = extract(member(z,identity['Manifest'],META,100765854,META_HASH))
    return build(table,original.read_bytes())


if __name__=='__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('ipsw',type=Path)
    parser.add_argument('release',type=Path)
    parser.add_argument('out',type=Path)
    args = parser.parse_args()
    medium = prepare(args.ipsw,args.release)
    with args.out.open('xb') as out:
        out.write(medium)
    print(json.dumps(dict(bytes=len(medium),sha256=sha256(medium).hexdigest())))
