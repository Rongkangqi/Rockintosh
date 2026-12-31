"""Negative tests for controller, service path, and BSD registration evidence."""
import json
from unittest import TestCase, main

import check_registry as r


def entry(kind,n=0,state='registered, matched, active'):
    return '  '*n+'+-o obj  <class '+kind+', id 0x0, '+state+', busy 0>\n'


class Tree(TestCase):
    def test_path(self):
        raw = entry(r.BUS)+entry('AppleVirtIONetwork',1)+entry(r.ETH,2)+entry(r.IP,3)
        self.assertEqual(r.paths(r.tree(raw),r.PATHS['ethernet']),1)

    def test_siblings(self):
        raw = entry(r.BUS)+entry('AppleVirtIONetwork',1)+entry(r.ETH,1)+entry(r.IP,2)
        self.assertEqual(r.paths(r.tree(raw),r.PATHS['ethernet']),0)

    def test_unmatched(self):
        for state in ['!registered, matched, active','registered, !matched, active',
                      'registered, matched, inactive']:
            raw = entry(r.ETH,0,state)+entry(r.IP,1)
            self.assertEqual(r.paths(r.tree(raw),[r.ETH,r.IP]),0)

    def test_gap(self):
        with self.assertRaises(ValueError):
            r.tree(entry(r.BUS)+entry(r.IP,2))

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            r.prop('"test" = 2\n"test" = 3\n','test')

    def test_missing(self):
        with self.assertRaises(ValueError):
            r.prop('','IOInterfaceState')

    def test_malformed_property(self):
        with self.assertRaises(ValueError):
            r.prop('"IOInterfaceUnit" = n/a','IOInterfaceUnit',required=False)

    def test_marker_order(self):
        data = '\n'.join(r.HEADERS+r.EXTRA+['A1END-581'])
        self.assertEqual(len(r.parts(data,True)),7)
        for bad in [data.replace('A1LINK-0-','A1LINK-1-'),data.replace('A1NET-','A1HID-'),
                    data.replace('A1END-581',''),data+'\nA1END-581']:
            with self.assertRaises(ValueError):
                r.parts(bad,True)


class Records(TestCase):
    def setUp(self):
        self.rows = r.validate(r.LOG.read_text(encoding='ascii'))

    def reject(self):
        with self.assertRaises(ValueError):
            r.validate('\n'.join(map(json.dumps,self.rows)))

    def test_hid_path(self):
        self.rows[0]['branches']['mouse'] = 0
        self.reject()

    def test_hid_usage(self):
        self.rows[1]['hid'][1][1] = 6
        self.reject()

    def test_ethernet_path(self):
        self.rows[0]['branches']['ethernet'] = 0
        self.reject()

    def test_ports(self):
        self.rows[1]['branches']['usb3'] = 5
        self.reject()

    def test_wrong_unit(self):
        self.rows[1]['network']['unit'] = 0
        self.reject()

    def test_bsd_name(self):
        self.rows[2]['network']['bsd'] = True
        self.reject()

    def test_registration(self):
        self.rows[2]['network']['state'] = 1
        self.reject()

    def test_speed(self):
        self.rows[2]['speed'] = 0
        self.reject()

    def test_controller_status(self):
        self.rows[2]['status'] = 1
        self.reject()

    def test_audio_engine(self):
        self.rows[1]['engines'] = 1
        self.reject()

    def test_audio_transport(self):
        self.rows[2]['sound_parent_matched'] = [False]
        self.reject()

    def test_audio_node(self):
        self.rows[1]['sound'][0][1] = 'matched'
        self.reject()

    def test_repeat_engine(self):
        self.rows[3]['late']['engines'] = 1
        self.reject()

    def test_repeat_sound(self):
        self.rows[3]['card'] = []
        self.reject()

    def test_repeat_branch(self):
        self.rows[3]['late']['branches']['usb2'] = 3
        self.reject()

    def test_loss(self):
        self.rows[1]['fifo'][2] += 1
        self.reject()

    def test_storage(self):
        self.rows[2]['wr'] = 1
        self.reject()

    def test_kernel_failure(self):
        self.rows[0]['events'].append('panic')
        self.reject()


if __name__=='__main__':
    main()
