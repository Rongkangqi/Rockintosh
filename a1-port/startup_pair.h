// SPDX-License-Identifier: GPL-2.0-or-later
// Correlate the return of a short list of public IOKit dictionary builders
// with the next wait call on the same stack. No addresses leave the plugin.
static struct qemu_plugin_register *lr_reg,*sp_reg,*timeout_reg;
struct match {
    uint64_t pc,stack,dict,when;
    const char *name;
    unsigned serial;
    enum {VACANT,BUILDING,READY,WAITING} phase;
};
static struct match observed[32];
static unsigned sequence;

static uint64_t register_value(struct qemu_plugin_register *reg) {
    uint64_t value=0;
    if (reg && scratch) {
        g_byte_array_set_size(scratch,0);
        if (qemu_plugin_read_register(reg,scratch) && scratch->len==8)
            memcpy(&value,scratch->data,8);
    }
    return value;
}

static void accept_register(qemu_plugin_reg_descriptor d) {
    if (!d.name) return;
    if (!strcmp(d.name,"x30") || !strcmp(d.name,"lr")) lr_reg=d.handle;
    if (!strcmp(d.name,"sp")) sp_reg=d.handle;
    if (!strcmp(d.name,"x1")) timeout_reg=d.handle;
}

static void correlate(const char *call,const char *name) {
    if (!lr_reg || !sp_reg || !arg || !timeout_reg) return;
    int builder=!strcmp(call,"service") || !strcmp(call,"resource");
    int match=!strcmp(call,"wait_match");
    if (!builder && !match && strcmp(call,"wait_service")) return;
    if (builder && strcmp(name,"IORTC") && strcmp(name,"IOAESAccelerator") &&
        strcmp(name,"AppleUSBHostResources") && strcmp(name,"IODTNVRAM")) return;
    uint64_t stack=register_value(sp_reg),pc=register_value(lr_reg),now=ms()-start;
    if (!stack || !pc || (pc&3)) return;
    for (unsigned i=0;i<NEL(observed);i++) {
        struct match *m=observed+i;
        if ((m->phase==READY || m->phase==BUILDING) && now-m->when>250)
            m->phase=VACANT;
        if (builder && m->phase==VACANT) {
            *m=(struct match){pc,stack,0,now,name,++sequence,BUILDING};
            return;
        }
        if (!builder && m->phase==READY && m->dict && m->stack==stack &&
            m->dict==register_value(arg)) {
            m->phase=WAITING;
            m->pc=pc;
            m->when=now;
            uint64_t timeout=register_value(timeout_reg);
            const char *kind=match ? (timeout==UINT64_MAX?"unbounded":"bounded") :
                                     (timeout==0?"default":"explicit");
            fprintf(stderr,"A1PAIR %llu %u %s %s %s\n",(unsigned long long)now,
                    m->serial,m->name,call,kind);
            return;
        }
    }
}

static void returned(unsigned int cpu,void *data) {
    if (cpu) return;
    for (unsigned i=0;i<NEL(observed);i++) {
        struct match *m=observed+i;
        if (m->pc!=(uintptr_t)data || (m->phase!=BUILDING && m->phase!=WAITING) ||
            m->stack!=register_value(sp_reg)) continue;
        uint64_t value=register_value(arg);
        uint64_t now=ms()-start;
        if (m->phase==BUILDING) {
            m->dict=value;
            m->phase=value ? READY : VACANT;
        } else {
            fprintf(stderr,"A1PAIR %llu %u %s returned %s\n",(unsigned long long)now,
                    m->serial,m->name,value?"object":"empty");
            m->phase=VACANT;
        }
    }
}

// A return site translated before the matching call might be cached. A missing
// return callback is inconclusive and must never be used as proof of a hang.
static void track_return(struct qemu_plugin_tb *tb,uint64_t pc) {
    for (unsigned i=0;i<NEL(observed);i++)
        if (observed[i].pc==pc && (observed[i].phase==BUILDING || observed[i].phase==WAITING)) {
            qemu_plugin_register_vcpu_tb_exec_cb(tb,returned,QEMU_PLUGIN_CB_R_REGS,(void *)(uintptr_t)pc);
            return;
        }
}
