"""Negative controls for the recovery tools report. No private data required."""
import json
from pathlib import Path
from unittest import TestCase, main

from check_recovery_tools import CHAIN, disk_path, validate, geometry
from prepare_console import arguments
from recovery_catalog import Catalog, check_job, JOBS, SCRATCH


class RecoveryTests(TestCase):
    def setUp(self):
        raw = Path(__file__).with_name('recovery-tools.log').read_text(encoding='ascii')
        self.rows = validate(raw)

    def reject(self):
        with self.assertRaises(ValueError):
            validate('\n'.join(json.dumps(r) for r in self.rows))

    def test_missing_control(self):
        self.rows.pop(3)
        self.reject()

    def test_echo_only(self):
        self.rows[2]['result'] = True
        self.reject()

    def test_fifo_full(self):
        self.rows[1]['fifo'][2] = 0
        self.reject()

    def test_launch_without_exit(self):
        self.rows[4]['exit'].pop('version')
        self.reject()

    def test_ls_missing_operand(self):
        self.rows[4]['no_disk1'] = False
        self.reject()

    def test_ls_unexpected_success(self):
        self.rows[4]['exit']['devices'] = 0
        self.reject()

    def test_geometry(self):
        import struct
        self.assertEqual(geometry(bytes(16)),[0,0])
        self.assertEqual(geometry(struct.pack('<4sIQ',b'NXSB',4096,262144)),[4096,262144])
        for bad in (b'NXSB',struct.pack('<4sIQ',b'APSB',4096,262144),
                    struct.pack('<4sIQ',b'NXSB',4096,262143)):
            with self.assertRaises(ValueError):
                geometry(bad)

    def test_ancestry(self):
        data = 'entering show_service_nodes\ndisk0\n\n'+''.join(
            label+' RegistryID : ...\n' for label in CHAIN)+'----\n'
        self.assertTrue(disk_path(data))
        self.assertFalse(disk_path(data.replace('disk0','disk1')))
        self.assertFalse(disk_path(data.replace(CHAIN[2],'----\n'+CHAIN[2])))
        self.assertFalse(disk_path(data.replace(CHAIN[-1],'Unknown')))

    def test_inventory_write(self):
        self.rows[4]['wr'] = 1
        self.reject()

    def test_false_format(self):
        self.rows[5]['tags'] = ['tag','created']
        self.reject()

    def test_unexpected_geometry(self):
        self.rows[5]['geometry'] = [4096,262144]
        self.reject()

    def test_scheduled_only(self):
        self.rows[7]['scheduled'] = False
        self.reject()

    def test_unexpected_disk_write(self):
        self.rows[7]['wr'] = 2
        self.reject()

    def test_progress(self):
        self.rows[6]['last_progress'][0] += 1000
        self.reject()

    def test_direct_launch(self):
        self.rows[6]['jobs'] = ['scratch']
        self.reject()

    def test_signature_diagnostic(self):
        self.rows[0]['events'].append('amfi')
        self.reject()

    def test_fixed_args(self):
        for key in ('tty','single','unknown'):
            with self.assertRaises(ValueError):
                arguments(bytes(4096),key)

    def test_invalid_image(self):
        with self.assertRaises(ValueError):
            Catalog(b'HX\0\5')

    def test_jobs(self):
        label = 'org.rockintosh.version'
        item = dict(Label=label, ProgramArguments=JOBS['version'], RunAtLoad=True,
                    StandardOutPath='/dev/console', StandardErrorPath='/dev/console')
        check_job(item,label,JOBS)
        for bad in (dict(item,ProgramArguments=SCRATCH['scratch']), dict(item,UserName='other'),
                    dict(item,RunAtLoad=1), dict(item,StandardOutPath='/tmp/unexpected')):
            with self.assertRaises(ValueError):
                check_job(bad,label,JOBS)


if __name__=='__main__':
    main()
