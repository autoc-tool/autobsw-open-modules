#include "Os_Cfg.h"

/* Observe these counters from the debugger. Each core owns one slot. */
volatile uint32_t OsDemo_Count[AUTOBSW_CORES];

void AUTOBSW_CALLBACK(void)
{
    OsDemo_Count[GetCoreID()]++;
}
