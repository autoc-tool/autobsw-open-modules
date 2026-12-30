#include "test_port.h"
#include "unity.h"
#include "MemAcc_Cfg.h"

static uint8_t input[512], output[512];

static Mem_ResultType finish(Mem_DeviceType *d)
{
    /* SysTick wakes this task while the virtual device operates independently. */
    for (unsigned i = 0; i < 200 && Mem_IsBusy(d); ++i) {
        __asm__ volatile("wfi");
        Mem_MainFunction(d, AUTOBSW_TICK_US);
    }
    return Mem_GetJobResult(d);
}

static void pattern(void)
{
    for (unsigned i = 0; i < sizeof(input); ++i) input[i] = (uint8_t)(0x31u + i * 7u + (i >> 8));
}

TEST_CASE("mem devices and routes", "[mem]")
{
    const MemAcc_RouteType *a = MemAcc_GetRoute(0, 0);
    const MemAcc_RouteType *b = MemAcc_GetRoute(0, 1);
    TEST_ASSERT_NOT_NULL(a);
    TEST_ASSERT_NOT_NULL(b);
    TEST_ASSERT_NULL(MemAcc_GetRoute(0, 2));
    TEST_ASSERT_EQUAL_UINT32(2, Mem_DEVICE_COUNT);
    TEST_ASSERT_EQUAL_PTR(&Mem_Devices_Mem[0], a->device);
    TEST_ASSERT_EQUAL_PTR(&Mem_Devices_Mem[1], b->device);
    TEST_ASSERT_EQUAL_UINT32(0, a->offset);
    TEST_ASSERT_EQUAL_UINT32(4096, b->offset);
    TEST_ASSERT_EQUAL_UINT32(2097152 - 4096, b->size);
    TEST_ASSERT_TRUE(Mem_Init(a->device));
    TEST_ASSERT_TRUE(Mem_Init(b->device));
}

TEST_CASE("mem alignment and bounds", "[mem]")
{
    const MemAcc_RouteType *r = MemAcc_GetRoute(0, 1);
    TEST_ASSERT_NOT_NULL(r);
    TEST_ASSERT_TRUE(Mem_Init(r->device));
    TEST_ASSERT_FALSE(MemAcc_Read(r, r->size - 1, output, 2));
    TEST_ASSERT_FALSE(MemAcc_Write(r, 1, input, 256));
    TEST_ASSERT_FALSE(MemAcc_Write(r, 0, input, 255));
    TEST_ASSERT_FALSE(MemAcc_Erase(r, 1, 4096));
    TEST_ASSERT_FALSE(MemAcc_Erase(r, 0, 4095));
    TEST_ASSERT_FALSE(Mem_Read(r->device, 1, output, UINT32_MAX));
    TEST_ASSERT_FALSE(Mem_Read(r->device, 0, output, 0));
    TEST_ASSERT_FALSE(Mem_Write(r->device, 0, NULL, 256));
}

TEST_CASE("mem erase program compare", "[mem]")
{
    const MemAcc_RouteType *r = MemAcc_GetRoute(0, 1);
    TEST_ASSERT_NOT_NULL(r);
    Mem_DeviceType *d = r->device;
    TEST_ASSERT_TRUE(Mem_Init(d));
    TEST_ASSERT_TRUE(MemAcc_Erase(r, 0, 4096));
    TEST_ASSERT_TRUE(Mem_IsBusy(d));
    TEST_ASSERT_FALSE(MemAcc_Write(r, 0, input, 256));
    TEST_ASSERT_EQUAL_INT(MEM_OK, finish(d));
    TEST_ASSERT_TRUE(Mem_BlankCheck(d, r->offset, 512));
    TEST_ASSERT_EQUAL_INT(MEM_OK, finish(d));
    pattern();
    TEST_ASSERT_TRUE(MemAcc_Write(r, 0, input, sizeof(input)));
    TEST_ASSERT_EQUAL_INT(MEM_OK, finish(d));
    TEST_ASSERT_TRUE(Mem_Compare(d, r->offset, input, sizeof(input)));
    TEST_ASSERT_EQUAL_INT(MEM_OK, finish(d));
    TEST_ASSERT_TRUE(input[0] != input[256]);
    input[257] ^= 1u;
    TEST_ASSERT_TRUE(Mem_Compare(d, r->offset, input, sizeof(input)));
    TEST_ASSERT_EQUAL_INT(MEM_INCONSISTENT, finish(d));
    input[257] ^= 1u;
    TEST_ASSERT_TRUE(MemAcc_Read(r, 1, output, 511));
    TEST_ASSERT_EQUAL_INT(MEM_OK, finish(d));
    TEST_ASSERT_EQUAL_HEX8_ARRAY(input + 1, output, 511);
    TEST_ASSERT_TRUE(Mem_BlankCheck(d, r->offset, 256));
    TEST_ASSERT_EQUAL_INT(MEM_INCONSISTENT, finish(d));
}

TEST_CASE("mem illegal reprogramming", "[mem]")
{
    Mem_DeviceType *d = &Mem_Devices_Mem[0];
    TEST_ASSERT_TRUE(Mem_Init(d));
    TEST_ASSERT_TRUE(Mem_Erase(d, 0, d->sector));
    TEST_ASSERT_EQUAL_INT(MEM_OK, finish(d));
    pattern();
    TEST_ASSERT_TRUE(Mem_Write(d, 0, input, 16));
    TEST_ASSERT_EQUAL_INT(MEM_OK, finish(d));
    for (unsigned i = 0; i < 8; ++i) output[i] = 0xff;
    TEST_ASSERT_TRUE(Mem_Write(d, 0, output, 8));
    TEST_ASSERT_EQUAL_INT(MEM_FAILED, finish(d));
    TEST_ASSERT_TRUE(Mem_Compare(d, 0, input, 16));
    TEST_ASSERT_EQUAL_INT(MEM_OK, finish(d));
}

TEST_CASE("mem invalid arguments", "[mem]")
{
    Mem_DeviceType *d = &Mem_Devices_Mem[0];
    TEST_ASSERT_FALSE(Mem_Init(NULL));
    TEST_ASSERT_EQUAL_INT(MEM_UNINIT, Mem_GetJobResult(NULL));
    TEST_ASSERT_FALSE(Mem_Read(NULL, 0, output, 1));
    TEST_ASSERT_FALSE(Mem_Cancel(NULL));
    TEST_ASSERT_TRUE(Mem_Init(d));
    TEST_ASSERT_FALSE(Mem_Read(d, 0, NULL, 1));
    TEST_ASSERT_FALSE(Mem_Compare(d, 0, NULL, 1));
    TEST_ASSERT_FALSE(MemAcc_Read(NULL, 0, output, 1));
    TEST_ASSERT_FALSE(MemAcc_Write(NULL, 0, input, 8));
    TEST_ASSERT_FALSE(MemAcc_Erase(NULL, 0, 4096));
    TEST_ASSERT_FALSE(Mem_Erase(d, d->size, d->sector));
    TEST_ASSERT_FALSE(Mem_IsBusy(d));
    TEST_ASSERT_EQUAL_INT(MEM_OK, Mem_GetJobResult(d));
}

TEST_CASE("mem last byte and recovery", "[mem]")
{
    const MemAcc_RouteType *r = MemAcc_GetRoute(0, 1);
    TEST_ASSERT_NOT_NULL(r);
    Mem_DeviceType *d = r->device;
    TEST_ASSERT_TRUE(Mem_Init(d));
    TEST_ASSERT_FALSE(MemAcc_Read(r, r->size, output, 1));
    TEST_ASSERT_FALSE(MemAcc_Read(r, 1, output, UINT32_MAX));
    TEST_ASSERT_FALSE(MemAcc_Read(r, 0, output, 0));
    TEST_ASSERT_TRUE(MemAcc_Read(r, r->size - 1, output, 1));
    TEST_ASSERT_FALSE(Mem_Init(d));
    TEST_ASSERT_EQUAL_INT(MEM_OK, finish(d));
    TEST_ASSERT_EQUAL_HEX8(0xFFu, output[0]);
    TEST_ASSERT_TRUE(MemAcc_Read(r, 0, output, 1));
    TEST_ASSERT_TRUE(Mem_Cancel(d));
    TEST_ASSERT_TRUE(MemAcc_Read(r, 0, output, 1));
    TEST_ASSERT_EQUAL_INT(MEM_OK, finish(d));
}

TEST_CASE("mem cancel", "[mem]")
{
    Mem_DeviceType *d = &Mem_Devices_Mem[0];
    TEST_ASSERT_TRUE(Mem_Init(d));
    TEST_ASSERT_TRUE(Mem_Erase(d, 0, d->sector));
    TEST_ASSERT_TRUE(Mem_Cancel(d));
    TEST_ASSERT_EQUAL_INT(MEM_CANCELLED, Mem_GetJobResult(d));
    TEST_ASSERT_FALSE(Mem_Cancel(d));
}

TEST_CASE("mem program failure", "[mem]")
{
    Mem_DeviceType *d = &Mem_Devices_Mem[0];
    TEST_ASSERT_TRUE(Mem_Init(d));
    pattern();
    TEST_ASSERT_TRUE(Mem_Write(d, 0, input, 8));
    TEST_ASSERT_EQUAL_INT(MEM_FAILED, finish(d));
}

TEST_CASE("mem erase failure", "[mem]")
{
    Mem_DeviceType *d = &Mem_Devices_Mem[0];
    TEST_ASSERT_TRUE(Mem_Init(d));
    TEST_ASSERT_TRUE(Mem_Erase(d, 0, d->sector));
    TEST_ASSERT_EQUAL_INT(MEM_FAILED, finish(d));
}

TEST_CASE("mem timeout", "[mem]")
{
    Mem_DeviceType *d = &Mem_Devices_Mem[0];
    TEST_ASSERT_TRUE(Mem_Init(d));
    TEST_ASSERT_TRUE(Mem_Erase(d, 0, d->sector));
    TEST_ASSERT_EQUAL_INT(MEM_TIMEOUT, finish(d));
    TEST_ASSERT_FALSE(Mem_IsBusy(d));
    pattern();
    TEST_ASSERT_TRUE(Mem_Read(d, 0, output, 16));
    TEST_ASSERT_EQUAL_INT(MEM_OK, finish(d));
    TEST_ASSERT_EQUAL_HEX8_ARRAY(input, output, 16);
}

TEST_CASE("mem power loss during erase", "[mem]")
{
    Mem_DeviceType *d = &Mem_Devices_Mem[0];
    TEST_ASSERT_TRUE(Mem_Init(d));
    TEST_ASSERT_TRUE(Mem_Erase(d, 0, d->sector));
    UnitySignalReady();
    TEST_ASSERT_EQUAL_INT(MEM_FAILED, finish(d));
    pattern();
    TEST_ASSERT_TRUE(Mem_Compare(d, 0, input, 16));
    TEST_ASSERT_EQUAL_INT(MEM_OK, finish(d));
}

TEST_CASE("mem restart readback", "[mem]")
{
    pattern();
    for (unsigned i = 0; i < 2; ++i) {
        const MemAcc_RouteType *r = MemAcc_GetRoute(0, i);
        TEST_ASSERT_NOT_NULL(r);
        TEST_ASSERT_TRUE(Mem_Init(r->device));
        unsigned length = i ? 512 : 16;
        TEST_ASSERT_TRUE(MemAcc_Read(r, 0, output, length));
        TEST_ASSERT_EQUAL_INT(MEM_OK, finish(r->device));
        TEST_ASSERT_EQUAL_HEX8_ARRAY(input, output, length);
    }
}
