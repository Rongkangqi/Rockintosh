"""Read only selected APFS metadata of the project's offline, private 24 GiB target."""
from argparse import ArgumentParser
from pathlib import Path
import base64
import json
import plistlib
import re
import subprocess

from handoff import check

CAPACITY = 24 << 30
BLOCK = 4096


def guard(stage, trial):
    check(len(stage)<=90 and re.fullmatch(r'/tmp/[A-Za-z0-9_-][A-Za-z0-9_.-]*/m12',stage),
          'private stage')
    check(re.fullmatch(r'\./test\.[a-zA-Z0-9]{6}',trial),'trial')
    # No user-supplied device name. The only readable file has to match this trial.
    return r'''set -eu
cd '''+stage+r'''
test "$(pwd -P)" = '''+stage+r'''
test "$(stat -c %u:%a .)" = 0:700
test "$(stat -f -c %T .)" = tmpfs
test "$(cat ../port)" = A1-COM8-LIVE
test ! -e active && test ! -L active || exit 2
if pidof m12-a64-qemu m12-io-qemu >/dev/null; then exit 2; fi
trial='''+trial+r'''
test -d "$trial" && test ! -L "$trial" || exit 2
test "$(stat -c %u:%a "$trial")" = 0:700
test "$(cat "$trial/medium")" = "179:8 ext4 25769803776 direct"
case "$(cat "$trial/rc")" in
    0) ;;
    124)
        # This run outlived its original 12 h supervisor. Require independent
        # Linux child wait status and terminal evidence, never infer success from 124.
        test "$(cat "$trial/extra/clock")" = bounded
        test "$(cat "$trial/extra/wait")" = 0
        test ! -e "$trial/extra/reason"
        test ! -e "$trial/stop"
        grep -q '^A1END-889' "$trial/serial"
        grep -q '^A1CHECK-0-1333' "$trial/serial"
        grep -q '^A1UH-0-2419' "$trial/serial"
        ;;
    *) exit 2 ;;
esac
test -f install-stage && test ! -L install-stage || exit 2
dest=$(cat install-stage)
echo "$dest" | grep -Eq '^/userdata/\.a1-install\.[a-zA-Z0-9]{6}$'
test "$(readlink -f "$dest")" = "$dest"
test "$(stat -c %u:%a:%F "$dest")" = 0:700:directory
test "$(awk '$5=="/userdata"{print $3,$(NF-2)}' /proc/self/mountinfo)" = "179:8 ext4"
test "$(stat -c %d "$dest")" = "$(stat -c %d /userdata)"
disk="$dest/target.raw"
test -f "$disk" && test ! -L "$disk" || exit 2
test "$(stat -c %u:%h:%a:%s "$disk")" = 0:1:600:25769803776
test "$(stat -c %d:%i "$disk")" = "$(cat "$trial/identity")"
test "$(stat -c %b "$disk")" = "$(cat "$trial/sectors")"
'''


class APFSBlocks:
    """Expose bounded aligned reads to dissect.apfs. Keep blocks in memory only."""
    def __init__(self,fetch):
        self.fetch = fetch
        self.pos = self.total = self.calls = 0

    def seek(self,pos):
        check(type(pos) is int and 0<=pos<CAPACITY and pos%BLOCK==0,'APFS block offset')
        self.pos = pos
        return pos

    def read(self,n):
        check(type(n) is int and 0<n<=1<<20 and n%BLOCK==0 and self.pos+n<=CAPACITY,'block range')
        self.total += n
        self.calls += 1
        check(self.total<=32<<20 and self.calls<=512,'metadata budget')
        data = self.fetch(self.pos//BLOCK,n//BLOCK)
        check(len(data)==n,'short read')
        self.pos += n
        return data


def report(reader,extra=None):
    from dissect.apfs import APFS
    container = APFS(reader)
    check(container.block_size==BLOCK and container.block_count==CAPACITY//BLOCK,'APFS geometry')
    volumes = []
    for volume in container.volumes:
        ob = volume.object
        role = int(volume.role)
        item = dict(slot=int(ob.apfs_fs_index),role=role,group=any(ob.apfs_volume_group_id),
                    snapshots=int(ob.apfs_num_snapshots),sealed=bool(int(ob.apfs_incompatible_features)&0x20),
                    scratch=volume.name=='A1Target')
        item['objects'] = [int(ob.apfs_num_files),int(ob.apfs_num_directories),
                           int(ob.apfs_num_symlinks),int(ob.apfs_num_other_fsobjects)]
        item['allocated_blocks'] = int(ob.apfs_fs_alloc_count)
        if role==1 or volume.name=='Macintosh HD':
            item['system_name'] = volume.name=='Macintosh HD'
            sizes = []
            for name in ('sbin/launchd','usr/lib/dyld','System/Library/CoreServices/Finder.app/Contents/MacOS/Finder'):
                try:
                    sizes.append(volume.get(name).size)
                except FileNotFoundError:
                    sizes.append(0)
            item['sizes'] = sizes
            try:
                file = volume.get('System/Library/CoreServices/SystemVersion.plist')
                check(file.size<=4096,'version length')
                item['release'] = plistlib.loads(file.open().read())['ProductBuildVersion']=='21G115'
            except FileNotFoundError:
                item['release'] = False
        if extra:
            extra(volume,item)
        volumes.append(item)
    return dict(volumes=volumes,reads=reader.calls,bytes=reader.total)


def decode(payload):
    # Some ADB builds for Windows translate LF into CRLF even for shell -T.
    return base64.b64decode(payload.replace(b'\r\n',b'\n').replace(b'\n',b''),validate=True)


def inspect_board(args,overlay=None,extra=None):
    header = guard(args.stage,args.trial)

    def run(command,timeout=30):
        proc = subprocess.run([str(args.adb),'-P',str(args.port),'-t',str(args.transport),
                               'shell','-T',header+command],timeout=timeout,stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL)
        check(proc.returncode==0,'offline target check or read failed')
        return proc.stdout

    def fetch(offset,count):
        return decode(run('dd if="$disk" bs=4096 skip=%d count=%d 2>/dev/null | base64'%(offset,count)))

    if overlay is not None:
        check(run('cat "$trial/disk-sha"').strip()==overlay.base_hash,'wrong backing file')
        data = report(APFSBlocks(lambda offset,count: overlay.read(fetch,offset,count)),extra)
    else:
        data = report(APFSBlocks(fetch),extra)
    check(run('test "$(sha256sum "$disk" | cut -c1-64)" = "$(cat "$trial/disk-sha")" && echo verified',
              timeout=240).strip()==b'verified','target changed since shutdown')
    data['unchanged'] = True
    return data


if __name__=='__main__':
    p = ArgumentParser(description=__doc__)
    p.add_argument('--adb',type=Path,required=True)
    p.add_argument('--port',type=int,default=5037)
    p.add_argument('--transport',type=int,required=True)
    p.add_argument('--stage',required=True)
    p.add_argument('--trial',required=True)
    print(json.dumps(inspect_board(p.parse_args()),separators=(',',':')))
