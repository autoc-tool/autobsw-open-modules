#include "MemAcc_Cfg.h"
#include <stddef.h>

const MemAcc_RouteType *MemAcc_GetRoute(uint32_t area, uint32_t subArea)
{
    for (uint32_t i = 0; i < MEMACC_ROUTE_COUNT; ++i) {
        const MemAcc_RouteType *r = &MemAcc_Routes[i];
        if (r->area == area && r->subArea == subArea) return r;
    }
    return NULL;
}

static bool fits(const MemAcc_RouteType *r, uint32_t offset, uint32_t n)
{
    return r && n && offset < r->size && n <= r->size - offset;
}

bool MemAcc_Read(const MemAcc_RouteType *r, uint32_t a, uint8_t *p, uint32_t n)
{
    return fits(r, a, n) && Mem_Read(r->device, r->offset + a, p, n);
}

bool MemAcc_Write(const MemAcc_RouteType *r, uint32_t a, const uint8_t *p, uint32_t n)
{
    return fits(r, a, n) && Mem_Write(r->device, r->offset + a, p, n);
}

bool MemAcc_Erase(const MemAcc_RouteType *r, uint32_t a, uint32_t n)
{
    return fits(r, a, n) && Mem_Erase(r->device, r->offset + a, n);
}
