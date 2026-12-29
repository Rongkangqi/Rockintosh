// SPDX-License-Identifier: MIT
// Single-core EL2 experiment. Accept only the test guest's exact addresses.
#include <stdint.h>
#include "layout.h"
#include "lse_common.h"
typedef uint64_t u64;
typedef volatile u64 *table;
#define READ(reg) ({ u64 v; __asm__ volatile("mrs %0, " #reg : "=r"(v)); v; })
#define BARRIER(seq) __asm__ volatile(seq ::: "memory")
static const u64 va = ALIAS;
static const u64 page = 4096;
static table const report = (table)REPORT;
extern char update_pte[];

// A restricted decoder for our guest. Never dereference a guest-supplied
// pointer outside ATOM. The upstream header supplies the LL/SC primitives.
int emulate(u64 *r,u64 pc) {
    if (pc<BASE || pc>=BASE+2048 || (pc&3)) return 0;
    uint32_t op=*(const volatile uint32_t *)pc;
    unsigned rs=(op>>16)&31, rn=(op>>5)&31, rt=op&31, size=op>>30;
    if (rs>=18 || rn>=18 || rt>=18 || r[rn]!=ATOM) return 0;
    table p=(table)ATOM;
    u64 old=0, second=0;
    if ((op&0xbfa07c00)==0x08207c00) {
        if ((rs|rt)&1) return 0;
        if (!pi3_lse_casp_aligned_try(p,size?8:4,r[rs],r[rs+1],r[rt],r[rt+1],&old,&second,8)) return 0;
        r[rs]=old; r[rs+1]=second;
    } else if ((op&0x3fa07c00)==0x08a07c00) {
        if (!pi3_lse_cas_aligned_try(p,1u<<size,r[rs],r[rt],&old,8)) return 0;
        r[rs]=old;
    } else if ((op&0x3f20fc00)==0x38208000 || (op&0x3f208c00)==0x38200000) {
        if (!pi3_lse_rmw_aligned_try(p,1u<<size,(op>>12)&15,r[rs],&old,8)) return 0;
        r[rt]=old;
    } else return 0;
    ++p[2];
    return 1;
}

static void serial(const char *msg) {
    volatile uint32_t *uart=(volatile uint32_t *)0x2ad40000;
    while (*msg) {
        unsigned retries=100000;
        while (!(uart[5]&32)) if (!--retries) return;
        uart[0]=(unsigned char)*msg++;
    }
}

static inline void link_to(u64 base, u64 addr, unsigned shift, unsigned mask, u64 child) {
    ((table)base)[(addr >> shift) & mask] = child | 3;
}

// For this experiment only, three 16 KiB guest tables, one leaf. No blocks.
static u64 walk16(u64 addr) {
    u64 root = ((table)G_L1)[(addr >> 36) & 2047];
    if (root != (G_L2|3)) return 0;
    u64 next = ((table)G_L2)[(addr >> 25) & 2047];
    if (next != (G_L3|3)) return 0;
    u64 leaf = ((table)G_L3)[(addr >> 14) & 2047];
    if (leaf != (PAGE_A|PTE_ATTR) && leaf != (PAGE_B|PTE_ATTR)) return 0;
    return leaf;
}

static int mirror(void) {
    u64 pte = walk16(va);
    table p = (table)HIGH_L3 + ((va >> 12) & 511);
    if (!pte) return 1;
    // Break before make. Exclude stale translations for all four subpages.
    for (int i=0; i<4; ++i) p[i] = 0;
    BARRIER("dsb ishst; tlbi vmalls12e1is; dsb ish; isb");
    for (int i=0; i<4; ++i) p[i] = pte + i*page;
    BARRIER("dsb ishst; isb");
    return 0;
}

int prepare(void) {
    for (u64 addr=REPORT; addr<S2_L3+page; addr+=8) *(table)addr=0;
    report[0]=0x4131524b;
    ((table)ATOM)[2]=0;
    serial("[A1] UART0 EL2\r\n");
    link_to(G_L1,va,36,2047,G_L2);
    link_to(G_L2,va,25,2047,G_L3);
    *(table)G_SLOT = PAGE_A | PTE_ATTR;
    for (int i=0; i<4; ++i) {
        *(table)(PAGE_A+i*page) = 0xa100+i;
        *(table)(PAGE_B+i*page) = 0xb200+i;
    }
    // The lower half maps the 2 MiB window 1:1, restricted by stage 2.
    link_to(LOW_L0,BASE,39,511,LOW_L1);
    link_to(LOW_L1,BASE,30,511,LOW_L2);
    ((table)LOW_L2)[(BASE>>21)&511] = BASE | 0x701;
    link_to(HIGH_L0,va,39,511,HIGH_L1);
    link_to(HIGH_L1,va,30,511,HIGH_L2);
    link_to(HIGH_L2,va,21,511,HIGH_L3);
    u64 leaf = walk16(va);
    if (!leaf) return 3;
    for (int i=0; i<4; ++i)
        ((table)HIGH_L3)[((va>>12)&511)+i] = leaf + i*page;
    link_to(S2_L1,BASE,30,511,S2_L2);
    link_to(S2_L2,BASE,21,511,S2_L3);
    // Stage 2 read-only. The guest page-table store must fault to EL2.
    for (u64 a=BASE; a<PAGE_B+16384; a+=page) {
        if (a<REPORT || (a>=G_L1 && a<S2_L1) || a>=PAGE_A)
            ((table)S2_L3)[(a-BASE)>>12] = a | 0x77f | (a>=REPORT ? 1ULL<<54 : 0);
    }
    for (u64 a=ATOM; a<EL1_TOP; a+=page)
        ((table)S2_L3)[(a-BASE)>>12]=a | 0x7ff | (1ULL<<54);
    BARRIER("dsb sy");
    return 0;
}

int handle(u64 x0, u64 x1, u64 x2, u64 x3, u64 x4) {
    u64 esr=READ(esr_el2), pc=READ(elr_el2);
    report[2]=esr; report[3]=pc;
    if (esr>>26 == 0x24) {
        u64 far=READ(far_el2);
        report[4]=esr; report[5]=far;
        // EL1 store to the expected RO stage-2 leaf, level 3 permission fault.
        if (report[1]!=1 || pc!=(u64)update_pte || (esr&0x7f)!=0x4f ||
            far!=G_SLOT || x2!=G_SLOT || x1!=(PAGE_B|PTE_ATTR)) return 4;
        *(table)G_SLOT=x1;
        if (mirror()) return 5;
        __asm__ volatile("msr elr_el2,%0"::"r"(pc+4));
        report[1]=2;
        return 0;
    }
    if (esr>>26 != 0x16) return 6;
    unsigned imm=esr&0xffff;
    if (imm==0x13 && report[1]==3) {
        report[12]=x0; report[13]=x1; report[14]=x2;
        if (x0!=0x51 || x1!=0x52 || x2!=6) return 10;
        report[1]=4;
        serial("[A1] EL1 remap + 6 LSE traps OK\r\n");
        return 0x55;
    }
    if (imm==0xee) {
        report[8]=x0; report[9]=x1; report[10]=x2;
        return 7;
    }
    int first=imm==0x11 && report[1]==0;
    if (!first && !(imm==0x12 && report[1]==2)) return 8;
    u64 want=first ? 0xa100 : 0xb200;
    report[first ? 6 : 7] = x0 | x1<<16 | x2<<32 | x3<<48;
    report[11]=x4;
    if (x4!=4 || x0!=want || x1!=want+1 || x2!=want+2 || x3!=want+3) return 9;
    report[1]=first ? 1 : 3;
    return 0;
}
