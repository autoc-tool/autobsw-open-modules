#pragma once
#include <stdbool.h>
#include <stdint.h>

typedef enum {
    MEM_UNINIT, MEM_OK, MEM_PENDING, MEM_FAILED, MEM_INCONSISTENT,
    MEM_TIMEOUT, MEM_CANCELLED, MEM_PROTECTED, MEM_IO_ERROR
} Mem_ResultType;

typedef struct {
    uint16_t id;
    uint32_t base, size, page, sector, timeoutUs;
    /* Owned by the driver. One outstanding job per device. */
    Mem_ResultType result;
    uint32_t operation, offset, remaining, budget;
    const uint8_t *source;
    uint8_t *destination;
} Mem_DeviceType;

bool Mem_Init(Mem_DeviceType *dev);
bool Mem_Read(Mem_DeviceType *dev, uint32_t offset, uint8_t *data, uint32_t length);
bool Mem_Write(Mem_DeviceType *dev, uint32_t offset, const uint8_t *data, uint32_t length);
bool Mem_Erase(Mem_DeviceType *dev, uint32_t offset, uint32_t length);
bool Mem_BlankCheck(Mem_DeviceType *dev, uint32_t offset, uint32_t length);
bool Mem_Compare(Mem_DeviceType *dev, uint32_t offset, const uint8_t *data, uint32_t length);
void Mem_MainFunction(Mem_DeviceType *dev, uint32_t elapsedUs);
bool Mem_Cancel(Mem_DeviceType *dev);
Mem_ResultType Mem_GetJobResult(const Mem_DeviceType *dev);
bool Mem_IsBusy(const Mem_DeviceType *dev);
