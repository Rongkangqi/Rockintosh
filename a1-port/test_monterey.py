"""No Apple files, physical devices, network or external services required."""
from io import BytesIO
import struct
from unittest import TestCase, main

import handoff as h
import monterey as m
import readonly_nbd as n
import check_monterey as check


class Stream:
    def __init__(self, data):
        self.src = BytesIO(data)
        self.dst = BytesIO()

    def recv(self, count):
        return self.src.read(min(count, 5))

    def sendall(self, b):
        self.dst.write(b)


def option(code, payload):
    return struct.pack('>QII', n.MAGIC, code, len(payload)) + payload


def request(op, at, length, flags=0):
    return struct.pack('>IHHQQI', n.REQUEST, flags, op, 81, at, length)


class MontereyTests(TestCase):
    def setUp(self):
        self.secret = b'unit-test'
        self.data = b'a'*512+b'b'*512
        self.stats = dict(reads=0, bytes=0, rejected=0, disc=0)
        self.handshake = struct.pack('>I',3) + option(1,self.secret)

    def transact(self, message):
        s = Stream(message)
        disk = BytesIO(self.data)
        try:
            n.serve(s,self.secret,disk,len(self.data),self.stats)
        finally:
            self.assertEqual(disk.getvalue(),self.data)
        return s.dst.getvalue()

    def test_legacy_option(self):
        result = self.transact(self.handshake + request(0,512,512) + request(2,0,0))
        body = struct.pack('>IIQ', n.SIMPLE,0,81) + self.data[512:]
        self.assertEqual(result[18:],struct.pack('>QH',1024,3)+body)
        self.assertEqual(self.stats,dict(reads=1,bytes=512,rejected=0,disc=1))

    def test_go(self):
        info = struct.pack('>I',len(self.secret))+self.secret+struct.pack('>HH',1,3)
        data = struct.pack('>I',3)+option(8,b'')+option(6,info)+option(7,info)
        result = self.transact(data+request(0,0,1024)+request(2,0,0))
        self.assertTrue(result.endswith(self.data))
        self.assertEqual(result.count(struct.pack('>HIII',3,512,4096,1<<20)),2)
        self.assertEqual(self.stats['disc'],1)

    def test_reject_bad_io(self):
        for req in [request(1,0,512),request(0,512,1024),request(0,1,512),
                    request(0,0,0),request(0,0,511),request(0,0,512,1),request(4,0,512)]:
            with self.assertRaises(ValueError):
                self.transact(self.handshake + req)
        self.assertEqual(self.stats['rejected'],7)
        self.assertEqual(self.stats['bytes'],0)

    def test_reject_bad_negotiation(self):
        for bad in (struct.pack('>I',0),struct.pack('>I',3)+option(1,b'other'),
                    struct.pack('>I',3)+option(7,b'bad'), self.handshake[:-1]):
            with self.assertRaises((ValueError,EOFError)):
                self.transact(bad)
        self.assertEqual(self.stats['reads'],0)

    def test_arguments(self):
        for name in ['md0','disk0','disk1s1']:
            data = m.boot(165788,name)
            self.assertEqual(len(data),4096)
            self.assertEqual(data[108:716].rstrip(b'\0'),b'-v serial=3 rd='+name.encode())
            self.assertEqual(struct.unpack_from('<QQ',data,0x2d0),(0,h.SIZE))
            self.assertEqual(data[0x478:0x480],bytes(8))
            first,=struct.unpack_from('<Q',data,32)
            self.assertEqual(first, (h.FIRST_FREE+m.RAM_BYTES+16383)&~16383
                             if name=='md0' else h.FIRST_FREE)
        with self.assertRaises(ValueError):
            m.boot(165788,'bad')

    def test_bad_tree(self):
        with self.assertRaises(ValueError):
            m.make(bytes(58476))
        with self.assertRaises(ValueError):
            m.validate_tree(bytes(165788),{m.CHOSEN+'/random-seed':(3272,64)})

    def test_dmg_bounds(self):
        import monterey_base as base
        with self.assertRaises(ValueError):
            base.expand(BytesIO(bytes(512)),BytesIO())
        self.assertEqual(n.MEDIA[base.BASE_BYTES],base.BASE_RAW)

    def test_negative_records(self):
        import json
        rows=[json.loads(line) for line in (check.ROOT/'monterey.log').read_text().splitlines()]
        for mode,field,value in [('large','svc',0),('large','user',0),('large','launchd',0),
                                 ('large','mount_changes',1),('large','pages',65536),
                                 ('ram-observe','platform',[]),('recovery','root','disk0'),
                                 ('os','wr',1),('volume','user',5),('ctx-ram','rc',124),
                                 ('panel','matched',0),('panel','contacts',1),
                                 ('base','root','disk0'),('mapped','wr',1)]:
            bad=[dict(r,**{field:value}) if r['mode']==mode else r for r in rows]
            with self.assertRaises(ValueError):
                check.observations('\\n'.join(json.dumps(r) for r in bad))


if __name__=='__main__':
    main()
