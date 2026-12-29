"""Prepare private 21G115 test media from a local, hash-pinned IPSW. No network."""
import argparse
from hashlib import sha256
from pathlib import Path
import plistlib
import struct
import zipfile
import zlib

from handoff import check
from monterey import KERNEL, TREE, RAM_SHA, RAM_BYTES, prepare

IPSW = '5113f8d3c77fd725ea6357ced5764bc57183d2d388492c58c46ff2729d0658e5'
OS_BYTES = 31678531 * 512
OS_SHA = '76b75a85462d9c31de61338c9c6aeda8fe3cd24a15051bbecc894619b191f30d'
MEMBERS = {
    'DeviceTree': (6024, '0df01591588df3d75029837a66e9892f97d5d053d5e314195b6d7a90f01a86ec'),
    'KernelCache': (60326134, 'abdb5f258f1fbc8e0c3676ee67489ce56d2aff082df62aa946ec1d16ce15a137'),
    'RestoreRamDisk': (167546907, '7d3a18984df93b63b54a9d059a5dd56587996dbb5e235b8463776e9f5aad906b')
}


# The only accepted trust data are the two unchanged release modules from
# this exact IPSW. Never accept individual hashes or user-supplied modules.
MODULES = {
    'RestoreTrustCache': ('recovery', 23, 424, 0x63000000,
        'e3da3f4456eb43f3a95c9e3bf95b7681d39bc659ebed1b3007b9838328924d79',
        '08f2bc78724c477a80361de194aff34ae2deca059a9cf4e1d377dfaa531f4fce'),
    'StaticTrustCache': ('system', 25, 15656, 0x62fac000,
        '1bc196ae7f79dc6ba8448345897102218bfaaf87f59450e39eccc3ba7b344c01',
        'e8d90638e9d0e56c6fe0bdb599ed377710280fb132aade86aa38a6d05d25cb5d'),
}


def add_modules(z, manifest, dest):
    import handoff as h
    from hashlib import sha384
    from monterey import CHOSEN
    for key, (name, offset, count, addr, digest, serial_hash) in MODULES.items():
        info = manifest[key]
        data = z.read(info['Info']['Path'])
        check(sha384(data).digest() == info['Digest'] and sha256(data).hexdigest() == digest,
              'mismatched Apple release module')
        module = data[offset:]
        check(len(module) == 24 + 22*count and struct.unpack_from('<I',module)[0] == 1
              and struct.unpack_from('<I',module,20)[0] == count, 'unexpected module format')
        # XNU serialized_trust_caches, one module and 16 KiB page padding.
        region = (struct.pack('<II',1,8)+module).ljust(0x63004000-addr,b'\0')
        check(h.PA <= addr and addr + len(region) == 0x63004000, 'kernel overlap')
        store(dest/(name+'.tc'),region,serial_hash)
        dt = h.DeviceTree((dest/('vm-ram.adt' if name=='recovery' else 'vm.adt')).read_bytes())
        path = CHOSEN+'/memory-map'
        check(dt.get(path,'MemoryMapReserved-1') == bytes(16), 'expected free map slot')
        del dt.nodes[path]['MemoryMapReserved-1']
        dt.set(path,'TrustCache',struct.pack('<QQ',addr,len(region)))
        blob, index = dt.serialize_indexed()
        check(len(blob)==166196 and index[CHOSEN+'/random-seed']==(3276,64),'handoff layout')
        with (dest/(name+'.adt')).open('xb') as out:
            out.write(blob)
        if name == 'recovery':
            from monterey import large_memory
            large, args = large_memory(blob,(dest/'vm-ram.args').read_bytes())
            for n, img in [('large.adt',large),('large.args',args)]:
                with (dest/n).open('xb') as out:
                    out.write(img)


def add_volume(z, manifest, dest):
    # Pass the exact SystemVolume payload from the same verified OS image.
    from hashlib import sha384
    import handoff as h
    from monterey import CHOSEN, boot
    info = manifest['SystemVolume']
    wrapper = z.read(info['Info']['Path'])
    check(len(wrapper)==229 and sha384(wrapper).digest()==info['Digest'] and
          sha256(wrapper).hexdigest()=='c902333cdd00850438111561be07388d33d7fc86cfbc90c9238fb6aad6859dee',
          'unexpected system volume manifest')
    dt = h.DeviceTree((dest/'system.adt').read_bytes())
    dt.set(CHOSEN,'system-volume-auth-blob',wrapper[21:])
    blob, index = dt.serialize_indexed()
    check(len(blob)==166440 and index[CHOSEN+'/random-seed']==(3276,64),'volume layout')
    second = h.DeviceTree((dest/'system.adt').read_bytes())
    second.set(CHOSEN+'/boot-object-manifests','system-volume-auth-blob',wrapper[21:])
    alt, slots = second.serialize_indexed()
    check(len(alt)==len(blob) and slots[CHOSEN+'/random-seed']==(3276,64),'object layout')
    for name, raw in [('object.adt',alt),('volume.adt',blob),('volume.args',boot(len(blob),'disk1s1'))]:
        with (dest/name).open('xb') as out:
            out.write(raw)


def checked_input(fp):
    h = sha256()
    for data in iter(lambda: fp.read(8 << 20), b''):
        h.update(data)
    check(fp.tell() == 14081739387 and h.hexdigest() == IPSW, 'expected UniversalMac 12.6 21G115')
    fp.seek(0)


def store(path, data, digest):
    check(sha256(data).hexdigest() == digest, 'unexpected ' + path.name)
    with path.open('xb') as dest:
        dest.write(data)


def extract_small(z, files, dest):
    import lzfse
    for name, (size, digest) in MEMBERS.items():
        check(files[name].file_size == size, 'wrapper length')
        data = z.read(files[name])
        check(sha256(data).hexdigest() == digest, 'wrapper hash')
        if name == 'DeviceTree':
            store(dest/'DeviceTree.raw', lzfse.decompress(data[52:6014]), TREE)
        elif name == 'KernelCache':
            store(dest/'KernelCache.raw', data[57:57+0x3988000], KERNEL)
        else:
            check(len(data) == 27 + RAM_BYTES and data[1051:1053] == b'HX', 'HFSX')
            store(dest/'restore.img', data[27:], RAM_SHA)
    for name, blob in prepare(dest).items():
        with (dest/name).open('xb') as fp:
            fp.write(blob)


def catalog(fp, osfile):
    # The local ZIP header and OS entry are fixed by the outer file hash.
    check(osfile.compress_type == zipfile.ZIP_STORED and not osfile.flag_bits and
          osfile.file_size == 12513842166 and osfile.CRC == 0xab6ff290, 'OS entry')
    fp.seek(osfile.header_offset)
    header = fp.read(30)
    n, extra = struct.unpack_from('<HH', header, 26)
    check(header[:4] == b'PK\x03\x04' and fp.read(n) == osfile.filename.encode(), 'ZIP header')
    start = fp.tell() + extra
    fp.seek(start + osfile.file_size - 512)
    trailer = fp.read(512)
    xml, length = struct.unpack_from('>QQ', trailer, 216)
    check(trailer[:4] == b'koly' and (xml, length) == (12512998259, 843395) and
          struct.unpack_from('>Q', trailer, 492)[0]*512 == OS_BYTES, 'UDIF trailer')
    fp.seek(start + xml)
    tables = plistlib.loads(fp.read(length))['resource-fork']['blkx']
    check(len(tables) == 7, 'UDIF sections')
    return tables, xml


def expand(src, dest, tables, limit):
    import lzfse
    h = sha256()
    for table in tables:
        a = table['Data']
        start, span, base = struct.unpack_from('>QQQ', a, 8)
        count, = struct.unpack_from('>I', a, 200)
        want, = struct.unpack_from('>I', a, 72)
        check(a[:4] == b'mish' and len(a) == 204 + 40*count and not base and
              dest.tell() == 512*start and (start+span)*512 <= OS_BYTES, 'block table')
        check(struct.unpack_from('>IIQQQQ', a, len(a)-40) == (0xffffffff, 0, span, 0, 0, 0),
              'missing terminator')
        crc = sectors = 0
        for kind, reserved, idx, n, pos, size in struct.iter_unpack('>IIQQQQ', a[204:-40]):
            check(not reserved and idx == sectors and 0 < n <= span-sectors and
                  n*512 <= 282066944, 'extent bounds')
            if kind == 2:
                check(size == 0, 'zero extent')
                data = bytes(n*512)
            else:
                check(src.tell() == pos and 0 < size <= limit-pos, 'disk data fork')
                if kind == 1:
                    check(size == n*512, 'stored size')
                    data = src.read(size)
                else:
                    check(kind == 0x80000007 and max(size,n*512) <= 1048576, 'LZFSE extent')
                    data = lzfse.decompress(src.read(size))
            check(len(data) == n*512, 'short extent')
            if start == 409634 and not sectors:
                check(data[32:36] == b'NXSB' and span == 31268864, 'APFS partition')
            dest.write(data)
            h.update(data)
            # Type 2 (IGNORE) spans occupy LBAs but contribute no data to this CRC.
            if kind != 2:
                crc = zlib.crc32(data, crc)
            sectors += n
            del data
        check(crc == want and sectors == span, 'section CRC or length')
    check(src.tell() == limit and dest.tell() == OS_BYTES and h.hexdigest() == OS_SHA,
          'raw disk digest')
    # Consume the XML and trailer through ZipExtFile for the ZIP CRC check.
    check(len(src.read()) == 843395+512, 'trailer length')


def extract(source, dest, full):
    check(source.is_file() and not source.is_symlink(), 'local IPSW required')
    with source.open('rb') as fp:
        checked_input(fp)
        with zipfile.ZipFile(fp) as z:
            manifest = plistlib.loads(z.read('BuildManifest.plist'))
            check((manifest['ProductVersion'],manifest['ProductBuildVersion']) ==
                  ('12.6','21G115'), 'build')
            identity, = [i for i in manifest['BuildIdentities']
                         if i['Info']['DeviceClass'] == 'vma2macosap' and
                         i['Info']['Variant'] == 'Customer Erase Install (IPSW)']
            files = {k:z.getinfo(identity['Manifest'][k]['Info']['Path'])
                     for k in list(MEMBERS)+['OS']}
            dest.mkdir(mode=0o700)
            extract_small(z, files, dest)
            add_modules(z, identity["Manifest"],dest)
            add_volume(z, identity['Manifest'],dest)
            if full:
                tables, limit = catalog(fp, files['OS'])
                with z.open(files['OS']) as src, (dest/'os.partial').open('xb') as out:
                    expand(src, out, tables, limit)
                (dest/'os.partial').rename(dest/'os.raw')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('ipsw', type=Path)
    p.add_argument('new_private_directory', type=Path)
    p.add_argument('--full', action='store_true', help='also expand the complete GPT disk')
    args = p.parse_args()
    extract(args.ipsw, args.new_private_directory, args.full)
    print('Verified and prepared 21G115 media')
