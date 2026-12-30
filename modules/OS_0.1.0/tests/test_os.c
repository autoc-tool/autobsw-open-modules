#include "test_port.h"
#include "unity.h"

static volatile uint32_t bad_task[AUTOBSW_CORES], bad_event[AUTOBSW_CORES];
static volatile uint32_t bad_table[AUTOBSW_CORES], bad_period[AUTOBSW_CORES];
static TickType last[AUTOBSW_CORES];

/* Sample each core in its own task. Only core 0 drives the Unity runner. */
void UnityObserveTick(unsigned core)
{
    TaskType task = INVALID_TASK;
    TaskStateType state;
    EventMaskType mask;
    ScheduleTableStatusType table;
    TickType tick;
    if (GetTaskID(&task) != E_OK || task != AUTOBSW_PERIODIC_TASK ||
        GetTaskState(task, &state) != E_OK || state != RUNNING)
        ++bad_task[core];
    if (GetEvent(AUTOBSW_PERIODIC_TASK, &mask) != E_OK || (mask & AUTOBSW_EVENT))
        ++bad_event[core];
    if (GetScheduleTableStatus(AUTOBSW_SCHEDULE, &table) != E_OK || table != SCHEDULETABLE_RUNNING)
        ++bad_table[core];
    if (GetCounterValue(AUTOBSW_COUNTER, &tick) != E_OK) {
        ++bad_period[core];
    } else {
        if (UnityCycles[core] > 1 && tick - last[core] != AUTOBSW_PERIOD_TICKS)
            ++bad_period[core];
        last[core] = tick;
    }
}

TEST_CASE("os startup and cores", "[os]")
{
    for (unsigned i = 0; i < AUTOBSW_CORES; ++i) {
        TEST_ASSERT_EQUAL_UINT8(E_OK, AutoBsw_Status[i]);
        TEST_ASSERT_GREATER_THAN_UINT32(2, UnityCycles[i]);
    }
}

TEST_CASE("os task identity", "[os]")
{
    for (unsigned i = 0; i < AUTOBSW_CORES; ++i)
        TEST_ASSERT_EQUAL_UINT32(0, bad_task[i]);
}

TEST_CASE("os schedule and counter", "[os]")
{
    for (unsigned i = 0; i < AUTOBSW_CORES; ++i) {
        TEST_ASSERT_EQUAL_UINT32(0, bad_table[i]);
        TEST_ASSERT_EQUAL_UINT32(0, bad_period[i]);
    }
}

TEST_CASE("os elapsed ticks", "[os]")
{
    TickType now, previous, delta;
    TEST_ASSERT_EQUAL_INT(E_OK, GetCounterValue(AUTOBSW_COUNTER, &now));
    TEST_ASSERT_GREATER_THAN_UINT32(3, now);
    previous = now - 3;
    TEST_ASSERT_EQUAL_INT(E_OK, GetElapsedValue(AUTOBSW_COUNTER, &previous, &delta));
    TEST_ASSERT_GREATER_OR_EQUAL_UINT32(3, delta);
    TEST_ASSERT_EQUAL_UINT32(previous - (now - 3), delta);
    previous = 1073741823u; /* max_allowed_value in the generated OS profile */
    TEST_ASSERT_EQUAL_INT(E_OK, GetElapsedValue(AUTOBSW_COUNTER, &previous, &delta));
    TEST_ASSERT_EQUAL_UINT32(previous + 1u, delta);
}

TEST_CASE("os current application", "[os]")
{
    ApplicationStateType state;
    TEST_ASSERT_EQUAL_UINT32(GetCoreID(), GetApplicationID());
    TEST_ASSERT_EQUAL_UINT32(GetApplicationID(), GetCurrentApplicationID());
    TEST_ASSERT_EQUAL_INT(E_OK, GetApplicationState(GetApplicationID(), &state));
    TEST_ASSERT_EQUAL_INT(APPLICATION_ACCESSIBLE, state);
}

TEST_CASE("os null outputs", "[os]")
{
    TickType tick = 0;
    TEST_ASSERT_EQUAL_INT(E_OS_PARAM_POINTER, GetCounterValue(AUTOBSW_COUNTER, NULL));
    TEST_ASSERT_EQUAL_INT(E_OS_PARAM_POINTER, GetElapsedValue(AUTOBSW_COUNTER, NULL, &tick));
    TEST_ASSERT_EQUAL_INT(E_OS_PARAM_POINTER, GetElapsedValue(AUTOBSW_COUNTER, &tick, NULL));
    TEST_ASSERT_EQUAL_INT(E_OS_PARAM_POINTER, GetEvent(AUTOBSW_PERIODIC_TASK, NULL));
}

TEST_CASE("os interrupt nesting", "[os]")
{
    TickType tick;
    /* Always restore the interrupt state before invoking Unity assertions. */
    DisableAllInterrupts();
    StatusType disabled = GetCounterValue(AUTOBSW_COUNTER, &tick);
    EnableAllInterrupts();
    SuspendAllInterrupts();
    SuspendAllInterrupts();
    ResumeAllInterrupts();
    StatusType nested = GetCounterValue(AUTOBSW_COUNTER, &tick);
    ResumeAllInterrupts();
    SuspendOSInterrupts();
    StatusType suspended = GetCounterValue(AUTOBSW_COUNTER, &tick);
    ResumeOSInterrupts();
    TEST_ASSERT_EQUAL_INT(E_OS_DISABLEDINT, disabled);
    TEST_ASSERT_EQUAL_INT(E_OS_DISABLEDINT, nested);
    TEST_ASSERT_EQUAL_INT(E_OS_DISABLEDINT, suspended);
    TEST_ASSERT_EQUAL_INT(E_OK, GetCounterValue(AUTOBSW_COUNTER, &tick));
}

TEST_CASE("os schedule restart", "[os]")
{
    ScheduleTableStatusType state = SCHEDULETABLE_RUNNING;
    StatusType stop = StopScheduleTable(AUTOBSW_SCHEDULE);
    StatusType query = GetScheduleTableStatus(AUTOBSW_SCHEDULE, &state);
    StatusType restart = StartScheduleTableRel(AUTOBSW_SCHEDULE, AUTOBSW_PERIOD_TICKS);
    TEST_ASSERT_EQUAL_INT(E_OK, stop);
    TEST_ASSERT_EQUAL_INT(E_OK, query);
    TEST_ASSERT_EQUAL_INT(SCHEDULETABLE_STOPPED, state);
    TEST_ASSERT_EQUAL_INT(E_OK, restart);
    TEST_ASSERT_EQUAL_INT(E_OK, GetScheduleTableStatus(AUTOBSW_SCHEDULE, &state));
    TEST_ASSERT_EQUAL_INT(SCHEDULETABLE_RUNNING, state);
}

TEST_CASE("os task events", "[os]")
{
    for (unsigned i = 0; i < AUTOBSW_CORES; ++i)
        TEST_ASSERT_EQUAL_UINT32(0, bad_event[i]);
    EventMaskType mask;
    TEST_ASSERT_EQUAL_INT(E_OK, SetEvent(AUTOBSW_PERIODIC_TASK, AUTOBSW_EVENT));
    TEST_ASSERT_EQUAL_INT(E_OK, GetEvent(AUTOBSW_PERIODIC_TASK, &mask));
    TEST_ASSERT_EQUAL_UINT32(AUTOBSW_EVENT, mask & AUTOBSW_EVENT);
    TEST_ASSERT_EQUAL_INT(E_OK, SetEvent(AUTOBSW_PERIODIC_TASK, AUTOBSW_EVENT));
    TEST_ASSERT_EQUAL_INT(E_OK, ClearEvent(AUTOBSW_EVENT));
    TEST_ASSERT_EQUAL_INT(E_OK, GetEvent(AUTOBSW_PERIODIC_TASK, &mask));
    TEST_ASSERT_EQUAL_UINT32(0, mask & AUTOBSW_EVENT);
}
