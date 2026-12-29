"""APFS USB timing controls and on-board execution checks."""
import copy
import json
import unittest

import check_panel as p


class PanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=json.loads((p.BASE/'panel.log').read_text())
        cls.local=(p.BASE/'panel-local.log').read_text()

    def bad(self,path,value):
        data=copy.deepcopy(self.data)
        sub=data
        for k in path[:-1]:
            sub=sub[k]
        sub[path[-1]]=value
        with self.subTest(path=path),self.assertRaises(ValueError):
            p.validate(data)

    def test_experiment(self):
        p.verify()
        self.assertEqual([x['submitted'] for x in p.validate(self.data)],[76,75,80])
        self.assertEqual([len(r['counts'])==0 for r in (self.data[k] for k in p.MODES)],
                         [True,False,False])
        self.assertEqual(self.data['ready']['args'],self.data['early']['args'])

    def test_controls(self):
        self.bad(('normal','args'),p.arguments('ready'))
        self.bad(('normal','counts'),{'report':5})
        self.bad(('normal','matches'),self.data['ready']['matches'])
        self.bad(('early','after_sync'),self.data['early']['first_interrupt'])
        self.bad(('early','actions',0),'input_event_sync')
        self.bad(('ready','viewer'),None)
        self.bad(('ready','display',5),p.EARLY)
        self.bad(('ready','trace_sha'),self.data['early']['trace_sha'])

    def test_delivery(self):
        self.bad(('ready','counts','dispatch_service'),4)
        self.bad(('ready','ep',1,1),1)
        for k,v in dict(slot=1,residual=0,size=8,status='CC_SUCCESS',calls=[]).items():
            self.bad(('ready','delivery','events',4,k),v)
        self.bad(('ready','delivery','events',2,'calls',0,0),0)

    def test_wait_and_user_boundary(self):
        obs=self.data['ready']['system']
        with self.assertRaises(ValueError):
            p.check_sched.verify_boot(obs,'apfs')
        self.bad(('ready','system','irq','last_ms'),obs['stats']['end_ms']+1)
        self.bad(('ready','system','wait','matched'),1)
        self.bad(('ready','system','stats','resumed'),1)
        self.bad(('ready','system','boot','rootvnode'),True)
        self.bad(('ready','system','boot','el0'),1)

    def test_pair_and_cleanup(self):
        self.assertEqual(len(p.validate_local(self.local)),2)
        for before,after in [('1280x720','480x800'),('driver=5','driver=4'),('plugin=1','plugin=0'),
                             ('panic=0','panic=1'),('finished=1','finished=0'),('user=0','user=1'),
                             ('mismatches=0','mismatches=1'),('writes=0','writes=1'),('offline=lo','offline=eth0'),
                             ('cleanup=verified',''),(p.READY,p.EARLY),('flags=02600000','flags=02600002')]:
            self.assertIn(before,self.local)
            with self.subTest(field=before),self.assertRaises(ValueError):
                p.validate_local(self.local.replace(before,after,1))


if __name__=='__main__':
    unittest.main()
