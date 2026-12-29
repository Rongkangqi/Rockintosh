"""Mutation checks for the origin profile, controls and endpoint records."""
import copy
import json
import unittest

import check_origin as o


class IssuerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=json.loads((o.BASE/'origin.log').read_text())

    def reject(self,path,value):
        data=copy.deepcopy(self.data)
        node=data
        for key in path[:-1]:
            node=node[key]
        node[path[-1]]=value
        with self.subTest(path=path),self.assertRaises(ValueError):
            o.validate(data)

    def test_profiles(self):
        o.validate(self.data)
        self.assertEqual(self.data['control']['tests'],[[1,1,1,1,1,0],[1,1,1,0,0,0]])

    def test_table(self):
        self.assertEqual(list(o.op.starts(bytes([4,128,1,0,0]),100)),[104,232])
        for bad in (b'',bytes([4]),bytes([1,0]),bytes([4,0,4]),bytes([128,0]),bytes([128])*12):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                list(o.op.starts(bad,0))

    def test_issuer(self):
        for mode in ('apfs','hfs','md'):
            calls=self.data[mode]['calls']
            k=next(j for j,r in enumerate(calls) if r[1]=='IOLockSleep')
            self.reject((mode,'calls',k,1),'IOLockWakeup')
            self.reject((mode,'calls',k,2),'hfs')
            self.reject((mode,'calls',k,3),99)
            self.reject((mode,'calls',k,4),999)
            self.reject((mode,'calls',k,5),'other')
            self.reject((mode,'calls',k-4,5),'IORTC')
            self.reject((mode,'calls',k-3,1),'rtcReadUTC')
            self.reject((mode,'calls',k-3,3),1)
            self.reject((mode,'calls',0,0),0)
            self.reject((mode,'totals',0),0)

    def test_prior_and_later_wake(self):
        self.reject(('control','tests',0,4),0)
        self.reject(('control','tests',1,3),1)
        self.reject(('control','thread','stats','resumed'),0)
        for mode in ('apfs','hfs','md'):
            self.reject((mode,'tests',0,3),0)
            self.reject((mode,'tests',0,4),1)
            self.reject((mode,'thread','wait','matched'),1)
            self.reject((mode,'thread','stats','resumed'),1)
            self.reject((mode,'thread','boot','rootvnode'),True)
            self.reject((mode,'thread','boot','el0'),1)


if __name__=='__main__':
    unittest.main()
