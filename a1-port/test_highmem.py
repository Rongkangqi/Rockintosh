import copy
import json
import unittest

import check_highmem as c
import highmem


class HighMemory(unittest.TestCase):
    def setUp(self):
        self.rows=json.loads((c.BASE/'highmem.log').read_text())

    def reject(self,mode,keys,value):
        rows=copy.deepcopy(self.rows)
        p=rows[mode]
        for k in keys[:-1]:
            p=p[k]
        p[keys[-1]]=value
        with self.subTest(mode=mode,keys=keys),self.assertRaises(ValueError):
            c.validate(rows)

    def test_all(self):
        c.validate(self.rows)
        self.assertEqual(sum(r['boot']['reads'] for r in self.rows.values()),195)

    def test_sizes(self):
        self.reject('4g',['machine'],4<<30)
        self.reject('4g',['free'],self.rows['1g']['free'])
        self.reject('1g',['wired'],0)
        self.reject('upper',['args'],self.rows['1g']['args'])
        for relocated in (False,True):
            with self.assertRaises(ValueError):
                highmem.extend(bytes(167212),relocated)

    def test_allocation_vs_use(self):
        self.reject('4g',['resident',1,3],42)
        self.reject('upper',['resident',1,3],self.rows['upper']['resident'][0][3])
        self.reject('upper',['resident',0,3],0)
        self.reject('1g',['resident',1,4],1)

    def test_queue_and_disk(self):
        self.reject('upper',['ring'],self.rows['1g']['ring'])
        self.reject('upper',['ring','vring-used'],0)
        self.reject('upper',['ring','used-idx'],64)
        self.reject('4g',['boot','fd'],2)
        self.reject('upper',['boot','device','stats','wr_operations'],1)

    def test_unexpected_userland(self):
        self.reject('4g',['boot','el0'],1)
        self.reject('upper',['boot','rootvnode'],True)
        self.reject('1g',['boot','samples'],0)
