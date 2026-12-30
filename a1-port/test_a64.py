from pathlib import Path
from unittest import TestCase, main
import json
import plistlib

from a64_jobs import MEDIA, EXPECTED_BYTES, SEED, header
from check_a64 import aggregate, validate
from recovery_catalog import check_job


class RecoveryControls(TestCase):
    def setUp(self):
        self.rows = validate(Path(__file__).with_name('a64.log').read_text(encoding='ascii'))

    def reject(self):
        with self.assertRaises(ValueError):
            validate('\n'.join(map(json.dumps,self.rows)))

    def test_duplicate_trial(self):
        self.rows[4] = self.rows[5]
        self.reject()

    def test_mixed_state(self):
        self.rows[1]['el012'] = '211'
        self.reject()

    def test_register_write(self):
        self.rows[1]['cases'] = '0123'
        self.reject()

    def test_context(self):
        self.rows[3]['roundtrip'] = False
        self.reject()

    def test_samples(self):
        x = 'sample 1 1 1 0 1\nsample 2 1 1 1 1\nsample 3 0 0 0 0\nsample 4 1 1 1 1'
        self.assertEqual(aggregate(x),[4,2,3,2])
        for bad in ('','query-error',x.replace('sample 3','sample 7'),x.replace('0 0 0 0','0 0 0 1')):
            with self.assertRaises(ValueError):
                aggregate(bad)

    def test_marker(self):
        self.rows[4]['tags'].remove('tag')
        self.reject()

    def test_no_disk_write(self):
        self.rows[4]['wr'] = 0
        self.reject()

    def test_no_container_check(self):
        self.rows[4]['fsck'].remove('container')
        self.reject()

    def test_wrong_geometry(self):
        self.rows[4]['geometry'] = ['tag']
        self.reject()

    def test_unchanged(self):
        self.rows[6]['identical'] = False
        self.reject()

    def test_reader_write(self):
        self.rows[6]['wr'] = 1
        self.reject()

    def test_short_read(self):
        self.rows[6]['file'][1] = 'match-42'
        self.reject()

    def test_write_failure(self):
        self.rows[5]['exit'] = {'writer':80}
        self.reject()

    def test_missed_unmount(self):
        self.rows[5]['file'].pop()
        self.reject()

    def test_fixed_payload(self):
        payload = ':'.join([SEED]*1024).encode('ascii')
        self.assertEqual(len(payload),EXPECTED_BYTES)
        self.assertEqual(len(payload),35839)

    def test_generated_jobs(self):
        for mode,items in MEDIA.items():
            stub = header(mode)
            k,v = json.loads('['+stub[4:-2]+']')
            self.assertEqual(k,mode)
            plist = plistlib.loads(('<plist version="1.0"><array>'+v+'</array></plist>').encode())
            label = 'org.rockintosh.'+mode
            item = dict(Label=label, ProgramArguments=plist, RunAtLoad=True,
                        StandardOutPath='/dev/console', StandardErrorPath='/dev/console')
            check_job(item,label,items)
            self.assertLess(len(stub),1500)
            self.assertEqual(plist[:2],['/bin/bash','-c'])
            if mode=='reader':
                self.assertNotIn('newfs_apfs',plist[2])
                self.assertIn('-o rdonly',plist[2])
            else:
                self.assertLess(plist[2].index('|| exit 74'),plist[2].index('/sbin/newfs_apfs'))
            plist[2] = 'echo changed'
            with self.assertRaises(ValueError):
                check_job(item,label,items)


    def test_stock_matches(self):
        self.rows[7]['samples'][3] = 1
        self.reject()

    def test_only_input_echo(self):
        self.rows[8]['answers'] = []
        self.reject()

    def test_rx_lost(self):
        self.rows[8]['fifo'][1] -= 1
        self.reject()

    def test_ordered_dialogue(self):
        self.rows[9]['sequence'].reverse()
        self.reject()

    def test_tool_help(self):
        self.rows[9]['help'][0] = False
        self.reject()

    def test_job_not_clean(self):
        self.rows[6]['rc'] = 124
        self.reject()

    def test_missing_sip_message(self):
        self.rows[5]['sip'] = False
        self.reject()

    def test_missing_application_mount(self):
        self.rows[5]['file'].pop(0)
        self.reject()

    def test_non_monotonic_progress(self):
        self.rows[4]['last_progress'][0] += 1000
        self.reject()


if __name__=='__main__':
    main()
