"""Offline, synthetic mutation cases for the A1 USB data path."""
from copy import deepcopy
import json
import struct
import unittest

import check_ecm as e

USB=struct.pack('<IHHIIII',0xa1b2c3d4,2,4,0,0,4160,220)
ETH=struct.pack('<IHHIIII',0xa1b2c3d4,2,4,0,0,65536,1)


def record(op,kind,ep,data=b'',tag=1,setup=None,t=1):
    n=64+min(256,len(data))
    buf=bytearray(64)
    struct.pack_into('<QBBB',buf,0,tag,ord(op),kind,ep)
    struct.pack_into('<iII',buf,28,0,len(data),n)
    if setup:
        struct.pack_into('<BBHHH',buf,40,*setup)
    return struct.pack('<4I',1,t,n,64+len(data))+buf+data[:256]


def ctl(setup):
    return record('S',2,0,setup=setup)+record('C',2,0)


def poll(data):
    return record('S',1,129)+record('C',1,129,data)


class Ecm(unittest.TestCase):
    def test_control_and_packet_bounds(self):
        data=USB+ctl(e.CONFIG)
        self.assertEqual(len(list(e.usb(data))),2)
        for bad in (data[:-1],data[1:],data+b'a',USB+record('C',2,0),
                    USB+record('S',2,0)*2,USB+record('C',1,129,e.STATUS),
                    USB+record('S',1,129)+record('C',3,130),
                    USB+record('S',3,2,e.STATUS),USB+record('S',3,130,e.STATUS)):
            with self.assertRaises(ValueError):
                list(e.usb(bad))

    def test_retry(self):
        data=USB+record('S',3,130)*3+record('C',3,130,bytes(1472))
        result=list(e.usb(data))[-1]
        self.assertEqual((result[3],result[4],len(result[5])),(130,1472,256))

    def test_long_frame_and_zlp(self):
        data=e.arp.loop.frame(4)
        eth=ETH+struct.pack('<4I',1,5,len(data),len(data))+data
        ctlphase=USB+ctl(e.CONFIG)+ctl(e.ALT1)+ctl((33,67,30,0,0))+poll(e.STATUS)
        rx=record('S',3,130)+record('C',3,130,data)
        zlp=record('S',3,130)+record('C',3,130)
        good=ctlphase+rx+zlp
        self.assertEqual(e.transfers(good,eth,'usb-wire')[2],1)
        # The USB snapshot cannot detect a mutation beyond byte 256.
        altered=eth[:-1]+bytes([eth[-1]^1])
        self.assertEqual(e.transfers(good,altered,'usb-wire'),e.transfers(good,eth,'usb-wire'))
        self.assertNotEqual(list(e.arp.parse(altered))[0][0],e.arp.loop.frame(4))
        for bad in (ctlphase+rx,ctlphase+rx+zlp*2,good.replace(ctl(e.ALT1),b''),
                    good.replace(data[:256],bytes(256)),good.replace(e.STATUS,bytes(8))):
            self.assertRaises(ValueError,e.transfers,bad,eth,'usb-wire')

    def test_data_vs_notifications(self):
        data=USB+ctl(e.CONFIG)+poll(e.STATUS)
        self.assertEqual(e.transfers(data,ETH,'usb-single'),([],[],1))
        self.assertRaises(ValueError,e.transfers,data,ETH,'usb-disk')
        self.assertRaises(ValueError,e.transfers,data+ctl(e.ALT1),ETH,'usb-single')

    def test_stuck_key_and_missing_release(self):
        quiet=poll(bytes(8))
        down=poll(e.SHIFT)
        keyboard=USB+quiet+down*2+quiet
        tablet=USB+b''.join(map(poll,e.POINTER))
        self.assertEqual(len(e.actions(keyboard,tablet,True)),5)
        self.assertRaises(ValueError,e.actions,USB+quiet+down,tablet,True)
        self.assertRaises(ValueError,e.actions,keyboard,USB+poll(e.POINTER[0]),True)
        self.assertRaises(ValueError,e.actions,keyboard,tablet,False)

    def test_overlap_requires_packet_progress(self):
        self.assertEqual(e.overlap(range(643),[13,19,25,29,33]),[5,8,11,13,15])
        for stamps in [[0,1,2,3,4],[150]*5,[6,7,8,9,643],[9,13,10,17,26],[10,20]]:
            self.assertRaises(ValueError,e.overlap,range(643),stamps)

    def test_usb_summary(self):
        e.verify()
        rows=json.loads((e.BASE/'ecm.log').read_text())
        for mode,key,value in [('usb-wire','truncated',0),('usb-echo','payloads',3),
            ('usb-hid','bulk_zlp',159),('usb-hid','prior_replies',[1]*5),
            ('usb-disk','notices',1),('usb-single','actions',0)]:
            row=deepcopy(rows[mode])
            row[key]=value
            self.assertRaises(ValueError,e.validate,mode,row)
        self.assertRaises(ValueError,e.validate,'usb-wire',rows['usb-single'])


if __name__=='__main__':
    unittest.main()
