/* Non-destructive on restart. Only the runner creates fresh test images. */
#include "Os_Cfg.h"
#include "MemAcc_Cfg.h"

volatile uint32_t MemDemo_Phase, MemDemo_Failure, MemDemo_Command, MemDemo_Cycles;
static const MemAcc_RouteType *routes[2];
static uint8_t expected[2][512], actual[2][512], ones[512], zeros[512];

#define CHECK(cond) do { if (!(cond)) { MemDemo_Failure = __LINE__; return; } } while (0)

static bool same(const uint8_t *a, const uint8_t *b, uint32_t n)
{
    for (uint32_t i = 0; i < n; ++i) if (a[i] != b[i]) return false;
    return true;
}

void AUTOBSW_CALLBACK(void)
{
    if (GetCoreID() != 0u || MemDemo_Failure) return;
    ++MemDemo_Cycles;
    if (!MemDemo_Phase) {
        for (uint32_t i = 0; i < 512; ++i) ones[i] = 0xFFu;
        CHECK(!MemAcc_GetRoute(0, 2));
        for (uint32_t i = 0; i < 2; ++i) {
            const MemAcc_RouteType *r = MemAcc_GetRoute(0, i);
            CHECK(r && r->device->page <= 256 && r->offset == i * 4096u);
            routes[i] = r;
            Mem_DeviceType *d = r->device;
            uint32_t n = 2u * d->page;
            for (uint32_t j = 0; j < n; ++j) expected[i][j] = (uint8_t)(0x31u + i * 79u + j * 7u);
            CHECK(Mem_Init(d));
            CHECK(!MemAcc_Erase(r, 1, d->sector));
            CHECK(!MemAcc_Write(r, 1, expected[i], n));
            CHECK(!MemAcc_Write(r, 0, expected[i], n - 1));
            CHECK(!MemAcc_Read(r, r->size - 1, actual[i], 2));
            CHECK(!Mem_Read(d, 1, actual[i], UINT32_MAX));
            CHECK(!Mem_Write(d, 0, 0, n));
            CHECK(MemAcc_Read(r, 0, actual[i], n));
            CHECK(!MemAcc_Erase(r, 0, d->sector));
        }
        CHECK(routes[0]->device != routes[1]->device);
        MemDemo_Phase = 1;
        return;
    }
    bool pending = false;
    for (uint32_t i = 0; i < 2; ++i) {
        Mem_DeviceType *d = routes[i]->device;
        Mem_MainFunction(d, AUTOBSW_PERIOD_TICKS * AUTOBSW_TICK_US);
        pending |= Mem_IsBusy(d);
    }
    if (pending || MemDemo_Phase == 200) return;
    const MemAcc_RouteType *first = routes[0];
    if (MemDemo_Phase >= 100) {
        if (MemDemo_Phase > 110) {
            CHECK(MemDemo_Phase == 110 + MemDemo_Command);
            CHECK(Mem_GetJobResult(first->device) ==
                  (MemDemo_Command == 3 ? MEM_TIMEOUT : MEM_FAILED));
            MemDemo_Phase -= 10;
            return;
        }
        if (MemDemo_Phase == 100 + MemDemo_Command) return;
        CHECK(MemDemo_Command == MemDemo_Phase - 99);
        if (MemDemo_Command == 1) {
            CHECK(MemAcc_Write(first, 0, zeros, first->device->page));
        } else {
            CHECK(MemAcc_Erase(first, 0, first->device->sector));
        }
        MemDemo_Phase = 110 + MemDemo_Command;
        return;
    }
    bool restored = true;
    for (uint32_t i = 0; i < 2; ++i) {
        const MemAcc_RouteType *r = routes[i];
        Mem_DeviceType *d = r->device;
        uint32_t n = 2u * d->page;
        CHECK(Mem_GetJobResult(d) == (MemDemo_Phase == 4 ? MEM_FAILED : MEM_OK));
        switch (MemDemo_Phase) {
        case 1:
            if (!same(actual[i], expected[i], n)) {
                CHECK(same(actual[i], ones, n));
                restored = false;
            }
            break;
        case 2:
            CHECK(Mem_Compare(d, r->offset, expected[i], n));
            break;
        case 3:
            CHECK(MemAcc_Write(r, 0, ones, d->page));
            break;
        case 4:
            CHECK(MemAcc_Erase(r, 0, d->sector));
            break;
        case 5:
            CHECK(Mem_BlankCheck(d, r->offset, n));
            break;
        case 6:
            CHECK(MemAcc_Write(r, 0, expected[i], n));
            break;
        case 7:
            CHECK(MemAcc_Read(r, 0, actual[i], n));
            break;
        case 8:
            CHECK(same(actual[i], expected[i], n));
            CHECK(MemAcc_Erase(r, 0, d->sector));
            CHECK(Mem_Cancel(d) && Mem_GetJobResult(d) == MEM_CANCELLED);
            break;
        default:
            CHECK(false);
        }
    }
    if (MemDemo_Phase == 1) {
        if (restored) { MemDemo_Phase = 200; return; }
        for (uint32_t i = 0; i < 2; ++i) {
            uint32_t n = 2u * routes[i]->device->page;
            CHECK(same(actual[i], ones, n));
            CHECK(MemAcc_Write(routes[i], 0, expected[i], n));
        }
    }
    MemDemo_Phase = MemDemo_Phase == 8 ? 100 : MemDemo_Phase + 1;
}
