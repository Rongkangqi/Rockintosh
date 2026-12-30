"""Checks for layered APFS evidence and the narrow, offline QCOW2 reader."""
import json
import struct
from unittest import TestCase, main

import inspect_layout as view
import check_layout as check

C = view.CLUSTER
B = view.BLOCK
D = view.COPIED


def example():
    result = bytearray(8*C)
    struct.pack_into('>4sIQIIQIIQQIIQQQQII',result,0,*view.LAYOUT)
    struct.pack_into('>Q',result,C,2*C)
    struct.pack_into('>8H',result,2*C,*([1]*8))
    struct.pack_into('>QQ',result,3*C,D|4*C,D|6*C)
    struct.pack_into('>QQQ',result,4*C,D|5*C,0,1)
    struct.pack_into('>Q',result,6*C,D|7*C)
    result[5*C:6*C] = b'A'*C
    result[7*C:8*C] = b'B'*C
    return result


class Overlay(TestCase):
    def setUp(self):
        self.buf = example()
        self.log = []

    def fetch(self,start,count):
        self.log.append((start,count))
        return b'R'*(count*B)

    def test_transition(self):
        delta = view.Delta(self.buf,None)
        self.assertEqual(delta.read(self.fetch,15,18),b'A'*B+b'R'*C+bytes(B))
        self.assertEqual(self.log,[(16,16)])
        self.assertEqual([delta.from_layer,delta.from_base,delta.from_zero],[1,16,1])

    def test_next_table(self):
        delta = view.Delta(self.buf,None)
        self.assertEqual(delta.read(self.fetch,131071,2),b'R'*B+b'B'*B)

    def test_last(self):
        delta = view.Delta(self.buf,None)
        self.assertEqual(delta.read(self.fetch,view.CAPACITY//B-1,1),b'R'*B)

    def test_short_backing(self):
        with self.assertRaises(ValueError):
            view.Delta(self.buf,None).read(lambda a,b:b'',16,1)

    def test_invalid_bounds(self):
        delta = view.Delta(self.buf,None)
        for pos,n in [(-1,1),(0,0),(0,257),(view.CAPACITY//B-1,2)]:
            with self.assertRaises(ValueError):
                delta.read(self.fetch,pos,n)

    def test_disallowed_headers(self):
        for pos in [0,7,15,19,23,31,35,39,47,55,59,63,71,79,87,95,99,103]:
            buf = self.buf.copy()
            buf[pos] ^= 1
            with self.assertRaises(ValueError):
                view.Delta(buf,None)

    def test_invalid_entries(self):
        for pos in [3*C,4*C]:
            for value in [1<<62,1<<63,7*C,6*C,(1<<63)|3*C,8*C,5*C+2]:
                buf = self.buf.copy()
                struct.pack_into('>Q',buf,pos,value)
                with self.assertRaises(ValueError):
                    view.Delta(buf,None)

    def test_refcount(self):
        self.buf[2*C+15] = 2
        with self.assertRaises(ValueError):
            view.Delta(self.buf,None)

    def test_partial_cluster(self):
        with self.assertRaises(ValueError):
            view.Delta(self.buf[:-1],None)


class Evidence(TestCase):
    def setUp(self):
        self.record = check.validate(json.loads(check.LOG.read_text(encoding='ascii')))
        self.rows = self.record['trials']
        self.view = self.record['view']

    def reject(self):
        with self.assertRaises(ValueError):
            check.validate(self.record)

    def test_host_flags(self):
        self.rows[0]['access'] = 'base=rw delta_ro=off'
        self.reject()

    def test_unbalanced_transitions(self):
        self.rows[0]['back'] = self.rows[0]['user']-2
        self.reject()

    def test_input(self):
        self.rows[0]['fifo'][1] -= 1
        self.reject()

    def test_fsck(self):
        self.rows[0]['fsck'].pop()
        self.reject()

    def test_data_access(self):
        self.rows[1]['data_ro'] = False
        self.reject()

    def test_data_read(self):
        self.rows[1]['sequence'].remove('A1GET-0-1106')
        self.reject()

    def test_guest_write(self):
        self.rows[1]['wr'] = 1
        self.reject()

    def test_new_layer(self):
        self.rows[1]['same_layer'] = False
        self.reject()

    def test_base_hash(self):
        self.rows[2]['same_disk'] = False
        self.reject()

    def test_readback_as_boot(self):
        self.rows[2]['root'] = 'md0'
        self.reject()

    def test_desktop_inference(self):
        self.rows[2]['launchd'] = 1
        self.reject()

    def test_panic_cause(self):
        self.rows[2]['events'].remove('root_rejected')
        self.reject()

    def test_unpaired(self):
        self.view['volumes'][2]['group'] = True
        self.reject()

    def test_seal(self):
        self.view['volumes'][1]['sealed'] = True
        self.reject()

    def test_wrong_role(self):
        self.view['volumes'][2]['role'] = 640
        self.reject()

    def test_wrong_marker(self):
        self.view['volumes'][2]['marker'] = False
        self.reject()

    def test_inventory(self):
        self.view['volumes'][1]['objects'][0] -= 1
        self.reject()

    def test_layer_only(self):
        self.view['source_blocks'][0] = 0
        self.reject()


if __name__=='__main__':
    main()
