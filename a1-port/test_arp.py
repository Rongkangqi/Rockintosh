"""Mutation tests for a board-local and a direct-cable en0 exchange."""
from copy import deepcopy
import json
import struct
import unittest
from unittest.mock import patch

import check_arp as a
import check_loop as loop
import inventory

HEADER=bytes.fromhex('d4c3b2a10200040000000000000000000000010001000000')


def record(frame):
    return struct.pack('<IIII',1,2,len(frame),len(frame))+frame


def packet(prefix,kind):
    icmp=struct.pack('!HHHH',kind,0,0x3576,1)+b'RK3576-ECHO-0001'
    return prefix+icmp[:2]+struct.pack('!H',a.checksum(icmp))+icmp[4:]


class Arp(unittest.TestCase):
    def setUp(self):
        self.first=HEADER+record(a.ANNOUNCE)
        self.pair=self.first+record(a.ASK)+record(a.REPLY)

    def test_network_userspace_names(self):
        entries={k:dict(Size=str(v),Mode='-rwxr-xr-x') for k,v in inventory.PRESENT.items()}
        entries['usr/local/bin/configdarwinbootargs']={}
        with patch.object(inventory,'directory',return_value=('test',entries)):
            self.assertIn('no exact basename configd',inventory.inventory(None,None))
            for name in ('usr/libexec/CONFIGD','System/Library/SystemConfiguration/InterfaceNamer.bundle',
                         'System/Library/LaunchDaemons/com.apple.configd.plist','sbin/ifconfig'):
                entries[name]={}
                self.assertRaises(ValueError,inventory.inventory,None,None)
                del entries[name]

    def test_empty_and_announce(self):
        for mode in ('disk','bare'):
            a.capture(HEADER,mode)
            self.assertRaises(ValueError,a.capture,self.first,mode)
        a.capture(self.first,'quiet')
        for data in [HEADER,self.first[:-1],self.first[:-1]+b'\2',self.first+b'\0',self.pair]:
            self.assertRaises(ValueError,a.capture,data,'quiet')

    def test_local(self):
        tx=a.GUEST+a.OTHER+bytes.fromhex('08004500002c357600004001c157')+a.B+a.A
        rx=a.OTHER+a.GUEST+bytes.fromhex('08004500002c357600004001c157')+a.A+a.B
        data=self.pair+record(packet(tx,2048)+bytes(2))+record(packet(rx,0))
        a.capture(data,'echo')
        for i in [0,36,81,120,201,254,264,308,340,343,365]:
            corrupt=bytearray(data)
            corrupt[i]^=1
            self.assertRaises(ValueError,a.capture,corrupt,'echo')

    def test_direct(self):
        data=self.pair+b''.join(record(loop.frame(i,r)) for i in range(1,321) for r in [False,True])
        self.assertEqual(a.capture(data,'wire')[0],loop.OUTGOING)
        bad=bytearray(data)
        bad[-1]^=1
        for v in [bad,data[:-1],data+record(a.ASK),data[:216]+data[292:368]+data[292:]]:
            self.assertRaises(ValueError,a.capture,v,'wire')

    def test_queues(self):
        def event(pair,size):
            return ('virtqueue_pop vq <ptr> elem <ptr> in_num %d out_num %d\n'%pair+
                    f'virtqueue_fill vq <ptr> elem <ptr> len {size} idx 0\n'
                    'virtqueue_flush vq <ptr> count 1\n')
        tx=event((0,2),0)
        rx=event((2,0),72)
        events=event((2,1),513)+tx+rx+tx+rx+tx
        self.assertEqual(a.queue_counts(events,'echo'),1)
        for s in [events+tx,events.replace('72','60'),events.replace('count 1','count 2'),
                  events[:-8],tx+tx+rx+rx+tx]:
            self.assertRaises(ValueError,a.queue_counts,s,'echo')

    def test_summary(self):
        a.verify()
        rows=json.loads((a.BASE/'arp.log').read_text())
        for key,value in [('apfs',True),('el0',1),('error',0),('writes',1),('tx',320),('ms',0)]:
            row=dict(rows['wire'])
            row[key]=value
            self.assertRaises(ValueError,a.validate,'wire',row)
        for group,key in [('hooks','attach_bsd'),('hooks','eth_demux'),('hooks','arp_in'),
                          ('link','replies'),('link','bytes_each'),('link','rejected')]:
            row=deepcopy(rows['wire'])
            row[group][key]-=1
            self.assertRaises(ValueError,a.validate,'wire',row)
        self.assertRaises(ValueError,a.validate,'disk',rows['quiet'])


if __name__=='__main__':
    unittest.main()
