#ifndef CAN_H
#define CAN_H

#include "can_generaltypes.h"
#include "Can_Cfg.h"

#include "Can_PBcfg.h"

void Can_Init(const Can_ConfigType *Config);
void Can_DeInit(void);
Can_ReturnType Can_SetControllerMode(uint8 controller, Can_StateTransitionType transition);
Can_ReturnType Can_Write(Can_HwHandleType hth, const Can_PduType *pdu);
void Can_MainFunction_Read(void);
void Can_MainFunction_Write(void);
void Can_Isr(void);

#endif
