/* SPDX-License-Identifier: GPL-2.0-or-later
 * Private, single-CPU, volatile QEMU virt test machine. No migration.
 * Only EL2 can select a context. No memory interface returns key material.
 * QEMU's existing architectural PAC instructions do all signing and checking.
 */
#include "qemu/guest-random.h"

typedef struct A1Pair {
    ARMPACKey instruction, data;
} A1Pair;

typedef struct A1Slot {
    uint64_t selector;
    A1Pair pair;
} A1Slot;

typedef struct A1Table {
    A1Slot slot[2048];
    unsigned count;
} A1Table;

typedef struct A1Contexts {
    MemoryRegion mmio;
    A1Table a, b;
    A1Pair kernel, *user, *temporary;
    uint64_t status;
    bool ready;
} A1Contexts;

static A1Pair *a1_find(A1Table *table, uint64_t id)
{
    for (unsigned i = 0; i < table->count; i++) {
        if (table->slot[i].selector == id) {
            return &table->slot[i].pair;
        }
    }
    if (table->count == ARRAY_SIZE(table->slot)) {
        return NULL;
    }
    A1Slot *slot = &table->slot[table->count++];
    slot->selector = id;
    qemu_guest_getrandom_nofail(&slot->pair, sizeof(slot->pair));
    return &slot->pair;
}

/* After exception entry and ERET, select the appropriate A register bank.
 * A temporary kernel use of a user bank never changes the CPU's EL0 selection.
 */
static void a1_level(ARMCPU *cpu, void *opaque)
{
    A1Contexts *s = opaque;
    CPUARMState *env = &cpu->env;
    if (s->ready) {
        unsigned el = extract32(env->pstate, 2, 2);
        A1Pair *a = el == 0 ? s->user :
                    (el == 1 && s->temporary ? s->temporary : &s->kernel);
        env->keys.apia = a->instruction;
        env->keys.apda = a->data;
    }
}

static bool a1_el2(void)
{
    if (current_cpu != first_cpu || !current_cpu) {
        return false;
    }
    CPUARMState *env = &ARM_CPU(current_cpu)->env;
    return is_a64(env) && extract32(env->pstate, 2, 2) == 2;
}

static uint64_t a1_status(void *opaque, hwaddr reg, unsigned size)
{
    A1Contexts *s = opaque;
    return reg == 48 && a1_el2() ? s->status : 0;
}

static void a1_select(void *opaque, hwaddr reg, uint64_t id, unsigned size)
{
    A1Contexts *s = opaque;
    A1Pair *pair;
    if (!a1_el2()) {
        return;
    }
    CPUARMState *env = &ARM_CPU(current_cpu)->env;
    s->status = 0;
    if (reg == 0 && !s->b.count && !s->ready) {
        s->kernel = (A1Pair){env->keys.apia, env->keys.apda};
        s->b.slot[0] = (A1Slot){id, {env->keys.apib, env->keys.apdb}};
        s->b.count = 1;
    } else if (reg == 8 && s->b.count == 1 && !s->ready) {
        s->user = a1_find(&s->a, id);
        if (!s->user) {
            return;
        }
        s->ready = true;
    } else if (!s->ready) {
        return;
    } else if (reg == 16 && !s->temporary) {
        pair = a1_find(&s->b, id);
        if (!pair) {
            return;
        }
        env->keys.apib = pair->instruction;
        env->keys.apdb = pair->data;
    } else if (reg == 24 && !s->temporary) {
        pair = a1_find(&s->a, id);
        if (!pair) {
            return;
        }
        s->user = pair;
    } else if (reg == 32 && !s->temporary) {
        pair = a1_find(&s->a, id);
        if (!pair) {
            return;
        }
        s->temporary = pair;
    } else if (reg == 40 && s->temporary) {
        s->temporary = NULL;
    } else {
        return;
    }
    s->status = 1;
}

static const MemoryRegionOps a1_ops = {
    .read = a1_status,
    .write = a1_select,
    .endianness = DEVICE_LITTLE_ENDIAN,
    .valid = { .min_access_size = 8, .max_access_size = 8 },
    .impl = { .min_access_size = 8, .max_access_size = 8 },
};

static void a1_contexts_init(MachineState *machine)
{
    if (!tcg_enabled() || machine->smp.max_cpus != 1) {
        error_report("A1 context test requires single-CPU TCG");
        exit(1);
    }
    A1Contexts *s = g_new0(A1Contexts, 1);
    memory_region_init_io(&s->mmio, OBJECT(machine), &a1_ops, s,
                          "a1-contexts", 0x1000);
    memory_region_add_subregion(get_system_memory(), 0x0a120000, &s->mmio);
    arm_register_el_change_hook(ARM_CPU(first_cpu), a1_level, s);
}
