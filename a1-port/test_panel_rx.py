"""Counterexamples for the APFS USB panel and isolated RX measurements."""
import copy
from hashlib import sha256
import json
from pathlib import Path
import struct
import tempfile
import unittest

import check_panel_rx as rx


class NetworkPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=json.loads((rx.BASE/'panel-rx.log').read_text())

    def reject(self,path,value):
        rows=copy.deepcopy(self.data)
        node=rows['ready']
        for k in path[:-1]:
            node=node[k]
        node[path[-1]]=value
        with self.subTest(path=path),self.assertRaises(ValueError):
            rx.validate(rows)

    def test_record(self):
        rx.validate(self.data)
        self.assertEqual(self.data['normal']['panel']['counts'],{})
        self.assertEqual(self.data['ready']['panel']['counts']['dispatch_service'],5)

    def test_prefix_and_clock(self):
        buf=bytearray.fromhex('d4c3b2a10200040000000000000000000000010001000000')
        peer='connected=unix\n'
        for i in range(12):
            n=rx.net.SIZES[i%3]
            now=i*100000 if i<10 else 35000000
            buf+=struct.pack('<4I',*divmod(now,1000000),n,n)
            buf+=bytes.fromhex('02357600000102357600000288b5')
            buf+=bytes((k+31*(i+1))%256 for k in range(14,n))
            if i==9: prefix=len(buf)
        peer+=''.join(f'sent={rx.net.SIZES[i%3]}\n' for i in range(288))
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)
            def summarize(size):
                text=''.join(f'{key} {n} {sha256(buf[:n]).hexdigest()}\n'
                             for key,n in [('running',size),('paused',len(buf)),('exited',len(buf))])
                (p/'capture').write_text(text,encoding='ascii')
                return rx.capture(p,buf,peer,'')
            self.assertEqual(summarize(prefix)['states']['paused'][1],12)
            with self.assertRaises(ValueError):
                summarize(prefix-1)
            struct.pack_into('<I',buf,prefix+4,1)
            with self.assertRaisesRegex(ValueError,'timing'):
                summarize(prefix)

    def test_capture_is_not_delivery(self):
        self.reject(('lengths',0),60)
        self.reject(('stalled',),0)
        self.reject(('queues','after','rx','used'),10)
        self.reject(('queues','late','tx','used'),1)
        self.reject(('queues','before','rx','used'),9)
        self.reject(('captured',),9)
        self.reject(('boundaries','tail_us'),1000000)
        self.reject(('boundaries','states','running',1),288)
        self.reject(('boundaries','states','paused',1),10)
        self.reject(('boundaries','states','exited',2),'0'*64)

    def test_stack_progress_requires_review(self):
        self.reject(('api_ms','register_all'),[60000])
        self.reject(('api_ms','if_input'),[85000])
        self.reject(('api_ms','published'),[40000])
        self.reject(('api_ms','root_search'),[100000])
        self.reject(('done_ms',),120)
        self.reject(('panel','counts','dispatch_service'),4)
        self.reject(('panel','system','boot','el0'),1)
        self.reject(('sources','qmp.full'),self.data['normal']['sources']['qmp.full'])


if __name__=='__main__':
    unittest.main()
