"""Create a private APFS diagnostic profile for testing IOKit deferred matching."""
import argparse
from hashlib import sha256
from pathlib import Path

import gpu_args
from handoff import check
import storage
import volume


def profile(wide=False):
    baseline=volume.args('disk1s1',167212)
    check(sha256(baseline).hexdigest()==gpu_args.BASE,'regular VMApple boot arguments')
    old=b'-v serial=3 rd=disk1s1\0'
    new=b'-v -s serial=3 rd=disk1s1\0'
    start=0x6c
    check(baseline[start:start+len(new)]==old.ljust(len(new),b'\0'),'boot command slot')
    out=baseline[:start]+new+baseline[start+len(new):]
    check(out==storage.input_args(167212).replace(b'disk0s1',b'disk1s1') and
          len(out)==len(baseline),'only the diagnostic flag may differ')
    if wide:
        # Preserve exactly the same command line in both panel shapes.
        v=gpu_args.landscape(baseline)
        out=v[:start]+out[start:]
        check(out==storage.input_args(167212,wide=True).replace(b'disk0s1',b'disk1s1'),
              'wide panel layout')
    return out


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('output',type=Path)
    p.add_argument('--wide',action='store_true')
    a=p.parse_args()
    raw=profile(a.wide)
    with a.output.open('xb') as f:
        f.write(raw)
    print(sha256(raw).hexdigest(),a.output.name)
