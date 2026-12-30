#ifndef CAN_GENERALTYPES_H
#define CAN_GENERALTYPES_H

#include "Std_Types.h"
#include "comstack_types.h"

typedef uint32 Can_IdType;
typedef uint16 Can_HwHandleType;

typedef enum
{
    CAN_UNINIT = 0,
    CAN_READY
} Can_DriverStateType;

typedef enum
{
    CAN_CS_UNINIT = 0,
    CAN_CS_STARTED,
    CAN_CS_STOPPED,
    CAN_CS_SLEEP
} Can_ControllerStateType;

typedef enum
{
    CAN_T_START,
    CAN_T_STOP,
    CAN_T_SLEEP,
    CAN_T_WAKEUP
} Can_StateTransitionType;

typedef enum
{
    CAN_OK = 0,
    CAN_NOT_OK,
    CAN_BUSY
} Can_ReturnType;

typedef enum
{
    CANTRCV_TRCVMODE_NORMAL = 0,
    CANTRCV_TRCVMODE_STANDBY,
    CANTRCV_TRCVMODE_SLEEP
} CanTrcv_TrcvModeType;

typedef enum
{
    CANTRCV_WUMODE_ENABLE = 0,
    CANTRCV_WUMODE_DISABLE,
    CANTRCV_WUMODE_CLEAR
} CanTrcv_TrcvWakeupModeType;

typedef enum
{
    CANTRCV_WU_ERROR = 0,
    CANTRCV_WU_NOT_SUPPORTED,
    CANTRCV_WU_BY_BUS,
    CANTRCV_WU_INTERNALLY,
    CANTRCV_WU_RESET,
    CANTRCV_WU_POWER_ON,
    CANTRCV_WU_BY_PIN,
    CANTRCV_WU_BY_SYSERR
} CanTrcv_TrcvWakeupReasonType;

typedef struct
{
    PduIdType swPduHandle;
    uint8 length;
    Can_IdType id;
    uint8 *sdu;
} Can_PduType;

typedef struct
{
    Can_IdType CanId;
    Can_HwHandleType Hoh;
    uint8 ControllerId;
} Can_HwType;

#endif
