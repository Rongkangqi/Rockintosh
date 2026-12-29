// SPDX-License-Identifier: GPL-2.0-or-later
// Narrow, read-only continuation check for two public storage calls.
// The saved link is compared as-is only. No PC, register or memory values
// are emitted. Execution of a continuation does not mean success.
#include <qemu-plugin.h>
#include <inttypes.h>
#include <stdio.h>
#include <string.h>
#include <time.h>

QEMU_PLUGIN_EXPORT int qemu_plugin_version=QEMU_PLUGIN_VERSION;
struct point { uint64_t pc; const char *name; uint64_t count,first,last; };
#include "root_labels.h"
#define N(a) (sizeof(a)/sizeof((a)[0]))
static struct qemu_plugin_register *link_reg;
static struct qemu_plugin_scoreboard *score;
static struct point *pending;
static GByteArray *scratch;
static uint64_t base;
static unsigned calls,resumed,invalid;
static struct point *targets[2];

static uint64_t ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC,&t);
    return t.tv_sec*1000ULL+t.tv_nsec/1000000-base;
}

static void cpu_init(unsigned cpu,void *opaque) {
    if (cpu) return;
    GArray *list=qemu_plugin_get_registers();
    if (!list) return;
    for (guint i=0;i<list->len;i++) {
        qemu_plugin_reg_descriptor d=g_array_index(list,qemu_plugin_reg_descriptor,i);
        if (d.name && (!strcmp(d.name,"x30") || !strcmp(d.name,"lr"))) link_reg=d.handle;
    }
    g_array_free(list,TRUE);
}

static void call(unsigned int cpu,void *data) {
    struct point *p=data;
    if (cpu || pending || !link_reg || p->count++) { invalid++; return; }
    calls++;
    g_byte_array_set_size(scratch,0);
    if (!qemu_plugin_read_register(link_reg,scratch) || scratch->len!=8) { invalid++; return; }
    uint64_t link=0;
    memcpy(&link,scratch->data,8);
    memset(scratch->data,0,8);
    if (!link || link%4) { invalid++; return; }
    pending=p;
    qemu_plugin_u64_set(qemu_plugin_scoreboard_u64(score),cpu,link);
    fprintf(stderr,"A1FLOW call %s %" PRIu64 "\n",p->name,ms());
}

static void continuation(unsigned int cpu,void *opaque) {
    if (cpu || !pending) { invalid++; return; }
    qemu_plugin_u64_set(qemu_plugin_scoreboard_u64(score),cpu,0);
    resumed++;
    fprintf(stderr,"A1FLOW resume %s %" PRIu64 "\n",pending->name,ms());
    pending=NULL;
}

static void translate(struct qemu_plugin_tb *tb,void *opaque) {
    uint64_t pc=qemu_plugin_tb_vaddr(tb);
    size_t n=qemu_plugin_tb_n_insns(tb);
    // Install during every translation, including those before either call.
    if (pc) qemu_plugin_register_vcpu_tb_exec_cond_cb(tb,continuation,
            QEMU_PLUGIN_CB_NO_REGS,QEMU_PLUGIN_COND_EQ,qemu_plugin_scoreboard_u64(score),pc,NULL);
    for (size_t i=0;i<N(targets);i++) {
        uint64_t addr=targets[i]->pc;
        if (addr<pc || addr-pc>=4*n) continue;
        struct qemu_plugin_insn *insn=qemu_plugin_tb_get_insn(tb,(addr-pc)/4);
        if (qemu_plugin_insn_vaddr(insn)==addr)
            qemu_plugin_register_vcpu_insn_exec_cb(insn,call,QEMU_PLUGIN_CB_R_REGS,targets[i]);
    }
}

static void finish(void *opaque) {
    fprintf(stderr,"A1FLOW end %" PRIu64 " calls=%u resumed=%u invalid=%u pending=%u\n",
            ms(),calls,resumed,invalid,pending!=NULL);
    g_byte_array_unref(scratch);
    qemu_plugin_scoreboard_free(score);
}

QEMU_PLUGIN_EXPORT int qemu_plugin_install(qemu_plugin_id_t id,const qemu_info_t *info,
                                           int argc,char **argv) {
    if (argc || !info->system_emulation || strcmp(info->target_name,"aarch64") ||
        info->system.smp_vcpus!=1 || info->system.max_vcpus!=1) return 1;
    for (size_t i=0;i<N(points);i++) {
        if (!strcmp(points[i].name,"IOFindBSDRoot")) targets[0]=points+i;
        if (!strcmp(points[i].name,"vfs_init_io_attributes")) targets[1]=points+i;
    }
    if (!targets[0] || !targets[1]) return 1;
    base=ms();
    score=qemu_plugin_scoreboard_new(sizeof(uint64_t));
    scratch=g_byte_array_sized_new(8);
    fprintf(stderr,"A1FLOW begin %d\n",QEMU_PLUGIN_VERSION);
    qemu_plugin_register_vcpu_init_cb(id,cpu_init,NULL);
    qemu_plugin_register_vcpu_tb_trans_cb(id,translate,NULL);
    qemu_plugin_register_atexit_cb(id,finish,NULL);
    return 0;
}
