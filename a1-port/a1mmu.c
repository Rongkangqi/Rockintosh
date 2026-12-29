// SPDX-License-Identifier: MIT
// Derived from Pumila 065b68e, malum-xlate/pi3/shadow_mmu.c.
// Copyright (c) 2026 cam396. See LICENSE.pumila.
// DshanPi A1: guest-relative metadata, sparse split stage 2, no BCM devices.
// Single boot CPU, masked EL2 exceptions, one operation at a time.
#include "a1vm.h"

#define PT_NONE 0u
#define PT_L1   1u
#define PT_L2   2u
#define PT_L3   3u

typedef struct {
    uint8_t role;       /* PT_NONE, PT_L1, PT_L2, PT_L3 */
    uint8_t root_slot;  /* index into g_roots */
    uint16_t shared : 1;  /* also linked from other roots, at the same VA (the shared cache's L3s) */
    uint16_t mirror : 15; /* PT_L3: its L3Mirror */
    uint32_t va_hi36;     /* VA[46:36] (11 bits) for an L2, VA[46:25] (22 bits) for an L3 */
} GuestPtMeta;

/* A guest L3 maps 32 MiB: sixteen of our L3 pages. Every address space that links the guest's table links these same
 * pages, so each program's view of the shared cache costs pointers, not copies. A page exists exactly while some
 * shadow L2 entry points to it, and then agrees with the guest's 128 entries. 0 = no page. */
typedef struct {
    uint16_t page[16]; /* index into the pool; a free record keeps the next free one in page[0] */
} L3Mirror;
#define MAX_L3_MIRRORS ((uint32_t)((MIRROR_END - L3_MIRRORS_PA) / sizeof(L3Mirror)))

typedef struct {
    uint16_t refs;   /* shadow L2 entries that point to this page; 0 for pages that are not a mirror's */
    uint16_t mirror; /* whose page this is, and which of its sixteen */
    uint16_t part;
    uint16_t pad;
} PoolPage;
_Static_assert(((SHADOW_POOL_END - SHADOW_POOL_PA) >> 12) * sizeof(PoolPage) <= L3_MIRRORS_PA - POOL_INFO_PA, "pool info");

#define MAX_SHADOW_ROOTS 256u
typedef struct {
    uint64_t guest_pa;    /* 16 KiB aligned guest root PA (bits [47:14]) */
    uint64_t shadow_l0;   /* 4 KiB aligned hardware L0 PA */
    uint32_t last_used;   /* g_root_clock when it was last loaded */
    uint8_t is_ttbr1;
    uint8_t valid;
} ShadowRoot;

static volatile GuestPtMeta *const g_pt_meta = (volatile GuestPtMeta *)PT_META_PA;
static PoolPage *const g_pool_info = (PoolPage *)POOL_INFO_PA;
static L3Mirror *const g_l3_mirrors = (L3Mirror *)L3_MIRRORS_PA;
static uint32_t g_mirror_next; /* record 0 stays unused */
static uint32_t g_mirror_free = 0;
static ShadowRoot g_roots[MAX_SHADOW_ROOTS];
static uint32_t g_root_count = 0;
static uint32_t g_root_clock = 0;
static uint32_t g_busy_slot; /* the root whose shadow is being changed */
static uint64_t g_pool_next; /* page 0 is never used: 0 means "none" in L3Mirror */
static uint64_t g_free_head = 0;   /* freed shadow pages, linked through their first word */
static int g_free_needs_tlbi = 0;  /* a freed page or a removed block may still be in the TLB */

typedef struct {
    uint64_t guest_ttbr0, guest_ttbr1, guest_sctlr;
    uint64_t shadow_ttbr0, shadow_ttbr1;
} AddressSpace;

static AddressSpace current_space;
static uint64_t saved_tcr;
_Static_assert(PT_META_PA + ((GUEST_END-GUEST_BASE)>>14)*sizeof(GuestPtMeta)<=POOL_INFO_PA,"IPAs");
_Static_assert(S2_L3_BASE+(((GUEST_END-S2_FIRST+0x1fffff)>>21)*4096ULL)<=PT_META_PA,"S2 tables");
_Static_assert(MAX_L3_MIRRORS<65536, "mirror indexes");
_Static_assert(((SHADOW_POOL_END-SHADOW_POOL_PA)>>12)<=65536,"page indexes");
static inline uint32_t meta_index(uint64_t pa) {
    if (pa<GUEST_BASE || pa>=GUEST_END) a1_stop();
    return (uint32_t)((pa-GUEST_BASE)>>14);
}

static inline void dcache_clean_line(const void *p) {
    __asm__ volatile("dc cvac, %0" :: "r"(p) : "memory");
}

static void zero_4k(uint64_t pa) {
    volatile uint64_t *p = (volatile uint64_t *)pa;
    for (uint32_t i = 0; i < 512u; ++i) p[i] = 0ULL;
}

static int evict_root(void);

static void flush_all_cpus(void) {
    __asm__ volatile("dsb ish\ntlbi vmalle1is\ndsb ish\nisb" ::: "memory");
}

static void flush_removed(void) {
    if (g_free_needs_tlbi) flush_all_cpus();
    g_free_needs_tlbi = 0;
}

static uint64_t alloc_shadow_4k(void) {
    if (!g_free_head && g_pool_next + 0x1000ULL > SHADOW_POOL_END) (void)evict_root();
    uint64_t pa = g_free_head;
    if (pa) {
        flush_removed();
        g_free_head = *(volatile uint64_t *)pa;
    } else {
        if (g_pool_next + 0x1000ULL > SHADOW_POOL_END) {
            ++REPORT->failed;
            uart_puts_raw("[SHADOW-MMU] OUT OF SHADOW PT POOL!\n");
            a1_stop();
        }
        pa = g_pool_next;
        g_pool_next += 0x1000ULL;
        REPORT->shadow_bytes = g_pool_next - SHADOW_POOL_PA;
    }
    zero_4k(pa);
    return pa;
}

static void free_shadow_4k(uint64_t pa) {
    *(volatile uint64_t *)pa = g_free_head;
    g_free_head = pa;
    g_free_needs_tlbi = 1;
}

static inline uint32_t pool_index(uint64_t pa) { return (uint32_t)((pa - SHADOW_POOL_PA) >> 12); }
static inline uint64_t pool_pa(uint32_t index) { return SHADOW_POOL_PA + ((uint64_t)index << 12); }

static __attribute__((noreturn)) void mirror_stop(const char *why) {
    ++REPORT->failed;
    uart_puts_raw(why);
    a1_stop();
}

static uint32_t mirror_alloc(void) {
    uint32_t i = g_mirror_free;
    if (i) g_mirror_free = g_l3_mirrors[i].page[0];
    else if (g_mirror_next < MAX_L3_MIRRORS) i = g_mirror_next++;
    else mirror_stop("[SHADOW-MMU] OUT OF L3 MIRRORS!\n");
    for (uint32_t k = 0; k < 16u; ++k) g_l3_mirrors[i].page[k] = 0;
    return i;
}

static void mirror_free(uint32_t i) {
    for (uint32_t k = 0; k < 16u; ++k) {
        if (g_l3_mirrors[i].page[k]) mirror_stop("[SHADOW-MMU] DEAD L3 STILL MIRRORED!\n");
    }
    g_l3_mirrors[i].page[0] = (uint16_t)g_mirror_free;
    g_mirror_free = i;
}

static void mirror_page_unref(uint64_t pa) {
    PoolPage *info = &g_pool_info[pool_index(pa)];
    if (info->refs == 0) mirror_stop("[SHADOW-MMU] L3 MIRROR FREED TWICE!\n");
    if (--info->refs) return;
    g_l3_mirrors[info->mirror].page[info->part] = 0;
    free_shadow_4k(pa);
}

/* Unhook the table at parent[idx], if any, and free it. level is the child's: 1, 2 or 3. */
static void shadow_free_entry(uint64_t *parent, uint32_t idx, uint32_t level) {
    const uint64_t e = parent[idx];
    if (e == 0ULL) return;
    parent[idx] = 0ULL;
    dcache_clean_line(&parent[idx]);
    g_free_needs_tlbi = 1;
    if ((e & 3ULL) != 3ULL) return; /* a 2 MiB block */
    uint64_t *child = (uint64_t *)(e & 0x0000fffffffff000ULL);
    if (level == 3u) {
        mirror_page_unref((uint64_t)child);
        return;
    }
    for (uint32_t i = 0; i < 512u; ++i) shadow_free_entry(child, i, level + 1u);
    free_shadow_4k((uint64_t)child);
}

static inline uint64_t *s2_pte_ptr(uint64_t ipa) {
    if (!allowed_ram(ipa) || ipa<GUEST_BASE || ipa>=GUEST_END) return 0;
    return (uint64_t *)((uintptr_t)S2_L3_BASE+(((ipa-S2_FIRST)>>12)*8));
}

// Build only mapped L3 tables. The private monitor, ATF and OP-TEE never
// appear in this stage-2 map. The shadow pages are RO for stage-1 walks.
void shadow_reset(void) {
    g_mirror_next=1;
    g_busy_slot=MAX_SHADOW_ROOTS;
    g_pool_next=SHADOW_POOL_PA+0x1000;
    current_space.guest_sctlr=0x30d00800;
    for (uint64_t pa=PT_META_PA;pa<MIRROR_END;pa+=4096) zero_4k(pa);
    zero_4k(S2_L1_PA); zero_4k(S2_L2_1); zero_4k(S2_L2_2);
    uint64_t *l1=(uint64_t *)S2_L1_PA;
    l1[1]=S2_L2_1|3; l1[2]=S2_L2_2|3;
    for (uint64_t pa=SHADOW_POOL_PA;pa<SHADOW_POOL_END;pa+=0x200000) {
        ((uint64_t *)S2_L2_1)[(pa>>21)&511]=pa|0x77d|(1ULL<<54);
    }
    for (uint64_t pa=GUEST_BASE;pa<GUEST_END;pa+=4096) {
        uint64_t *leaf=s2_pte_ptr(pa);
        if (!leaf) continue;
        uint64_t *l2=(uint64_t *)(uintptr_t)((pa>>30)==1?S2_L2_1:S2_L2_2);
        unsigned j=(pa>>21)&511;
        if (!l2[j]) {
            uint64_t t=(uintptr_t)leaf&~4095ULL;
            zero_4k(t); l2[j]=t|3;
        }
#ifdef A1_BOOT
        // Leave the original kernel unmapped until the host supplies each page.
        *leaf=(pa>=GUEST_CODE && pa<XNU_END)?0:pa|0x7ff|(1ULL<<54);
#else
        *leaf=pa|((pa>=GUEST_CODE && pa<GUEST_CODE+16384)?0x77f:0x7ff|(1ULL<<54));
#endif
#ifdef A1_USER
        if (pa>=USER_TEXT && pa<USER_TEXT+16384) *leaf=pa|0x77f;
#endif
    }
    __asm__ volatile("dsb sy":::"memory");
}
static void s2_set_16k_ap(uint64_t pa16k, uint64_t s2ap) {
    for (uint64_t off = 0; off < 0x4000ULL; off += 0x1000ULL) {
        uint64_t *pte = s2_pte_ptr(pa16k + off);
        if (!pte) continue;
        uint64_t v = *pte;
        if ((v & 3ULL) == 0ULL) continue;
        *pte = (v & ~(3ULL << 6)) | ((s2ap & 3ULL) << 6);
        dcache_clean_line(pte);
    }
    __asm__ volatile("dsb ish" ::: "memory");
    /* Writable again: a CPU that still has the old entry faults once and drops it in s2_make_writable(). */
    if (s2ap == 3ULL) return;
    for (uint64_t off = 0; off < 0x4000ULL; off += 0x1000ULL) {
        uint64_t ipa_shifted = (pa16k + off) >> 12;
        __asm__ volatile("tlbi ipas2e1is, %0" :: "r"(ipa_shifted) : "memory");
    }
    __asm__ volatile("dsb ish\ntlbI vmalle1is\ndsb ish\nisb" ::: "memory");
}

/* After a fault on a page that needs no protection. The page may be writable already, with a stale entry here. */
static void s2_make_writable(uint64_t pa4k) {
    uint64_t *pte = s2_pte_ptr(pa4k);
    if (!pte || (*pte & 3ULL) == 0ULL) return;
    *pte |= 3ULL << 6;
    dcache_clean_line(pte);
    __asm__ volatile("dsb ish\ntlbi ipas2e1, %0\ndsb nsh\ntlbi vmalle1\ndsb nsh\nisb" :: "r"(pa4k >> 12) : "memory");
}

static uint64_t *shadow_get_or_alloc_table(uint64_t *parent, uint32_t idx) {
    uint64_t e = parent[idx];
    if ((e & 3ULL) == 3ULL) {
        return (uint64_t *)(e & 0x0000fffffffff000ULL);
    }
    uint64_t child = alloc_shadow_4k();
    parent[idx] = child | 3ULL;
    dcache_clean_line(&parent[idx]);
    return (uint64_t *)child;
}

static uint64_t *shadow_l2_for(uint64_t l0_pa, uint64_t va) {
    uint64_t *l1 = shadow_get_or_alloc_table((uint64_t *)l0_pa, (uint32_t)((va >> 39) & 0xffu));
    return shadow_get_or_alloc_table(l1, (uint32_t)((va >> 30) & 0x1ffu));
}

static void shadow_map_2m_block(uint64_t l0_pa, uint64_t va_2m, uint64_t desc_2m) {
    uint32_t l2_i = (uint32_t)((va_2m >> 21) & 0x1ffu);
    uint64_t *l2 = shadow_l2_for(l0_pa, va_2m);
    l2[l2_i] = desc_2m;
    dcache_clean_line(&l2[l2_i]);
}

static void shadow_unmap_32m(uint64_t l0_pa, uint64_t va_32m) {
    uint32_t l0_i = (uint32_t)((va_32m >> 39) & 0xffu);
    uint32_t l1_i = (uint32_t)((va_32m >> 30) & 0x1ffu);
    uint32_t l2_base = (uint32_t)((va_32m >> 21) & 0x1f0u);
    uint64_t *l0 = (uint64_t *)l0_pa;
    if ((l0[l0_i] & 3ULL) != 3ULL) return;
    uint64_t *l1 = (uint64_t *)(l0[l0_i] & 0x0000fffffffff000ULL);
    if ((l1[l1_i] & 3ULL) != 3ULL) return;
    uint64_t *l2 = (uint64_t *)(l1[l1_i] & 0x0000fffffffff000ULL);
    for (uint32_t k = 0; k < 16u; ++k) shadow_free_entry(l2, l2_base + k, 3u);
}

static void shadow_unmap_64g(uint64_t l0_pa, uint64_t va_64g) {
    uint64_t *l0 = (uint64_t *)l0_pa;
    const uint64_t e = l0[(va_64g >> 39) & 0xffu];
    if ((e & 3ULL) != 3ULL) return;
    uint64_t *l1 = (uint64_t *)(e & 0x0000fffffffff000ULL);
    const uint32_t base = (uint32_t)((va_64g >> 30) & 0x1c0u);
    for (uint32_t k = 0; k < 64u; ++k) shadow_free_entry(l1, base + k, 2u);
}

/* Convert guest 16 KiB leaf descriptor attributes to ARMv8.0 4 KiB leaf attributes.
 * Keep UXN (bit 54), PXN (bit 53), lower attrs [11:2] (nG, AF, SH, AP, NS, AttrIndx).
 * Strip Contiguous (bit 52) and upper software/IMPDEF bits [63:55].
 */
static inline uint64_t convert_leaf_attrs(uint64_t g_pte, uint64_t type_bits) {
    uint64_t upper = g_pte & ((1ULL << 54) | (1ULL << 53));
    uint64_t lower = g_pte & 0xffcULL;
    return upper | lower | type_bits;
}

/* Does this root still reach pt_pa as a table of this role at this VA? Reads the guest's own tables, which
 * cannot have changed unnoticed: they are write-protected for as long as they are linked. */
static int pt_linked(uint32_t slot, uint64_t pt_pa, uint8_t role, uint32_t va_hi36) {
    if (!g_roots[slot].valid) return 0;
    uint64_t pa = g_roots[slot].guest_pa;
    if (role == PT_L1) return pa == pt_pa;
    uint64_t e = ((const volatile uint64_t *)pa)[(role == PT_L2 ? va_hi36 : va_hi36 >> 11) & 0x7ffu];
    pa = e & 0x0000ffffffffc000ULL;
    if ((e & 3ULL) != 3ULL || !valid_table(pa)) return 0;
    if (role == PT_L2) return pa == pt_pa;
    e = ((const volatile uint64_t *)pa)[va_hi36 & 0x7ffu];
    return (e & 3ULL) == 3ULL && (e & 0x0000ffffffffc000ULL) == pt_pa;
}

static int root_is_current(uint64_t guest_pa) {
    return guest_pa == (current_space.guest_ttbr0 & 0x0000ffffffffc000ULL) ||
           guest_pa == (current_space.guest_ttbr1 & 0x0000ffffffffc000ULL);
}

static void release_root(uint32_t slot) {
    uint64_t root = g_roots[slot].shadow_l0 | 3ULL;
    g_roots[slot].valid = 0;
    shadow_free_entry(&root, 0u, 0u);
}

/* Out of room: drop the shadow of the address space that has been unused for longest. The next TTBR write that loads
 * it builds it again. Never the ones in use, by the guest or still in the hardware, nor the one being changed. */
static int evict_root(void) {
    const uint64_t in_hw0 = current_space.shadow_ttbr0 & 0x0000fffffffff000ULL, in_hw1 = current_space.shadow_ttbr1 & 0x0000fffffffff000ULL;
    uint32_t oldest = MAX_SHADOW_ROOTS;
    for (uint32_t i = 0; i < g_root_count; ++i) {
        const ShadowRoot *r = &g_roots[i];
        if (!r->valid || r->is_ttbr1 || i == g_busy_slot || root_is_current(r->guest_pa)) continue;
        if (r->shadow_l0 == in_hw0 || r->shadow_l0 == in_hw1) continue;
        if (oldest == MAX_SHADOW_ROOTS || r->last_used < g_roots[oldest].last_used) oldest = i;
    }
    if (oldest == MAX_SHADOW_ROOTS) return 0;
    ++REPORT->evictions;
    release_root(oldest);
    return 1;
}

/* Is the tracked page still a page table? Nothing tells us when the guest frees one, so look for a link to it.
 * Anything unlinked can be forgotten, because linking it again (or loading it into a TTBR) reads all of it.
 * The same goes for a root that no TTBR holds, so changing one drops its shadow; the next TTBR write rebuilds it. */
static int pt_is_live(uint64_t pt_pa) {
    volatile GuestPtMeta *m = &g_pt_meta[meta_index(pt_pa)];
    if (m->role == PT_L1) {
        if (root_is_current(pt_pa)) return 1;
        for (uint32_t i = 0; i < g_root_count; ++i) {
            if (g_roots[i].valid && g_roots[i].guest_pa == pt_pa) release_root(i);
        }
        return 0;
    }
    if (pt_linked(m->root_slot, pt_pa, m->role, m->va_hi36)) return 1;
    for (uint32_t i = 0; m->shared && i < g_root_count; ++i) {
        if (pt_linked(i, pt_pa, m->role, m->va_hi36)) {
            m->root_slot = (uint8_t)i;
            return 1;
        }
    }
    return 0;
}

/* About to write to a tracked page: if it is no longer a page table, stop tracking it. Returns 1 if so. */
static int release_if_dead(uint64_t pt_pa) {
    if (pt_is_live(pt_pa)) return 0;
    if (g_pt_meta[meta_index(pt_pa)].role == PT_L3) mirror_free(g_pt_meta[meta_index(pt_pa)].mirror);
    g_pt_meta[meta_index(pt_pa)].role = PT_NONE;
    s2_set_16k_ap(pt_pa, 3ULL);
    return 1;
}

static void register_guest_pt(uint64_t pt_pa, uint8_t role, uint8_t root_slot, uint32_t va_hi36) {
    if (!valid_table(pt_pa)) return;
    volatile GuestPtMeta *m = &g_pt_meta[meta_index(pt_pa)];
    const int tracked = m->role != PT_NONE;
    if (tracked && pt_is_live(pt_pa)) {
        if (m->role != role || m->va_hi36 != va_hi36) {
            ++REPORT->failed;
            uart_puts_raw("[SHADOW-MMU] PAGE TABLE LINKED AT TWO ADDRESSES! pa=");
            uart_hex_raw(pt_pa);
            uart_puts_raw("\n");
            a1_stop();
        }
        if (m->root_slot != root_slot) m->shared = 1;
        return;
    }
    if (tracked && m->role == PT_L3) mirror_free(m->mirror);
    m->role = role;
    m->root_slot = root_slot;
    m->shared = 0;
    m->mirror = role == PT_L3 ? mirror_alloc() : 0u;
    m->va_hi36 = va_hi36;
    if (!tracked) s2_set_16k_ap(pt_pa, 1ULL); /* RO in Stage-2 */
}

/* One guest entry is four of ours. */
static void mirror_write_entry(uint64_t *l3, uint32_t index_in_page, uint64_t g_pte) {
    const uint64_t first = (g_pte & 3ULL) == 3ULL ? (g_pte & 0x0000ffffffffc000ULL) | convert_leaf_attrs(g_pte, 3ULL) : 0ULL;
    for (uint32_t m = 0; m < 4u; ++m) l3[index_in_page * 4u + m] = first ? first + ((uint64_t)m << 12) : 0ULL;
    dcache_clean_line(&l3[index_in_page * 4u]);
}

/* The page that mirrors part `part` of this guest L3, made now if it does not exist and has something to hold.
 * The caller gets a reference, or 0. Making one can evict address spaces, but not the busy one. */
static uint64_t mirror_page_ref(uint32_t mirror, uint64_t l3_pa, uint32_t part) {
    const volatile uint64_t *g_l3 = (const volatile uint64_t *)l3_pa + part * 128u;
    uint32_t index = g_l3_mirrors[mirror].page[part];
    if (!index) {
        uint32_t i = 0;
        while (i < 128u && (g_l3[i] & 3ULL) != 3ULL) ++i;
        if (i == 128u) return 0ULL;
        const uint64_t pa = alloc_shadow_4k();
        for (; i < 128u; ++i) {
            if ((g_l3[i] & 3ULL) == 3ULL) mirror_write_entry((uint64_t *)pa, i, g_l3[i]);
        }
        __asm__ volatile("dmb ishst" ::: "memory"); /* complete before any CPU can walk to it */
        index = pool_index(pa);
        g_pool_info[index].mirror = (uint16_t)mirror;
        g_pool_info[index].part = (uint16_t)part;
        g_l3_mirrors[mirror].page[part] = (uint16_t)index;
    }
    ++g_pool_info[index].refs;
    return pool_pa(index);
}

static void sync_guest_l3_table(uint8_t root_slot, uint64_t l3_pa, uint64_t va_32m_base) {
    if (!valid_table(l3_pa)) return;
    register_guest_pt(l3_pa, PT_L3, root_slot, (uint32_t)(va_32m_base >> 25));
    const uint32_t mirror = g_pt_meta[meta_index(l3_pa)].mirror;
    /* The caller has taken down what was here, so nothing in these sixteen entries is overwritten. */
    uint64_t *l2 = 0;
    for (uint32_t part = 0; part < 16u; ++part) {
        const uint64_t page = mirror_page_ref(mirror, l3_pa, part);
        if (!page) continue;
        if (!l2) l2 = shadow_l2_for(g_roots[root_slot].shadow_l0, va_32m_base);
        uint64_t *entry = &l2[((va_32m_base >> 21) & 0x1f0u) + part];
        *entry = page | 3ULL;
        dcache_clean_line(entry);
    }
}

/* The guest changed one entry of a tracked L3. */
static void sync_guest_l3_entry(uint64_t l3_pa, uint64_t va_32m_base, uint32_t l3_idx, uint64_t g_pte) {
    const uint32_t mirror = g_pt_meta[meta_index(l3_pa)].mirror, part = l3_idx >> 7;
    if (g_l3_mirrors[mirror].page[part]) { /* every root that links the table links this page */
        mirror_write_entry((uint64_t *)pool_pa(g_l3_mirrors[mirror].page[part]), l3_idx & 127u, g_pte);
        return;
    }
    if ((g_pte & 3ULL) != 3ULL) return;
    g_busy_slot = MAX_SHADOW_ROOTS;
    const uint64_t page = mirror_page_ref(mirror, l3_pa, part); /* our own reference, until all are linked */
    for (uint32_t slot = 0; slot < g_root_count; ++slot) {
        if (!pt_linked(slot, l3_pa, PT_L3, (uint32_t)(va_32m_base >> 25))) continue;
        g_busy_slot = slot;
        uint64_t *entry = &shadow_l2_for(g_roots[slot].shadow_l0, va_32m_base)[((va_32m_base >> 21) & 0x1f0u) + part];
        ++g_pool_info[pool_index(page)].refs;
        *entry = page | 3ULL;
        dcache_clean_line(entry);
    }
    mirror_page_unref(page);
}

static void sync_guest_l2_entry(uint8_t root_slot, uint64_t va_64g_base, uint32_t l2_idx, uint64_t g_pte) {
    g_busy_slot = root_slot;
    uint64_t l0_pa = g_roots[root_slot].shadow_l0;
    uint64_t va_32m = va_64g_base | ((uint64_t)l2_idx << 25);
    uint64_t kind = g_pte & 3ULL;
    shadow_unmap_32m(l0_pa, va_32m); /* the entry may have held another table or block */
    if (kind == 1ULL) {
        /* 32 MiB block -> 16 * 2 MiB hardware L2 blocks */
        uint64_t pa_base = g_pte & 0x0000fffffe000000ULL;
        uint64_t attrs = convert_leaf_attrs(g_pte, 1ULL);
        for (uint32_t k = 0; k < 16u; ++k) {
            shadow_map_2m_block(l0_pa, va_32m + ((uint64_t)k << 21), (pa_base + ((uint64_t)k << 21)) | attrs);
        }
    } else if (kind == 3ULL) {
        uint64_t l3_pa = g_pte & 0x0000ffffffffc000ULL;
        sync_guest_l3_table(root_slot, l3_pa, va_32m);
    }
}

static void sync_guest_l2_table(uint8_t root_slot, uint64_t l2_pa, uint64_t va_64g_base) {
    if (!valid_table(l2_pa)) return;
    register_guest_pt(l2_pa, PT_L2, root_slot, (uint32_t)(va_64g_base >> 36));
    const volatile uint64_t *g_l2 = (const volatile uint64_t *)l2_pa;
    for (uint32_t i = 0; i < 2048u; ++i) {
        uint64_t pte = g_l2[i];
        if ((pte & 1ULL) == 0ULL) continue;
        sync_guest_l2_entry(root_slot, va_64g_base, i, pte);
    }
}

static void sync_guest_l1_entry(uint8_t root_slot, uint32_t l1_idx, uint64_t g_pte) {
    uint64_t va_64g = ((uint64_t)l1_idx << 36);
    shadow_unmap_64g(g_roots[root_slot].shadow_l0, va_64g);
    if ((g_pte & 3ULL) != 3ULL) return;
    uint64_t l2_pa = g_pte & 0x0000ffffffffc000ULL;
    sync_guest_l2_table(root_slot, l2_pa, va_64g);
}

static uint64_t shadow_root_for_guest(uint64_t guest_ttbr, uint8_t is_ttbr1) {
    uint64_t root_pa = guest_ttbr & 0x0000ffffffffc000ULL;
    if (root_pa == 0ULL || !valid_table(root_pa)) return 0ULL;

    for (uint32_t i = 0; i < g_root_count; ++i) {
        if (g_roots[i].valid && g_roots[i].guest_pa == root_pa && g_roots[i].is_ttbr1 == is_ttbr1) {
            g_roots[i].last_used = ++g_root_clock;
            ++REPORT->root_loads;
            return (guest_ttbr & 0xffff000000000000ULL) | g_roots[i].shadow_l0;
        }
    }

    g_busy_slot = MAX_SHADOW_ROOTS; /* none yet */
    uint32_t free_slot = 0;
    while (free_slot < g_root_count && g_roots[free_slot].valid) ++free_slot;
    if (free_slot >= MAX_SHADOW_ROOTS && evict_root()) {
        for (free_slot = 0; g_roots[free_slot].valid; ++free_slot) {}
    }
    if (free_slot >= MAX_SHADOW_ROOTS) {
        ++REPORT->failed;
        uart_puts_raw("[SHADOW-MMU] OUT OF SHADOW ROOTS!\n");
        a1_stop();
    }
    if (free_slot == g_root_count) ++g_root_count;
    uint8_t slot = (uint8_t)free_slot;
    uint64_t l0 = alloc_shadow_4k();
    g_roots[slot].guest_pa = root_pa;
    g_roots[slot].shadow_l0 = l0;
    g_roots[slot].is_ttbr1 = is_ttbr1;
    g_roots[slot].valid = 1;
    g_roots[slot].last_used = ++g_root_clock;
    ++REPORT->roots_built;
    g_busy_slot = slot;

    register_guest_pt(root_pa, PT_L1, slot, 0u);
    const volatile uint64_t *g_l1 = (const volatile uint64_t *)root_pa;
    for (uint32_t i = 0; i < 2048u; ++i) {
        uint64_t pte = g_l1[i];
        if ((pte & 3ULL) == 3ULL) {
            sync_guest_l1_entry(slot, i, pte);
        }
    }
    __asm__ volatile("dsb ish\ntlbI vmalle1is\ndsb ish\nisb" ::: "memory");
    return (guest_ttbr & 0xffff000000000000ULL) | l0;
}

static uint64_t convert_tcr_to_4k(uint64_t g_tcr) {
    /* Replace TG0[15:14]=10 (16K) -> 00 (4K) and TG1[31:30]=01 (16K) -> 10 (4K).
     * Keep T0SZ, T1SZ, IPS, AS, TBI0/1, SH, ORGN, IRGN, A1, EPD0/1. Clear unsupported ARMv8.1+ upper bits.
     */
    uint64_t tcr = g_tcr & 0x0000007fffffffffULL;
    tcr &= ~((3ULL << 14) | (3ULL << 30));
    tcr |= (2ULL << 30); /* TG1 = 4 KiB */
    return tcr;
}

static uint64_t sanitize_sctlr(uint64_t g_sctlr) {
    /* Only the A53 control bits are implemented. */
    return (g_sctlr & 0x3fffffffULL) | 0x30d00800ULL;
}
void shadow_mmu_sync_active_roots(void) {
    if (current_space.guest_ttbr0) {
        current_space.shadow_ttbr0 = shadow_root_for_guest(current_space.guest_ttbr0, 0u);
        __asm__ volatile("msr ttbr0_el1, %0" :: "r"(current_space.shadow_ttbr0) : "memory");
    }
    if (current_space.guest_ttbr1) {
        current_space.shadow_ttbr1 = shadow_root_for_guest(current_space.guest_ttbr1, 1u);
        __asm__ volatile("msr ttbr1_el1, %0" :: "r"(current_space.shadow_ttbr1) : "memory");
    }
    __asm__ volatile("dsb ish\ntlbI vmalle1is\ndsb ish\nisb" ::: "memory");
}
static int handle_sysreg_locked(TrapFrame *tf, uint32_t iss) {
    uint32_t is_read = iss & 1u;
    uint32_t rt = (iss >> 5) & 31u;
    uint32_t op0 = (iss >> 20) & 3u;
    uint32_t op2 = (iss >> 17) & 7u;
    uint32_t op1 = (iss >> 14) & 7u;
    uint32_t crn = (iss >> 10) & 15u;
    uint32_t crm = (iss >> 1) & 15u;
    uint64_t val = (rt < 31u) ? tf->x[rt] : 0ULL;

    /* HCR_EL2.TID3: ID registers */
    if (is_read && op0 == 3u && op1 == 0u && crn == 0u) {
        uint64_t v = 0;
        if (crm == 7u && op2 == 0u) {
            /* ID_AA64MMFR0_EL1: TGran16 = 1 (bits 23:20) so XNU accepts 16K pages */
            v = REG(id_aa64mmfr0_el1) | (1ULL<<20);
        } else if (crm == 4u && op2 == 0u) {
            __asm__ volatile("mrs %0, id_aa64pfr0_el1" : "=r"(v));
        } else if (crm == 4u && op2 == 1u) {
            __asm__ volatile("mrs %0, id_aa64pfr1_el1" : "=r"(v));
        } else if (crm == 6u && op2 == 0u) {
            __asm__ volatile("mrs %0, id_aa64isar0_el1" : "=r"(v));
        } else if (crm == 6u && op2 == 1u) {
            __asm__ volatile("mrs %0, id_aa64isar1_el1" : "=r"(v));
        } else if (crm == 7u && op2 == 1u) {
            __asm__ volatile("mrs %0, id_aa64mmfr1_el1" : "=r"(v));
        } else if (crm == 7u && op2 == 2u) {
            __asm__ volatile("mrs %0, id_aa64mmfr2_el1" : "=r"(v));
        }
        if (rt < 31u) tf->x[rt] = v;
        tf->elr += 4;
        return 1;
    }

    if (is_read) {
        uint64_t v;
        if (op0!=3 || op1!=0) return 0;
        if (crn==2 && !crm && op2==0) v=current_space.guest_ttbr0;
        else if (crn==2 && !crm && op2==1) v=current_space.guest_ttbr1;
        else if (crn==2 && !crm && op2==2) v=saved_tcr;
        else if (crn==1 && !crm && !op2) v=current_space.guest_sctlr;
        else if (crn==10 && crm==2 && !op2) v=REG(mair_el1);
        else if (crn==5 && crm==2 && !op2) v=REG(esr_el1);
        else if (crn==6 && !crm && !op2) v=REG(far_el1);
        else if (crn==13 && !crm && op2==1) v=REG(contextidr_el1);
        else return 0;
        if (rt<31) tf->x[rt]=v;
        tf->elr+=4;
        return 1;
    }

    if (op0 == 3u && op1 == 0u) {
        /* TCR_EL1: crn=2, crm=0, op2=2 */
        if (crn == 2u && crm == 0u && op2 == 2u) {
            // This engine implements 47-bit, 16 KiB stage 1 on both sides.
            if ((val & 0xc03fc03fULL) != 0x40118011ULL) return 0;
            saved_tcr=val;
            REPORT->guest_tcr=val;
            uint64_t hw_tcr = convert_tcr_to_4k(val);
            __asm__ volatile("msr tcr_el1, %0\nisb" :: "r"(hw_tcr) : "memory");
            tf->elr += 4;
            return 1;
        }
        /* TTBR0_EL1: crn=2, crm=0, op2=0 */
        if (crn == 2u && crm == 0u && op2 == 0u) {
            if (val && !valid_table(val&0x0000ffffffffc000ULL)) return 0;
            current_space.guest_ttbr0 = val;
            if (current_space.guest_sctlr & 1ULL) {
                current_space.shadow_ttbr0 = shadow_root_for_guest(val, 0u);
                __asm__ volatile("msr ttbr0_el1, %0\nisb" :: "r"(current_space.shadow_ttbr0) : "memory");
            }
            tf->elr += 4;
            return 1;
        }
        /* TTBR1_EL1: crn=2, crm=0, op2=1 */
        if (crn == 2u && crm == 0u && op2 == 1u) {
            if (val && !valid_table(val&0x0000ffffffffc000ULL)) return 0;
            current_space.guest_ttbr1 = val;
            if (current_space.guest_sctlr & 1ULL) {
                current_space.shadow_ttbr1 = shadow_root_for_guest(val, 1u);
                __asm__ volatile("msr ttbr1_el1, %0\nisb" :: "r"(current_space.shadow_ttbr1) : "memory");
            }
            tf->elr += 4;
            return 1;
        }
        /* MAIR_EL1: crn=10, crm=2, op2=0 */
        if (crn == 10u && crm == 2u && op2 == 0u) {
            __asm__ volatile("msr mair_el1, %0\nisb" :: "r"(val) : "memory");
            tf->elr += 4;
            return 1;
        }
        /* SCTLR_EL1: crn=1, crm=0, op2=0 */
        if (crn == 1u && crm == 0u && op2 == 0u) {
            uint64_t was_on = current_space.guest_sctlr & 1ULL;
            current_space.guest_sctlr = val;
            if ((val & 1ULL) && !was_on) {
                shadow_mmu_sync_active_roots();
            }
            uint64_t hw_sctlr = sanitize_sctlr(val);
            __asm__ volatile("dsb ish\nmsr sctlr_el1, %0\nisb" :: "r"(hw_sctlr) : "memory");
            if ((val & 1ULL) != was_on) {
                /* HCR_EL2.DC is for the MMU-off phase only (see el2_setup_cpu) and overrides SCTLR_EL1.M. */
                uint64_t hcr = 0;
                __asm__ volatile("mrs %0, hcr_el2" : "=r"(hcr));
                hcr = (val & 1ULL) ? hcr & ~(1ULL << 12) : hcr | (1ULL << 12);
                __asm__ volatile("msr hcr_el2, %0\nisb\ntlbi vmalle1is\ndsb ish\nisb" :: "r"(hcr) : "memory");
            }
            tf->elr += 4;
            return 1;
        }
        /* CONTEXTIDR_EL1 / AMAIR_EL1 / AFSR0/1_EL1 / ESR_EL1 */
        if (crn == 5u && crm == 2u && op2 == 0u) {
            __asm__ volatile("msr esr_el1, %0\nisb" :: "r"(val) : "memory");
            tf->elr += 4;
            return 1;
        }
        if (crn == 13u && crm == 0u && op2 == 1u) {
            __asm__ volatile("msr contextidr_el1, %0\nisb" :: "r"(val) : "memory");
            tf->elr += 4;
            return 1;
        }
        if ((crn == 10u && crm == 3u && op2 == 0u) || (crn == 5u && crm == 1u)) {
            tf->elr += 4;
            return 1;
        }
    }
    return 0;
}

static void sync_guest_pt_entry_at(uint64_t fault_pa) {
    const uint64_t pt_pa = fault_pa & ~0x3fffULL;
    GuestPtMeta meta = g_pt_meta[meta_index(fault_pa)];
    uint32_t pte_idx = (uint32_t)((fault_pa & 0x3fffULL) >> 3);
    uint64_t val = *(const volatile uint64_t *)(fault_pa & ~7ULL);
    if (meta.role == PT_NONE) return;
    if (meta.role == PT_L3) {
        sync_guest_l3_entry(pt_pa, (uint64_t)meta.va_hi36 << 25, pte_idx, val);
        /* The guest invalidates a changed page itself (guest_tlbi()). */
        __asm__ volatile("dsb ish" ::: "memory");
        return;
    }

    /* Usually one root; a shared table is mirrored into every root that links it. */
    const int every = meta.shared || meta.role == PT_L1;
    for (uint32_t slot = every ? 0u : meta.root_slot; slot < (every ? g_root_count : meta.root_slot + 1u); ++slot) {
        if (!pt_linked(slot, pt_pa, meta.role, meta.va_hi36)) continue;
        if (meta.role == PT_L1) sync_guest_l1_entry((uint8_t)slot, pte_idx, val);
        else sync_guest_l2_entry((uint8_t)slot, (uint64_t)meta.va_hi36 << 36, pte_idx, val);
    }

    /* Tables and blocks we took away are ours to flush: the guest's own invalidation by address would only cover part
     * of them. */
    __asm__ volatile("dsb ish" ::: "memory");
    flush_removed();
}

/* Write one tracked entry. An unchanged value must not be synced: that takes a table's mappings down for a moment,
 * and another CPU may be using them. */
static void store_guest_entry(uint64_t pa, uint64_t val) {
    volatile uint64_t *const p = (volatile uint64_t *)pa;
    if (*p == val) return;
    *p = val;
    sync_guest_pt_entry_at(pa);
}


// For a normal stage-2 permission abort HPFAR may not be valid.
// Ask stage 1 for the IPA and preserve the guest PAR across the operation.
static uint64_t guest_ipa(uint64_t va) {
    uint64_t before=REG(par_el1), par;
    __asm__ volatile("at s1e1r,%1\nisb\nmrs %0,par_el1\nmsr par_el1,%2"
                     :"=&r"(par):"r"(va),"r"(before):"memory");
    if (par&1) return 0;
    return (par&0x0000fffffffff000ULL)|(va&4095);
}
static uint32_t read_guest_el1_insn(uint64_t pc) {
    uint64_t ipa=guest_ipa(pc);
    if (!allowed_ram(ipa) || (ipa&3)) return 0;
    return *(const volatile uint32_t *)ipa;
}

int shadow_mmu_handle_s2_dabt(TrapFrame *tf,uint64_t esr,uint64_t far) {
    if ((esr & 0x4ff)!=0x4f) return 0; // write, level-3 permission, !S1PTW, !FnV
    uint64_t ipa=guest_ipa(far);
    REPORT->ipa=ipa;
    if (!valid_table(ipa & ~0x3fffULL)) return 0;
    uint32_t meta_idx=meta_index(ipa);
    if (g_pt_meta[meta_idx].role==PT_NONE) return 0;
    if (release_if_dead(ipa & ~0x3fffULL)) {
        s2_make_writable(ipa & ~4095ULL);
        return 1;
    }
    REPORT->pt_writes++;
    uint32_t isv = (uint32_t)((esr >> 24) & 1u);
    uint32_t sas = (uint32_t)((esr >> 22) & 3u);
    uint32_t srt = (uint32_t)((esr >> 16) & 31u);
    if (isv && sas == 3u && (ipa & 7ULL) == 0ULL) {
        store_guest_entry(ipa, (srt < 31u) ? tf->x[srt] : 0ULL);
        tf->elr += 4;
        return 1;
    }

    uint32_t insn = read_guest_el1_insn(tf->elr);
    /* Fast path STLR Xt, [Xn|SP] (reports ISV=0 in ESR_EL2 on Cortex-A53) */
    if ((insn & 0xfffffc00u) == 0xc89ffc00u && (ipa & 7ULL) == 0ULL) {
        uint32_t rt = insn & 31u;
        uint64_t val = (rt < 31u) ? tf->x[rt] : 0ULL;
        __asm__ volatile("dmb ish" ::: "memory");
        store_guest_entry(ipa, val);
        tf->elr += 4;
        return 1;
    }

    /* Exclusive stores (STXR/STLXR/STXP/STLXP): ERET clears the exclusive monitor,
     * so failing cleanly lets lse_el1.c fall back to HVC 0x77770010 atomic in EL2. */
    if ((insn & 0x3fe07c00u) == 0x08007c00u || (insn & 0xbfe00000u) == 0x88200000u) {
        uint32_t ws = (insn >> 16) & 31u;
        if (ws < 31u) tf->x[ws] = 1ULL;
        tf->elr += 4;
        return 1;
    }

    /* Never open a shared stage-2 page for a single CPU's software step. */
    if ((insn & 0xffffffe0u) == 0xd50b7420u) {
        uint64_t base = ipa & ~63ULL;
        for (unsigned i = 0; i < 8; ++i) store_guest_entry(base + i * 8, 0);
        tf->elr += 4;
        return 1;
    }
    unsigned rn = (insn >> 5) & 31u;
    if ((insn & 0xffe00400u) == 0xf8000400u && !(ipa & 7) && rn != 31 && rn != (insn & 31u)) {
        unsigned rt = insn & 31u;
        store_guest_entry(ipa, rt < 31 ? tf->x[rt] : 0);
        tf->x[rn] += (int32_t)(insn << 11) >> 23;
        tf->elr += 4;
        return 1;
    }
    if ((insn & 0xfe400000u) == 0xa8000000u && !(ipa & 7) && (ipa & 4095) <= 4080) {
        unsigned mode = (insn >> 23) & 3u, rt = insn & 31u, rt2 = (insn >> 10) & 31u;
        const int64_t offset = ((int32_t)(insn << 10) >> 25) * 8;
        /* The fault can be on the second half of a pair that straddles two pages: then far is not where it starts. */
        const int starts_here = rn != 31 && ((tf->x[rn] + (mode == 1u ? 0 : offset)) ^ far) << 8 == 0;
        if (!starts_here || ((mode & 1) && (rn == rt || rn == rt2))) {
            ++REPORT->failed;
            uart_puts_raw("[A1-VM] unsupported protected pair "); uart_hex_raw(insn);
            return 0;
        }
        const uint64_t second = rt2 < 31 ? tf->x[rt2] : 0;
        store_guest_entry(ipa, rt < 31 ? tf->x[rt] : 0);
        store_guest_entry(ipa + 8, second);
        if (mode & 1) tf->x[rn] += offset;
        tf->elr += 4;
        return 1;
    }
    ++REPORT->failed;
    uart_puts_raw("[A1-VM] unsupported protected store "); uart_hex_raw(insn);
    return 0;
}
/* HCR_EL2.TTLB: the guest's TLBI instructions, made to reach every CPU. One of its pages is four of ours. Needs no lock. */
static void guest_tlbi(uint64_t val, uint32_t op2) {
    __asm__ volatile("dsb ishst" ::: "memory");
    if (op2 == 2u) {
        __asm__ volatile("tlbi aside1is, %0" :: "r"(val) : "memory");
    } else if (op2 & 1u) {
        val &= ~((0xfULL << 44) | 3ULL); /* the level hint is for its page size */
        for (uint64_t page = val; page < val + 4u; ++page) {
            if (op2 & 2u) __asm__ volatile("tlbi vaae1is, %0" :: "r"(page) : "memory");
            else __asm__ volatile("tlbi vae1is, %0" :: "r"(page) : "memory");
        }
    } else {
        __asm__ volatile("tlbi vmalle1is" ::: "memory");
    }
    __asm__ volatile("dsb ish\nisb" ::: "memory");
}

int shadow_mmu_handle_sysreg(TrapFrame *tf, uint32_t iss) {
    if (!(iss & 1u) && ((iss >> 20) & 3u) == 1u && ((iss >> 10) & 15u) == 8u) {
        const uint32_t rt = (iss >> 5) & 31u;
        REPORT->tlbi++;
        guest_tlbi(rt < 31u ? tf->x[rt] : 0ULL, ((iss >> 14) & 7u) ? 0u : (iss >> 17) & 7u);
        tf->elr += 4;
        return 1;
    }
    return handle_sysreg_locked(tf,iss);
}
