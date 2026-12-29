// SPDX-License-Identifier: GPL-2.0-or-later
// API 7, one CPU. Compare an opaque current-thread tag for equality only.
// The event token is compared only at public wait/wakeup interfaces.
// Never dereference a guest pointer or emit register data.
#include <qemu-plugin.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

QEMU_PLUGIN_EXPORT int qemu_plugin_version=QEMU_PLUGIN_VERSION;
enum { SEARCH, ATTR, GET=8, ASSERT=26, MUTEX=34, SLEEP=38, WAKE=59, N=64, LIMIT=128 };
struct point {
    uint64_t pc;
    unsigned id;
    uint64_t inside,after,other,first,last;
};
static struct point table[N];
static struct qemu_plugin_register *tp_reg,*link_reg,*x0,*x1,*x2;
static struct qemu_plugin_scoreboard *next,*vnode;
static GByteArray *buf;
static uint64_t zero,search_tag,owner,events,irq_own,irq_else,last_own,fail;
static unsigned phase,io_matches,resumed,alternate,ctrl,search_count,attr_count;
static unsigned waiting=N;
static unsigned get_pending,gets,matching_mutex,matching_assert,matching_wake,all_wakes;
static uint64_t token;
static uint64_t stamp(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC,&t);
    return t.tv_sec*1000ULL+t.tv_nsec/1000000-zero;
}
static void cpu_init(unsigned cpu,void *opaque) {
    GArray *list=qemu_plugin_get_registers();
    if (!list || cpu) return;
    for (guint i=0;i<list->len;i++) {
        qemu_plugin_reg_descriptor d=g_array_index(list,qemu_plugin_reg_descriptor,i);
        if (!d.name) continue;
        if (!g_ascii_strcasecmp(d.name,"tpidr_el1")) tp_reg=d.handle;
        if (!strcmp(d.name,"x30") || !strcmp(d.name,"lr")) link_reg=d.handle;
        if (!strcmp(d.name,"x0")) x0=d.handle;
        if (!strcmp(d.name,"x1")) x1=d.handle;
        if (!strcmp(d.name,"x2")) x2=d.handle;
    }
    g_array_free(list,TRUE);
    fprintf(stderr,"A1SCHED registers tp=%d lr=%d args=%d\n",!!tp_reg,!!link_reg,x0 && x1 && x2);
}
static uint64_t read_reg(struct qemu_plugin_register *r) {
    uint64_t value=0;
    g_byte_array_set_size(buf,0);
    if (r && qemu_plugin_read_register(r,buf) && buf->len==8)
        memcpy(&value,buf->data,8);
    if (buf->len) memset(buf->data,0,buf->len);
    if (!value) fail++;
    return value;
}
#ifdef A1_ORIGIN
#include "origin.h"
#endif
#ifdef A1_WAIT
#include "wait_trace.h"
#endif
static void event(const char *kind,unsigned id,uint64_t now) {
    if (++events<=LIMIT)
        fprintf(stderr,"A1SCHED e %" PRIu64 " %u %s %u\n",now,phase,kind,id);
}
static void arm(unsigned id) {
    if (waiting!=N) { fail++; return; }
    uint64_t link=read_reg(link_reg);
    if (!link || (link&3)) { fail++; return; }
    waiting=id;
    qemu_plugin_u64_set(qemu_plugin_scoreboard_u64(next),0,link);
}
static void entry(unsigned cpu,void *opaque) {
    struct point *p=opaque;
    unsigned id=p->id;
    if (cpu || !tp_reg || !link_reg || !x0 || !x1 || !x2) return;
#ifdef A1_WAIT
    wait_note(id);
#endif
    if (id==SEARCH) {
        search_tag=read_reg(tp_reg);
        search_count++;
        event("find",id,stamp());
        return;
    }
    if (id==ATTR) {
        if (attr_count++) { fail++; return; }
        owner=read_reg(tp_reg);
        io_matches=owner && owner==search_tag;
        phase=1;
        event("attr",id,stamp());
        arm(id);
        return;
    }
    if (!phase) return;
#ifdef A1_ORIGIN
    if (phase==2 && id>=WAKE && waiting==SLEEP)
        origin_other(id);
#endif
    if (waiting==SLEEP && id>=WAKE) {
        all_wakes++;
        if (read_reg(id==WAKE?x1:x0)==token) {
            matching_wake++;
            event("wake",id,stamp());
        }
    }
    if (read_reg(tp_reg)!=owner) { p->other++; return; }
    uint64_t t=stamp();
    if (!p->inside && !p->after) p->first=t;
    p->last=t;
    if (phase==1) p->inside++;
    else p->after++;
    event("call",id,t);
    if (phase!=2) return;
#ifdef A1_ORIGIN
    origin_call(id,t);
#endif
    if (id==GET) {
        uint64_t link=read_reg(link_reg);
        if (get_pending || !link || (link&3)) { fail++; return; }
        get_pending=1;
        qemu_plugin_u64_set(qemu_plugin_scoreboard_u64(vnode),0,link);
    }
    if (id==SLEEP) {
        arm(id);
        token=read_reg(x1);
    }
    if (waiting==SLEEP && id==MUTEX && read_reg(x2)==token) matching_mutex++;
    if (waiting==SLEEP && id==ASSERT && read_reg(x0)==token) matching_assert++;
}
static void continuation(unsigned cpu,void *opaque) {
    if (opaque==vnode) {
        if (cpu || !get_pending) { fail++; return; }
        if (read_reg(tp_reg)!=owner) { alternate++; return; }
        qemu_plugin_u64_set(qemu_plugin_scoreboard_u64(vnode),0,0);
        get_pending=0;
        gets++;
        event("return",GET,stamp());
        return;
    }
    if (cpu || waiting==N) { fail++; return; }
    if (read_reg(tp_reg)!=owner) { alternate++; return; }
    qemu_plugin_u64_set(qemu_plugin_scoreboard_u64(next),0,0);
    if (waiting==ATTR) phase=2;
    else { resumed++; token=0; }
    event("return",waiting,stamp());
    waiting=N;
}
static void irq(unsigned cpu,enum qemu_plugin_discon_type type,
                uint64_t from,uint64_t to,void *unused) {
    if (cpu || phase!=2) return;
    if (read_reg(tp_reg)==owner) {
        irq_own++;
        last_own=stamp();
    } else irq_else++;
}
static void translate(struct qemu_plugin_tb *tb,void *unused) {
    uint64_t pc=qemu_plugin_tb_vaddr(tb);
    size_t n=qemu_plugin_tb_n_insns(tb);
#ifdef A1_WAIT
    if (pc) wait_translate(tb,pc);
#endif
#ifdef A1_ORIGIN
    if (!ctrl && n) origin_translate(tb,pc,n);
#endif
    if (pc) qemu_plugin_register_vcpu_tb_exec_cond_cb(tb,continuation,QEMU_PLUGIN_CB_R_REGS,
            QEMU_PLUGIN_COND_EQ,qemu_plugin_scoreboard_u64(next),pc,NULL);
    if (pc) qemu_plugin_register_vcpu_tb_exec_cond_cb(tb,continuation,QEMU_PLUGIN_CB_R_REGS,
            QEMU_PLUGIN_COND_EQ,qemu_plugin_scoreboard_u64(vnode),pc,vnode);
    if (!n || pc>table[N-1].pc || pc+4*(n-1)<table[0].pc) return;
    size_t low=0,high=N;
    while (low<high) {
        size_t m=(low+high)/2;
        if (table[m].pc<pc) low=m+1;
        else high=m;
    }
    for (size_t i=low;i<N && table[i].pc-pc<4*n;i++) {
        struct qemu_plugin_insn *insn=qemu_plugin_tb_get_insn(tb,(table[i].pc-pc)/4);
        if (qemu_plugin_insn_vaddr(insn)==table[i].pc)
            qemu_plugin_register_vcpu_insn_exec_cb(insn,entry,QEMU_PLUGIN_CB_R_REGS,table+i);
    }
}
static int by_pc(const void *a,const void *b) {
    uint64_t x=((const struct point *)a)->pc,y=((const struct point *)b)->pc;
    return (x>y)-(x<y);
}
static void finish(void *opaque) {
#ifdef A1_WAIT
    wait_finish();
#endif
#ifdef A1_ORIGIN
    origin_finish();
#endif
    for (unsigned i=0;i<N;i++) {
        struct point *p=table+i;
        fprintf(stderr,"A1SCHED n %u %" PRIu64 " %" PRIu64 " %" PRIu64 " %" PRIu64 " %" PRIu64 "\n",
                p->id,p->inside,p->after,p->other,p->first,p->last);
    }
    fprintf(stderr,"A1SCHED irq %" PRIu64 " %" PRIu64 " %" PRIu64 "\n",irq_own,irq_else,last_own);
    fprintf(stderr,"A1SCHED waits get=%u open=%u mutex=%u assert=%u match=%u wakes=%u\n",
            gets,get_pending,matching_mutex,matching_assert,matching_wake,all_wakes);
    fprintf(stderr,"A1SCHED end %" PRIu64 " search=%u attr=%u same=%u phase=%u resumed=%u"
            " pending=%u alternate=%u events=%" PRIu64 " fail=%" PRIu64 "\n",
            stamp(),search_count,attr_count,io_matches,phase,resumed,waiting,alternate,events,fail);
    g_byte_array_unref(buf);
    qemu_plugin_scoreboard_free(next);
    qemu_plugin_scoreboard_free(vnode);
}
QEMU_PLUGIN_EXPORT int qemu_plugin_install(qemu_plugin_id_t id,const qemu_info_t *info,
                                           int argc,char **argv) {
    if (argc!=1 || !info->system_emulation || strcmp(info->target_name,"aarch64") ||
        info->system.smp_vcpus!=1 || info->system.max_vcpus!=1) return 1;
    ctrl=!strcmp(argv[0],"mode=control");
    if (!ctrl && strcmp(argv[0],"mode=mount")) return 1;
#ifdef A1_ORIGIN
    if (!origin_load()) return 1;
#endif
    FILE *f=ctrl?NULL:fopen("./sched.map","rb");
    for (unsigned i=0;i<N;i++) {
        uint64_t pc=0x40201000ULL+16*i;
        if (!ctrl && (!f || fread(&pc,8,1,f)!=1 || (pc>>48)!=0xffff || (pc&3))) return 1;
        table[i].pc=pc;
        table[i].id=i;
    }
    if (f && (fgetc(f)!=EOF || ferror(f) || fclose(f))) return 1;
    qsort(table,N,sizeof *table,by_pc);
    for (unsigned i=1;i<N;i++) if (table[i-1].pc==table[i].pc) return 1;
    zero=stamp();
    next=qemu_plugin_scoreboard_new(sizeof(uint64_t));
    vnode=qemu_plugin_scoreboard_new(sizeof(uint64_t));
    buf=g_byte_array_sized_new(8);
#ifdef A1_WAIT
    wait_init();
#endif
    fprintf(stderr,"A1SCHED begin %d %d %u\n",QEMU_PLUGIN_VERSION,N,ctrl);
    qemu_plugin_register_vcpu_init_cb(id,cpu_init,NULL);
    qemu_plugin_register_vcpu_tb_trans_cb(id,translate,NULL);
    qemu_plugin_register_vcpu_discon_cb(id,QEMU_PLUGIN_DISCON_INTERRUPT,irq,NULL);
    qemu_plugin_register_atexit_cb(id,finish,NULL);
    return 0;
}
