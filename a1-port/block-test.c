// SPDX-License-Identifier: MIT
// Self-contained AArch64 QEMU virt witness for one dedicated, marked test file.
// Never run this program on physical hardware. No filesystem or Apple input.
#include <stdint.h>
#include <stddef.h>

#define PCI ((uintptr_t)0x3f010000) // ECAM 00:02.0
#define BAR ((uintptr_t)0x10000000)
#define REG(a,t) (*(volatile t *)(uintptr_t)(a))
#define B(a) REG((a),uint8_t)
#define H(a) REG((a),uint16_t)
#define W(a) REG((a),uint32_t)
#define QSZ 8
#define NSEC 733184u
#define RO (1u<<5)
#define FLUSH (1u<<9)
#define IN 0
#define OUT 1
#define SYNC 4
#define NEXT 1
#define WRITE 2
#define ALIGN __attribute__((aligned(4096)))
struct desc {uint64_t pa; uint32_t len; uint16_t flags, next;};
struct req {uint32_t op,reserved; uint64_t sector;};
struct used_entry {uint32_t head,len;};
static volatile struct desc desc[QSZ] ALIGN;
static volatile struct {uint16_t flags,idx,head[QSZ],used_event;} avail ALIGN;
static volatile struct {uint16_t flags,idx; struct used_entry entry[QSZ];uint16_t avail_event;} used ALIGN;
static volatile struct req req ALIGN;
static volatile uint8_t status ALIGN;
static volatile uint8_t buf[4096] ALIGN;
static uintptr_t common,notify,device;
static uint32_t stride;
static int readonly;
static unsigned posted;

static void say(const char *s) {
    while (*s) {
        while (W(0x9000018)&32) {}
        W(0x9000000)=*s++;
    }
}
static void fence(void) { __asm__ volatile("dsb sy":::"memory"); }
static uint64_t now(void) {
    uint64_t t;
    __asm__ volatile("isb; mrs %0,cntpct_el0":"=r"(t));
    return t;
}
static void address(unsigned off,uintptr_t p) {
    W(common+off)=p;
    W(common+off+4)=p>>32;
}
static int setup(void) {
    if (W(PCI)!=0x1a00106b) return 1;
    // Validate the actual modern PCI capability offsets and 64-bit BAR.
    if ((W(PCI+0x20)&7)!=4) return 2;
    unsigned cap=B(PCI+0x34);
    for (unsigned count=0;cap && count<48;count++) {
        if (cap<64 || cap>=256 || (cap&3)) return 3;
        uintptr_t p=PCI+cap;
        if (B(p)==9 && B(p+2)>=16 && B(p+4)==4) {
            uint32_t off=W(p+8),len=W(p+12);
            if (off>0x3000 || len>0x4000-off) return 4;
            if (B(p+3)==1 && len>=56) common=BAR+off;
            if (B(p+3)==2 && B(p+2)>=20 && len>=2) {notify=BAR+off; stride=W(p+16);}
            if (B(p+3)==4 && len>=8) device=BAR+off;
        }
        cap=B(p+1);
    }
    if (common!=BAR || notify!=BAR+0x3000 || device!=BAR+0x2000) return 5;
    W(PCI+0x20)=BAR;
    W(PCI+0x24)=0;
    H(PCI+4)=0x406; // bus master, memory, poll instead of INTx
    fence();
    B(common+20)=0;
    fence();
    if (B(common+20)) return 6;
    B(common+20)=1;
    B(common+20)=3;
    W(common)=0;
    uint32_t feat=W(common+4);
    if (!(feat&FLUSH)) return 7;
    readonly=!!(feat&RO);
    W(common)=1;
    if (!(W(common+4)&1)) return 8;
    W(common+8)=0;
    W(common+12)=feat&(RO|FLUSH);
    W(common+8)=1;
    W(common+12)=1;
    B(common+20)=11;
    fence();
    if (B(common+20)!=11 || W(device)!=NSEC || W(device+4)!=0) return 9;
    H(common+22)=0;
    if (H(common+24)<QSZ || H(common+28) || H(common+30)*stride!=0) return 10;
    H(common+24)=QSZ;
    avail.flags=1;
    address(32,(uintptr_t)desc);
    address(40,(uintptr_t)&avail);
    address(48,(uintptr_t)&used);
    fence();
    H(common+28)=1;
    B(common+20)=15;
    fence();
    return (B(common+20)!=15 || H(common+28)!=1) ? 11:0;
}
static const uint32_t sites[]={2048, NSEC-16};
static int run(unsigned op,uint32_t lba) {
    if ((op==OUT && (readonly || (lba!=sites[0] && lba!=sites[1]))) ||
        (op!=SYNC && (lba>NSEC-8 || (lba&7)))) return 0;
    req=(struct req){op,0,lba};
    status=0xff;
    desc[0]=(struct desc){(uintptr_t)&req,16,NEXT,op==SYNC ? 2:1};
    desc[1]=(struct desc){(uintptr_t)buf,sizeof buf,NEXT|(op==IN?WRITE:0),2};
    desc[2]=(struct desc){(uintptr_t)&status,1,WRITE,0};
    unsigned slot=posted%QSZ;
    avail.head[slot]=0;
    fence();
    avail.idx=++posted;
    fence();
    H(notify)=0;
    uint64_t end=now()+125000000;
    while (used.idx!=posted) if (now()>end) return 0;
    fence();
    return !status && !used.entry[slot].head && used.entry[slot].len==(op==IN?4097:1);
}
static int guard(uint32_t lba) {
    const char *s=lba?"A1-BLOCK-END-v1\n":"A1-BLOCK-BEGIN-v1\n";
    if (!run(IN,lba)) return 0;
    for (unsigned i=0;i<sizeof buf;i++) {
        uint8_t c=*s;
        if (buf[i]!=c) return 0;
        if (c) s++;
    }
    return 1;
}
static uint8_t pattern(unsigned site,unsigned i) {
    return (i*37+(i>>5)*13+site*113+91)&255;
}
static int verify(unsigned site,int blank) {
    if (!run(IN,sites[site])) return 0;
    for (unsigned i=0;i<sizeof buf;i++)
        if (buf[i]!=(blank?0:pattern(site,i))) return 0;
    return 1;
}
void run_disk_test(void) {
    int rc=setup();
    if (rc) {
        char err[]="A1BLK setup=00\n";
        err[12]+=(char)(rc/10); err[13]+=(char)(rc%10);
        say(err); return;
    }
    if (!guard(0) || !guard(NSEC-8)) {say("A1BLK guard failed\n");return;}
    if (!readonly) {
        if (!verify(0,1) || !verify(1,1)) {say("A1BLK blank failed\n");return;}
        for (unsigned site=0;site<2;site++) {
            for (unsigned i=0;i<sizeof buf;i++) buf[i]=pattern(site,i);
            if (!run(OUT,sites[site])) {say("A1BLK write failed\n");return;}
        }
        if (!run(SYNC,0)) {say("A1BLK flush failed\n");return;}
    }
    if (!verify(0,0) || !verify(1,0) || !guard(0) || !guard(NSEC-8)) {
        say("A1BLK verify failed\n"); return;
    }
    say(readonly?"A1BLK ro reads=6 writes=0 flush=0 verified=8192\n":
                 "A1BLK rw reads=8 writes=2 flush=1 verified=8192\n");
}
