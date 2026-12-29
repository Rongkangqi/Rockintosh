"""All tests use synthetic or reduced records. No live network access."""
from copy import deepcopy
import json
import struct
import unittest

import check_loop as c
import loop_echo as echo


def packets():
    buf=bytearray(struct.pack('<IHHIIII',0xa1b2c3d4,2,4,0,0,65536,1))
    for seq,n in enumerate(c.SIZES,1):
        for reply in (False,True):
            buf.extend(struct.pack('<IIII',0,seq,n,n))
            buf.extend(echo.frame(seq,reply))
    return bytes(buf)


class NetworkTest(unittest.TestCase):
    def setUp(self):
        self.data=json.loads((c.BASE/'loop.log').read_text())

    def test_round_trip(self):
        c.validate(self.data)
        self.assertEqual(c.capture(packets())[0],c.OUTGOING)
        self.assertEqual(c.TOTAL,141520)

    def test_ipv4_and_icmp(self):
        for seq in (1,2,3,4,256,320):
            pkt=echo.frame(seq,True,0x2468,0x4000)
            self.assertEqual(echo.checksum(pkt[14:34]),0)
            self.assertEqual(echo.checksum(pkt[34:]),0)
            echo.verify_reply(seq,pkt)
            for pos in (0,7,16,20,22,24,33,34,36,38,41,42,len(pkt)-1):
                bad=bytearray(pkt)
                bad[pos]^=1
                with self.assertRaises(ValueError):
                    echo.verify_reply(seq,bad)
        for seq in (0,321):
            with self.assertRaises(ValueError):
                echo.frame(seq)

    def test_reject_bad_capture(self):
        data=packets()
        for buf in (data[1:],data[:-1],data+b'\0',data[:40]+data[116:176]+data[100:]):
            with self.assertRaises(ValueError):
                c.capture(buf)

    def test_queue_and_host(self):
        for key,value in dict(queues=[[256,320,320],[256,320,319]],interrupts=[320,0],
                              packets=[319,320],bytes=[141520,141519],rejected=0,
                              errors=1,dropped=1,physical_packets=[326,0],restored=False,
                              requests='0'*64,responses=self.data['its']['responses']).items():
            data=deepcopy(self.data)
            data['v2m'][key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):
                c.validate(data)

    def test_no_offlink(self):
        for a,b in [('192.0.2.1','169.254.1.2'),('169.254.1.1','192.0.2.2'),
                    ('169.254.1.1','169.254.1.1')]:
            with self.assertRaises(ValueError):
                echo.exchange(a,b)


if __name__=='__main__':
    unittest.main()
