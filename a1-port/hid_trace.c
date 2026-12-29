// SPDX-License-Identifier: GPL-2.0-or-later
// Count selected public HID functions during synthetic input only.
// No guest memory, register, event contents or host input device access.
#include <stdint.h>
#include <string.h>
#include <stdio.h>
#include <time.h>
#include <qemu-plugin.h>

QEMU_PLUGIN_EXPORT int qemu_plugin_version = QEMU_PLUGIN_VERSION;
struct api { uint64_t entry; const char *label; };
static const struct api functions[] = {
#include "hid_labels.h"
};
#define COUNT (sizeof functions/sizeof *functions)
static uint64_t start;
#ifdef A1_QUAD
enum { VCPUS=4 };
static unsigned int totals[VCPUS];
#else
enum { VCPUS=1 };
static unsigned int total;
#endif

static uint64_t ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec*1000ULL + t.tv_nsec/1000000;
}
static void hit(unsigned int cpu, void *opaque) {
#ifdef A1_QUAD
    // One writer per vCPU. Only aggregate after the vCPUs have stopped.
    if (cpu>=VCPUS || totals[cpu]>=65536) return;
    ++totals[cpu];
#else
    if (cpu || total>=65536) return;
#endif
    fprintf(stderr, "A1HID %llu %s\n", (unsigned long long)(ms()-start), (const char *)opaque);
#ifndef A1_QUAD
    total++;
#endif
}
static void translated(struct qemu_plugin_tb *tb, void *opaque) {
    uint64_t pc = qemu_plugin_tb_vaddr(tb);
    if (pc + 4096 < functions[0].entry || pc > functions[COUNT-1].entry) return;
    for (size_t i=0; i<qemu_plugin_tb_n_insns(tb); ++i) {
        struct qemu_plugin_insn *insn = qemu_plugin_tb_get_insn(tb,i);
        uint64_t addr = qemu_plugin_insn_vaddr(insn);
        size_t lo=0, hi=COUNT;
        while (lo<hi) {
            size_t mid=lo+(hi-lo)/2;
            if (functions[mid].entry < addr) lo=mid+1;
            else hi=mid;
        }
        if (lo<COUNT && functions[lo].entry==addr)
            qemu_plugin_register_vcpu_insn_exec_cb(insn,hit,QEMU_PLUGIN_CB_NO_REGS,
                                                    (void *)functions[lo].label);
    }
}
static void finish(void *opaque) {
#ifdef A1_QUAD
    unsigned total=0;
    for (unsigned i=0;i<VCPUS;i++) total+=totals[i];
#endif
    fprintf(stderr,"A1HID done count=%u\n",total);
}
QEMU_PLUGIN_EXPORT int qemu_plugin_install(qemu_plugin_id_t id,const qemu_info_t *info,
                                           int argc, char **argv) {
    if (argc || !info->system_emulation || strcmp(info->target_name,"aarch64") ||
        info->system.smp_vcpus!=VCPUS || info->system.max_vcpus!=VCPUS) return 1;
    start=ms();
    fprintf(stderr,"A1HID init api=%d points=%zu\n",QEMU_PLUGIN_VERSION,COUNT);
    qemu_plugin_register_vcpu_tb_trans_cb(id,translated,NULL);
    qemu_plugin_register_atexit_cb(id,finish,NULL);
    return 0;
}
