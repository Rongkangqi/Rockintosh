"""Reject incomplete clock observations and isolated identity stop misclassification."""
from pathlib import Path
import re
import unittest

import check_clock as c
import prepare_model
import startup_map


class ClockTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sections = (c.BASE/'clock.log').read_text().strip().split('\n\n')
        cls.data = dict(zip(c.PROFILES, sections))

    def change(self, mode, pattern, value):
        old = self.data[mode]
        new = re.sub(pattern, value, old, count=1)
        self.assertNotEqual(new, old)
        with self.assertRaises(ValueError):
            c.trial(new, mode)

    def test_profiles(self):
        for k in c.PROFILES:
            c.trial(self.data[k], k)

    def test_stop(self):
        self.change('model', 'rc=86', 'rc=124')
        self.change('model', c.STOP+'\n', '')
        self.change('control', c.RUNTIME, '0'*64)
        self.change('control', 'rc=124', 'rc=86')

    def test_clock(self):
        self.change('rtc', r'value 0x6[0-9a-f]{7}', 'value 0x00000001')
        self.change('rtc', 'reads=3', 'reads=2')
        self.change('baseline', 'writes=0', 'writes=1')

    def test_pairs(self):
        self.change('paired', r' \d+ IORTC returned object', ' 999 IORTC returned object')
        self.change('paired', 'IOAESAccelerator wait_match unbounded',
                    'IOAESAccelerator wait_match bounded')
        self.change('paired', 'IODTNVRAM returned object', 'IODTNVRAM returned empty')

    def test_evidence(self):
        self.change('control', 'mount-complete', 'mount-failed')
        self.change('observe', 'user=0', 'user=1')
        self.change('observe', 'svc=0', 'svc=1')
        self.change('paired', r'elapsed=90 ', 'elapsed=1 ')

    def test_inputs(self):
        with self.assertRaises(ValueError):
            startup_map.generate(bytes(4096))
        with self.assertRaises((ValueError, FileNotFoundError)):
            prepare_model.prepare(Path(__file__).parent)


if __name__ == '__main__':
    unittest.main()
