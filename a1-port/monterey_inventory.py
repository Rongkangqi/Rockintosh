"""List selected executables on the 21G115 APFS partition without mounting it."""
import argparse
from pathlib import Path
from hashlib import sha256
import subprocess
import tempfile

from handoff import check
from monterey_media import OS_BYTES, OS_SHA

APFS_HASH = 'cae04de42644c48126e297f992e4858c3da4ec5ebfc657f75b52fa1177069134'
START = 409634*512
END = START + 31268864*512
NAMES = {'launchd','dyld','loginwindow','WindowServer','Finder','configd','SystemVersion.plist'}


def partition(raw, out):
    check(raw.is_file() and not raw.is_symlink() and raw.stat().st_size == OS_BYTES, 'raw GPT file')
    h = sha256()
    apfs = sha256()
    with raw.open('rb') as src, out.open('xb') as dst:
        for limit in (START, END, OS_BYTES):
            while src.tell() < limit:
                data = src.read(min(8 << 20,limit-src.tell()))
                check(data, 'short GPT')
                h.update(data)
                if limit == END:
                    dst.write(data)
                    apfs.update(data)
    check(h.hexdigest() == OS_SHA and apfs.hexdigest() == APFS_HASH, 'unexpected disk')


def listing(tool, path):
    result = {}
    count = 0
    properties = {}
    kind = None
    cmd = [tool,'l','-tapfs','-slt','-sccUTF-8',str(path.resolve())]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, encoding='utf8',errors='replace') as proc:
        for row in proc.stdout:
            if row.startswith('Type = '):
                kind = row.strip().split(' = ')[1]
            if row.startswith('Path = '):
                name = row[7:].rstrip().replace('\\','/')
                count += 1
                properties = {}
                if name.rsplit('/',1)[-1] in NAMES:
                    result[name] = properties
            if row.startswith(('Size = ','Mode = ')):
                k,v = row.rstrip('\r\n').split(' = ',1)
                properties[k] = v
    check(not proc.returncode and kind == 'APFS' and count > 1000, 'APFS listing failed')
    print("entries", count-1)
    for name, props in sorted(result.items()):
        if props.get('Mode','').startswith('-') and props.get('Size','').isdigit():
            print(name, props['Mode'], props['Size'])


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('raw',type=Path)
    p.add_argument('--tool',default='7z')
    a = p.parse_args()
    with tempfile.TemporaryDirectory(dir=a.raw.parent) as folder:
        apfs_path = Path(folder)/'volume.apfs'
        partition(a.raw,apfs_path)
        listing(a.tool,apfs_path)
