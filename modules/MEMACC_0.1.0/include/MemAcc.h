#pragma once
#include "Mem.h"

typedef struct {
    uint32_t area, subArea;
    Mem_DeviceType *device;
    uint32_t offset, size;
} MemAcc_RouteType;

const MemAcc_RouteType *MemAcc_GetRoute(uint32_t area, uint32_t subArea);
bool MemAcc_Read(const MemAcc_RouteType *route, uint32_t offset, uint8_t *data, uint32_t length);
bool MemAcc_Write(const MemAcc_RouteType *route, uint32_t offset, const uint8_t *data, uint32_t length);
bool MemAcc_Erase(const MemAcc_RouteType *route, uint32_t offset, uint32_t length);
