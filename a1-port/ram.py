"""Generate U-Boot RAM-load commands only, and decode a 24-word probe dump."""
import argparse
import pathlib
import re
import struct
import zlib

BASE = 0x50000000
REGS = ("CurrentEL MIDR MPIDR CNTFRQ MMFR0 ISAR0 PFR0 CTR "
        "SCTLR_EL2 HCR_EL2 TCR_EL2 VBAR_EL2").split()

def chunks(data, addr):
    if not 0 < len(data) <= 0x20000 or addr % 0x1000 or not BASE <= addr < BASE + 0x1000000:
        raise ValueError("use a checked, fresh page in the A1 scratch range")
    padded = data + bytes(-len(data) % 4)
    writes = [f"mw.l {addr:08x} 0 {len(padded)//4:x}"]
    writes.extend(f"mw.l {addr + i:08x} {int.from_bytes(padded[i:i+4], 'little'):08x}"
                  for i in range(0, len(padded), 4) if any(padded[i:i+4]))
    for i in range(0, len(writes), 3):
        yield ';'.join(writes[i:i+3])

def read_words(log, addr, n):
    result = []
    for line in log.splitlines():
        if not line.lower().startswith(f"{addr+4*len(result):08x}:"):
            continue
        for w in line[9:].split()[:min(4,n-len(result))]:
            if not re.fullmatch('[a-fA-F0-9]{8}', w):
                raise ValueError('invalid word')
            result.append(int(w,16))
    if len(result) != n:
        raise ValueError("incomplete md.l result")
    return struct.pack(f'<{n}I', *result)

def decode(log, addr):
    values = dict(zip(REGS,struct.unpack('<12Q',read_words(log,addr+0x200,24))))
    for name,value in values.items():
        print(f"{name:10} = 0x{value:016x}")
    print("EL",values['CurrentEL']>>2, "TGran16",values['MMFR0']>>20 & 15,
          "Atomic",values['ISAR0']>>20 & 15, "timer Hz",values['CNTFRQ'])
    return values

if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('path',type=pathlib.Path)
    p.add_argument('--address',type=lambda x:int(x,0),default=BASE)
    p.add_argument('--decode',action='store_true')
    args=p.parse_args()
    if args.decode:
        decode(args.path.read_text(encoding='utf8'),args.address)
    else:
        buf=args.path.read_bytes()
        print(*chunks(buf,args.address),sep='\n')
        print(f"crc32 {args.address:x} {len(buf):x}")
        print(f"Expected CRC32 = {zlib.crc32(buf):08x}")
