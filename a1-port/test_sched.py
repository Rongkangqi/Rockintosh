"""Offline controls for time, event, queue and identity correlation."""
import copy
import json
import unittest

import check_sched as s


class WaitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=json.loads((s.BASE/'sched.log').read_text())

    def bad(self,path,value):
        data=copy.deepcopy(self.data)
        p=data
        for k in path[:-1]:
            p=p[k]
        p[path[-1]]=value
        with self.subTest(path=path),self.assertRaises(ValueError):
            s.validate(data)

    def test_baseline(self):
        s.validate(self.data)
        self.assertEqual(len(set(s.NAMES)),64)
        for k in s.MODES[1:]:
            e=self.data[k]['entries']
            self.assertEqual([x[-1] for x in e[-3:]],['IOLockSleep','lck_mtx_sleep','assert_wait'])

    def test_synthetic_tag(self):
        for k,v in dict(alternate=0,same=0,resumed=2,pending=64,fail=1).items():
            self.bad(('control','stats',k),v)
        self.bad(('control','wait','matched'),4)
        self.bad(('control','counters','vnode_ref',2),0)
        self.bad(('control','entries',10,3),'wakeup_one')

    def test_new_progress_is_reviewed(self):
        for mode in s.MODES[1:]:
            for k,v in dict(resumed=1,pending=64,same=0,phase=1).items():
                self.bad((mode,'stats',k),v)
            for k,v in dict(matched=1,mutex=0,asserted=0,wakes=0,open=1).items():
                self.bad((mode,'wait',k),v)
            self.bad((mode,'irq','last_ms'),self.data[mode]['stats']['end_ms'])
            self.bad((mode,'irq','other'),0)

    def test_cross_checks(self):
        for mode in s.MODES[1:]:
            for k,v in dict(samples=0,last_ms=64000,rootvnode=True,el0=1,writes=1,
                            failed=1,reads=99,volume='other',attr_ms=99999).items():
                self.bad((mode,'boot',k),v)
            self.bad((mode,'entries',-1,3),'vnode_get')
            self.bad((mode,'counters','lck_mtx_sleep',1),0)
            self.bad((mode,'entries',-2,0),0)
            self.bad((mode,'entries'),self.data[mode]['entries'][:-1])

    def test_different_vnode_paths(self):
        self.bad(('hfs','wait','get'),1)
        self.bad(('apfs','wait','get'),0)
        self.bad(('md','wait','get'),0)


if __name__=='__main__':
    unittest.main()
