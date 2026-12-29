// SPDX-License-Identifier: GPL-2.0-or-later
// Read-only QEMU TCG counters for CPU startup. No register or memory callbacks.
#include <qemu-plugin.h>
#include <inttypes.h>
#include <stdio.h>
#include <string.h>
#include <time.h>

QEMU_PLUGIN_EXPORT int qemu_plugin_version=QEMU_PLUGIN_VERSION;
#define N(a) (sizeof(a)/sizeof((a)[0]))
static const struct marker {uint64_t pc; const char *name;} calls[] = {
#include "core_labels.h"
};
enum event {
    LOW, HIGH, SCTLR, TTBR1, VBAR, DAIF, VCTL, PCTL, VCVAL, PCVAL, WFE, WFI,
    SEV, IDLE, RESUME, APIS
};
static const char *const names[] = {
    "low", "high", "sctlr", "ttbr1", "vbar", "unmask", "vctl", "pctl",
    "vcval", "pcval", "wfe", "wfi", "sev", "idle", "resume"
};
_Static_assert(N(names)==APIS,"event table");
struct counter { uint64_t count, first, last; };
// A vCPU is the only writer to its row. Read the rows on QEMU exit.
static struct counter stats[4][APIS+N(calls)];
static unsigned cpus;
static uint64_t origin;

static uint64_t millis(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC,&t);
    return t.tv_sec*1000ULL+t.tv_nsec/1000000;
}
static void mark(unsigned cpu,void *arg) {
    struct counter *s=&stats[cpu][(uintptr_t)arg];
    s->count++;
    // For very frequent events, last is a lower bound on the last timestamp.
    if (s->count<=64 || !(s->count&1023)) {
        s->last=millis()-origin;
        if (s->count==1) s->first=s->last;
    }
}
static void first_tb(unsigned cpu,void *arg) {
    struct counter *s=&stats[cpu][(uintptr_t)arg];
    if (!s->count++) s->first=s->last=millis()-origin;
}
static int event_for(uint32_t w) {
    switch (w&~31u) {
    case 0xd5181000: return SCTLR;
    case 0xd5182020: return TTBR1;
    case 0xd518c000: return VBAR;
    case 0xd51be320: return VCTL;
    case 0xd51be220: return PCTL;
    case 0xd51be340: return VCVAL;
    case 0xd51be240: return PCVAL;
    }
    if ((w&0xfffff0ff)==0xd50340ff && (w&0x300)) return DAIF;
    switch (w) {
    case 0xd503205f: return WFE;
    case 0xd503207f: return WFI;
    case 0xd503209f: return SEV;
    }
    return -1;
}
static void translate(struct qemu_plugin_tb *tb,void *unused) {
    uint64_t pc=qemu_plugin_tb_vaddr(tb);
    size_t count=qemu_plugin_tb_n_insns(tb);
    if (!count) return;
    bool hi=pc>=UINT64_C(0xfffffe0000000000);
    if (!hi && (pc<0x62f04000 || pc>=0xa2f04000)) return;
    qemu_plugin_register_vcpu_tb_exec_cb(tb,first_tb,QEMU_PLUGIN_CB_NO_REGS,
                                        (void*)(uintptr_t)(hi ? HIGH : LOW));
    size_t lo=0,end=N(calls);
    while (lo<end) {
        size_t mid=(lo+end)/2;
        if (calls[mid].pc<pc) lo=mid+1; else end=mid;
    }
    for (size_t i=0;i<count;i++) {
        struct qemu_plugin_insn *in=qemu_plugin_tb_get_insn(tb,i);
        uint64_t va=qemu_plugin_insn_vaddr(in);
        while (lo<N(calls) && calls[lo].pc<va) lo++;
        if (lo<N(calls) && calls[lo].pc==va)
            qemu_plugin_register_vcpu_insn_exec_cb(in,mark,QEMU_PLUGIN_CB_NO_REGS,
                                                   (void*)(uintptr_t)(APIS+lo));
        uint32_t word;
        if (qemu_plugin_insn_data(in,&word,sizeof word)==4) {
            int event=event_for(word);
            if (event>=0)
                qemu_plugin_register_vcpu_insn_exec_cb(in,mark,QEMU_PLUGIN_CB_NO_REGS,
                                                       (void*)(uintptr_t)event);
        }
    }
}
static void finish(void *unused) {
    for (unsigned cpu=0;cpu<cpus;cpu++) {
        for (size_t i=0;i<N(stats[0]);i++) {
            struct counter *s=stats[cpu]+i;
            const char *label=i<APIS?names[i]:calls[i-APIS].name;
            fprintf(stderr,"A1CORE %u %s %" PRIu64 " %" PRIu64 " %" PRIu64 "\n",
                    cpu,label,s->count,s->first,s->last);
        }
    }
    fprintf(stderr,"A1CORE end %u %zu %" PRIu64 "\n",cpus,N(stats[0]),millis()-origin);
}
QEMU_PLUGIN_EXPORT int qemu_plugin_install(qemu_plugin_id_t id,const qemu_info_t *info,
                                           int argc,char **argv) {
    if (argc || !info->system_emulation || strcmp(info->target_name,"aarch64") ||
        info->system.smp_vcpus<1 || info->system.smp_vcpus>4 ||
        info->system.max_vcpus!=info->system.smp_vcpus) return 1;
    cpus=info->system.smp_vcpus;
    origin=millis();
    qemu_plugin_register_vcpu_idle_cb(id,mark,(void*)(uintptr_t)IDLE);
    qemu_plugin_register_vcpu_resume_cb(id,mark,(void*)(uintptr_t)RESUME);
    qemu_plugin_register_vcpu_tb_trans_cb(id,translate,NULL);
    qemu_plugin_register_atexit_cb(id,finish,NULL);
    return 0;
}
