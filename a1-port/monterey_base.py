"""Additional, hash-locked 21G115 volume handoffs. Only unmodified Apple inputs."""
from pathlib import Path
from hashlib import sha256, sha384
import argparse
import plistlib
import struct
import zipfile
import zlib

from handoff import DeviceTree, check, BA, FIRST_FREE
from monterey import CHOSEN, large_memory
from monterey_media import checked_input, store

BASE_DMG='e4e2b8196780254848045e95ff523612436008a0ad3ba8399163db5768e9ba25'
BASE_RAW='cd78f18942ce2afa4f5f60e6c381cea29ffe94d7a23803d4db92a19c28ef1ba2'
BASE_BYTES=1891665408
ADDRESS=0x68044000


def expand(image, out):
    image.seek(-512,2)
    trailer=image.read(512)
    xml,length=struct.unpack_from('>QQ',trailer,216)
    check(trailer[:4]==b'koly' and (xml,length)==(1822082560,7955),'base UDIF layout')
    image.seek(xml)
    tables=plistlib.loads(image.read(length))['resource-fork']['blkx']
    check(len(tables)==6,'base tables')
    digest=sha256()
    for entry in tables:
        a=entry['Data']
        start,n,base=struct.unpack_from('>QQQ',a,8)
        check(a[:4]==b'mish' and not base and start*512==out.tell(),'base section')
        crc=0
        for kind,zero,idx,num,pos,span in struct.iter_unpack('>IIQQQQ',a[204:-40]):
            check(not zero and kind in (1,2) and (start+idx)*512==out.tell() and
                  0<num<=n-idx and span==(512*num if kind==1 else 0) and pos+span<=xml,
                  'base extent')
            image.seek(pos)
            left=num*512
            while left:
                size=min(left,8<<20)
                block=image.read(size) if kind==1 else bytes(size)
                check(len(block)==size,'short base extent')
                if kind==1:
                    crc=zlib.crc32(block,crc)
                digest.update(block)
                out.write(block)
                left-=size
        check(crc==struct.unpack_from('>I',a,72)[0] and out.tell()==(start+n)*512,'base CRC')
    check(out.tell()==BASE_BYTES and digest.hexdigest()==BASE_RAW,'base disk digest')


def tree(raw, name, tc, payload):
    dt=DeviceTree(raw)
    maps=CHOSEN+'/memory-map'
    check(dt.get(maps,'MemoryMapReserved-2')==bytes(16),'map slot')
    del dt.nodes[maps]['MemoryMapReserved-2']
    check(BA+4096<=ADDRESS and ADDRESS+len(payload)<FIRST_FREE,'payload bounds')
    dt.set(maps,name,struct.pack('<QQ',ADDRESS,len(payload)))
    dt.set(maps,'TrustCache',struct.pack('<QQ',0x63004000-tc,tc))
    result,index=dt.serialize_indexed()
    check(len(result)==166196 and index[CHOSEN+'/random-seed']==(3276,64),'map size')
    return result


def manifests(z, root, folder):
    def member(key, fp):
        info=root[key]
        data=z.read(info['Info']['Path'])
        check(sha384(data).digest()==info['Digest'] and sha256(data).hexdigest()==fp,
              'unexpected Apple file')
        return data
    module=member('Ap,BaseSystemTrustCache',
                  '1c040d49625656622b8378928de88bd4149c425812bbd0fc93e5991318ce213f')
    check(len(module)==22663 and struct.unpack_from('<I',module,43)==(1028,), 'base module')
    block=(struct.pack('<II',1,8)+module[23:]).ljust(32768,b'\0')
    store(folder/'base.tc',block,'2b1b034af5dc4c357c4efa98d276782a2dc4548c0a9ddad2d230739393cf45ec')
    original=(folder/'system.adt').read_bytes()
    args=(folder/'vm.args').read_bytes()
    check(sha256(original).hexdigest()=='c65b7e04947acf52af8ed5e9fc724e80268139bdbab7c228bfab88ef9070b3e6'
          and sha256(args).hexdigest()=='fe86500625c7569336dde7552990f4c772f6c8c3689db08673e77dc6c213be20',
          'wrong source profile')
    for key,mode,property_name,tc,digest in [
        ('SystemVolume','mapped','system-volume-auth-blob',0x58000,
         'c902333cdd00850438111561be07388d33d7fc86cfbc90c9238fb6aad6859dee'),
        ('BaseSystemVolume','base','base-system-volume-auth-blob',0x8000,
         'b81fe7757df1b6871f6b1d3722706752d230d540259c36bff5b50c1b24093b70')]:
        payload=member(key,digest)[21:]
        check(len(payload)==208,'root hash payload')
        blob=tree(original,property_name,tc,payload)
        expanded,boot=large_memory(blob,args)
        for suffix,data in [('adt',expanded),('args',boot),('payload',payload)]:
            with (folder/(mode+'.'+suffix)).open('xb') as out:
                out.write(data)


def extract(ipsw, folder):
    import tempfile
    with ipsw.open('rb') as fp:
        checked_input(fp)
        with zipfile.ZipFile(fp) as z:
            bm=plistlib.loads(z.read('BuildManifest.plist'))
            match,=[i['Manifest'] for i in bm['BuildIdentities']
                    if i['Info']['DeviceClass']=='vma2macosap' and
                    i['Info']['Variant']=='Customer Erase Install (IPSW)']
            manifests(z,match,folder)
            info=match['BaseSystem']
            with tempfile.TemporaryFile(dir=folder) as disk:
                digest=sha256()
                check384=sha384()
                with z.open(info['Info']['Path']) as src:
                    for part in iter(lambda:src.read(8<<20),b''):
                        disk.write(part)
                        digest.update(part)
                        check384.update(part)
                check(digest.hexdigest()==BASE_DMG and check384.digest()==info['Digest'],'base hash')
                with (folder/'base.partial').open('xb') as out:
                    expand(disk,out)
                (folder/'base.partial').rename(folder/'base.raw')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('ipsw',type=Path)
    p.add_argument('folder',type=Path)
    args=p.parse_args()
    extract(args.ipsw,args.folder)
