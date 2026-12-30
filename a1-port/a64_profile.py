"""Build-time AArch64-only configuration for a private QEMU 11.1.4 TCG tree."""
# SPDX-License-Identifier: GPL-2.0-or-later
from pathlib import Path
from hashlib import sha256
import sys


def profile(src):
    cpu = src/'target/arm/tcg/cpu64.c'
    regs = src/'target/arm/helper.c'
    sources = [(cpu,'f0239b3db990c5caf45a8a4e097cbff9eec52be4e231cfd7486385590ab4df3b'),
               (regs,'314542e712669a63ee1db3a40dce93f1782530deeb05959073bba44b48221af2')]
    for path,expected in sources:
        if not path.is_file() or path.is_symlink() or sha256(path.read_bytes()).hexdigest()!=expected:
            raise ValueError('unexpected input '+path.name)
    core = cpu.read_bytes()
    control = regs.read_bytes()
    old = b'    /* Replicate the same data to the 32-bit id registers.  */\n    aa32_max_features(cpu);'
    new = b'''    /* Dedicated TCG max profile, no AArch32 execution at any EL. */
    FIELD_DP64_IDREG(isar, ID_AA64PFR0, EL0, 1);
    FIELD_DP64_IDREG(isar, ID_AA64PFR0, EL1, 1);
    FIELD_DP64_IDREG(isar, ID_AA64PFR0, EL2, 1);
    FIELD_DP64_IDREG(isar, ID_AA64PFR0, EL3, 1);
    cpu->reset_sctlr = (cpu->reset_sctlr & ~SCTLR_CP15BEN) | SCTLR_ITD;'''
    hook = b'    if (ri->state == ARM_CP_STATE_AA64) {\n        if (!cpu_isar_feature(aa64_mte, cpu)) {'
    model = b'''    if (ri->state == ARM_CP_STATE_AA64) {
        /* No AArch32 barrier aliases or IT blocks on this 64-bit-only CPU.
         * EL1 only. Retain the full 64-bit value of every unrelated field. */
        if (ri->opc1 == 0 && !cpu_isar_feature(aa64_aa32, cpu)) {
            value = (value & ~(uint64_t)SCTLR_CP15BEN) | SCTLR_ITD;
        }
        if (!cpu_isar_feature(aa64_mte, cpu)) {'''
    if core.count(old)!=1 or control.count(hook)!=1:
        raise ValueError('changed source layout')
    cpu.write_bytes(core.replace(old,new))
    regs.write_bytes(control.replace(hook,model))


if __name__=='__main__':
    profile(Path(sys.argv[1]))
