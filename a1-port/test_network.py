"""Offline mutation cases for the combined APFS, network and HID observations."""
import json
from pathlib import Path
import struct
import unittest

import check_network as n
import net_points
import observe_rx


class Pipeline(unittest.TestCase):
    def sample(self):
        header=bytes.fromhex('d4c3b2a10200040000000000000000000000010001000000')
        peer='connected=unix\n'
        trace=''
        for i,size in enumerate([60,94,142],1):
            peer+=f'sent={size}\n'
            header+=struct.pack('<4I',i,0,size,size)+bytes.fromhex('02357600000102357600000288b5')
            header+=bytes(range(31*i+14,31*i+size))
            trace+=('virtqueue_pop vq <ptr> elem <ptr> in_num 2 out_num 0\n'
                    f'virtqueue_fill vq <ptr> elem <ptr> len {size+12} idx 0\n'
                    'virtqueue_flush vq <ptr> count 1\n')
        return header,peer,trace

    def test_peer_capture_and_completion_are_distinct(self):
        data,peer,trace=self.sample()
        self.assertEqual(n.receive(data,peer,trace),(3,3,[72,106,154]))
        self.assertEqual(n.receive(data,peer,''),(3,3,[]))
        self.assertEqual(n.receive(data[:24],peer,''),(3,0,[]))
        self.assertRaises(ValueError,n.receive,data[:24],peer,trace)

    def test_malformed_data(self):
        data,peer,trace=self.sample()
        for bad in (data+b'x',data[:-1],data[:-1]+b'\0',bytes(24)+data[24:]):
            self.assertRaises(ValueError,n.receive,bad,peer,trace)
        for bad in (trace.replace('in_num 2','in_num 1'),trace.replace('106','72'),trace.rsplit('\n',2)[0]):
            self.assertRaises(ValueError,n.receive,data,peer,bad)
        self.assertRaises(ValueError,n.receive,data,peer.replace('sent=94','sent=97'),trace)
        self.assertRaises(ValueError,net_points.generate,b'unknown')
        self.assertRaises(ValueError,observe_rx.adapt,b'unknown')

    def test_no_missing_observers(self):
        api='A1NET begin 42 7\nA1API init api=7 x0=1 points=19\n'
        for name in sorted(n.LABELS):
            api+=f'A1NET count {name} 0 0 0\n'
        api+='A1NET done 180000\n'
        self.assertEqual(n.network(api),({},180000))
        self.assertRaises(ValueError,n.network,api.replace('count if_input ','count if_output '))
        self.assertRaises(ValueError,n.network,api.replace('count if_input 0','count if_input 1'))
        self.assertRaises(ValueError,n.network,api+'A1NET hit unexpected 1 5000\n')

    def test_profile_boundaries(self):
        raw=(n.BASE/'network.log').read_text()
        n.validate(json.loads(raw)['runs'])
        for name,key,value in [
            ('diag','controls.backpressure',0),('cycle','captured',288),('cycle','rx_lengths',[72]),
            ('three','sent',0),('quiet','captured',1),('usb','controls.reports_ms',[1]),
            ('mouse','api_ms.if_input',[88000]),('tablet','controls.eight_bytes',0),
            ('diag','services.wait_ms',[]),('three','api_ms.published',[]),
            ('display','display.totals',[2,1,0,1]),('display','counts.user',1),
            ('tablet','controls.reports_ms',[150,151,152,153,154]),
            ('display','virtio_errors',1),('display','root',[1,1,0,0]),
            ('quiet','runtime',n.INPUT),('mouse','controls.acks',[])]:
            with self.subTest(name=name,key=key):
                rows=json.loads(raw)['runs']
                target=rows[name]
                *path,last=key.split('.')
                for k in path: target=target[k]
                target[last]=value
                self.assertRaises(ValueError,n.validate,rows)


if __name__=='__main__':
    unittest.main()
