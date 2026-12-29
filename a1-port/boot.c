// SPDX-License-Identifier: MIT
// A1 EL2 early boot monitor. Guest text is loaded unchanged from host pages.
#include "a1vm.h"
typedef uint64_t u64;
typedef uint32_t u32;
#define MMIO(a) (*(volatile u32 *)(uintptr_t)(a))
#define U(off) MMIO(UART_PA+(off))
#define D(off) MMIO(0x2a701000+(off))
#define C(off) MMIO(GICC_PA+(off))
#define BIT (1u<<26)
#define BARRIER() __asm__ volatile("dsb sy;isb":::"memory")
#define TICKS 24000000UL
typedef struct {
    u64 magic,code,requests,exec_faults,data_faults,sysregs,traps,clean;
    u64 pc,esr,far,ipa,elr1,esr1,far1,vbar1;
    u64 ttbr0,ttbr1,tcr,sctlr,spsr,sp0,sp1,irq;
    u64 last_page,last_crc,first_pc,first_x0,last_op,last_val,enabled,post;
    u64 regs[31],spsr1;
} BootLog;
#define L ((volatile BootLog *)(RESULTS+256))
_Static_assert(sizeof(BootLog)==512,"boot result");
static u64 hp_ctl,hp_cval,start;
static unsigned armed;
void uart_puts_raw(const char *s) {
    while (*s) {
        u32 n=200000;
        while (!(U(20)&32)) if (!--n) return;
        U(0)=(unsigned char)*s++;
    }
}
void uart_hex_raw(u64 x) {
    char s[17];
    s[16]=0;
    for (int i=15;i>=0;i--,x>>=4) s[i]="0123456789abcdef"[x&15];
    uart_puts_raw(s);
}
static void field(const char *label,u64 v) {
    uart_puts_raw(label); uart_hex_raw(v);
}
static void line(const char *label,u64 v) {
    field(label,v); uart_puts_raw("\r\n");
}
static int nibble(u64 end) {
    for (;;) {
        u32 s=U(20);
        if ((s&0x1e) || REG(cntpct_el0)>end) return -1;
        if (s&1) {
            u32 v=U(0)&255;
            if (v>='0' && v<='9') return v-'0';
            if (v>='A' && v<='F') return v-'A'+10;
            return -1;
        }
    }
}
// One frame, exactly 4096 bytes plus transport CRC. No host-provided addresses.
static int receive(u64 pa) {
    if ((pa&4095) || !((pa>=GUEST_CODE && pa<XNU_END) ||
        (pa>=XNU_DT && pa<XNU_DT+9*4096) || pa==XNU_ARGS)) return 0;
    if (L->requests>=512 || REG(cntpct_el0)-start>TICKS*90) return 0;
    L->last_page=pa;
    line("@A1P ",pa);
    u64 end=REG(cntpct_el0)+TICKS*3;
    u32 crc=~0u,expected=0;
    volatile unsigned char *dst=(volatile unsigned char *)pa;
    for (unsigned i=0;i<4100;i++) {
        int a=nibble(end),b=nibble(end);
        if (a<0 || b<0) return 0;
        u32 v=(a<<4)|b;
        if (i<4096) {
            dst[i]=v;
            crc^=v;
            for (int j=0;j<8;j++) crc=(crc>>1)^((crc&1)?0xedb88320u:0);
        } else expected=(expected<<8)|v;
    }
    L->last_crc=~crc;
    if (~crc!=expected) return 0;
    ++L->requests;
    for (u64 p=pa;p<pa+4096;p+=64) __asm__ volatile("dc cvau,%0"::"r"(p):"memory");
    __asm__ volatile("dsb ish":::"memory");
    for (u64 p=pa;p<pa+4096;p+=64) __asm__ volatile("ic ivau,%0"::"r"(p):"memory");
    BARRIER();
    return 1;
}
static int page_in(u64 pa) {
    if (pa<GUEST_CODE || pa>=XNU_END || (pa&4095)) return 0;
    volatile u64 *leaf=(volatile u64 *)S2_L3_BASE+((pa-S2_FIRST)>>12);
    if (*leaf || !receive(pa)) return 0;
    *leaf=pa|((pa>=XNU_TEXT && pa<XNU_TEXT_END)?0x77f:0x7ff|(1ULL<<54));
    __asm__ volatile("dsb ishst;tlbi ipas2e1is,%0;dsb ish;tlbi vmalle1is;dsb ish;isb"
                     ::"r"(pa>>12):"memory");
    return 1;
}
static void off(void) {
    __asm__ volatile("msr cnthp_ctl_el2,xzr;isb":::"memory");
}
void arm_deadline(void) {
    __asm__ volatile("msr cnthp_tval_el2,%0;msr cnthp_ctl_el2,%1;isb"
                     ::"r"(TICKS/4),"r"(1ULL):"memory");
}
void prepare_guest(void) {
    for (unsigned i=0;i<64;i++) ((volatile u64 *)L)[i]=0;
    REPORT->magic=0x41314b43;
    L->magic=0x41314254;
    L->code=1;
    L->enabled=D(0x100);
    hp_ctl=REG(cnthp_ctl_el2);
    hp_cval=REG(cnthp_cval_el2);
    if ((hp_ctl&1) || (REG(cntv_ctl_el0)&1) || ((D(0x100)|D(0x200)|D(0x300))&BIT) ||
        !(D(0)&1) || C(0)!=1 || !C(4) || C(0x18)!=1023 ||
        REG(cntfrq_el0)!=TICKS || (REG(dczid_el0)&31)!=4 ||
        REG(midr_el1)!=0x410fd034ULL || (U(20)&1)) a1_stop();
    uart_puts_raw("[A1] EL2 RAM pager v1\r\n");
    // Never let the guest read leftover RAM from the previous Linux session.
    for (u64 a=GUEST_BASE;a<GUEST_END;a+=64) __asm__ volatile("dc zva,%0"::"r"(a):"memory");
    BARRIER();
    shadow_reset();
    start=REG(cntpct_el0);
    L->code=2;
    if (!receive(XNU_ARGS)) a1_stop();
    for (u64 pa=XNU_DT;pa<XNU_DT+9*4096;pa+=4096) if (!receive(pa)) a1_stop();
    volatile u64 *args=(volatile u64 *)XNU_ARGS;
    if (args[0]!=0x20002 || args[1]!=0xfffffe0006f04000ULL ||
        args[2]!=GUEST_BASE || args[3]!=GUEST_END-GUEST_BASE ||
        args[4]!=0x68400000 || args[12]!=args[1]+XNU_DT-GUEST_BASE ||
        MMIO(XNU_ARGS+0x68)!=35360) a1_stop();
    armed=1;
    D(0x100)=BIT;
    BARRIER();
    L->code=3;
    if (!(D(0x100)&BIT)) a1_stop();
    line("[A1] EL1 entry ",XNU_ENTRY);
}
static void save(TrapFrame *t) {
    L->pc=t->elr; L->spsr=t->spsr;
    L->elr1=REG(elr_el1); L->esr1=REG(esr_el1); L->far1=REG(far_el1);
    L->vbar1=REG(vbar_el1); L->spsr1=REG(spsr_el1);
    L->ttbr0=REG(ttbr0_el1); L->ttbr1=REG(ttbr1_el1);
    L->tcr=REG(tcr_el1); L->sctlr=REG(sctlr_el1);
    L->sp0=REG(sp_el0); L->sp1=REG(sp_el1);
    for (int i=0;i<31;i++) L->regs[i]=t->x[i];
}
int irq_forward(TrapFrame *t) {
    save(t);
    L->irq=C(0x18);
    if (L->irq==26) {
        u32 iar=C(12);
        off();
        BARRIER();
        if (iar<1020) C(16)=iar;
        BARRIER();
    }
    return 0x71;
}
int vm_trap(TrapFrame *t) {
    off();
    save(t);
    L->esr=REG(esr_el2); L->far=REG(far_el2);
    u64 esr=L->esr;
    u32 ec=esr>>26;
    if (!L->traps) { L->first_pc=t->elr; L->first_x0=t->x[0]; }
    if (++L->traps>500000 || REG(cntpct_el0)-start>90*TICKS) return 0x72;
    if ((ec==0x20 || ec==0x24) && (esr&0x43f)==7) {
        u64 pa=(REG(hpfar_el2)&0xfffffffff0ULL)<<8;
        L->ipa=pa|(L->far&4095);
        if (ec==0x20) ++L->exec_faults; else ++L->data_faults;
        if (pa<GUEST_CODE || pa>=XNU_END) return 0x73;
        if (!page_in(pa)) return 0x74;
    } else if (ec==0x18) {
        u32 rt=(esr>>5)&31;
        L->last_op=esr;
        L->last_val=rt<31?t->x[rt]:0;
        if (++L->sysregs<=20) {
            field("[A1] SYS ",t->elr);
            field(" esr ",esr); line(" val ",L->last_val);
        }
        if (!shadow_mmu_handle_sysreg(t,esr&0x1ffffff)) return 0x75;
    } else if (ec==0x24) {
        if (!shadow_mmu_handle_s2_dabt(t,esr,L->far)) return 0x76;
    } else {
#ifdef A1_WALK
        // The original stop is terminal. Inspect only the translation state,
        // with no response to the HVC and no return to guest execution.
        if (esr==0x5a000000 && t->elr==0x65ed4354 && L->requests==31 &&
            L->traps==28 && !(L->sctlr&1) && L->first_pc==XNU_ENTRY) {
            extern void a1_walk(void);
            a1_walk();
        }
#endif
        return 0x77;
    }
    arm_deadline();
    return 0;
}
u64 irq_cleanup(u64 rc) {
    if (armed) {
        armed=0;
        off(); D(0x180)=BIT;
        BARRIER();
        D(0x280)=BIT;
        __asm__ volatile("msr cnthp_cval_el2,%0;msr cnthp_ctl_el2,%1;isb"
                         ::"r"(hp_cval),"r"(hp_ctl):"memory");
        BARRIER();
        L->post=D(0x100);
        L->clean=L->post==L->enabled && !((D(0x200)|D(0x300))&BIT) &&
            REG(cnthp_cval_el2)==hp_cval && (REG(cnthp_ctl_el2)&3)==(hp_ctl&3);
    }
    field("[A1] STOP ",rc); field(" pc ",L->pc); line(" esr ",L->esr);
    field("[A1] EL1 elr ",L->elr1); field(" esr ",L->esr1); line(" vbar ",L->vbar1);
    field("[A1] phase ",L->code); field(" pages ",L->requests); line(" restore ",L->clean);
    return rc;
}
