// SPDX-License-Identifier: GPL-2.0-or-later
// Only included in wait.so. Compare opaque tags. No guest memory, paths,
// register contents or code addresses are exported.
enum { HISTORY=65536, LOOKUP=12, PEER_MAX=40 };
struct sample {
    uint64_t time,thread,lock,event,link;
    unsigned id;
};
static struct sample history[HISTORY];
static unsigned noted,selected,skipped,peer_events,peer_hits,peer_return,peer_other;
static unsigned lookups,looked,wrong,seen_prior,signals;
static uint64_t peer_tag,lookup_tag,last_lookup,dispatch_lock,dispatch_event;
static unsigned peer_stage,builders,requests;
static uint64_t dictionary;
static struct region mock={0,0,0,64};
static struct qemu_plugin_scoreboard *lookup_pc,*peer_pc;

static unsigned module(uint64_t link) {
    if (link<4 || link%4) { fail++; return 0; }
    if (ctrl) return 0;
    for (unsigned i=0;i<IMAGES;i++)
        if (link-4>=info[i].start && link-4<info[i].end) return info[i].band;
    return 0;
}
static void wait_init(void) {
    lookup_pc=qemu_plugin_scoreboard_new(sizeof(uint64_t));
    peer_pc=qemu_plugin_scoreboard_new(sizeof(uint64_t));
    fprintf(stderr,"A1WAIT start %u\n",ctrl);
}
static void wait_builder(unsigned cpu,void *opaque) {
    unsigned id=((struct region *)opaque)->hook;
    if (cpu || !peer_return || requests || id<64 || id>67 || read_reg(tp_reg)!=peer_tag) return;
    uint64_t arg=read_reg(x0),link=read_reg(link_reg);
    unsigned label=0;
    if (ctrl) label=arg==31?6:0;
    else for (unsigned i=IMAGES;i<INFO;i++)
        if (info[i].start==arg) label=info[i].hook;
    fprintf(stderr,"A1WAIT build %" PRIu64 " %u %u %u\n",stamp(),id,module(link),label);
    builders++;
    dictionary=0;
    peer_stage=1;
    qemu_plugin_u64_set(qemu_plugin_scoreboard_u64(peer_pc),0,link);
}
static void wait_return(unsigned cpu,void *data) {
    struct qemu_plugin_scoreboard *s=data;
    if (cpu) { fail++; return; }
    uint64_t tag=read_reg(tp_reg);
    if (s==lookup_pc) {
        if (tag!=lookup_tag) { wrong++; return; }
        // Public vnode_lookup returns an errno. Return only a category.
        g_byte_array_set_size(buf,0);
        if (!qemu_plugin_read_register(x0,buf) || buf->len!=8) { fail++; return; }
        uint32_t status;
        memcpy(&status,buf->data,sizeof status);
        memset(buf->data,0,8);
        fprintf(stderr,"A1WAIT result %" PRIu64 " %u %s\n",stamp(),++looked,
                !status?"ok":status==2?"missing":"other");
        lookup_tag=0;
    } else {
        if (!peer_tag || tag!=peer_tag) { peer_other++; return; }
        if (peer_stage==0) {
            fprintf(stderr,"A1WAIT resume %" PRIu64 "\n",stamp());
            peer_return++;
        } else if (peer_stage==1) {
            dictionary=read_reg(x0);
            fprintf(stderr,"A1WAIT built %" PRIu64 "\n",stamp());
        } else fprintf(stderr,"A1WAIT service_return %" PRIu64 "\n",stamp());
    }
    qemu_plugin_u64_set(qemu_plugin_scoreboard_u64(s),cpu,0);
}
static void wait_translate(struct qemu_plugin_tb *tb,uint64_t pc) {
    if (ctrl && pc==0x40201400)
        qemu_plugin_register_vcpu_insn_exec_cb(qemu_plugin_tb_get_insn(tb,0),
            wait_builder,QEMU_PLUGIN_CB_R_REGS,&mock);
    qemu_plugin_register_vcpu_tb_exec_cond_cb(tb,wait_return,QEMU_PLUGIN_CB_R_REGS,
            QEMU_PLUGIN_COND_EQ,qemu_plugin_scoreboard_u64(lookup_pc),pc,lookup_pc);
    qemu_plugin_register_vcpu_tb_exec_cond_cb(tb,wait_return,QEMU_PLUGIN_CB_R_REGS,
            QEMU_PLUGIN_COND_EQ,qemu_plugin_scoreboard_u64(peer_pc),pc,peer_pc);
}
static void dispatch_note(uint64_t lock,uint64_t event_tag) {
    dispatch_lock=lock;
    dispatch_event=event_tag;
    unsigned matched=0,same=0,prior=0;
    const struct sample *candidate=NULL;
    for (unsigned i=noted;i>0;i--) {
        const struct sample *p=history+i-1;
        if (p->lock!=lock) continue;
        same++;
        if (p->event!=event_tag) continue;
        if (p->id==WAKE) { prior++; continue; }
        matched++;
        if (prior==0 && !candidate) candidate=p;
    }
    fprintf(stderr,"A1WAIT dispatch %" PRIu64 " %u %u %u %u\n",stamp(),noted,same,matched,prior);
    if (!candidate) return;
    selected=1;
    peer_tag=candidate->thread;
    fprintf(stderr,"A1WAIT prior %" PRIu64 " %u %u %d\n",candidate->time,
            candidate->id,module(candidate->link),peer_tag==owner);
    qemu_plugin_u64_set(qemu_plugin_scoreboard_u64(peer_pc),0,candidate->link);
}
static void wait_note(unsigned id) {
    if (id==LOOKUP) {
        if (lookup_tag || lookups>=16) { fail++; return; }
        uint64_t link=read_reg(link_reg);
        lookup_tag=read_reg(tp_reg);
        fprintf(stderr,"A1WAIT lookup %" PRIu64 " %u %u %d %d %u\n",
                stamp(),++lookups,module(link),lookup_tag==search_tag,
                lookup_tag==last_lookup,phase);
        last_lookup=lookup_tag;
        qemu_plugin_u64_set(qemu_plugin_scoreboard_u64(lookup_pc),0,link);
    }
    if (dispatch_lock) {
        if (peer_tag && read_reg(tp_reg)==peer_tag) {
            if (id==54 && !requests) {
                uint64_t link=read_reg(link_reg);
                fprintf(stderr,"A1WAIT match %" PRIu64 " %u %d %d\n",stamp(),builders,
                        dictionary && dictionary==read_reg(x0),read_reg(x1)==UINT64_MAX);
                requests++;
                dictionary=0;
                peer_stage=2;
                qemu_plugin_u64_set(qemu_plugin_scoreboard_u64(peer_pc),0,link);
            }
            peer_hits++;
            if (peer_events<PEER_MAX) {
                fprintf(stderr,"A1WAIT peer %" PRIu64 " %u %u\n",stamp(),id,module(read_reg(link_reg)));
                peer_events++;
            }
        }
        if ((id==SLEEP || id==SLEEP+1 || id==WAKE) && read_reg(x0)==dispatch_lock) {
            signals++;
            if (signals<=PEER_MAX)
                fprintf(stderr,"A1WAIT lock %" PRIu64 " %u %u %d %d\n",stamp(),id,
                        module(read_reg(link_reg)),read_reg(x1)==dispatch_event,read_reg(tp_reg)==owner);
        }
        return;
    }
    if (id!=SLEEP && id!=SLEEP+1 && id!=WAKE) return;
    uint64_t tag=read_reg(tp_reg),lock=read_reg(x0),ev=read_reg(x1);
    if (id==WAKE && phase==2 && tag==owner) {
        seen_prior=noted;
        dispatch_note(lock,ev);
        return;
    }
    if (noted==HISTORY) { skipped++;return; }
    history[noted++]=(struct sample){stamp(),tag,lock,ev,read_reg(link_reg),id};
}
static void wait_finish(void) {
    fprintf(stderr,"A1WAIT end %u %u %u %u %u %u %u %u %u %u %u\n",
            lookups,looked,wrong,seen_prior,skipped,selected,peer_return,peer_other,peer_hits,
            peer_events,signals);
    qemu_plugin_scoreboard_free(lookup_pc);
    qemu_plugin_scoreboard_free(peer_pc);
}
