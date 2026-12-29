"""Stage pinned ARM64 QEMU runtime files in a new directory, without installing packages."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import io
from pathlib import Path
import re
import tarfile
from urllib.request import urlopen

def stage(spec):
    digest,rel=spec.split()
    if not re.fullmatch('[a-f0-9]{64}',digest) or not rel.startswith('pool/main/') or '..' in rel:
        raise ValueError('bad lock entry')
    file=Path(rel).name
    if not file.endswith('_arm64.deb'): raise ValueError(file)
    if args.cache:
        p=args.cache/file
        if not p.exists(): p=args.cache/(file.split('_')[0]+'.deb')
        data=p.read_bytes()
    else:
        with urlopen('https://deb.debian.org/debian/'+rel,timeout=90) as stream:
            data=stream.read(32*1024*1024)
    if sha256(data).hexdigest()!=digest or not data.startswith(b'!<arch>\n'):
        raise ValueError('package integrity '+file)
    pos=8
    while pos+60<=len(data):
        tag=data[pos:pos+16].strip()
        size=int(data[pos+48:pos+58])
        pos+=60
        if tag.startswith(b'data.tar'): break
        pos+=size+size%2
    else: raise ValueError('missing archive')
    with tarfile.open(fileobj=io.BytesIO(data[pos:pos+size])) as tar:
        for entry in tar:
            if not (entry.isfile() or entry.issym()): continue
            directory,_,base=entry.name.rpartition('/')
            if directory in ('./lib/aarch64-linux-gnu','./usr/lib/aarch64-linux-gnu'):
                if not re.fullmatch(r'lib[0-9a-zA-Z.+_-]+\.so(\.[0-9]+)*(?:t64)?',base): continue
                if '.so.' in base and entry.isfile() and '.' in base.split('.so.')[-1]: continue
            elif entry.name!='./usr/bin/qemu-system-aarch64': continue
            f=tar.extractfile(entry)
            if not f: continue
            blob=f.read()
            if not blob.startswith(b'\x7fELF'): continue
            if blob[18:20]!=b'\xb7\x00': raise ValueError('wrong machine '+base)
            with (args.out/base).open('xb') as out:
                out.write(blob)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('out',type=Path)
    p.add_argument('--cache',type=Path,help='Use local arm64 debs instead of downloading')
    p.add_argument('--usb',action='store_true',help='Use the QEMU 11 USB test lock')
    args=p.parse_args()
    lock='usb-arm64.lock' if args.usb else 'arm64.lock'
    lines=Path(__file__).with_name(lock).read_text(encoding='ascii').splitlines()
    args.out.mkdir(parents=True,exist_ok=False)
    with ThreadPoolExecutor(4) as pool: list(pool.map(stage,lines))
    (args.out/'qemu-system-aarch64').chmod(0o700)
    files=sorted(args.out.iterdir())
    content=''.join(sha256(f.read_bytes()).hexdigest()+'  '+f.name+'\n' for f in files)
    (args.out/'SHA256SUMS').write_bytes(content.encode('ascii'))
    print('Staged',len(files),'files in',args.out)
