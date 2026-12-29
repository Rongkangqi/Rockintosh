// SPDX-License-Identifier: MIT
// Single known test image. This monitor is not a general Mach-O loader.
#include "a1vm.h"
#include "lse_common.h"
typedef uint64_t u64;
typedef uint32_t u32;
typedef struct {
    u64 magic,status,entry,filesize,svc,lse,denials,exit_code;
    u64 esr,pc,far,load_esr,store_esr,exec_esr,first,second;
} UserReport;
_Static_assert(sizeof(UserReport)==128,"user result");
#define R ((volatile UserReport *)USER_RESULT)
#define PAGE(a) ((volatile u64 *)(uintptr_t)(a))
extern const unsigned char macho_start[],macho_end[];
static u32 le32(const unsigned char *p) {
    return p[0]|((u32)p[1]<<8)|((u32)p[2]<<16)|((u32)p[3]<<24);
}
static u64 le64(const unsigned char *p) {
    return le32(p)|((u64)le32(p+4)<<32);
}

// Parse only LC_MAIN and the one-page __TEXT segment of our own executable.
int user_load(void) {
    for (unsigned i=0;i<16;i++) PAGE(USER_RESULT)[i]=0;
    R->magic=0x41315553;
    R->status=1;
    const unsigned char *p=macho_start;
    u64 len=(uintptr_t)macho_end-(uintptr_t)p;
    R->filesize=len;
    if (len<16384 || le32(p)!=0xfeedfacf || le32(p+4)!=0x0100000c ||
        le32(p+12)!=2 || le32(p+20)>16384-32) return 0;
    u32 n=le32(p+16),end=32+le32(p+20),off=32;
    u64 pc=0;
    int found=0;
    for (u32 i=0;i<n;i++) {
        if (end-off<8) return 0;
        const unsigned char *c=p+off;
        u32 cmd=le32(c), sz=le32(c+4);
        if (sz<8 || (sz&7) || sz>end-off) return 0;
        if (cmd==0x19 && sz>=72 && le64(c+8)==0x545845545f5fULL) {
            if (found++ || le64(c+24)!=USER_VA || le64(c+32)!=16384 ||
                le64(c+40)!=0 || le64(c+48)!=16384 || le32(c+60)!=5) return 0;
        } else if (cmd==0x80000028) {
            if (pc || sz!=24) return 0;
            pc=le64(c+8);
        }
        off+=sz;
    }
    if (off!=end || !found || pc<end || pc>=16384 || (pc&3)) return 0;
    R->entry=USER_VA+pc;
    for (unsigned i=0;i<2048;i++) {
        PAGE(USER_L3)[i]=0;
        PAGE(USER_TEXT)[i]=le64(p+i*8);
    }
    for (u64 a=USER_TEXT;a<USER_TEXT+16384;a+=64)
        __asm__ volatile("dc cvau,%0"::"r"(a):"memory");
    __asm__ volatile("dsb ish":::"memory");
    for (u64 a=USER_TEXT;a<USER_TEXT+16384;a+=64)
        __asm__ volatile("ic ivau,%0"::"r"(a):"memory");
    // Root A is active at the end of the even number of remaps.
    PAGE(L2_A)[USER_VA>>25]=USER_L3|3;
    PAGE(USER_L3)[0]=(1ULL<<53)|USER_TEXT|0xfc3; // user RX, PXN
    PAGE(L3_A)[0]=(3ULL<<53)|DATA_A|0xf43; // user RW, UXN+PXN
    __asm__ volatile("dsb ish; isb":::"memory");
    R->status=2;
    return 1;
}

// Ask hardware about the current user mapping, including access rights.
static u64 translate(u64 va,int write) {
    u64 saved=REG(par_el1),par;
    if (write) __asm__ volatile("at s1e0w,%0"::"r"(va):"memory");
    else __asm__ volatile("at s1e0r,%0"::"r"(va):"memory");
    __asm__ volatile("isb\nmrs %0,par_el1\nmsr par_el1,%1"
                     :"=&r"(par):"r"(saved):"memory");
    if (par&1) return 0;
    return (par&0x0000fffffffff000ULL)|(va&4095);
}
static int code(u64 pc) {
    return pc>=R->entry && pc<USER_VA+16384 && !(pc&3) &&
           translate(pc,0)==USER_TEXT+(pc-USER_VA);
}
static int atomic_op(u64 *x,u64 pc) {
    u32 op=*(const volatile u32 *)(USER_TEXT+(pc-USER_VA));
    unsigned rs=(op>>16)&31,rt=op&31,rn=(op>>5)&31;
    if (rn!=8 || rs>=16 || rt>=16 || x[rn]!=LOW_VA ||
        translate(LOW_VA,1)!=DATA_A || translate(LOW_VA,0)!=DATA_A) return 0;
    volatile u64 *p=PAGE(DATA_A);
    u64 old,second;
    if ((op&0xffe0fc00u)==0xf8e00000u) {
        if (!pi3_lse_rmw_aligned_try(p,8,0,x[rs],&old,8)) return 0;
        x[rt]=old;
    } else if ((op&0xffe0fc00u)==0xc8e0fc00u) {
        if (!pi3_lse_cas_aligned_try(p,8,x[rs],x[rt],&old,8)) return 0;
        x[rs]=old;
    } else if ((op&0xffe0fc00u)==0x4860fc00u && !((rs|rt)&1)) {
        if (!pi3_lse_casp_aligned_try(p,8,x[rs],x[rs+1],x[rt],x[rt+1],&old,&second,8)) return 0;
        x[rs]=old; x[rs+1]=second;
    } else return 0;
    R->lse++;
    return 1;
}
static int resume(u64 pc) {
    __asm__ volatile("msr elr_el1,%0"::"r"(pc):"memory");
    return 1;
}
int user_trap(TrapFrame *tf) {
    u64 esr=REG(esr_el1),pc=REG(elr_el1),far=REG(far_el1),*x=tf->x;
    R->pc=pc; R->esr=esr; R->far=far;
    if ((REG(spsr_el1)&31)!=0 || R->lse>67 || R->svc>2 || R->denials>3) return 0;
    u32 ec=esr>>26;
    if (ec==0x20 && R->denials==2 && pc==LOW_VA && far==LOW_VA &&
        (esr&63)==15 && code(x[30])) {
        R->exec_esr=esr;
        x[10]=++R->denials;
        return resume(x[30]);
    }
    if (!code(pc)) return 0;
    if (!ec && atomic_op(x,pc)) return resume(pc+4);
    if (ec==0x24 && (esr&63)==15) {
        if (R->denials==0 && far==GUEST_DATA && !(esr&64)) R->load_esr=esr;
        else if (R->denials==1 && far==USER_VA && (esr&64)) R->store_esr=esr;
        else return 0;
        x[10]=++R->denials;
        return resume(pc+4);
    }
    if (ec!=0x15 || (esr&0xffff)!=0x80) return 0;
    R->svc++;
    if (x[16]==4 && R->svc==1 && x[0]==1 && x[2]==24 &&
        x[1]>=R->entry && x[1]<=USER_VA+16384-24 &&
        translate(x[1],0)==USER_TEXT+x[1]-USER_VA) {
        char msg[25];
        for (unsigned i=0;i<24;i++) msg[i]=*(volatile char *)(USER_TEXT+x[1]-USER_VA+i);
        msg[24]=0;
        uart_puts_raw(msg); x[0]=24;
        return 1;
    }
    if (x[16]!=1 || R->svc!=2) return 0;
    R->exit_code=x[0]; R->first=PAGE(DATA_A)[0]; R->second=PAGE(DATA_A)[1];
    if (x[0] || R->denials!=3 || R->lse!=67 || R->first!=0x135 || R->second!=0x246) return 0;
    R->status=0;
    uart_puts_raw("[A1] EL0 + 3 permission faults + 67 LSE traps OK\r\n");
    return 2;
}
