import unittest
import check_platform as cp


class InputTests(unittest.TestCase):
    def test_unplugged(self):
        cp.hdmi_disconnected(cp.load('hdmi-input'))

    def test_misreported_or_incomplete(self):
        sample=cp.load('hdmi-input')
        for key in ('checksums=2','power=0','power_again=0','returned=64x64',
                    'active_unchanged=1','candidate_720p=0','candidate_1080p=0','exit=3'):
            with self.subTest(key=key),self.assertRaises(ValueError):
                cp.hdmi_disconnected(sample.replace(key,key.split('=')[0]+'=9',1))
        with self.assertRaises(ValueError):
            cp.hdmi_disconnected(sample[:len(sample)//2])


if __name__=='__main__': unittest.main()
