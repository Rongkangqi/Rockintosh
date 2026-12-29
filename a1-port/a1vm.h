// SPDX-License-Identifier: MIT
// Physical layout for the single-core A1 EL2 monitor. End addresses exclusive.
#define MONITOR       0x50c00000
#define RESULTS       0x50c18000
#define S2_L1_PA      0x51800000
#define S2_L2_1       0x51801000
#define S2_L2_2       0x51802000
#define S2_L3_BASE    0x51804000
#define PT_META_PA    0x51b00000
#define POOL_INFO_PA  0x51b80000
#define L3_MIRRORS_PA 0x51ba0000
#define SHADOW_POOL_PA  0x54000000
#define SHADOW_POOL_END 0x56000000
#define MIRROR_END    0x51c00000
#define GUEST_BASE    0x62f04000
#define GUEST_END     0xa2f04000
#define S2_FIRST      0x62e00000
#define GUEST_CODE    0x63004000
#define GUEST_VA      0xfffffe0007004000
#define ROOT_H        0x63010000
#define L2_H          0x63014000
#define L3_H          0x63018000
#define ROOT_A        0x6301c000
#define L2_A          0x63020000
#define L3_A          0x63024000
#define ROOT_B        0x63028000
#define L2_B          0x6302c000
#define L3_B          0x63030000
#define DATA_A        0x63040000
#define DATA_B        0x82004000
#define TABLE_EXTRA   0x82008000
#define GUEST_DATA    0xfffffe0006000000
#define LOW_VA        0x30000000
#define EXTRA_VA      0x32000000
#define N_ROUNDS      128
#define GICC_PA       0x2a702000
#define UART_PA       0x2ad40000
#define IRQ_ROUNDS    16
#define IRQ_TICKS     24000
#define USER_VA       0x100000000
#define USER_TEXT     0x63044000
#define USER_L3       0x63048000
#define USER_RESULT   0x50c18100
#define XNU_ENTRY     0x65ed0480
#define XNU_TEXT      0x63f98000
#define XNU_TEXT_END  0x66868000
#define XNU_END       0x67de8000
#define XNU_DT        0x68000000
#define XNU_ARGS      0x68040000
// A1=0 selects the ASID from TTBR0_EL1, which the test switches.
#define TCR16         0x27111b511

#ifndef __ASSEMBLER__
#include <stdint.h>
typedef struct { uint64_t x[31], elr, spsr; } TrapFrame;
_Static_assert(sizeof(TrapFrame)==264, "register frame");
typedef struct {
    uint64_t magic, status, esr, pc, far, ipa, hvc, sysregs;
    uint64_t tlbi, pt_writes, roots_built, root_loads, evictions, shadow_bytes;
    uint64_t high_pc, hw_tcr, samples, fault_acks, guest_tcr, failed, ticks, guest_err;
    uint64_t stage, test_index, detail[7], restore_sp;
} VmReport;
_Static_assert(__builtin_offsetof(VmReport,restore_sp)==248,"monitor stack");
#define REPORT ((volatile VmReport *)(uintptr_t)RESULTS)
#define REG(r) ({ uint64_t tmp__; __asm__ volatile("mrs %0, " #r : "=r"(tmp__)); tmp__; })
void uart_puts_raw(const char *);
void uart_hex_raw(uint64_t);
_Noreturn void a1_stop(void);
void shadow_reset(void);
int shadow_mmu_handle_sysreg(TrapFrame *,uint32_t);
int shadow_mmu_handle_s2_dabt(TrapFrame *,uint64_t,uint64_t);
void shadow_mmu_sync_active_roots(void);
#ifdef A1_USER
int user_load(void);
int user_trap(TrapFrame *);
#endif
#ifdef A1_IRQ
int irq_prepare(void);
int irq_verify(TrapFrame *);
int uart_mmio(TrapFrame *,uint64_t,uint64_t);
#endif
// Only guest-owned memory for this boot profile. No low firmware or host MMIO.
static inline int allowed_ram(uint64_t pa) {
#ifdef A1_BOOT
    return pa>=GUEST_BASE && pa<GUEST_END;
#else
    return (pa>=0x63000000 && pa<0x63200000) ||
           (pa>=0x82000000 && pa<0x82200000);
#endif
}
static inline int valid_table(uint64_t pa) {
    return !(pa & 0x3fff) && pa>=GUEST_BASE && pa<=GUEST_END-0x4000 &&
           allowed_ram(pa) && allowed_ram(pa+0x3fff) && pa!=GUEST_CODE;
}
#endif
