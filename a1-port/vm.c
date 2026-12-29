// SPDX-License-Identifier: MIT
#include "a1vm.h"
typedef uint64_t u64;
#define TABLE(a) ((volatile u64 *)(uintptr_t)(a))
extern const unsigned char guest_begin[],guest_end[];

void uart_puts_raw(const char *text) {
    volatile uint32_t *uart=(volatile uint32_t *)0x2ad40000;
    for (;*text;text++) {
        unsigned timeout=100000;
        while (!(uart[5]&0x20)) if (!--timeout) return;
        uart[0]=(unsigned char)*text;
    }
}
void uart_hex_raw(u64 n) {
    char text[17];
    for (int i=15;i>=0;i--,n>>=4) text[i]="0123456789abcdef"[n&15];
    text[16]=0;
    uart_puts_raw(text);
}
static void zero16(u64 pa) {
    for (unsigned i=0;i<2048;i++) TABLE(pa)[i]=0;
}
static void user_map(u64 root,u64 l2,u64 l3,u64 data) {
    TABLE(root)[0]=l2|3;
    TABLE(l2)[GUEST_CODE>>25]=(GUEST_CODE&0xfe000000)|0x701;
    TABLE(l2)[DATA_B>>25]=(DATA_B&0xfe000000)|0x701;
    TABLE(l2)[LOW_VA>>25]=l3|3;
#ifdef A1_IRQ
    // Device-nGnRnE under MAIR index 1. Stage 2 only maps GICV.
    TABLE(l2)[GICC_PA>>25]=0x006000002a000705ULL;
#endif
    TABLE(l3)[0]=data|0xf03;
}
void prepare_guest(void) {
    REPORT->magic=0x4131564d;
    uart_puts_raw("[A1] EL2 dynamic 16K -> 4K\r\n");
    shadow_reset();
#ifdef A1_IRQ
    if (!irq_prepare()) a1_stop();
#endif
    for (u64 pa=ROOT_H;pa<=L3_B;pa+=16384) zero16(pa);
    zero16(TABLE_EXTRA);
    for (unsigned i=0;i<4;i++) {
        TABLE(DATA_A)[i*512]=0xa00+i;
        TABLE(DATA_B)[i*512]=0xb00+i;
    }
    user_map(ROOT_A,L2_A,L3_A,DATA_A);
    user_map(ROOT_B,L2_B,L3_B,DATA_B);
#ifdef A1_USER
    if (!user_load()) a1_stop();
#endif
    TABLE(ROOT_H)[(GUEST_VA>>36)&2047]=L2_H|3;
    TABLE(L2_H)[(GUEST_VA>>25)&2047]=L3_H|3;
    TABLE(L3_H)[(GUEST_VA>>14)&2047]=GUEST_CODE|0x783;
    TABLE(L3_H)[(GUEST_DATA>>14)&2047]=DATA_A|0x703;
    const u64 length=(uintptr_t)guest_end-(uintptr_t)guest_begin;
    volatile unsigned char *dest=(volatile unsigned char *)GUEST_CODE;
    for (u64 i=0;i<length;i++) dest[i]=guest_begin[i];
    for (u64 p=GUEST_CODE;p<GUEST_CODE+length;p+=64)
        __asm__ volatile("dc cvau,%0"::"r"(p):"memory");
    __asm__ volatile("dsb ish":::"memory");
    for (u64 p=GUEST_CODE;p<GUEST_CODE+length;p+=64)
        __asm__ volatile("ic ivau,%0"::"r"(p):"memory");
    __asm__ volatile("dsb ish; isb":::"memory");
    REPORT->ticks=REG(cntpct_el0);
}

static int from_guest(TrapFrame *t,unsigned id) {
    REPORT->hvc++;
    switch (id) {
    case 0x21:
        REPORT->high_pc=t->elr-4;
        REPORT->hw_tcr=REG(tcr_el1);
        if (t->elr<GUEST_VA || t->elr>=GUEST_VA+2048 || REPORT->hw_tcr!=0x2b1113511ULL) return 0;
        uart_puts_raw("[A1] EL1 high VA reached\r\n");
        return 1;
    case 0x22:
        REPORT->detail[4]=t->x[16]; REPORT->detail[5]=t->x[17];
        if ((t->x[16]>>26)!=0x25 || (t->x[16]&63)!=7 || t->x[17]!=EXTRA_VA) return 0;
        REPORT->fault_acks++;
        return 1;
    case 0x23:
        REPORT->samples=t->x[0];
        REPORT->ticks=REG(cntpct_el0)-REPORT->ticks;
        if (t->x[1]!=4 || t->x[0]!=N_ROUNDS || REPORT->fault_acks!=1 ||
            REPORT->roots_built!=3 || REPORT->root_loads!=N_ROUNDS-1 ||
            REPORT->tlbi!=3+N_ROUNDS || REPORT->pt_writes!=5+2*N_ROUNDS ||
            REPORT->guest_tcr!=TCR16 || REPORT->hvc!=3) return 0;
        uart_puts_raw("[A1] roots + TLBI + fault return + 128 remaps OK\r\n");
#ifdef A1_IRQ
        return 1;
    case 0x24:
        return irq_verify(t) ? 2 : 0;
#elif defined(A1_USER)
        t->x[0]=TABLE(USER_RESULT)[2];
        return 1;
    case 0x25:
        return user_trap(t);
#else
        return 2;
#endif
    default:
        REPORT->guest_err=id;
        return 0;
    }
}

int vm_trap(TrapFrame *t) {
    const u64 esr=REG(esr_el2),far=REG(far_el2);
    const unsigned ec=esr>>26;
    REPORT->stage=t->x[14]; REPORT->test_index=t->x[15];
    REPORT->esr=esr; REPORT->pc=t->elr;
    if (ec==0x18) {
        REPORT->sysregs++;
        if (shadow_mmu_handle_sysreg(t,esr&0x1ffffff)) return 0;
    } else if (ec==0x24) {
#ifdef A1_IRQ
        if (uart_mmio(t,esr,far)) return 0;
#endif
        REPORT->far=far;
        if (shadow_mmu_handle_s2_dabt(t,esr,far)) return 0;
    } else if (ec==0x16) {
        int rc=from_guest(t,esr&0xffff);
        if (rc==1) return 0;
        if (rc==2) return 0x55;
    }
    REPORT->failed++;
    REPORT->detail[0]=t->x[0]; REPORT->detail[1]=t->x[1];
    REPORT->detail[2]=t->x[16]; REPORT->detail[3]=t->x[17];
    REPORT->detail[6]=t->x[11];
    uart_puts_raw("[A1] stopped, ESR="); uart_hex_raw(esr);
    uart_puts_raw(" at "); uart_hex_raw(t->elr); uart_puts_raw("\r\n");
    return 2;
}
