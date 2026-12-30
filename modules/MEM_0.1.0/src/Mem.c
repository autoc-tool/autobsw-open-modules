#include "Mem.h"
#include <stddef.h>

enum { PROGRAM = 1, ERASE = 2, ABORT = 3, READ = 4, BLANK = 5, COMPARE = 6 };
enum { MAGIC, STATUS, ADDRESS, LENGTH, COMMAND, CAPACITY, PAGE, SECTOR, BUFFER = 64 };
enum { HW_BUSY = 1, HW_DONE = 2, HW_PROTECTED = 4, HW_IO_ERROR = 5 };

static volatile uint32_t *registers(const Mem_DeviceType *d)
{
    return (volatile uint32_t *)(uintptr_t)(d->base + d->size);
}

Mem_ResultType Mem_GetJobResult(const Mem_DeviceType *d)
{
    return d ? d->result : MEM_UNINIT;
}

bool Mem_IsBusy(const Mem_DeviceType *d)
{
    return Mem_GetJobResult(d) == MEM_PENDING;
}

bool Mem_Init(Mem_DeviceType *d)
{
    if (!d || Mem_IsBusy(d)) return false;
    volatile uint32_t *r = registers(d);
    d->result = MEM_UNINIT;
    if (r[MAGIC] != 0x4D454D31u || r[CAPACITY] != d->size ||
        r[PAGE] != d->page || r[SECTOR] != d->sector) return false;
    r[COMMAND] = ABORT;
    d->result = MEM_OK;
    return true;
}

static uint32_t chunk(const Mem_DeviceType *d)
{
    if (d->operation == ERASE) return d->sector;
    return d->remaining < d->page ? d->remaining : d->page;
}

static void dispatch(Mem_DeviceType *d)
{
    volatile uint32_t *r = registers(d);
    uint32_t length = chunk(d);
    if (d->operation == PROGRAM) {
        for (uint32_t i = 0; i < length; i += 4) {
            const uint8_t *p = d->source + i;
            r[BUFFER + i / 4] = (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
                                 ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
        }
    }
    d->budget = d->timeoutUs;
    r[ADDRESS] = d->offset;
    r[LENGTH] = length;
    r[COMMAND] = d->operation;
}

static bool submit(Mem_DeviceType *d, uint32_t op, uint32_t offset, uint32_t length,
                   const uint8_t *source, uint8_t *destination)
{
    if (!d || d->result == MEM_UNINIT || Mem_IsBusy(d) ||
        !length || offset >= d->size || length > d->size - offset) return false;
    uint32_t alignment = op == ERASE ? d->sector : op == PROGRAM ? d->page : 1u;
    if (offset % alignment || length % alignment) return false;
    d->operation = op;
    d->offset = offset;
    d->remaining = length;
    d->source = source;
    d->destination = destination;
    d->result = MEM_PENDING;
    if (op == PROGRAM || op == ERASE) dispatch(d);
    return true;
}

bool Mem_Read(Mem_DeviceType *d, uint32_t a, uint8_t *p, uint32_t n)
{
    return p && submit(d, READ, a, n, NULL, p);
}
bool Mem_Write(Mem_DeviceType *d, uint32_t a, const uint8_t *p, uint32_t n)
{
    return p && submit(d, PROGRAM, a, n, p, NULL);
}
bool Mem_Erase(Mem_DeviceType *d, uint32_t a, uint32_t n)
{
    return submit(d, ERASE, a, n, NULL, NULL);
}
bool Mem_BlankCheck(Mem_DeviceType *d, uint32_t a, uint32_t n)
{
    return submit(d, BLANK, a, n, NULL, NULL);
}
bool Mem_Compare(Mem_DeviceType *d, uint32_t a, const uint8_t *p, uint32_t n)
{
    return p && submit(d, COMPARE, a, n, p, NULL);
}

bool Mem_Cancel(Mem_DeviceType *d)
{
    if (!Mem_IsBusy(d)) return false;
    registers(d)[COMMAND] = ABORT;
    d->result = MEM_CANCELLED;
    return true;
}

void Mem_MainFunction(Mem_DeviceType *d, uint32_t elapsedUs)
{
    if (!Mem_IsBusy(d)) return;
    uint32_t count = chunk(d);
    bool mutation = d->operation == PROGRAM || d->operation == ERASE;
    if (mutation) {
        volatile uint32_t *r = registers(d);
        uint32_t status = r[STATUS];
        if (status == HW_BUSY) {
            if (elapsedUs >= d->budget) {
                r[COMMAND] = ABORT;
                d->result = MEM_TIMEOUT;
            } else d->budget -= elapsedUs;
            return;
        }
        if (status != HW_DONE) {
            d->result = status == HW_PROTECTED ? MEM_PROTECTED :
                        status == HW_IO_ERROR ? MEM_IO_ERROR : MEM_FAILED;
            return;
        }
    } else {
        const volatile uint32_t *memory = (const volatile uint32_t *)(uintptr_t)d->base;
        uint32_t word = 0;
        for (uint32_t i = 0; i < count; ++i) {
            uint32_t a = d->offset + i;
            if (!i || !(a & 3u)) word = memory[a / 4];
            uint8_t value = (uint8_t)(word >> (8 * (a & 3u)));
            if (d->operation == READ) d->destination[i] = value;
            else if (value != (d->operation == BLANK ? 0xFFu : d->source[i])) {
                d->result = MEM_INCONSISTENT;
                return;
            }
        }
    }
    d->remaining -= count;
    if (!d->remaining) {
        d->result = MEM_OK;
        return;
    }
    d->offset += count;
    if (d->source) d->source += count;
    if (d->destination) d->destination += count;
    if (mutation) dispatch(d);
}
