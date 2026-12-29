"""List a small fixed set of paths from the pinned plain restore APFS image."""
import argparse
from hashlib import sha256
from pathlib import Path
import re
import subprocess

from handoff import check
import recovery

PRESENT = {'sbin/launchd':1319360, 'usr/lib/dyld':2965824,
           'bin/sh':133808, 'usr/local/bin/restored_external':5500032,
           'System/Library/Frameworks/SystemConfiguration.framework/Versions/A/SystemConfiguration':2040160}
ABSENT = ('WindowServer','loginwindow','Finder','configd','com.apple.configd.plist',
          'InterfaceNamer.bundle','InterfaceNamer','ifconfig','ipconfig')


def directory(image,tool):
    check(image.is_file() and not image.is_symlink() and image.stat().st_size == recovery.SIZE,
          'expected a local 356 MiB APFS file')
    digest = sha256()
    with image.open('rb') as fp:
        for data in iter(lambda:fp.read(1048576),b''):
            digest.update(data)
    check(digest.hexdigest() == recovery.IMG_SHA256, 'unexpected restore image')
    result = subprocess.run([tool,'l','-tapfs','-slt','-sccUTF-8',str(image.resolve())],
                            check=True,capture_output=True,encoding='utf8',timeout=90)
    check('Type = APFS' in result.stdout, 'APFS listing required')
    entries = {}
    for block in re.split(r'(?m)^Path = ', result.stdout)[1:]:
        path = block.splitlines()[0].replace('\\','/')
        properties = dict(line.split(' = ',1) for line in block.splitlines()[1:] if ' = ' in line)
        if 'Size' in properties:
            check(path not in entries,'ambiguous APFS path')
            entries[path] = properties
    check(len(entries)>1000,'incomplete APFS listing')
    return digest.hexdigest(),entries


def inventory(image,tool):
    fingerprint,entries=directory(image,tool)
    lines = ['APFS SHA256 '+fingerprint]
    for path,size in PRESENT.items():
        item = entries.get(path,{})
        check(item.get('Size') == str(size) and item.get('Mode','').startswith('-rwx'),
              'missing regular executable '+path)
        lines.append(f'listed /{path} bytes={size}')
    names = {p.rsplit('/',1)[-1].casefold() for p in entries}
    for name in ABSENT:
        check(name.casefold() not in names, 'unexpected basename '+name)
        lines.append(f'no exact basename {name}')
    return '\n'.join(lines)+'\n'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', type=Path)
    parser.add_argument('--tool', default='7z')
    options = parser.parse_args()
    print(inventory(options.image,options.tool),end='')
