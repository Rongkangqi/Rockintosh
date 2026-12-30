"""Generate two private, fixed single-user argument pages from 21G115 large.args."""
import argparse
from hashlib import sha256
from pathlib import Path

from handoff import check

ORIGINAL = '93673d2c1169a68225c2ee184ac71c90b98ad73014ce16357f17fbd2257ecb7e'
PAGES = {
    'single': (3, '8470db28aa819f66725f752cfe0262996079548dba2db5be2024b038bdce7ce0'),
    'tty': (11, '9bc89ed530cd349a4b9fc79d028440a1a907c8dcfa08464adf6496239942e7d0')
}


def arguments(raw, mode):
    check(mode in PAGES, 'unknown mode')
    check(len(raw)==4096 and sha256(raw).hexdigest()==ORIGINAL, 'large.args digest')
    serial, expected = PAGES[mode]
    cmd = f'-v -s serial={serial} rd=md0\0'.encode('ascii')
    check(raw[108:108+len(cmd)]==b'-v serial=3 rd=md0\0'.ljust(len(cmd), b'\0'), 'command line')
    out = raw[:108]+cmd+raw[108+len(cmd):]
    check(sha256(out).hexdigest()==expected, 'argument page mismatch')
    return out


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('large', type=Path)
    p.add_argument('out', type=Path)
    a = p.parse_args()
    check(a.large.is_file() and not a.large.is_symlink() and a.large.stat().st_size==4096, 'page')
    data = a.large.read_bytes()
    a.out.mkdir(mode=0o700, parents=True, exist_ok=False)
    for key in PAGES:
        page = arguments(data,key)
        with (a.out/(key+'.args')).open('xb') as f:
            f.write(page)
        print(key,sha256(page).hexdigest())
