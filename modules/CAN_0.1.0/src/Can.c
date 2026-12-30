#include <nuttx/config.h>
#include <stdint.h>

#include <nuttx/irq.h>
#include <nuttx/arch.h>
#include <arch/irq.h>

#include "Can.h"

#define REG_CTRL     0x00u
#define REG_STATUS   0x04u
#define REG_TX_ID    0x08u
#define REG_TX_DLC   0x0Cu
#define REG_TX_DATA0 0x10u
#define REG_TX_DATA1 0x14u
#define REG_TX_KICK  0x18u
#define REG_RX_ID    0x1Cu
#define REG_RX_DLC   0x20u
#define REG_RX_DATA0 0x24u
#define REG_RX_DATA1 0x28u
#define REG_RX_POP   0x2Cu
#define REG_KBPS     0x30u
#define REG_CODE     0x34u
#define REG_MASK     0x38u

#define CTRL_ENABLE  (1u << 0)
#define CTRL_STARTED (1u << 1)

#define STATUS_RX_PENDING (1u << 0)
#define STATUS_TX_DONE    (1u << 1)
#define STATUS_TX_BUSY    (1u << 2)

extern void canif_tx_confirmation(PduIdType can_tx_pdu_id);
extern void canif_rx_indication(const Can_HwType *mailbox, const PduInfoType *pdu_info_ptr);

typedef struct
{
    uint32 base;
    uint8 id;
    uint8 irq;
    uint8 polling;
    Can_HwHandleType hth;
    Can_HwHandleType hrh;
} Can_CtrlCfg;

static const Can_CtrlCfg can_cfg[CAN_CONTROLLER_COUNT] =
{
    {
        CAN_CTRL0_BASE, CAN_CTRL0_ID, CAN_CTRL0_IRQ, CAN_CTRL0_POLLING,
        CAN_CTRL0_HTH, CAN_CTRL0_HRH
    },
    {
        CAN_CTRL1_BASE, CAN_CTRL1_ID, CAN_CTRL1_IRQ, CAN_CTRL1_POLLING,
        CAN_CTRL1_HTH, CAN_CTRL1_HRH
    },
};

static Can_DriverStateType can_driver_state = CAN_UNINIT;
static Can_ControllerStateType can_controller_state[CAN_CONTROLLER_COUNT];
static volatile PduIdType can_tx_pdu[CAN_CONTROLLER_COUNT];
static volatile uint8 can_tx_pending[CAN_CONTROLLER_COUNT];
static uint8 can_rx_sdu[CAN_CONTROLLER_COUNT][8];
static uint8 can_irq_attached[CAN_CONTROLLER_COUNT];

_Static_assert(CAN_CONTROLLER_COUNT == 2, "two mailboxes required");
_Static_assert(CAN_CTRL0_ID == 0 && CAN_CTRL1_ID == 1, "controller index");
_Static_assert(CAN_CTRL0_HTH != CAN_CTRL1_HTH && CAN_CTRL0_HRH != CAN_CTRL1_HRH, "ambiguous handle");
_Static_assert(CAN_CTRL0_IRQ != CAN_CTRL1_IRQ && CAN_CTRL0_IRQ < AUTOC_IRQ_NEXTINT &&
               CAN_CTRL1_IRQ < AUTOC_IRQ_NEXTINT, "CAN IRQ routing");

static uint32 can_read(uint32 base, uint32 offset)
{
    return *(volatile uint32 *)(base + offset);
}

static void can_write(uint32 base, uint32 offset, uint32 value)
{
    *(volatile uint32 *)(base + offset) = value;
}

static int can_index_by_id(uint8 controller)
{
    uint32 index;

    for (index = 0u; index < CAN_CONTROLLER_COUNT; index++)
    {
        if (can_cfg[index].id == controller)
        {
            return (int)index;
        }
    }
    return -1;
}

static int can_index_by_hth(Can_HwHandleType hth)
{
    uint32 index;

    for (index = 0u; index < CAN_CONTROLLER_COUNT; index++)
    {
        if (can_cfg[index].hth == hth)
        {
            return (int)index;
        }
    }
    return -1;
}

static void can_confirm_tx(uint32 index)
{
    const Can_CtrlCfg *cfg = &can_cfg[index];
    uint32 status = can_read(cfg->base, REG_STATUS);

    if ((status & STATUS_TX_DONE) == 0u)
    {
        return;
    }

    can_write(cfg->base, REG_STATUS, STATUS_TX_DONE);
    if (can_tx_pending[index] != 0u)
    {
        PduIdType pdu = can_tx_pdu[index];

        can_tx_pending[index] = 0u;
        canif_tx_confirmation(pdu);
    }
}

static void can_deliver_rx(uint32 index)
{
    const Can_CtrlCfg *cfg = &can_cfg[index];
    uint32 status = can_read(cfg->base, REG_STATUS);
    uint32 dlc;
    uint32 data0;
    uint32 data1;
    uint32 byte;
    Can_HwType mailbox;
    PduInfoType info;

    if ((status & STATUS_RX_PENDING) == 0u)
    {
        return;
    }

    dlc = can_read(cfg->base, REG_RX_DLC) & 0xFu;
    if (dlc > 8u)
    {
        can_write(cfg->base, REG_RX_POP, 1u);
        return;
    }
    data0 = can_read(cfg->base, REG_RX_DATA0);
    data1 = can_read(cfg->base, REG_RX_DATA1);
    for (byte = 0u; byte < 4u; byte++)
    {
        can_rx_sdu[index][byte] = (uint8)((data0 >> (8u * byte)) & 0xFFu);
        can_rx_sdu[index][byte + 4u] = (uint8)((data1 >> (8u * byte)) & 0xFFu);
    }

    mailbox.CanId = can_read(cfg->base, REG_RX_ID);
    mailbox.Hoh = cfg->hrh;
    mailbox.ControllerId = cfg->id;
    info.SduDataPtr = can_rx_sdu[index];
    info.MetaDataPtr = (uint8 *)0;
    info.SduLength = (PduLengthType)dlc;

    can_write(cfg->base, REG_RX_POP, 1u);
    canif_rx_indication(&mailbox, &info);
}

static void can_service(uint32 index)
{
    if ((can_driver_state != CAN_READY) || (can_controller_state[index] != CAN_CS_STARTED))
    {
        return;
    }
    can_confirm_tx(index);
    can_deliver_rx(index);
}

static int can_nvic_isr(int irq, void *context, void *arg)
{
    (void)irq;
    (void)context;
    can_service((uint32)(uintptr_t)arg);
    return OK;
}

static void can_irq_set(uint32 index, int enable)
{
    int irq = AUTOC_IRQ_EXINT + can_cfg[index].irq;

    if (can_cfg[index].polling != 0u)
    {
        return;
    }
    if (enable != 0)
    {
        up_enable_irq(irq);
    }
    else
    {
        up_disable_irq(irq);
    }
}

#if CAN_CONFIG_MODE == CAN_PRE_COMPILE
static const Can_ConfigType Can_PreCompile = {
    CAN_CONFIG_MAGIC, CAN_CONFIG_COMPATIBILITY,
    {{CAN_CTRL0_KBPS, CAN_CTRL0_CODE, CAN_CTRL0_MASK},
     {CAN_CTRL1_KBPS, CAN_CTRL1_CODE, CAN_CTRL1_MASK}}
};
#endif

static int Can_Valid(const Can_ConfigType *cfg)
{
    if (cfg == NULL || cfg->Magic != CAN_CONFIG_MAGIC ||
        cfg->Compatibility != CAN_CONFIG_COMPATIBILITY) return 0;
    for (uint32 i = 0; i < CAN_CONTROLLER_COUNT; ++i)
    {
        const Can_ChannelType *c = &cfg->Channel[i];
        if ((c->BaudRate != 125u && c->BaudRate != 250u &&
             c->BaudRate != 500u && c->BaudRate != 1000u) ||
            c->FilterCode > 0x1FFFFFFFu || c->FilterMask > 0x1FFFFFFFu) return 0;
    }
    return 1;
}

void Can_Init(const Can_ConfigType *Config)
{
    uint32 index;

    if (can_driver_state != CAN_UNINIT) return;
#if CAN_CONFIG_MODE == CAN_PRE_COMPILE
    if (Config != NULL) return;
    Config = &Can_PreCompile;
#elif CAN_CONFIG_MODE == CAN_LINK_TIME
    if (Config != NULL) return;
    Config = &Can_LinkConfig;
#endif
    /* Reject the entire set before the first peripheral access. */
    if (!Can_Valid(Config)) return;
    for (index = 0u; index < CAN_CONTROLLER_COUNT; index++)
    {
        const Can_ChannelType *channel = &Config->Channel[index];
        can_irq_set(index, 0);
        can_write(can_cfg[index].base, REG_KBPS, channel->BaudRate);
        can_write(can_cfg[index].base, REG_CODE, channel->FilterCode);
        can_write(can_cfg[index].base, REG_MASK, channel->FilterMask);
        can_write(can_cfg[index].base, REG_CTRL, CTRL_ENABLE);
        can_write(can_cfg[index].base, REG_RX_POP, 1u);
        can_tx_pending[index] = 0u;
        can_controller_state[index] = CAN_CS_STOPPED;
        if ((can_irq_attached[index] == 0u) && (can_cfg[index].polling == 0u))
        {
            if (irq_attach(AUTOC_IRQ_EXINT + can_cfg[index].irq, can_nvic_isr,
                           (void *)(uintptr_t)index) != OK)
            {
                return;
            }
            can_irq_attached[index] = 1u;
        }
    }
    can_driver_state = CAN_READY;
}

void Can_DeInit(void)
{
    if (can_driver_state != CAN_READY) return;
    irqstate_t flags = enter_critical_section();
    for (uint32 i = 0; i < CAN_CONTROLLER_COUNT; ++i)
    {
        if (can_controller_state[i] == CAN_CS_STARTED)
        {
            leave_critical_section(flags);
            return;
        }
    }
    can_driver_state = CAN_UNINIT;
    for (uint32 i = 0; i < CAN_CONTROLLER_COUNT; ++i)
    {
        can_irq_set(i, 0);
        can_write(can_cfg[i].base, REG_CTRL, 0u);
        can_write(can_cfg[i].base, REG_STATUS, STATUS_TX_DONE);
        can_write(can_cfg[i].base, REG_RX_POP, 1u);
        can_tx_pending[i] = 0u;
        can_controller_state[i] = CAN_CS_UNINIT;
    }
    leave_critical_section(flags);
}

Can_ReturnType Can_SetControllerMode(uint8 controller, Can_StateTransitionType transition)
{
    int index;
    uint32 base;

    index = can_index_by_id(controller);
    if ((can_driver_state != CAN_READY) || (index < 0))
    {
        return CAN_NOT_OK;
    }
    base = can_cfg[index].base;

    Can_ControllerStateType state = can_controller_state[index];
    if ((transition == CAN_T_START && state != CAN_CS_STOPPED) ||
        (transition == CAN_T_SLEEP && state != CAN_CS_STOPPED) ||
        (transition == CAN_T_WAKEUP && state != CAN_CS_SLEEP))
    {
        return CAN_NOT_OK;
    }
    switch (transition)
    {
    case CAN_T_START:
        can_write(base, REG_CTRL, CTRL_ENABLE | CTRL_STARTED);
        can_controller_state[index] = CAN_CS_STARTED;
        can_irq_set((uint32)index, 1);
        break;
    case CAN_T_STOP:
        can_irq_set((uint32)index, 0);
        can_write(base, REG_CTRL, CTRL_ENABLE);
        can_write(base, REG_RX_POP, 1u);
        can_controller_state[index] = CAN_CS_STOPPED;
        can_tx_pending[index] = 0u;
        break;
    case CAN_T_SLEEP:
        can_irq_set((uint32)index, 0);
        can_write(base, REG_CTRL, CTRL_ENABLE);
        can_write(base, REG_RX_POP, 1u);
        can_controller_state[index] = CAN_CS_SLEEP;
        can_tx_pending[index] = 0u;
        break;
    case CAN_T_WAKEUP:
        can_write(base, REG_CTRL, CTRL_ENABLE);
        can_controller_state[index] = CAN_CS_STOPPED;
        break;
    default:
        return CAN_NOT_OK;
    }

    return CAN_OK;
}

Can_ReturnType Can_Write(Can_HwHandleType hth, const Can_PduType *pdu)
{
    int index;
    uint32 base;
    uint32 data0;
    uint32 data1;
    uint32 byte;
    uint8 length;

    index = can_index_by_hth(hth);
    if ((can_driver_state != CAN_READY) || (index < 0) || (pdu == (const Can_PduType *)0))
    {
        return CAN_NOT_OK;
    }
    if (can_controller_state[index] != CAN_CS_STARTED)
    {
        return CAN_NOT_OK;
    }
    if (pdu->length > 8u || (pdu->length != 0u && pdu->sdu == NULL) || pdu->id > 0x1fffffffu)
    {
        return CAN_NOT_OK;
    }
    base = can_cfg[index].base;

    length = pdu->length;
    data0 = 0u;
    data1 = 0u;
    for (byte = 0u; byte < length && byte < 4u; byte++)
    {
        data0 |= (uint32)pdu->sdu[byte] << (8u * byte);
    }
    for (; byte < length; byte++)
    {
        data1 |= (uint32)pdu->sdu[byte] << (8u * (byte - 4u));
    }

    irqstate_t flags = enter_critical_section();
    if (can_controller_state[index] != CAN_CS_STARTED)
    {
        leave_critical_section(flags);
        return CAN_NOT_OK;
    }
    if (can_tx_pending[index] || (can_read(base, REG_STATUS) & (STATUS_TX_BUSY | STATUS_TX_DONE)))
    {
        leave_critical_section(flags);
        return CAN_BUSY;
    }
    can_tx_pdu[index] = pdu->swPduHandle;
    can_tx_pending[index] = 1u;
    can_write(base, REG_TX_ID, pdu->id);
    can_write(base, REG_TX_DLC, length);
    can_write(base, REG_TX_DATA0, data0);
    can_write(base, REG_TX_DATA1, data1);
    can_write(base, REG_TX_KICK, 1u);
    leave_critical_section(flags);
    return CAN_OK;
}

void Can_MainFunction_Read(void)
{
    uint32 index;

    if (can_driver_state != CAN_READY)
    {
        return;
    }
    for (index = 0u; index < CAN_CONTROLLER_COUNT; index++)
    {
        if (can_cfg[index].polling != 0u && can_controller_state[index] == CAN_CS_STARTED)
        {
            can_deliver_rx(index);
        }
    }
}

void Can_MainFunction_Write(void)
{
    uint32 index;

    if (can_driver_state != CAN_READY)
    {
        return;
    }
    for (index = 0u; index < CAN_CONTROLLER_COUNT; index++)
    {
        if (can_cfg[index].polling != 0u && can_controller_state[index] == CAN_CS_STARTED)
        {
            can_confirm_tx(index);
        }
    }
}

void Can_Isr(void)
{
    uint32 index;

    for (index = 0u; index < CAN_CONTROLLER_COUNT; index++)
    {
        if (can_cfg[index].polling == 0u)
        {
            can_service(index);
        }
    }
}
