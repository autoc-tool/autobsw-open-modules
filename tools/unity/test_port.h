#pragma once
#include "Os_Cfg.h"

/* A test may signal that it is ready for a frame from the host. */
void UnitySignalReady(void);
void UnityObserveTick(unsigned core);
extern volatile uint32_t UnityCycles[AUTOBSW_CORES];
