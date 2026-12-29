// SPDX-License-Identifier: MIT
// Terminal EL2 diagnostic. Address-translation instructions do not transfer
// data to/from the target address and never enter the EL1 guest.
#include "a1vm.h"
typedef uint64_t u64;
#define ROOTS 0x638a8000ULL
#define FIRST 0x62000000ULL
#define LIMIT 0xa0000000ULL
#define BIAS  (0xfffffe0006000000ULL-FIRST)
#define W ((volatile Walk *)(uintptr_t)(RESULTS+0x300))
#define SYNC() __asm__ volatile("dsb sy;isb":::"memory")
typedef struct {
    u64 magic,phase,ticks,bad;
    u64 table_words,blocks,guest_tcr,hw_tcr;
    u64 low,high,sctlr,hcr;
    u64 one[2],read[2],write[2],table[2],code[2],lazy[2],gap[2],outside[2];
    u64 first_va,first_pa,first_par,first_kind;
} Walk;
_Static_assert(sizeof(Walk)==256,"walk report");

// Check all four guest tables before deriving any shadow from them.
// Bootstrap blocks are 32 MiB, have AF set and are UXN.
static int tables(void) {
    const volatile u64 *words=(const volatile u64 *)(uintptr_t)ROOTS;
    for (unsigned i=0;i<8192;i++) {
        u64 expected=0;
        if (!i) expected=ROOTS+0x8003;
        if (i==0x7f00/8) expected=ROOTS+0xc003;
        unsigned k=i-(i<6144 ? 0x8188/8 : 0xc018/8);
        if (k<31) {
            expected=(FIRST+((u64)k<<25))|0x40000000000601ULL;
            ++W->blocks;
        }
        if (words[i]!=expected) return 0;
        ++W->table_words;
    }
    return 1;
}

#define AT(op,va,out) __asm__ volatile("at " #op ",%1;isb;mrs %0,par_el1" \
    :"=r"(out):"r"(va):"memory")
static void wrong(u64 va,u64 pa,u64 par,u64 kind) {
    if (!W->bad++) {
        W->first_va=va;
        W->first_pa=pa;
        W->first_par=par;
        W->first_kind=kind;
    }
}
static int mapped(u64 par,u64 pa) {
    return !(par&1) && (par&0x0000fffffffff000ULL)==pa;
}
static int translation_fault(u64 par,unsigned second) {
    // S marks a stage 2 fault. PTW must be clear on a final output fault.
    return (par&0x301)==(1ULL|(second<<9)) && ((par>>3)&15)==1;
}
static int permission_fault(u64 par) {
    return (par&0x301)==0x201 && ((par>>1)&63)==15;
}
static void sweep(unsigned n) {
    u64 bias=n ? BIAS : 0;
    for (u64 pa=FIRST;pa<LIMIT;pa+=4096) {
        u64 va=pa+bias,s,r,w;
        AT(s1e1r,va,s);
        AT(s12e1r,va,r);
        AT(s12e1w,va,w);
        if (mapped(s,pa)) ++W->one[n]; else wrong(va,pa,s,1);
        // Independent of the stage-2 descriptors. The pinned 31 page
        // transcript contains four code pages, one other page and 16
        // table pages in the kernel interval, plus the ADT and arguments.
        int table=pa>=ROOTS && pa<ROOTS+65536;
        int code=pa==0x65ed0000 || pa==0x65ed4000 || pa==0x65ed5000 || pa==0x66864000;
        int lazy=pa>=GUEST_CODE && pa<XNU_END && !table && !code && pa!=0x63008000;
        if (pa<GUEST_BASE || lazy) {
            if (!translation_fault(r,1)) wrong(va,pa,r,2);
            else if (!translation_fault(w,1)) wrong(va,pa,w,3);
            else if (lazy) ++W->lazy[n];
            else ++W->gap[n];
        } else {
            if (mapped(r,pa)) ++W->read[n]; else wrong(va,pa,r,4);
            if (table || code) {
                if (!permission_fault(w)) wrong(va,pa,w,5);
                else if (table) ++W->table[n]; else ++W->code[n];
            } else if (mapped(w,pa)) ++W->write[n];
            else wrong(va,pa,w,6);
        }
    }
    for (unsigned i=0;i<2;i++) {
        u64 va=bias+(i?LIMIT:FIRST-4096),par;
        AT(s1e1r,va,par);
        if (translation_fault(par,0)) ++W->outside[n]; else wrong(va,0,par,7);
    }
}

void a1_walk(void) {
    for (unsigned i=0;i<32;i++) ((volatile u64 *)W)[i]=0;
    W->magic=0x4131574b;
    W->phase=1;
    W->guest_tcr=REPORT->guest_tcr;
    W->hw_tcr=REG(tcr_el1);
    if (!tables() || W->guest_tcr!=0x800326511a511ULL ||
        W->hw_tcr!=0x32a5112511ULL || REG(ttbr0_el1) || REG(ttbr1_el1)) return;
    W->phase=2;
    u64 saved_sctlr=REG(sctlr_el1),saved_hcr=REG(hcr_el2),saved_par=REG(par_el1);
    u64 start=REG(cntpct_el0);
    // Use the monitor's existing transition path with its own local frame.
    // Do not alter the guest's return address, GPRs or control flow.
    TrapFrame tf;
    tf.x[0]=saved_sctlr|1;
    tf.elr=0;
    if (!shadow_mmu_handle_sysreg(&tf,0x300400)) return;
    W->low=REG(ttbr0_el1);
    W->high=REG(ttbr1_el1);
    W->sctlr=REG(sctlr_el1);
    W->hcr=REG(hcr_el2);
    if (W->low!=W->high && W->low>=SHADOW_POOL_PA && W->low<SHADOW_POOL_END &&
        W->high>=SHADOW_POOL_PA && W->high<SHADOW_POOL_END && (W->sctlr&1) &&
        (W->hcr&0x1001)==1 && REPORT->roots_built==2) {
        W->phase=3;
        sweep(0);
        sweep(1);
        W->phase=4;
    }
    W->ticks=REG(cntpct_el0)-start;
    tf.x[0]=saved_sctlr;
    if (!shadow_mmu_handle_sysreg(&tf,0x300400)) return;
    __asm__ volatile("msr ttbr0_el1,xzr;msr ttbr1_el1,xzr;msr par_el1,%0;"
                     "dsb sy;isb;tlbi vmalls12e1is;dsb sy;isb"::"r"(saved_par):"memory");
    if (REG(hcr_el2)==saved_hcr && REG(sctlr_el1)==saved_sctlr &&
        !REG(ttbr0_el1) && !REG(ttbr1_el1) && REG(par_el1)==saved_par && W->phase==4)
        W->phase=5;
    SYNC();
}
