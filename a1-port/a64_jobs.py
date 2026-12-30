"""Fixed LaunchDaemon arguments and header generator for 21G115 scratch volumes."""
import argparse
import json
from xml.sax.saxutils import escape

SEED = 'A1-DshanPi-RK3576-21G115-APFS-data'
EXPECTED_BYTES = (len(SEED)+1)*1024-1
PAYLOAD = (
    f'p={SEED}; i=0; while test "$i" -lt 10; do p="$p:$p"; i=$((i+1)); done; '
    'test "${#p}" = '+str(EXPECTED_BYTES)+' || exit 78; '
)
WAIT = (
    'j=0; while test ! -b /dev/disk1s1; do '
    'j=$((j+1)); test "$j" -le 30 || exit 77; /bin/sleep 1; done; '
)
WRITER = (
    'test -b /dev/md0 || exit 70; test -b /dev/disk0 || exit 71; test -c /dev/rdisk0 || exit 72; '
    'test ! -e /dev/disk1 || exit 73; '
    'test "$(/bin/dd if=/dev/rdisk0 bs=512 count=1)" = A1-Rockintosh-TEST-ONLY-20261230 || exit 74; '
    'echo A1SCRATCH-tag; /sbin/newfs_apfs -v A1Scratch /dev/rdisk0 || exit 75; echo A1SCRATCH-created; '
    + WAIT + PAYLOAD +
    '/sbin/mount_apfs /dev/disk1s1 /mnt8 || exit 79; echo A1FILE-mounted; '
    'umask 077; set -C; printf %s "$p" > /mnt8/A1-Probe || exit 80; '
    'echo A1FILE-wrote-${#p}; /sbin/umount /mnt8 || exit 81; echo A1FILE-unmounted; '
    '/sbin/fsck_apfs -n /dev/rdisk0 || exit 76; echo A1SCRATCH-checked'
)
READER = (
    'test -b /dev/md0 || exit 70; test -b /dev/disk0 || exit 71; '
    + WAIT + PAYLOAD +
    '/sbin/mount_apfs -o rdonly /dev/disk1s1 /mnt8 || exit 79; echo A1FILE-readonly; '
    'test -f /mnt8/A1-Probe || exit 82; test ! -L /mnt8/A1-Probe || exit 83; '
    'got=$(/bin/cat /mnt8/A1-Probe && printf X) || exit 84; '
    'test "$got" = "${p}X" || exit 85; echo A1FILE-match-${#p}; '
    '/sbin/umount /mnt8 || exit 81; echo A1FILE-unmounted'
)
MEDIA = {label:{label:['/bin/bash','-c',cmd]} for label,cmd in [('writer',WRITER),('reader',READER)]}


def header(mode):
    args = ''.join('<string>'+escape(s)+'</string>' for s in MEDIA[mode][mode])
    return 'job('+json.dumps(mode)+','+json.dumps(args)+');'


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=MEDIA)
    print(header(parser.parse_args().mode))
