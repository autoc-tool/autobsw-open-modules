/* Compile with the generated headers from examples/multi. */
#include "MemAcc_Cfg.h"

enum { Mem_Internal, Mem_External };

_Static_assert(MEMACC_ROUTE_COUNT == 3u, "memory routes");
_Static_assert(Mem_Internal_DEVICE_COUNT == 1u && Mem_External_DEVICE_COUNT == 2u, "memory devices");
_Static_assert(MemAcc_ROUTE_0_DRIVER == Mem_Internal && MemAcc_ROUTE_0_DEVICE == 0u, "internal Flash0");
_Static_assert(MemAcc_ROUTE_1_DRIVER == Mem_External && MemAcc_ROUTE_1_DEVICE == 1u, "external Flash1");
_Static_assert(MemAcc_ROUTE_2_DRIVER == Mem_External && MemAcc_ROUTE_2_DEVICE == 0u, "external Flash0");
_Static_assert(MemAcc_ROUTE_1_BATCH == 0u, "sector batch");
