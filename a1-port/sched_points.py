"""Resolve only public filesystem and scheduler entry points for local comparison."""
from hashlib import sha256
from pathlib import Path
import argparse
import struct

from handoff import check
from root_points import select

# The control image provides fixed 16-byte slots in this order.
NAMES=(
    'IOFindBSDRoot','vfs_init_io_attributes','thread_block','thread_block_parameter',
    'vfs_getattr','vfs_update_vfsstat','vnode_ref','vnode_put','vnode_get','vfs_unbusy',
    'vfs_statfs','vfs_rootvnode','vnode_lookup','vnode_open','vfs_busy','vfs_get_statfs64',
    'IOBSDMountChange','vnode_getattr','vnode_mount','vfs_setioattr','vfs_devvp',
    'vfs_isrdonly','vfs_fsprivate','vfs_context_kernel','vfs_flags','spec_ioctl',
    'assert_wait','assert_wait_deadline','assert_wait_deadline_with_leeway',
    'assert_wait_timeout','assert_wait_timeout_with_leeway','semaphore_wait',
    'semaphore_wait_deadline','semaphore_timedwait','lck_mtx_sleep','lck_mtx_sleep_deadline',
    'lck_rw_sleep','lck_rw_sleep_deadline','IOLockSleep','IOLockSleepDeadline',
    'IORecursiveLockSleep','IORecursiveLockSleepDeadline','IOSleep','IOSleepWithLeeway',
    'msleep','msleep0','msleep1','tsleep','sleep','thread_set_pending_block_hint',
    'waitQuiet','waitQuietTime','waitMatchIdle','waitForService','waitForMatchingService',
    'sleepGate','sleepGateTime','commandSleep','commandSleepTime',
    'IOLockWakeup','thread_wakeup_prim','thread_wakeup_thread','wakeup','wakeup_one',
)
METHODS={
    'waitQuiet':'_ZN9IOService9waitQuietEy',
    'waitQuietTime':'_ZN9IOService9waitQuietEP13mach_timespec',
    'waitMatchIdle':'_ZN9IOService13waitMatchIdleEj',
    'waitForService':'_ZN9IOService14waitForServiceEP12OSDictionaryP13mach_timespec',
    'waitForMatchingService':'_ZN9IOService22waitForMatchingServiceEP12OSDictionaryy',
    'sleepGate':'_ZN10IOWorkLoop9sleepGateEPvj',
    'sleepGateTime':'_ZN10IOWorkLoop9sleepGateEPvyj',
    'commandSleep':'_ZN13IOCommandGate12commandSleepEPvj',
    'commandSleepTime':'_ZN13IOCommandGate12commandSleepEPvyj',
}


def generate(kc):
    syms=[METHODS.get(k,k) for k in NAMES]
    check(len(NAMES)==64 and len(set(syms))==len(syms),'symbol set')
    found=select(kc,{},syms)
    return b''.join(struct.pack('<Q',found['_'+v]) for v in syms)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('kernel',type=Path)
    p.add_argument('output',type=Path)
    a=p.parse_args()
    data=generate(a.kernel.read_bytes())
    with a.output.open('xb') as f:
        f.write(data)
    print(len(NAMES),sha256(data).hexdigest())
