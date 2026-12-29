// SPDX-License-Identifier: GPL-2.0-or-later
// Read-only TCG observer for the pinned, one-CPU A1 boot experiment.
#include <qemu-plugin.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

QEMU_PLUGIN_EXPORT int qemu_plugin_version = QEMU_PLUGIN_VERSION;
struct entry { uint64_t address; const char *label; unsigned int labelled; };
#include "boot_labels.h"

static struct qemu_plugin_register *arg;
static GByteArray *scratch;
static uint64_t start;
static unsigned int records;
#define NEL(x) (sizeof(x)/sizeof((x)[0]))

static uint64_t ms(void) {
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC,&now);
    return now.tv_sec*1000ULL + now.tv_nsec/1000000;
}

static const struct entry *find(uint64_t value, const struct entry *list, size_t n) {
    size_t lo=0, hi=n;
    while (lo<hi) {
        size_t mid=lo+(hi-lo)/2;
        if (list[mid].address==value) return list+mid;
        if (list[mid].address<value) lo=mid+1;
        else hi=mid;
    }
    return NULL;
}

#ifdef A1_PAIR
#include "startup_pair.h"
#endif
static void cpu_ready(unsigned int cpu, void *data) {
    if (cpu) return;
    GArray *regs=qemu_plugin_get_registers();
    for (guint i=0;i<regs->len;i++) {
        qemu_plugin_reg_descriptor desc=g_array_index(regs,qemu_plugin_reg_descriptor,i);
#ifdef A1_PAIR
        accept_register(desc);
#endif
        if (desc.name && !strcmp(desc.name,"x0")) arg=desc.handle;
    }
    g_array_free(regs,TRUE);
    scratch=g_byte_array_sized_new(8);
    fprintf(stderr,"A1API init api=%d x0=%d points=%zu\n",QEMU_PLUGIN_VERSION,arg!=NULL,NEL(calls));
}

static void hit(unsigned int index, void *data) {
    const struct entry *entry=data;
    if (index || records>=4096) return;
    const char *label="-";
    if (entry->labelled && arg && scratch) {
        g_byte_array_set_size(scratch,0);
        if (qemu_plugin_read_register(arg,scratch) && scratch->len==8) {
            uint64_t va;
            memcpy(&va,scratch->data,8);
            const struct entry *found=find(va,literals,NEL(literals));
            if (found) label=found->label;
        }
    }
    records++;
    fprintf(stderr,"A1API %llu %s %s\n",(unsigned long long)(ms()-start),entry->label,label);
#ifdef A1_PAIR
    correlate(entry->label,label);
#endif
}

static void translated(struct qemu_plugin_tb *tb, void *data) {
    uint64_t pc=qemu_plugin_tb_vaddr(tb);
    const struct entry *point=find(pc,calls,NEL(calls));
#ifdef A1_PAIR
    track_return(tb,pc);
    if (point && (!strcmp(point->label,"wait_match") || !strcmp(point->label,"wait_service"))) {
        qemu_plugin_register_vcpu_tb_exec_cb(tb,hit,QEMU_PLUGIN_CB_R_REGS,(void *)point);
        return;
    }
#endif
    if (point)
        qemu_plugin_register_vcpu_tb_exec_cb(tb,hit,
            point->labelled?QEMU_PLUGIN_CB_R_REGS:QEMU_PLUGIN_CB_NO_REGS,(void *)point);
}

static void finished(void *data) {
    fprintf(stderr,"A1API done records=%u\n",records);
    if (scratch) g_byte_array_unref(scratch);
}

QEMU_PLUGIN_EXPORT int qemu_plugin_install(qemu_plugin_id_t id,const qemu_info_t *info,
                                           int argc, char **argv) {
    if (argc || !info->system_emulation || strcmp(info->target_name,"aarch64") ||
        info->system.smp_vcpus!=1 || info->system.max_vcpus!=1) return 1;
    start=ms();
    qemu_plugin_register_vcpu_init_cb(id,cpu_ready,NULL);
    qemu_plugin_register_vcpu_tb_trans_cb(id,translated,NULL);
    qemu_plugin_register_atexit_cb(id,finished,NULL);
    return 0;
}
