"""Synthetic loader inputs and negative controls for the A1 page test."""
import struct
import unittest
from hashlib import sha256

import check_pages as p
import runtime_layout as l


def fake(sub,flags=5,marker=0x1a741800,addr=1<<32,prot=5,entry=512):
    # Header and strings only. There are no guest instructions in this fixture.
    commands=[
        struct.pack('<II16sQQQQiiII',0x19,72,b'__TEXT',addr,l.PAGE,0,l.PAGE,5,prot,0,0),
        struct.pack('<6I',0x32,24,1,0,0,0),
        struct.pack('<IIQQ',0x80000028,24,entry,0),
        struct.pack('<3I',14,32,12)+b'/usr/lib/dyld'.ljust(20,b'\0'),
        struct.pack('<7I',0x80000018,48,28,marker,0,0,flags)+b'/usr/lib/test'.ljust(20,b'\0')]
    body=b''.join(commands)
    header=struct.pack('<8I',0xfeedfacf,l.ARM64,sub,2,len(commands),len(body),0,0)
    return (header+body).ljust(l.PAGE,b'\0')


def fat(offset=2*l.PAGE):
    a,b=l.SUBTYPES
    hdr=(struct.pack('>II',0xcafebabe,2)+
         struct.pack('>5I',l.ARM64,a,l.PAGE,l.PAGE,14)+
         struct.pack('>5I',l.ARM64,b,offset,l.PAGE,14))
    return hdr.ljust(l.PAGE,b'\0')+fake(a)+fake(b,flags=13)


class Headers(unittest.TestCase):
    def test_extended(self):
        a,b=l.parse(fat()).values()
        self.assertEqual(a['arcs'],[('dyld','/usr/lib/dyld'),('weak','/usr/lib/test')])
        self.assertEqual(a['uses'],dict(records=1,weak=1,reexport=0,upward=1,delayed=0))
        self.assertEqual(b['uses']['delayed'],1)
        self.assertEqual(b['groups'],[('rx',1)])

    def test_bad_slice(self):
        sub=l.SUBTYPES[0]
        for opts in (dict(marker=0),dict(flags=17),dict(flags=4),dict(addr=3),
                     dict(prot=7),dict(entry=0),dict(entry=513),dict(entry=l.PAGE)):
            with self.subTest(opts=opts),self.assertRaises(ValueError):
                l.parse_slice(fake(sub,**opts),sub)

    def test_truncated_or_overlapping_fat(self):
        for blob in (fat()[:-1],fat(offset=l.PAGE),fat()[:36]):
            with self.assertRaises(ValueError):
                l.parse(blob)

    def test_aliases(self):
        entries={'usr':{'Mode':'d'},'usr/z':{'Mode':'-'},
                 'usr/y':{'Mode':'l','Symbolic Link':'../a'},
                 'a':{'Mode':'l','Symbolic Link':'/usr/z'},
                 'b':{'Mode':'l','Symbolic Link':'/b'}}
        self.assertEqual(l.resolve(entries,'/usr/y'),'usr/z')
        self.assertIsNone(l.resolve(entries,'/missing'))
        for name in ('/../x','@rpath/y','/b','/usr/z/x'):
            with self.assertRaises(ValueError): l.resolve(entries,name)

    def test_strong_after_weak(self):
        graph={'start':[('weak','lib'),('load','middle')],
               'lib':[('upward','start'),('reexport','missing'),('weak','other')],
               'middle':[('load','lib')]}
        seen,missing=l.walk('start',lambda f:dict(arcs=graph[f]),
                            lambda path:path if path in graph else None)
        self.assertEqual(seen,dict(start=False,lib=False,middle=False))
        self.assertEqual(missing,dict(missing=False,other=True))


class Evidence(unittest.TestCase):
    def setUp(self):
        self.data=l.load()
        self.raw=(p.BASE/'pages.log').read_text(encoding='ascii')

    def test_two_passes(self):
        self.assertEqual(p.validate(self.raw,self.data),
                         dict(read=148982,run=91550,atomic=13688,guard=10980,
                              write_denied=3736,execute_denied=9112,svc=16))
        binary=l.workload(self.data)
        self.assertEqual(len(binary),8640)
        self.assertEqual(sha256(binary).hexdigest(),p.PLAN)
        self.assertEqual(sha256(l.encode(self.data).encode('ascii')).hexdigest(),p.RECORD)

    def test_false_success(self):
        for field in ('asid_bits=16','pass=2 id=5','atomic=260','guard=322','done=16',
                      'boot=1','kernel=0','user=23844','back=23844','svc=16','data=14716',
                      'code=9112','status=0','integrity=verified'):
            self.assertIn(field,self.raw)
            with self.subTest(field=field),self.assertRaises(ValueError):
                p.validate(self.raw.replace(field,field+'0',1),self.data)
        rows=self.raw.splitlines()
        rows[9],rows[10]=rows[10],rows[9]
        with self.assertRaises(ValueError): p.validate('\n'.join(rows),self.data)
        with self.assertRaises(ValueError): p.validate(self.raw+'extra\n',self.data)

    def test_histogram(self):
        self.data['profiles'][0]['runs'][0][2]+=1
        with self.assertRaises(ValueError): l.workload(self.data)

    def test_usage_counts(self):
        self.data['extended']['weak']-=1
        with self.assertRaises(ValueError): l.validate(self.data)


if __name__=='__main__':
    unittest.main()
