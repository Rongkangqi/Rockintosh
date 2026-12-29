// SPDX-License-Identifier: MIT
// QEMU virt control. Consumes permission histograms, never a guest executable.
#include <stdint.h>
typedef uint64_t u64;
typedef uint32_t u32;
enum { PAGE=16384, SPACES=8, LIMIT=1500, UART=0x09000000 };
#define UXN (1ULL<<54)
#define PXN (1ULL<<53)
#define RO  (1ULL<<7)
#define USER ((1ULL<<6)|(1ULL<<11)|PXN)
#define NORMAL (3|4|(3<<8)|(1<<10))
#define TABLES 0x42000000ULL
#define META 0x43000000ULL
#define DATA 0x48000000ULL
#define USER_PC 0x100000000ULL
#define FIRST 0x104000000ULL
#define SP_TOP 0x100040000ULL
#define PLAN ((const u32 *)0x41000000)
extern const char user_blob[];
extern const u64 test_stub;
extern void start_space(u64,u64,u64,u64) __attribute__((noreturn));
struct run { u64 va; u32 pages,prot; };
struct context { u64 ttbr; u32 runs,rx,rw,ro,guards,wn,nx; };
struct state { struct context list[SPACES]; u32 index,visits; };
#define STATE ((struct state *)0x40400000)

static void put(char c) { *(volatile u32 *)UART=(unsigned char)c; }
static void say(const char *s) { while (*s) put(*s++); }
static void number(u32 n) {
    char digits[12]; unsigned i=0;
    do { digits[i++]='0'+n%10; n/=10; } while (n);
    while (i) put(digits[--i]);
}
static void field(const char *s,u32 n) { say(s); number(n); }
static __attribute__((noreturn)) void stop(void) {
    __asm__ volatile("dsb sy; ldr w0,=0x84000008; smc #0" ::: "x0","memory");
    for (;;) __asm__ volatile("wfi");
}
static void require(int ok,u32 line) {
    if (!ok) {field("PAGES failed check=",line);put('\n');stop();}
}
#define CHECK(x) require(!!(x),__LINE__)
static void clear(u64 *p) { for (unsigned i=0;i<PAGE/8;i++) p[i]=0; }
struct tables { u64 *base; u64 free; };
static void page(struct tables *t,u64 addr,u64 entry) {
    u64 slot=addr>>25;
    CHECK(slot<2048 && !(addr&(PAGE-1)));
    if (!t->base[slot]) {
        CHECK(t->free<(u64)t->base+0x100000);
        clear((u64 *)t->free);
        t->base[slot]=t->free|3;
        t->free+=PAGE;
    }
    u64 *leaf=(u64 *)(t->base[slot]&~(u64)(PAGE-1));
    unsigned index=(addr>>14)&2047;
    CHECK(!leaf[index]);
    leaf[index]=entry;
}
static void kernel(struct tables *t) {
    clear(t->base);
    page(t,UART,UART|3|(1<<10)|UXN|PXN);
    for (u64 p=0x40000000;p<0x42000000;p+=PAGE) {
        int code=p>=0x40200000 && p<0x40240000;
        page(t,p,p|NORMAL|UXN|(code?RO:PXN));
    }
}
static void launch(void) {
    u32 n=STATE->visits;
    // Visit all eight spaces again with stride three, starting at space 5.
    u32 ix=n<SPACES?n:(3*n+4)%SPACES;
    STATE->index=ix;
    struct context *c=STATE->list+ix;
    c->guards=c->wn=c->nx=0;
    start_space(c->ttbr,c->runs,ix+1,n/SPACES);
}

void prepare_pages(void) {
    const u32 *p=PLAN;
    CHECK(p[0]==0x314c3141 && p[1]==SPACES);
    p+=2;
    CHECK(((u64)user_blob&(PAGE-1))==0 && (u64)&test_stub<0x40240000);
    u64 backing=DATA;
    STATE->visits=0;
    for (unsigned i=0;i<SPACES;i++) {
        CHECK(p+5<=PLAN+PAGE/4 && p[0]==i+1 && p[1]>0 && p[1]<=160);
        u64 root=TABLES+0x100000*i;
        u64 meta=META+0x20000*i;
        u64 cookie=(u64)(i+1)<<32;
        struct tables t={(u64 *)root,root+PAGE};
        struct context *c=STATE->list+i;
        *c=(struct context){.ttbr=root|((u64)(i+1)<<48)};
        struct run *records=(struct run *)meta;
        kernel(&t);
        page(&t,USER_PC,(u64)user_blob|NORMAL|USER|RO);
        for (unsigned j=0;j<2;j++)
            page(&t,USER_PC+(j+1)*PAGE,(meta+j*PAGE)|NORMAL|USER|UXN|RO);
        page(&t,SP_TOP-PAGE,(meta+2*PAGE)|NORMAL|USER|UXN);
        u64 va=FIRST;
        const u32 *start=p;
        p+=5;
        for (unsigned j=0;j<start[1];j++,p+=3) {
            CHECK(p+3<=PLAN+PAGE/4);
            u32 prot=p[0],n=p[1],times=p[2];
            CHECK((prot==1 || prot==3 || prot==5) && n && n<=2048 &&
                  times && times<=LIMIT-c->runs);
            u64 flags=NORMAL|USER|(prot==3?0:RO)|(prot==5?0:UXN);
            for (u32 k=0;k<times;k++) {
                records[c->runs++]=(struct run){va,n,prot};
                if (prot==5) c->rx+=n;
                else if (prot==3) c->rw+=n;
                else c->ro+=n;
                for (u32 q=0;q<n;q++,va+=PAGE,backing+=PAGE) {
                    CHECK(backing<0xb0000000ULL);
                    u64 *dst=(u64 *)backing;
                    dst[0]=test_stub;
                    dst[1]=++cookie;
                    dst[2]=0;
                    dst[PAGE/8-1]=~cookie;
                    page(&t,va,backing|flags);
                }
                page(&t,va,0);
                va+=PAGE;
            }
        }
        CHECK(c->rx==start[2] && c->rw==start[3] && c->ro==start[4]);
    }
    // EL1 stage 1, 36-bit VA, 16 KiB granule, L2 root, non-global user leaves.
    u64 features;
    __asm__ volatile("mrs %0,id_aa64mmfr0_el1":"=r"(features));
    CHECK(((features>>4)&15)==2);
    u64 tcr=(2ULL<<14)|(3<<12)|(1<<10)|(1<<8)|28|(1ULL<<23)|(1ULL<<30)|(1ULL<<36);
    u64 sctlr=0x30d01805;
    __asm__ volatile(
        "dsb sy; ic iallu; dsb sy; isb; msr mair_el1,%0; msr tcr_el1,%1;"
        "msr ttbr0_el1,%2; isb; tlbi vmalle1; dsb sy; isb;"
        "msr sctlr_el1,%3; isb"
        :: "r"(0xff04ULL),"r"(tcr),"r"(STATE->list[0].ttbr),"r"(sctlr):"memory");
    say("PAGES granule=16384 spaces=8 asid_bits=16\n");
    launch();
}

u64 page_trap(u64 esr,u64 far,u64 pc,u64 link,u64 target,u64 event,u64 count) {
    u32 ix=STATE->index;
    struct context *c=STATE->list+ix;
    u32 ec=(esr>>26)&63,fsc=esr&63;
    if (event==4) {
        u64 actual,config,tls;
        __asm__ volatile("mrs %0,ttbr0_el1; mrs %1,tcr_el1; mrs %2,tpidr_el0"
                         :"=r"(actual),"=r"(config),"=r"(tls));
        CHECK(actual==c->ttbr && (actual>>48)==ix+1 && tls==ix+1);
        CHECK((config&((1ULL<<36)|(1<<22)|(3<<14)))==((1ULL<<36)|(2<<14)));
        CHECK(ec==0x15 && !(esr&0xffff) && count==c->rx+c->ro+c->rw && c->guards==c->runs);
        field("PAGES pass=",1+STATE->visits/SPACES);field(" id=",ix+1);
        field(" read=",count);field(" run=",c->rx);
        field(" atomic=",c->rw);field(" guard=",c->guards);
        field(" write_denied=",c->wn);field(" execute_denied=",c->nx);put('\n');
        if (++STATE->visits<2*SPACES) launch();
        say("PAGES done=16\n");
        stop();
    }
    CHECK(c->guards<c->runs && far>=FIRST && far<0x120000000ULL);
    if (event==1) {
        CHECK(ec==0x24 && fsc==7 && !(esr&64) && far==target);
        c->guards++;
    } else if (event==2) {
        CHECK(ec==0x24 && fsc==15 && (esr&64) && far==target+16);
        c->wn++;
    } else {
        CHECK(event==3 && ec==0x20 && fsc==15 && far==target && pc==target);
        CHECK(link>=USER_PC && link<USER_PC+PAGE);
        c->nx++;
        return link;
    }
    CHECK(pc>=USER_PC && pc<USER_PC+PAGE);
    return pc+4;
}
