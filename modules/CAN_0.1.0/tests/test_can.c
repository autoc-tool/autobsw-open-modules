#include "test_port.h"

#include "Can.h"
#include "unity.h"

static volatile int rx_seen;
static volatile Can_IdType rx_id;
static volatile uint8 rx_controller;
static volatile uint8 rx_length;
static volatile uint8 rx_sdu[8];
static volatile int tx_seen;
static volatile PduIdType confirmed_handle;
static volatile Can_HwHandleType received_hrh;

void canif_tx_confirmation(PduIdType can_tx_pdu_id)
{
	confirmed_handle = can_tx_pdu_id;
	++tx_seen;
}

void canif_rx_indication(const Can_HwType *mailbox, const PduInfoType *pdu_info_ptr)
{
	uint8 index;
	uint8 length = 0u;

	received_hrh = mailbox->Hoh;
	rx_id = mailbox->CanId;
	rx_controller = mailbox->ControllerId;
	if (pdu_info_ptr != (const PduInfoType *)0) {
		length = (uint8)pdu_info_ptr->SduLength;
		if (length > 8u) {
			length = 8u;
		}
		for (index = 0u; index < length; index++) {
			rx_sdu[index] = pdu_info_ptr->SduDataPtr[index];
		}
	}
	rx_length = length;
	rx_seen = 1;
}

static Can_PduType make_pdu(Can_IdType id, uint8 *sdu, uint8 length)
{
	Can_PduType pdu;

	pdu.swPduHandle = 1u;
	pdu.length = length;
	pdu.id = id;
	pdu.sdu = sdu;
	return pdu;
}

static void reset_can(void)
{
    (void)Can_SetControllerMode(0u, CAN_T_STOP);
    (void)Can_SetControllerMode(1u, CAN_T_STOP);
    Can_DeInit();
    Can_Init(NULL);
}

TEST_CASE("can init configuration contract", "[can]")
{
    const Can_ConfigType invalid = {0};
    reset_can();
    TEST_ASSERT_EQUAL_INT(CAN_OK, Can_SetControllerMode(0u, CAN_T_START));
    Can_Init(NULL);
    TEST_ASSERT_EQUAL_INT(CAN_NOT_OK, Can_SetControllerMode(0u, CAN_T_START));
    TEST_ASSERT_EQUAL_INT(CAN_OK, Can_SetControllerMode(0u, CAN_T_STOP));
    Can_DeInit();
    Can_Init(&invalid);
    TEST_ASSERT_EQUAL_INT(CAN_NOT_OK, Can_SetControllerMode(0u, CAN_T_START));
    Can_Init(NULL);
    TEST_ASSERT_EQUAL_INT(CAN_OK, Can_SetControllerMode(0u, CAN_T_START));
}

TEST_CASE("can poll tx", "[can][hil]")
{
	uint8 sdu[2] = { 0xAAu, 0xBBu };
	Can_PduType pdu = make_pdu(0x123u, sdu, 2u);

	reset_can();
	Can_SetControllerMode(CAN_CTRL0_ID, CAN_T_START);
	TEST_ASSERT_EQUAL_INT(CAN_OK, Can_Write(CAN_CTRL0_HTH, &pdu));
}

TEST_CASE("can poll busy", "[can]")
{
	uint8 sdu[1] = { 0x11u };
	Can_PduType pdu = make_pdu(0x111u, sdu, 1u);

	reset_can();
	Can_SetControllerMode(CAN_CTRL0_ID, CAN_T_START);
	(void)Can_Write(CAN_CTRL0_HTH, &pdu);
	TEST_ASSERT_EQUAL_INT(CAN_BUSY, Can_Write(CAN_CTRL0_HTH, &pdu));
}

TEST_CASE("can poll rx", "[can][hil]")
{
	volatile uint32 spins;

	rx_seen = 0;
	reset_can();
	Can_SetControllerMode(CAN_CTRL0_ID, CAN_T_START);
	UnitySignalReady();
	for (spins = 0u; (rx_seen == 0) && (spins < 20000000u); spins++) {
		Can_MainFunction_Read();
	}
	TEST_ASSERT_TRUE(rx_seen);
	TEST_ASSERT_EQUAL_HEX(0x456u, rx_id);
	TEST_ASSERT_EQUAL_UINT8(CAN_CTRL0_ID, rx_controller);
	TEST_ASSERT_EQUAL_UINT16(CAN_CTRL0_HRH, received_hrh);
	TEST_ASSERT_EQUAL_UINT8(1, rx_length);
	TEST_ASSERT_EQUAL_HEX8(0xAB, rx_sdu[0]);
}

TEST_CASE("can poll stop", "[can]")
{
	uint8 sdu[1] = { 0x22u };
	Can_PduType pdu = make_pdu(0x222u, sdu, 1u);

	reset_can();
	Can_SetControllerMode(CAN_CTRL0_ID, CAN_T_START);
	Can_SetControllerMode(CAN_CTRL0_ID, CAN_T_STOP);
	TEST_ASSERT_EQUAL_INT(CAN_NOT_OK, Can_Write(CAN_CTRL0_HTH, &pdu));
	tx_seen = rx_seen = 0;
	Can_Isr();
	TEST_ASSERT_EQUAL_INT(0, tx_seen);
	TEST_ASSERT_EQUAL_INT(0, rx_seen);
}

TEST_CASE("can irq tx", "[can][hil]")
{
	uint8 sdu[2] = { 0xCCu, 0xDDu };
	Can_PduType pdu = make_pdu(0x321u, sdu, 2u);
	volatile uint32 spins;

	tx_seen = 0;
	reset_can();
	Can_SetControllerMode(CAN_CTRL1_ID, CAN_T_START);
	TEST_ASSERT_EQUAL_INT(CAN_OK, Can_Write(CAN_CTRL1_HTH, &pdu));
	for (spins = 0u; (tx_seen == 0) && (spins < 1000000u); spins++) {
	}
	TEST_ASSERT_TRUE(tx_seen);
	TEST_ASSERT_EQUAL_UINT32(pdu.swPduHandle, confirmed_handle);
	TEST_ASSERT_EQUAL_INT(1, tx_seen);
}

TEST_CASE("can irq rx", "[can][hil]")
{
	volatile uint32 spins;

	rx_seen = 0;
	reset_can();
	Can_SetControllerMode(CAN_CTRL1_ID, CAN_T_START);
	UnitySignalReady();
	for (spins = 0u; (rx_seen == 0) && (spins < 20000000u); spins++) {
	}
	TEST_ASSERT_TRUE(rx_seen);
	TEST_ASSERT_EQUAL_HEX(0x789u, rx_id);
	TEST_ASSERT_EQUAL_UINT8(CAN_CTRL1_ID, rx_controller);
	TEST_ASSERT_EQUAL_UINT16(CAN_CTRL1_HRH, received_hrh);
	TEST_ASSERT_EQUAL_UINT8(1, rx_length);
	TEST_ASSERT_EQUAL_HEX8(0xCD, rx_sdu[0]);
}

static int wait_for_rx(int poll_read)
{
	volatile uint32 spins;

	for (spins = 0u; (rx_seen == 0) && (spins < 20000000u); spins++) {
		if (poll_read != 0) {
			Can_MainFunction_Read();
		}
	}
	return rx_seen;
}

TEST_CASE("can poll sends to irq", "[can]")
{
	uint8 sdu[2] = { 0x11u, 0x22u };
	Can_PduType pdu = make_pdu(0x151u, sdu, 2u);

	rx_seen = 0;
	reset_can();
	Can_SetControllerMode(CAN_CTRL1_ID, CAN_T_START);
	Can_SetControllerMode(CAN_CTRL0_ID, CAN_T_START);
	TEST_ASSERT_EQUAL_INT(CAN_OK, Can_Write(CAN_CTRL0_HTH, &pdu));
	TEST_ASSERT_TRUE(wait_for_rx(0));
	TEST_ASSERT_EQUAL_HEX(0x151u, rx_id);
	TEST_ASSERT_EQUAL_UINT8(CAN_CTRL1_ID, rx_controller);
	TEST_ASSERT_EQUAL_UINT8(2u, rx_length);
	TEST_ASSERT_EQUAL_HEX8(0x11u, rx_sdu[0]);
	TEST_ASSERT_EQUAL_HEX8(0x22u, rx_sdu[1]);
}

TEST_CASE("can external rx", "[can][hil]")
{
	volatile uint32 spins;

	rx_seen = 0;
	reset_can();
	Can_SetControllerMode(CAN_CTRL0_ID, CAN_T_START);
	UnitySignalReady();
	for (spins = 0u; (rx_seen == 0) && (spins < 20000000u); spins++) {
		Can_MainFunction_Read();
	}
	TEST_ASSERT_TRUE(rx_seen);
	TEST_ASSERT_EQUAL_HEX(0x654u, rx_id);
	TEST_ASSERT_EQUAL_UINT8(1u, rx_length);
	TEST_ASSERT_EQUAL_HEX8(0x5Au, rx_sdu[0]);
}

TEST_CASE("can external tx", "[can][hil]")
{
	uint8 sdu[2] = { 0x10u, 0x20u };
	Can_PduType pdu = make_pdu(0x222u, sdu, 2u);

	reset_can();
	Can_SetControllerMode(CAN_CTRL0_ID, CAN_T_START);
	TEST_ASSERT_EQUAL_INT(CAN_OK, Can_Write(CAN_CTRL0_HTH, &pdu));
}

TEST_CASE("can irq sends to poll", "[can]")
{
	uint8 sdu[2] = { 0x33u, 0x44u };
	Can_PduType pdu = make_pdu(0x251u, sdu, 2u);

	rx_seen = 0;
	reset_can();
	Can_SetControllerMode(CAN_CTRL0_ID, CAN_T_START);
	Can_SetControllerMode(CAN_CTRL1_ID, CAN_T_START);
	TEST_ASSERT_EQUAL_INT(CAN_OK, Can_Write(CAN_CTRL1_HTH, &pdu));
	TEST_ASSERT_TRUE(wait_for_rx(1));
	TEST_ASSERT_EQUAL_HEX(0x251u, rx_id);
	TEST_ASSERT_EQUAL_UINT8(CAN_CTRL0_ID, rx_controller);
	TEST_ASSERT_EQUAL_UINT8(2u, rx_length);
	TEST_ASSERT_EQUAL_HEX8(0x33u, rx_sdu[0]);
	TEST_ASSERT_EQUAL_HEX8(0x44u, rx_sdu[1]);
}

TEST_CASE("can invalid requests", "[can]")
{
	uint8 bytes[9] = {0};
	Can_PduType pdu = make_pdu(0, bytes, 9);
	reset_can();
	TEST_ASSERT_EQUAL_INT(CAN_NOT_OK, Can_SetControllerMode(0xFFu, CAN_T_START));
	TEST_ASSERT_EQUAL_INT(CAN_NOT_OK, Can_SetControllerMode(CAN_CTRL0_ID, (Can_StateTransitionType)99));
	TEST_ASSERT_EQUAL_INT(CAN_OK, Can_SetControllerMode(CAN_CTRL0_ID, CAN_T_START));
	TEST_ASSERT_EQUAL_INT(CAN_NOT_OK, Can_Write(CAN_CTRL0_HTH, NULL));
	TEST_ASSERT_EQUAL_INT(CAN_NOT_OK, Can_Write(CAN_CTRL0_HTH, &pdu));
	pdu.length = 1;
	TEST_ASSERT_EQUAL_INT(CAN_NOT_OK, Can_Write(0xFFFFu, &pdu));
	pdu.sdu = NULL;
	TEST_ASSERT_EQUAL_INT(CAN_NOT_OK, Can_Write(CAN_CTRL0_HTH, &pdu));
	pdu.sdu = bytes;
	pdu.id = 0x20000000u;
	TEST_ASSERT_EQUAL_INT(CAN_NOT_OK, Can_Write(CAN_CTRL0_HTH, &pdu));
}

TEST_CASE("can sleep wake transitions", "[can]")
{
	Can_PduType pdu = make_pdu(0, NULL, 0);
	reset_can();
	TEST_ASSERT_EQUAL_INT(CAN_NOT_OK, Can_SetControllerMode(CAN_CTRL0_ID, CAN_T_WAKEUP));
	TEST_ASSERT_EQUAL_INT(CAN_OK, Can_SetControllerMode(CAN_CTRL0_ID, CAN_T_SLEEP));
	TEST_ASSERT_EQUAL_INT(CAN_NOT_OK, Can_Write(CAN_CTRL0_HTH, &pdu));
	TEST_ASSERT_EQUAL_INT(CAN_NOT_OK, Can_SetControllerMode(CAN_CTRL0_ID, CAN_T_START));
	TEST_ASSERT_EQUAL_INT(CAN_OK, Can_SetControllerMode(CAN_CTRL0_ID, CAN_T_WAKEUP));
	TEST_ASSERT_EQUAL_INT(CAN_OK, Can_SetControllerMode(CAN_CTRL0_ID, CAN_T_START));
	TEST_ASSERT_EQUAL_INT(CAN_NOT_OK, Can_SetControllerMode(CAN_CTRL0_ID, CAN_T_START));
	TEST_ASSERT_EQUAL_INT(CAN_NOT_OK, Can_SetControllerMode(CAN_CTRL0_ID, CAN_T_SLEEP));
	TEST_ASSERT_EQUAL_INT(CAN_OK, Can_Write(CAN_CTRL0_HTH, &pdu));
}

TEST_CASE("can poll confirmation and reuse", "[can]")
{
	uint8 data[] = {0, 1, 2, 3, 0x80, 0xAA, 0xFE, 0xFF};
	Can_PduType pdu = make_pdu(0x1FFFFFFFu, data, 8);
	reset_can();
	TEST_ASSERT_EQUAL_INT(CAN_OK, Can_SetControllerMode(CAN_CTRL0_ID, CAN_T_START));
	TEST_ASSERT_EQUAL_INT(CAN_OK, Can_SetControllerMode(CAN_CTRL1_ID, CAN_T_START));
	tx_seen = rx_seen = 0;
	pdu.swPduHandle = 37;
	TEST_ASSERT_EQUAL_INT(CAN_OK, Can_Write(CAN_CTRL0_HTH, &pdu));
	TEST_ASSERT_EQUAL_INT(0, tx_seen);
	TEST_ASSERT_TRUE(wait_for_rx(0));
	TEST_ASSERT_EQUAL_HEX32(0x1FFFFFFFu, rx_id);
	TEST_ASSERT_EQUAL_UINT8(8, rx_length);
	TEST_ASSERT_EQUAL_UINT16(CAN_CTRL1_HRH, received_hrh);
	for (unsigned i = 0; i < 8; ++i) TEST_ASSERT_EQUAL_HEX8(data[i], rx_sdu[i]);
	Can_MainFunction_Write();
	Can_MainFunction_Write();
	TEST_ASSERT_EQUAL_INT(1, tx_seen);
	TEST_ASSERT_EQUAL_UINT32(37, confirmed_handle);
	pdu.swPduHandle = 42;
	TEST_ASSERT_EQUAL_INT(CAN_OK, Can_Write(CAN_CTRL0_HTH, &pdu));
	Can_MainFunction_Write();
	TEST_ASSERT_EQUAL_INT(2, tx_seen);
	TEST_ASSERT_EQUAL_UINT32(42, confirmed_handle);
}

void autoc_mcal_can_test_anchor(void)
{
}
