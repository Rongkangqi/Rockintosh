import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import check_restart as r


class RestartTests(unittest.TestCase):
    def setUp(self):
        self.text = (r.BASE/'restart.log').read_text(encoding='ascii')

    def test_boot_boundaries(self):
        a, b = r.validate(self.text)
        for entry, starts, end, pair in (a, b):
            self.assertLessEqual(entry, starts[0])
            self.assertLess(starts[0], starts[1])
            self.assertLess(starts[1], end)
            self.assertEqual(len(pair), 2)
        rows = self.text.splitlines(keepends=True)
        half = rows[:(len(rows)-6)//2]
        with self.assertRaises(ValueError):
            r.validate(''.join(half * 2 + rows[-6:]))

    def test_normal_boot_control(self):
        for damaged in [self.text.replace('clean=1', 'clean=0'),
                        re.sub(r'uptime=\d+', 'uptime=29', self.text),
                        self.text.replace(r.CONTROL, r.MARKERS[5]+'\n'+r.CONTROL)]:
            with self.assertRaises(ValueError):
                r.validate(damaged)

    def test_require_real_start_and_cleanup(self):
        for old in r.MARKERS + ['boot=changed', 'init=removed', 'cleanup=verified',
                                'stage_absent=1', 'idle=1', 'init_restored=1', 'same_board=1',
                                'distinct_boot=1', 'exit=0', 'user=0', 'mismatches=0',
                                'flags=02600000', 'writes=0', 'reports=5']:
            with self.subTest(old), self.assertRaises(ValueError):
                r.validate(self.text.replace(old, 'absent', 1))

    def test_time_and_order(self):
        for name in ('end', 'entry', 'offset'):
            with self.subTest(name), self.assertRaises(ValueError):
                r.validate(re.sub(name+r'=\d+', name+'=9999', self.text, count=1))

    @unittest.skipUnless(os.name == 'posix' and shutil.which('sh'), 'requires POSIX sh')
    def test_init_shutdown_then_start(self):
        with tempfile.TemporaryDirectory() as temp:
            hook = Path(temp)/'test'
            script = (r.BASE/'once-init.sh').read_text()
            subprocess.run(['sh', '-n'], input=script, text=True, check=True)
            # Execute only the disarm prefix and record whether dispatch is reached.
            prefix, sep, _ = script.partition('worker </dev/null')
            self.assertTrue(sep)
            hook.write_text(prefix.replace('/etc/init.d/S99rockintosh-once', str(hook))
                            .replace('\nsync\n', '\n:\n') + 'test ! -e "$0" && echo dispatch\n')
            for arg, expected in [('stop', ''), ('restart', ''), ('start', 'A1-ONCE-DISARMED\ndispatch\n')]:
                result = subprocess.run(['sh', str(hook), arg], capture_output=True, text=True, check=True)
                self.assertEqual(result.stdout, expected)
                self.assertEqual(hook.exists(), arg != 'start')


if __name__ == '__main__':
    unittest.main()
