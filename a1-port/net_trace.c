// SPDX-License-Identifier: GPL-2.0-or-later
// Count executions of public interface entries. No guest memory, registers or packet data.
#include <qemu-plugin.h>
#include <inttypes.h>
#include <stdio.h>
#include <string.h>
#include <time.h>

QEMU_PLUGIN_EXPORT int qemu_plugin_version = QEMU_PLUGIN_VERSION;
struct site { uint64_t pc; const char *name; uint64_t total,first,last; };
static struct site list[] = {
#include "net_labels.h"
};
#define COUNT (sizeof(list)/sizeof(list[0]))
static uint64_t base;

static uint64_t now(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC,&ts);
    return ts.tv_sec*1000ULL+ts.tv_nsec/1000000;
}

static void entry(unsigned int cpu,void *data) {
    struct site *s=data;
    if (cpu) return;
    s->last=now()-base;
    if (!s->total++) s->first=s->last;
    if (s->total<=12)
        fprintf(stderr,"A1NET hit %s %" PRIu64 " %" PRIu64 "\n",s->name,s->total,s->last);
}

static void scan(struct qemu_plugin_tb *tb, void *data) {
    size_t count=qemu_plugin_tb_n_insns(tb);
    uint64_t start=qemu_plugin_tb_vaddr(tb);
    if (!count || start>list[COUNT-1].pc || start+4*(count-1)<list[0].pc) return;
    size_t lo=0,hi=COUNT;
    while (lo<hi) {
        size_t mid=(lo+hi)/2;
        if (list[mid].pc<start) lo=mid+1;
        else hi=mid;
    }
    for (;lo<COUNT && list[lo].pc-start<4*count;lo++) {
        size_t i=(list[lo].pc-start)/4;
        struct qemu_plugin_insn *insn=qemu_plugin_tb_get_insn(tb,i);
        if (qemu_plugin_insn_vaddr(insn)==list[lo].pc)
            qemu_plugin_register_vcpu_insn_exec_cb(insn,entry,QEMU_PLUGIN_CB_NO_REGS,list+lo);
    }
}

static void end_trace(void *data) {
    for (size_t i=0;i<COUNT;i++) {
        struct site *s=list+i;
        fprintf(stderr,"A1NET count %s %" PRIu64 " %" PRIu64 " %" PRIu64 "\n",
                s->name,s->total,s->first,s->last);
    }
    fprintf(stderr,"A1NET done %" PRIu64 "\n",now()-base);
}

QEMU_PLUGIN_EXPORT int qemu_plugin_install(qemu_plugin_id_t id,const qemu_info_t *info,
                                           int argc,char **argv) {
    if (argc || !info->system_emulation || strcmp(info->target_name,"aarch64") ||
        info->system.smp_vcpus!=1 || info->system.max_vcpus!=1) return 1;
    base=now();
    fprintf(stderr,"A1NET begin %zu %d\n",COUNT,QEMU_PLUGIN_VERSION);
    qemu_plugin_register_vcpu_tb_trans_cb(id,scan,NULL);
    qemu_plugin_register_atexit_cb(id,end_trace,NULL);
    return 0;
}
