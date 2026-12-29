"""Check the terminal A1 EL2 translation sweep against the unmodified boot trace."""
import argparse
import hashlib
from pathlib import Path
import re
import struct
import zlib

from handoff import check
import ram

BASE=Path(__file__).resolve().parent
IMAGE='dc742c6d1ed456a1f156935e5ba6200fa872782e8c2e9f4354c09f73b3d5d0f1'
START='=> crc32 50c00000 3f7e\n'
GO='=> go 50c00000\n'
WALK=0x50c18300
BOOT=0x50c18100
TICK=24_000_000
GIC={0x2a701100:0xbfff,0x2a701200:0,0x2a701300:0,0x2a702018:1023}
LO=0x62000000
HI=0xfffffe0006000000
COUNT=31
BLOCK=32<<20
STEP=4096


def table_crc():
    # Derive table indices from VAs, independently of the offsets in walk.c.
    tables=bytearray(4*16384)
    for i,base in enumerate((LO,HI)):
        offset=16384*(2+i)
        struct.pack_into('<Q',tables,16384*i+8*((base>>36)&2047),0x638a8000+offset+3)
        for n in range(COUNT):
            idx=((base+BLOCK*n)>>25)&2047
            struct.pack_into('<Q',tables,offset+idx*8,(LO+BLOCK*n)|0x40000000000601)
    return zlib.crc32(tables)


def expected_pages(ref):
    loaded={int(s,16) for s in re.findall(r'^@A1P ([0-9a-f]{16})$',ref,re.M)}
    check(len(loaded)==31,'page count')
    tables=set(range(0x638a8000,0x638b8000,STEP))
    text={x for x in loaded if 0x63f98000<=x<0x66868000}
    missing=set(range(0x63004000,0x67de8000,STEP))-loaded
    check(tables<=loaded and len(text)==4,'protected pages')
    total=COUNT*BLOCK//STEP
    gap=(0x62f04000-LO)//STEP
    read=total-gap-len(missing)
    write=read-len(tables|text)
    return total,read,write,len(tables),len(text),len(missing),gap,2


def dump(addr,data):
    result=f'=> md.l {addr:x} {len(data)//4:x}\n'
    for offset in range(0,len(data),16):
        chunk=data[offset:offset+16]
        words=' '.join(f'{n:08x}' for n in struct.unpack('<'+'I'*(len(chunk)//4),chunk))
        chars=''.join(chr(v) if 32<=v<127 else '.' for v in chunk)
        result+=f'{addr+offset:08x}: {words:35s}    {chars}\n'
    return result


def validate(text):
    original=(BASE/'xnu.log').read_text(encoding='ascii').split(GO)[1]
    stop=original.split('=> md.l',1)[0]
    check('rc = 0x77\n' in stop and stop.count('SYS ')==6,'original stop')
    boot=ram.read_words(original,BOOT,32)
    counters=expected_pages(stop)
    prefix=('crc32 for 50c00000 ... 50c03f7d ==> ca9da191\n'
            '=> crc32 50010000 40\ncrc32 for 50010000 ... 5001003f ==> 0a2c3dd2\n'
            '=> go 50010000\n## Starting application at 0x50010000 ...\n'
            '## Application terminated, rc = 0x0\n'+GO+stop)
    suffix=('=> crc32 638a8000 10000\n'
            f'crc32 for 638a8000 ... 638b7fff ==> {table_crc():08x}\n')
    suffix+=''.join(dump(a,struct.pack('<I',v)) for a,v in GIC.items())+dump(BOOT,boot)
    trials=text.split(START)
    check(len(trials)==4 and not trials[0],'trial count')
    ticks=[]
    for trial in trials[1:]:
        data=ram.read_words(trial,WALK,64)
        w=struct.unpack('<32Q',data)
        check(w[0:2]==(0x4131574b,5) and 0<w[2]<TICK*90 and not w[3],'sweep status')
        check(w[4:8]==(8192,62,0x800326511a511,0x32a5112511),'guest tables or TCR')
        check(w[8:12]==(0x54001000,0x54005000,0x30d00801,0xc60c603b),'shadow state')
        check(w[12:28:2]==w[13:28:2]==counters,'page or fault counts')
        check(not any(w[28:]),'unexpected first error')
        check(trial==prefix+dump(WALK,data)+suffix,'console, GIC or kernel state')
        ticks.append(w[2])
    check(len(set(ticks))==3,'repeated transcript')
    return ticks


def collect(raw):
    # Exclude console traffic, identifiers and everything after the last dump.
    pattern=re.compile(r'^'+re.escape(START)+r'(?=crc32 for [^\n]+\n=> crc32 50010000 )'
                       r'.*?^50c18170: [^\n]+\n',re.M|re.S)
    selected=''.join(pattern.findall(raw))
    validate(selected)
    return selected


def verify(build=None):
    times=validate((BASE/'walk.log').read_text(encoding='ascii'))
    if build:
        blob=(build/'walk.bin').read_bytes()
        check(len(blob)==0x3f7e and zlib.crc32(blob)==0xca9da191 and
              hashlib.sha256(blob).hexdigest()==IMAGE,'walk monitor')
    print('A1 EL2 after first HVC, 507904 translations per sweep, no resume, ms',
          *(round(t*1000/TICK,3) for t in times))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--collect',type=Path)
    p.add_argument('--build',type=Path)
    args=p.parse_args()
    if args.collect:
        print(collect(args.collect.read_text(encoding='utf8',errors='replace')),end='')
    else:
        verify(args.build)
