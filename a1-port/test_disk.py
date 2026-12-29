"""Regression checks for the four root boots and independent VirtIO test."""
from copy import deepcopy
import json
import unittest

import check_disk as d


class DiskTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=json.loads((d.BASE/'disk.log').read_text(encoding='ascii'))

    def reject(self, path, value):
        data=deepcopy(self.data)
        current=data
        for part in path[:-1]:
            current=current[part]
        current[path[-1]]=value
        with self.subTest(path=path,value=value),self.assertRaises(ValueError):
            d.validate(data)

    def test_reference(self):
        d.validate(self.data)
        self.assertEqual(sum(r['samples'] for r in self.data['xnu'].values()),19008)
        for fs in d.FS:
            ro,rw=(self.data['xnu'][fs+'_'+m] for m in ('ro','rw'))
            self.assertEqual(ro['io_sha'],rw['io_sha'])
            self.assertEqual((ro['fd'],rw['fd']),(0,2))
            self.assertEqual((ro['device']['accepted_ro'],rw['device']['accepted_ro']),(True,False))

    def test_permission_and_coverage(self):
        for k in d.RUNS:
            ro=k.endswith('_ro')
            for field in ('read_only','accepted_ro','offered_ro'):
                self.reject(('xnu',k,'device',field),not ro)
            self.reject(('xnu',k,'fd'),2 if ro else 0)
            self.reject(('xnu',k,'cap'),32768000)
            self.reject(('xnu',k,'device','interval_ms'),60000)
            self.reject(('xnu',k,'device','direct'),True)
            self.reject(('xnu',k,'unchanged'),False)

    def test_new_boot_progress_requires_review(self):
        for field,value in dict(el0=1,block_ms=0,failed=1,rootvnode=True,vfs_ms=10,
                                final_ms=6000,samples=0,volume='other',root='disk0s1').items():
            self.reject(('xnu','apfs_ro',field),value)

    def test_backend_and_guest_must_agree(self):
        for k in d.RUNS:
            for field in ('reads','bytes','done'):
                self.reject(('xnu',k,field),0)
            for field in d.KEYS:
                self.reject(('xnu',k,'device','stats',field),1)
        data=deepcopy(self.data)
        for k in ('hfs_ro','hfs_rw'):
            data['xnu'][k]['io_sha']='0'*64
        with self.assertRaises(ValueError):
            d.validate(data)

    def test_writes_are_confined(self):
        for mode in ('guard','ro'):
            self.reject(('witness',mode,'io',1),'W 733176 8')
            self.reject(('witness',mode,'device','stats','wr_operations'),1)
        self.reject(('witness','rw','io',4),'W 2049 8')
        self.reject(('witness','rw','io',5),'W 733176 8')
        self.reject(('witness','rw','io',-1),'done=10 errors=0')
        for field in ('wr_highest_offset','wr_bytes','flush_operations'):
            self.reject(('witness','rw','device','stats',field),0)
        for mode in d.REQUESTS:
            self.reject(('witness',mode,'device','direct'),False)
            self.reject(('witness',mode,'device','flush'),False)

    def test_verify_full_image_reopen_and_removal(self):
        lines=self.data['witness']['report']
        self.assertEqual(lines[7],lines[10])
        self.assertEqual(len(set(d.expected_image(i) for i in range(3))),3)
        for index in range(len(lines)):
            self.reject(('witness','report',index),'missing')
        self.reject(('witness','report'),lines[:-1])

    def test_reject_extra_fields(self):
        self.reject(('xnu','apfs_rw','raw'),'unexpected')
        self.reject(('witness','ro','device','path'),'unexpected')


if __name__=='__main__':
    unittest.main()
