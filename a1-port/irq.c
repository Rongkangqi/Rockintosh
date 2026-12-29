// SPDX-License-Identifier: MIT
// RK3576, GIC-400. Only the banked virtual timer PPI on the boot CPU.
#include "a1vm.h"
#define GICD 0x2a701000
#define GICH 0x2a704000
#define GICV 0x2a706000
#define L2_IO 0x51803000
#define L3_IO 0x51a06000
#define MMIO(pa) (*(volatile uint32_t *)(uintptr_t)(pa))
#define H(i) MMIO(GICH+(i))
#define C(i) MMIO(GICC_PA+(i))
#define D(i) MMIO(GICD+(i))
#define BARRIER() __asm__ volatile("dsb sy\nisb" ::: "memory")
#define PPI (1u<<27)
typedef uint64_t u64;
typedef struct {
    u64 magic,rc,phys_count,virt_count,phys_id,virt_id,max_ticks,total_ticks;
    u64 uart_reads,uart_writes,hppir,ctl,lr,pre_enable,post_enable,clean;
} IrqReport;
_Static_assert(sizeof(IrqReport)==128,"irq result");
#define R ((volatile IrqReport *)(RESULTS+256))
static uint32_t saved_vmcr, saved_lr, saved_ctl;
static u64 saved_cval;
static int configured;

int irq_prepare(void) {
    for (unsigned i=0;i<16;i++) ((volatile u64 *)R)[i]=0;
    R->magic=0x41314952;
    R->rc=1;
    saved_ctl=REG(cntv_ctl_el0);
    saved_cval=REG(cntv_cval_el0);
    R->ctl=saved_ctl;
    saved_vmcr=H(8);
    saved_lr=H(0x100);
    R->pre_enable=D(0x100);
    // Refuse to repurpose any interface already in use.
    if ((saved_ctl&1) || (R->pre_enable&PPI) || ((D(0x200)|D(0x300))&PPI) ||
        (H(4)&63)!=3 || H(0)!=0 || H(0xf0)!=0 || H(0x30)!=15 ||
        C(0)!=1 || !C(4) || C(0x18)!=1023 || !(D(0)&1) ||
        REG(cntfrq_el0)!=24000000) {
        uart_puts_raw("[A1] IRQ preconditions not met\r\n");
        return 0;
    }
    // Map the virtual CPU interface, never the distributor or physical CPU interface.
    volatile u64 *l2=(volatile u64 *)L2_IO,*l3=(volatile u64 *)L3_IO;
    for (unsigned i=0;i<512;i++) l2[i]=l3[i]=0;
    l3[(GICC_PA>>12)&511]=(1ULL<<54)|GICV|0x7c3;
    l2[(GICC_PA>>21)&511]=L3_IO|3;
    ((volatile u64 *)S2_L1_PA)[0]=L2_IO|3;
    configured=1;
    H(8)=0xf8000001; // group 0, PMR=0xf8
    H(0)=1;
    D(0x100)=PPI;
    BARRIER();
    R->rc=2;
    return (D(0x100)&PPI)!=0 && (H(8)&1);
}

// A tiny transmit-only view of the DW UART. A 32-bit status read or data
// write must fault on the guest's L2 hole. No physical UART registers exposed.
int uart_mmio(TrapFrame *t,u64 esr,u64 far) {
    if ((esr&0x1c004bf)!=0x1800006 || (far!=UART_PA && far!=UART_PA+20)) return 0;
    if (((REG(hpfar_el2)&0xfffffffff0ULL)<<8)!=UART_PA) return 0;
    unsigned rt=(esr>>16)&31;
    if (rt>=31) return 0;
    if (far==UART_PA+20 && !(esr&64)) {
        t->x[rt]=0x60;
        R->uart_reads++;
    } else if (far==UART_PA && (esr&64) && R->uart_writes<128) {
        char out[2]={(char)t->x[rt],0};
        uart_puts_raw(out);
        R->uart_writes++;
    } else return 0;
    t->elr+=4;
    return 1;
}

int irq_forward(void) {
    R->hppir=C(0x18);
    R->ctl=REG(cntv_ctl_el0);
    if (R->hppir!=27 || (R->ctl&7)!=5 || R->phys_count>=IRQ_ROUNDS) return 0x61;
    uint32_t iar=C(0xc);
    R->phys_id=iar;
    __asm__ volatile("msr cntv_ctl_el0,%0\nisb" :: "r"(3ULL) : "memory");
    BARRIER();
    if (iar<1020) C(0x10)=iar;
    BARRIER();
    if (iar!=27 || H(0x30)!=15) return 0x62;
    H(0x100)=(1u<<28)|27; // software, pending, group 0, virtual INTID 27
    BARRIER();
    R->lr=H(0x100);
    R->phys_count++;
    return 0;
}

int irq_verify(TrapFrame *t) {
    R->virt_count=t->x[0]; R->virt_id=t->x[1];
    R->max_ticks=t->x[2]; R->total_ticks=t->x[3];
    if (R->virt_count!=IRQ_ROUNDS || R->phys_count!=IRQ_ROUNDS ||
        R->virt_id!=27 || R->phys_id!=27 || R->max_ticks<IRQ_TICKS ||
        R->total_ticks<IRQ_ROUNDS*IRQ_TICKS || H(0x30)!=15 || H(0xf0) ||
        R->uart_reads!=R->uart_writes || R->uart_reads!=sizeof("[EL1] UART0 via stage 2\r\n")-1 ||
        (REG(cntv_ctl_el0)&1)) return 0;
    R->rc=0;
    return 1;
}

u64 irq_cleanup(u64 rc) {
    if (!configured) return rc;
    configured=0;
    __asm__ volatile("msr cntv_ctl_el0,xzr\nisb" ::: "memory");
    D(0x180)=PPI;
    BARRIER();
    D(0x280)=PPI;
    H(0)=0;
    H(0x100)=saved_lr;
    H(0xf0)=0;
    H(8)=saved_vmcr;
    __asm__ volatile("msr cntv_cval_el0,%0\nmsr cntv_ctl_el0,%1\nisb"
                     :: "r"(saved_cval),"r"((u64)saved_ctl) : "memory");
    BARRIER();
    R->post_enable=D(0x100);
    R->clean=R->pre_enable==R->post_enable && !((D(0x200)|D(0x300))&PPI) &&
        H(0)==0 && H(0x30)==15 && H(8)==saved_vmcr && H(0x100)==saved_lr &&
        !H(0xf0) && REG(cntv_cval_el0)==saved_cval && (REG(cntv_ctl_el0)&3)==(saved_ctl&3);
    if (!R->clean) return 0x63;
    if (rc==0x55) uart_puts_raw("[A1] 16 timer IRQs -> GICV -> EL1 + restore OK\r\n");
    return rc;
}
