"""Generate a fresh argument page for the ASR result on the only attached USB disk."""
import argparse
from hashlib import sha256
from pathlib import Path

from handoff import check

BEFORE = '8205b3f5a9c7f9f2d6fd19f36ad5fbaae150a2a08d7dfba092e8dc9bd619d8d1'
AFTER = 'ac7c35cfe6c1263a69cd35d58c01c8542af65852cc374e0c84cdf510b92fd7eb'


def select(raw):
    src = b'-v serial=3 rd=disk1s1\0'
    dst = b'-v serial=3 rd=disk1s2\0'
    check(len(raw)==4096 and sha256(raw).hexdigest()==BEFORE and raw[108:].startswith(src),
          'expected mapped.args for 21G115')
    data = raw[:108]+dst+raw[108+len(src):]
    check(sha256(data).hexdigest()==AFTER,'ASR root arguments')
    return data


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path,help='private 21G115 directory')
    directory = parser.parse_args().directory
    path = directory/'mapped.args'
    check(path.is_file() and not path.is_symlink() and path.stat().st_size==4096,'argument page')
    data = select(path.read_bytes())
    with (directory/'restored.args').open('xb') as out:
        out.write(data)
