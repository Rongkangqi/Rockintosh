"""Generate private XNU volume selectors and sparse GPT test frames for A1."""
import argparse
from hashlib import sha256
from pathlib import Path
import mmap
import struct
from uuid import UUID
from zlib import crc32

from appledt import DeviceTree
from handoff import check
import highmem
import quad_args
import recovery
import volume

CHOSEN='/device-tree/chosen'
MIB=1<<20
DISK_BYTES=32<<30
START=31<<30
HFS=UUID('48465300-0000-11aa-aa11-00306543ecac').bytes_le
TEST=UUID('bf198ac2-a0e2-4b9a-aa64-2fa16d14660e').bytes_le
OTHER=UUID('16c9cd32-0af2-437e-9298-d0258955432a')
SELECTORS=('resource','match','absent','named')


def volume_id(path):
    # This is intentionally specific to the known, one-volume restore image.
    # A general APFS reader needs checkpoint and object-map traversal.
    check(not path.is_symlink() and path.is_file() and
          path.stat().st_size==recovery.SIZE,'restore input size')
    with path.open('rb') as f,mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as data:
        check(sha256(data).hexdigest()==recovery.IMG_SHA256,'restore digest')
        check(data[32:36]==b'NXSB' and struct.unpack_from('<IQ',data,36)==
              (4096,recovery.SIZE//4096),'container geometry')
        copies=[i for i in range(0,len(data),4096) if data[i+32:i+36]==b'APSB']
        check(len(copies)==2 and all(struct.unpack_from('<I',data,i+24)==(13,) and
              data[i+36:i+40]==bytes(4) and data[i+704:i+712]==b'ramdisk\0'
              for i in copies),'expected volume headers')
        values={UUID(bytes=data[i+240:i+256]) for i in copies}
        check(len(values)==1,'volume ID disagreement')
        result=values.pop()
        check(result.int and result!=OTHER and result.bytes!=data[72:88],'volume ID')
        return result


def select(tree,args,kind,uid):
    """Change only root selection and the associated tree length."""
    check(kind in SELECTORS and isinstance(uid,UUID) and uid.int and uid!=OTHER,'selector')
    dt=DeviceTree(tree)
    check(not {'boot-uuid','root-matching'} & dt.nodes[CHOSEN].keys() and
          'RAMDisk' not in dt.nodes[CHOSEN+'/memory-map'],'ambiguous root')
    offset=0x6c
    original=b'-v serial=3 rd=disk1s1'
    check(len(args)==4096 and struct.unpack_from('<I',args,0x68)==(len(tree),) and
          args[offset:offset+256]==original.ljust(256,b'\0'),'base arguments')
    cmd=b'-v serial=3'
    if kind=='resource':
        cmd+=b' rd=uuid boot-uuid='+str(uid).upper().encode('ascii')
    elif kind=='named':
        cmd=original
    else:
        name=str(OTHER if kind=='absent' else uid).upper()
        xml=('<dict><key>IOProviderClass</key><string>IOMedia</string>'
             '<key>IOPropertyMatch</key><dict><key>UUID</key>'
             f'<string>{name}</string></dict></dict>')
        dt.set(CHOSEN,'root-matching',xml.encode('ascii')+b'\0')
    data,index=dt.serialize_indexed()
    check(index[CHOSEN+'/random-seed']==(5272,256) and len(data)<0x40000,'tree boundaries')
    undo=DeviceTree(data)
    undo.nodes[CHOSEN].pop('root-matching',None)
    check(undo.serialize()==tree,'other tree fields')
    new=bytearray(args)
    new[offset:offset+256]=cmd.ljust(256,b'\0')
    struct.pack_into('<I',new,0x68,len(data))
    return data,bytes(new)


def frame(sector):
    check(sector in (512,4096),'sector size')
    front,back=bytearray(MIB),bytearray(MIB)
    last=DISK_BYTES//sector-1
    struct.pack_into('<B3sB3sII',front,446,0,b'\0\x02\0',0xee,b'\xff'*3,1,last)
    front[510:512]=b'\x55\xaa'
    records=bytearray(16384)
    for i,(kind,part,start,length,name) in enumerate([
        (HFS,TEST,MIB,30*MIB,'A1EMPTY'),
        (volume.APFS,volume.PART,START,recovery.SIZE,'A1APFS')]):
        struct.pack_into('<16s16sQQQ72s',records,i*128,kind,part,start//sector,
                         (start+length)//sector-1,0,name.encode('utf-16le'))
    n=len(records)//sector
    for dest,at,table,here,peer,lba in [
        (front,sector,2*sector,1,last,2),
        (back,MIB-sector,MIB-sector-16384,last,1,last-n)]:
        hdr=bytearray(struct.pack(volume.FIELDS,b'EFI PART',0x10000,92,0,0,here,peer,
                                  2+n,last-1-n,volume.DISK,lba,128,128,crc32(records)))
        struct.pack_into('<I',hdr,16,crc32(hdr))
        dest[at:at+len(hdr)]=hdr
        dest[table:table+len(records)]=records
    return bytes(front),bytes(back)


def generate(source):
    uid=volume_id(source/'restore.img')
    base=volume.msi((source/'DeviceTree.raw').read_bytes())
    tree,args=highmem.extend(base['msi.adt'])
    files={}
    for k in SELECTORS:
        t,a=select(tree,args,k,uid)
        files[k+'.adt']=t
        files[k+'.args']=a
    for wide,name in [(False,'panel.args'),(True,'wide.args')]:
        panel=bytearray(quad_args.args(wide,False))
        check(panel[0x6c:0x6c+256]==b'-v -s serial=3 rd=disk1s1'.ljust(256,b'\0'),
              'panel diagnostic options')
        panel[0x6c:0x6c+256]=b'-v -s serial=3'.ljust(256,b'\0')
        struct.pack_into('<I',panel,0x68,len(files['match.adt']))
        files[name]=bytes(panel)
    for sector in (512,4096):
        files[f'front.{sector}'],files[f'back.{sector}']=frame(sector)
    return files


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=Path)
    p.add_argument('out',type=Path)
    a=p.parse_args()
    items=generate(a.source)
    a.out.mkdir(mode=0o700,exist_ok=False)
    for name,data in items.items():
        with (a.out/name).open('xb') as f:
            f.write(data)
        print(sha256(data).hexdigest()+'  select/'+name)
