"""Build a private label table of public CPU and scheduler interfaces."""
import argparse
from hashlib import sha256
from pathlib import Path

from root_points import select

CALLS = (
    'ml_processor_register','processor_start',
    'PE_cpu_start','PE_cpu_machine_init',
    'ml_cpu_init_completed','ml_cpu_signal','PE_cpu_signal',
    'ml_set_interrupts_enabled','ml_get_interrupts_enabled','ml_at_interrupt_context',
    'clock_get_uptime','thread_block','thread_wakeup_prim','kernel_thread_start',
    'IOKitBSDInit','IOFindBSDRoot','vfs_init_io_attributes',
)


def generate(raw):
    found = select(raw, {}, CALLS)
    ordered = sorted(CALLS, key=lambda name: found['_'+name])
    return ''.join(f'    {{0x{found["_"+name]:x}ULL, "{name}"}},\n'
                   for name in ordered).encode('ascii')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('kernel', type=Path)
    p.add_argument('out', type=Path)
    a = p.parse_args()
    header = generate(a.kernel.read_bytes())
    a.out.write_bytes(header)
    print(sha256(header).hexdigest(), len(CALLS))
