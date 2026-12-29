"""Reject invalid display, endpoint, controller and mode-switch evidence."""
import unittest
from contextlib import redirect_stdout
from io import StringIO
import struct

import check_screen as s
import check_platform as p
import storage


class PlatformTests(unittest.TestCase):
    def reject(self,name,func,edits):
        data = p.load(name)
        for old,new in edits:
            self.assertIn(old,data)
            with self.subTest(name=name,field=old), redirect_stdout(StringIO()), self.assertRaises(ValueError):
                func(data.replace(old,new))

    def test_panel(self):
        self.reject('screen',lambda t:s.excerpt(t,'portrait','probe'),[
            ('matched=75','matched=74'), ('displayed=DSI-1','displayed=HDMI-A-1'),
            ('area=0,0','area=1,0'), ('seat_touch=1','seat_touch=0'),
            ('button left, down 1','button left, down 0'), ('0x200a','0x200b'),
            ('acknowledged=3','acknowledged=2'), ('epid 3','epid 4'),
            ('0x02038001','0x03038001'), ('CC_SHORT_PACKET','CC_STALL_ERROR')])
        self.reject('wide',lambda t:s.excerpt(t,'wide','probe'),[
            ('0,265,480,270','0,264,480,270'), ('0x1fe1','0x200a'), ('len 6','len 8')])
        self.reject('screen-md0',lambda t:s.excerpt(t,'portrait','view'),[
            ('contacts=0','contacts=1'), ('mount-complete','not-mounted')])

    def test_boot_video(self):
        normal=storage.input_args(166976)
        wide=storage.input_args(166976,wide=True)
        self.assertEqual(normal[:0x28]+normal[0x58:],wide[:0x28]+wide[0x58:])
        self.assertEqual(struct.unpack_from('<6Q',wide,0x28),(0x51000000,1,5120,1280,720,32))

    def test_controller(self):
        self.reject('bt',p.bluetooth,[('01 01 10 00','01 01 10 01'),('03 20 00','03 20 01'),
                                      ('tainted=0','tainted=1'), ('errors:0','errors:1')])
        self.reject('ethernet',p.ethernet,[('received=4','received=3'),('neighbor_match=True','neighbor_match=False'),
                                           ('errors_delta=0','errors_delta=1'),('IPv4_routes=0','IPv4_routes=1')])
        self.reject('pcm',p.pcm,[('98064','48984'), ('exit=0','exit=1')])
        self.reject('gpu',p.graphics,[('Success','Failure'),('Mali-G52','software')])
        self.reject('gpu',p.links,[('power_present: 0','power_present: 1')])

    def test_modes(self):
        self.reject('transitions',p.transitions,[('EL0_SVC=3\n','EL0_SVC=2\n'),
                                               ('md0 limit=360','md0 limit=30'),
                                               ('mount-complete','not-mounted')])

    def test_all(self):
        with redirect_stdout(StringIO()):
            s.verify()
            p.verify()


if __name__=='__main__':
    unittest.main()
