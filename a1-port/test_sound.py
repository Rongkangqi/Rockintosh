"""Local synthetic USB and PCM checks, including refusal of any audible sample."""
from pathlib import Path
import json
import os
import shutil
import struct
import subprocess
import tempfile
import unittest

import check_sound as s


def wave(n,rate=48000):
    return struct.pack('<4sI8sIHHIIHH4sI',b'RIFF',36+n,b'WAVEfmt ',16,1,2,rate,
                       rate*4,4,16,b'data',n)+bytes(n)


def record(key,submit,xfer,ep,setup=bytes(8),data=b'',status=0):
    b=bytearray(64)
    struct.pack_into('<QBBB',b,0,key,ord('S' if submit else 'C'),xfer,ep)
    struct.pack_into('<iII',b,28,status,len(data),64+len(data))
    b[40:48]=setup
    b+=data
    return struct.pack('<4I',0,0,len(b),len(b))+b


def capture(payload=bytes(192),status=0,alt=1):
    return (struct.pack('<IHHIIII',0xa1b2c3d4,2,4,0,0,4160,220)+
            record(1,True,2,0,struct.pack('<BBHHH',0,9,1,0,0))+record(1,False,2,0)+
            record(2,True,2,0,struct.pack('<BBHHH',1,11,alt,1,0))+record(2,False,2,0)+
            record(3,True,0,1,data=payload)+record(3,False,0,1,status=status))


class Audio(unittest.TestCase):
    def test_zero(self):
        self.assertEqual(s.pcm(wave(192)),48)
        self.assertEqual(s.packets(capture())['iso'],1)

    def test_pcm_rejected(self):
        for v in (wave(192,44100),wave(192)[:-4],wave(192)[:-1]+b'\x01',wave(191)):
            with self.assertRaises(ValueError): s.pcm(v)

    def test_iso_rejected(self):
        for v in (capture()[:-1],capture()[:-80],capture(bytes(191)),capture(status=-121),
                  capture(alt=0),capture(bytes(191)+b'\x01'),capture()+record(3,False,0,1)):
            with self.assertRaises(ValueError): s.packets(v)

    def test_report(self):
        rows=json.loads((s.BASE/'sound.log').read_text())
        s.validate(rows)
        for mode,key,v in [('md','frames',1),('file','pointers',[123]),
                           ('repeat','lookup',[0,0,0]),('ports','lookupat',[2,17,26]),
                           ('md','lookup',[2,123,rows['md']['block_ms']]),
                           ('codec2','pointers',[47000,45000,81000])]:
            r=rows[mode]
            old=r[key]
            r[key]=v
            with self.assertRaises(ValueError): s.validate(rows)
            r[key]=old
        rows['md']['usb']['iso']=1
        with self.assertRaises(ValueError): s.validate(rows)

    @unittest.skipUnless(os.name=='posix' and shutil.which('cc'),'requires a POSIX C compiler')
    def test_relay(self):
        with tempfile.TemporaryDirectory() as folder:
            exe=Path(folder)/'relay'
            f=Path(folder)/'silence'
            subprocess.run(['cc','-Wall','-Wextra','-O2','-Werror',str(s.BASE/'sound-relay.c'),
                            '-o',str(exe)],check=True)
            clean=wave(768000)
            for buf,rc in ((clean,0),(wave(768000,44100),5),
                           (clean[:44]+b'\x01'+clean[45:],7),(clean[:120],4)):
                f.write_bytes(buf)
                run=subprocess.run([str(exe),str(f)],capture_output=True,timeout=5)
                self.assertEqual(run.returncode,rc)
                self.assertEqual(run.stdout,b'' if rc else clean[44:])


if __name__=='__main__':
    unittest.main()
