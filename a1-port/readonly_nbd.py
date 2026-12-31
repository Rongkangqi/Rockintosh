"""One read-only NBD connection from an isolated A1 using adb reverse."""
import argparse
import hashlib
import hmac
import os
from pathlib import Path
import re
import secrets
import socket
import stat
import struct
import subprocess

MAX_READ = 1 << 20
MAGIC = 0x49484156454f5054
REPLY = 0x3e889045565a9
SIMPLE = 0x67446698
REQUEST = 0x25609513
MEDIA = {
    1891665408: 'cd78f18942ce2afa4f5f60e6c381cea29ffe94d7a23803d4db92a19c28ef1ba2',
    16219407872: '76b75a85462d9c31de61338c9c6aeda8fe3cd24a15051bbecc894619b191f30d',
    167546880: '10e50ead175ee1a5ef68af02f696c00fa09a5cbffff43aabd92ec4fd8d28d426',
}


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def receive(sock, n):
    data = bytearray()
    while len(data) < n:
        part = sock.recv(n - len(data))
        if not part:
            raise EOFError('connection closed')
        data.extend(part)
    return bytes(data)


def negotiate(sock, secret, size):
    sock.sendall(struct.pack('>QQH', 0x4e42444d41474943, MAGIC, 3))
    flags, = struct.unpack('>I', receive(sock, 4))
    check(flags in (1, 3), 'newstyle flags')
    for _ in range(24):
        magic, opt, n = struct.unpack('>QII', receive(sock, 16))
        check(magic == MAGIC and n <= 4096, 'option header')
        data = receive(sock, n)

        def reply(code, buf=b''):
            sock.sendall(struct.pack('>QIII', REPLY, opt, code, len(buf)) + buf)

        if opt == 2:
            reply(1)
            return False
        if opt == 1:
            check(hmac.compare_digest(data, secret), 'unknown export')
            sock.sendall(struct.pack('>QH', size, 3) + (b'' if flags & 2 else bytes(124)))
            return True
        if opt not in (6, 7):
            reply(0x80000001)  # unsupported option, use simple replies only
            continue
        check(n >= 6, 'short GO')
        length, = struct.unpack_from('>I', data)
        check(n >= 6 + length and hmac.compare_digest(data[4:4+length], secret),
              'unknown export')
        count, = struct.unpack_from('>H', data, 4 + length)
        check(n == length + 6 + 2 * count, 'info request')
        kinds = struct.unpack_from('>' + 'H' * count, data, length + 6)
        reply(3, struct.pack('>HQH', 0, size, 3))  # HAS_FLAGS | READ_ONLY
        if 3 in kinds:
            reply(3, struct.pack('>HIII', 3, 512, 4096, MAX_READ))
        reply(1)
        if opt == 7:
            return True
    raise ValueError('option limit')


def serve(sock, secret, disk, size, stats):
    if not negotiate(sock, secret, size):
        return
    while True:
        magic, flags, op, tag, offset, n = struct.unpack('>IHHQQI', receive(sock, 28))
        check(magic == REQUEST, 'bad request')
        if op == 2 and not (flags or offset or n):
            stats['disc'] = 1
            return
        if op != 0 or flags or offset % 512 or n % 512 or not 0 < n <= MAX_READ or offset + n > size:
            stats['rejected'] += 1
            sock.sendall(struct.pack('>IIQ', SIMPLE, 1 if op == 1 else 22, tag))
            raise ValueError('invalid or non-read request')
        disk.seek(offset)
        payload = disk.read(n)
        check(len(payload) == n, 'short file')
        sock.sendall(struct.pack('>IIQ', SIMPLE, 0, tag) + payload)
        stats['reads'] += 1
        stats['bytes'] += n


def inspect_disk(fp):
    info = os.fstat(fp.fileno())
    check(stat.S_ISREG(info.st_mode) and info.st_size in MEDIA, 'disk type or size')
    digest = hashlib.sha256()
    for part in iter(lambda: fp.read(8 << 20), b''):
        digest.update(part)
    check(digest.hexdigest() == MEDIA[info.st_size], 'disk hash')
    return info.st_size


def expose(a, fp, size, *, idle_timeout=240):
    path = a.stage
    check(re.fullmatch('/tmp/[A-Za-z0-9_-][A-Za-z0-9_.-]*/m12', path) and len(path) <= 90, 'stage path')
    endpoint = 'localfilesystem:' + path + '/os.sock'

    def adb(*args, data=b''):
        cmd = [str(a.adb), '-P', str(a.port), '-t', str(a.transport), *args]
        return subprocess.run(cmd, input=data, stdout=subprocess.PIPE, timeout=15,
                              check=True).stdout.strip()
    guard = ('cd ' + path + ' && test "$(pwd -P)" = ' + path +
             ' && test "$(stat -c %u:%a .)" = 0:700 && test "$(stat -f -c %T .)" = tmpfs' +
             ' && test "$(cat ../port)" = A1-COM8-LIVE && ')
    check(adb('shell', guard + 'test ! -e export && test ! -L export && test ! -e os.sock && '
              'test ! -L os.sock && echo ready') == b'ready', 'private stage unavailable')
    secret = secrets.token_hex(16).encode()
    stats = dict(reads=0, bytes=0, rejected=0, disc=0)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        server.bind(('127.0.0.1', 0))
        server.listen(1)
        server.settimeout(90)
        adb('reverse', '--no-rebind', endpoint, 'tcp:' + str(server.getsockname()[1]))
        try:
            adb('shell', '-T', guard + '(umask 077; set -C; cat > export)', data=secret)
            print('ready', size, flush=True)
            with server.accept()[0] as conn:
                server.close()
                conn.settimeout(idle_timeout)
                conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                try:
                    serve(conn, secret, fp, size, stats)
                except EOFError:
                    if not stats['reads']:
                        raise
        finally:
            try:
                adb('reverse', '--remove', endpoint)
            finally:
                adb('shell', '-T', guard + 'if [ -f export ] && [ "$(cat export)" = "$(cat)" ]; '
                    'then rm export; fi; if test -S os.sock; then rm os.sock; fi', data=secret)
                print(' '.join('%s=%d' % pair for pair in stats.items()), flush=True)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--adb', type=Path, required=True)
    p.add_argument('--port', type=int, default=5037)
    p.add_argument('--transport', type=int, required=True)
    p.add_argument('--stage', required=True)
    p.add_argument('--disk', type=Path, required=True)
    p.add_argument('--base-seal', action='store_true',
                   help='allow long idle intervals for the 21G115 Base System seal check')
    a = p.parse_args()
    check(a.disk.is_file() and not a.disk.is_symlink(), 'expected a plain local file')
    with a.disk.open('rb') as fp:
        size = inspect_disk(fp)
        if a.base_seal:
            check(size == 1891665408, 'expected the pinned Base System disk')
        expose(a, fp, size, idle_timeout=28860 if a.base_seal else 240)
