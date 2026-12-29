// SPDX-License-Identifier: GPL-2.0-or-later
// Included by sched_watch.c only in the separate origin.so build.
// Use local function-start intervals, never publish addresses or guest values.
enum { RANGES=28775, EXTRA=20, MAX_ROWS=160 };
struct region { uint64_t start,end; uint32_t band,hook; };
static struct region areas[RANGES],extra[EXTRA];
enum { IMAGES=216, INFO=303 };
static struct region info[INFO];
static uint64_t known[MAX_ROWS],prior_lock,prior_event,prior_primitive,sleep_lock;
static unsigned used,recorded,compares,prior_seen,prim_seen,reused,wake_checks;

static int origin_load(void) {
    if (ctrl) {
        areas[0]=(struct region){0x40200000,0x40201000,14,0};
        areas[1]=(struct region){0x40202000,0x40203000,15,0};
    } else {
        FILE *f=fopen("./origin.map","rb");
        if (!f) return 0;
        int ok=fread(areas,sizeof(*areas),RANGES,f)==RANGES &&
               fread(info,sizeof(*info),INFO,f)==INFO && fgetc(f)==EOF && !ferror(f);
        fclose(f);
        if (!ok) return 0;
        for (unsigned i=0;i<IMAGES;i++)
            if (!info[i].band || info[i].band>IMAGES || info[i].start>=info[i].end ||
                (i && info[i-1].end>info[i].start) || info[i].hook) return 0;
        for (unsigned i=IMAGES;i<INFO;i++)
            if (!info[i].hook || info[i].hook>19 || info[i].band || info[i].end) return 0;
        unsigned mask=0,n=0;
        for (unsigned i=0;i<RANGES;i++) {
            struct region r=areas[i];
            if (r.start>=r.end || (r.start>>48)!=0xffff || (r.end|r.start)&3 ||
                !r.band || r.band==14 || r.band==15 || r.band>=22 ||
                (i && r.start<areas[i-1].end)) return 0;
            if (!r.hook) continue;
            if (r.hook<N || r.hook>=N+EXTRA || (mask & (1u<<(r.hook-N)))) return 0;
            mask|=1u<<(r.hook-N);
            extra[n++]=r;
        }
        if (n!=EXTRA) return 0;
    }
    fprintf(stderr,"A1ORIGIN start %u %u %u\n",ctrl,ctrl?2:RANGES,ctrl?0:EXTRA);
    return 1;
}

static void origin_call(unsigned id,uint64_t t) {
    if (recorded>=MAX_ROWS) { fail++; return; }
    uint64_t link=read_reg(link_reg);
    if (link<4 || link&3) { fail++; return; }
    // LR identifies the continuation, not necessarily the immediate caller
    // (tail calls). Classify the preceding instruction without reading it.
    uint64_t site=link-4;
    unsigned n=ctrl?2:RANGES,lo=0,hi=n;
    while (lo<hi) {
        unsigned m=lo+(hi-lo)/2;
        if (areas[m].end<=site) lo=m+1;
        else hi=m;
    }
    unsigned band=0,group=0;
    if (lo<n && areas[lo].start<=site) {
        band=areas[lo].band;
        unsigned i=0;
        for (;i<used && known[i]!=areas[lo].start;i++) {}
        if (i==used) known[used++]=areas[lo].start;
        group=i+1;
    }
    recorded++;
    unsigned module=0,service=0;
    if (!ctrl) {
        for (unsigned i=0;i<IMAGES;i++)
            if (site>=info[i].start && site<info[i].end) module=info[i].band;
        if (id==64 || id==65) {
            uint64_t key=read_reg(x0);
            for (unsigned i=IMAGES;i<INFO;i++)
                if (key==info[i].start) service=info[i].hook;
        }
    }
    fprintf(stderr,"A1ORIGIN call %" PRIu64 " %u %u %u %u %u\n",t,id,band,group,module,service);
    if (id==WAKE) {
        prior_seen++;
        prior_lock=read_reg(x0);
        prior_event=read_reg(x1);
        prior_primitive=0;
        prim_seen=0;
    } else if (id==WAKE+1 && prior_seen) {
        prior_primitive=read_reg(x0);
        prim_seen++;
    } else if (id==SLEEP) {
        sleep_lock=read_reg(x0);
        uint64_t event_tag=read_reg(x1);
        fprintf(stderr,"A1ORIGIN compare %u %u %d %d %d %d\n",prior_seen,prim_seen,
                prior_event && prior_event==prior_primitive,prior_lock==sleep_lock,
                prior_event==event_tag,sleep_lock==event_tag);
        compares++;
        prior_event=prior_lock=prior_primitive=prior_seen=prim_seen=0;
    }
}

static void origin_other(unsigned id) {
    if (id!=WAKE) return;
    wake_checks++;
    if (read_reg(x0)==sleep_lock) reused++;
}

#ifdef A1_WAIT
static void wait_builder(unsigned cpu,void *opaque);
#endif
static void origin_extra(unsigned cpu,void *opaque) {
#ifdef A1_WAIT
    wait_builder(cpu,opaque);
#endif
    if (phase!=2 || cpu || !tp_reg || !owner || waiting==SLEEP) return;
    if (read_reg(tp_reg)==owner) origin_call(((struct region *)opaque)->hook,stamp());
}

static void origin_translate(struct qemu_plugin_tb *tb,uint64_t pc,size_t count) {
    if (pc>extra[EXTRA-1].start || pc+4*(count-1)<extra[0].start) return;
    for (unsigned i=0;i<EXTRA;i++) {
        uint64_t addr=extra[i].start;
        if (addr<pc || (addr-pc)/4>=count) continue;
        struct qemu_plugin_insn *insn=qemu_plugin_tb_get_insn(tb,(addr-pc)/4);
        if (qemu_plugin_insn_vaddr(insn)==addr)
            qemu_plugin_register_vcpu_insn_exec_cb(insn,origin_extra,QEMU_PLUGIN_CB_R_REGS,extra+i);
    }
}

static void origin_finish(void) {
    fprintf(stderr,"A1ORIGIN end %u %u %u %u %u\n",recorded,used,compares,wake_checks,reused);
}
