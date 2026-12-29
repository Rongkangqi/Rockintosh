// SPDX-License-Identifier: GPL-2.0-or-later
// Single CPU. Sample only exported, fixed-size bootstrap fields. No pointer
// following, argument inspection, guest writes or raw values in the log.
#include <qemu-plugin.h>
#include <inttypes.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
QEMU_PLUGIN_EXPORT int qemu_plugin_version=QEMU_PLUGIN_VERSION;
struct point { uint64_t pc; const char *name; uint64_t count,first,last; };
#include "root_labels.h"
#define N(a) (sizeof(a)/sizeof((a)[0]))
static GByteArray *value;
static uint64_t base,samples,failed,irq_samples,next_tick;
static unsigned state=~0u;
static int started;

static uint64_t ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC,&t);
    return t.tv_sec*1000ULL+t.tv_nsec/1000000-base;
}

static void sample(uint64_t now,const char *via,int irq) {
    unsigned current=0;
    _Static_assert(N(fields)==6,"field count");
    for (unsigned i=0;i<N(fields);i++) {
        size_t width=i<3?4:8;
        uint64_t temp=0;
        g_byte_array_set_size(value,0);
        if (!qemu_plugin_read_memory_vaddr(fields[i],value,width) || value->len!=width) {
            failed++;
            return;
        }
        memcpy(&temp,value->data,width);
        memset(value->data,0,width);
        if ((i==0 && temp!=16384) || (i==1 && temp!=14)) { failed++; return; }
        if (i==2 && temp!=UINT32_MAX) current|=1;
        if (i>=3 && temp!=0) current|=1u<<(i-2);
    }
    samples++;
    irq_samples+=irq;
    if (state!=current || now>=next_tick) {
        fprintf(stderr,"A1ROOT state %" PRIu64 " %s dev=%u block=%u root=%u kern=%u\n",
                now,via,current&1,(current>>1)&1,(current>>2)&1,(current>>3)&1);
        state=current;
        next_tick=now+5000;
    }
}

static void interrupt(unsigned int cpu,enum qemu_plugin_discon_type type,
                      uint64_t from,uint64_t to,void *unused) {
    if (!cpu && started) sample(ms(),"irq",1);
}

static void entry(unsigned int cpu,void *data) {
    if (cpu) return;
    struct point *p=data;
    uint64_t now=ms();
    if (!p->count++) p->first=now;
    p->last=now;
    if (!strcmp(p->name,"IOKitBSDInit") || !strcmp(p->name,"IOFindBSDRoot")) started=1;
    if (started && (p->count<=32 || !(p->count%64))) sample(now,p->name,0);
}

static void translate(struct qemu_plugin_tb *tb,void *unused) {
    size_t n=qemu_plugin_tb_n_insns(tb);
    uint64_t start=qemu_plugin_tb_vaddr(tb);
    if (!n || start>points[N(points)-1].pc || start+4*(n-1)<points[0].pc) return;
    size_t a=0,b=N(points);
    while (a<b) {
        size_t m=(a+b)/2;
        if (points[m].pc<start) a=m+1;
        else b=m;
    }
    for (;a<N(points) && points[a].pc-start<4*n;a++) {
        struct qemu_plugin_insn *insn=qemu_plugin_tb_get_insn(tb,(points[a].pc-start)/4);
        if (qemu_plugin_insn_vaddr(insn)==points[a].pc)
            qemu_plugin_register_vcpu_insn_exec_cb(insn,entry,QEMU_PLUGIN_CB_R_REGS,points+a);
    }
}

static void finish(void *unused) {
    for (size_t i=0;i<N(points);i++) {
        struct point *p=points+i;
        fprintf(stderr,"A1ROOT api %s %" PRIu64 " %" PRIu64 " %" PRIu64 "\n",
                p->name,p->count,p->first,p->last);
    }
    fprintf(stderr,"A1ROOT end %" PRIu64 " samples=%" PRIu64 " irq=%" PRIu64 " failed=%" PRIu64 "\n",
            ms(),samples,irq_samples,failed);
    g_byte_array_unref(value);
}

QEMU_PLUGIN_EXPORT int qemu_plugin_install(qemu_plugin_id_t id,const qemu_info_t *info,
                                           int argc,char **argv) {
    if (argc || !info->system_emulation || strcmp(info->target_name,"aarch64") ||
        info->system.smp_vcpus!=1 || info->system.max_vcpus!=1) return 1;
    value=g_byte_array_sized_new(8);
    base=ms();
    fprintf(stderr,"A1ROOT begin %zu %zu %d\n",N(fields),N(points),QEMU_PLUGIN_VERSION);
    qemu_plugin_register_vcpu_tb_trans_cb(id,translate,NULL);
    qemu_plugin_register_vcpu_discon_cb(id,QEMU_PLUGIN_DISCON_INTERRUPT,interrupt,NULL);
    qemu_plugin_register_atexit_cb(id,finish,NULL);
    return 0;
}
