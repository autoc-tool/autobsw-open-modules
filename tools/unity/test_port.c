/* Embedded Unity port for the test executable only. No shell or UART is required. */
#include "test_port.h"
#include "unity.h"

enum { IDLE, REQUEST, RUNNING_CASE, WAIT_INPUT, PASSED, FAILED, MISSING };
volatile uint32_t UnityState;
volatile uint32_t UnityCases;
volatile uint32_t UnityCycles[AUTOBSW_CORES];
volatile char UnityRequest[96];
volatile char UnityLog[512];
/* Observe the OS before the first callback. A failed wakeup must not look
 * like an empty test registry. The wrapper is linked only into the test ELF. */
volatile uint32_t UnityEventReads[AUTOBSW_CORES];
volatile uint32_t UnityEventMask[AUTOBSW_CORES];
volatile uint32_t UnityEventStatus[AUTOBSW_CORES];
volatile uint32_t UnityExpectedEvent = AUTOBSW_EVENT;
StatusType __real_GetEvent(TaskType task, EventMaskRefType mask);
StatusType __wrap_GetEvent(TaskType task, EventMaskRefType mask)
{
    StatusType status = __real_GetEvent(task, mask);
    unsigned core = GetCoreID();
    UnityEventStatus[core] = status;
    UnityEventMask[core] = status == E_OK && mask ? *mask : 0;
    ++UnityEventReads[core];
    return status;
}

static unsigned used;
static TickType start, elapsed;

void unity_putc(int c)
{
    if (used < sizeof(UnityLog)-1) {
        UnityLog[used++] = (char)c;
        UnityLog[used] = 0;
    }
}
void unity_flush(void) {}
void unity_exec_time_start(void) { (void)GetCounterValue(AUTOBSW_COUNTER, &start); }
void unity_exec_time_stop(void) { (void)GetElapsedValue(AUTOBSW_COUNTER, &start, &elapsed); }
uint32_t unity_exec_time_get_ms(void) { return elapsed * AUTOBSW_TICK_US / 1000u; }
void setUp(void) {}
void tearDown(void) {}
void UnitySignalReady(void) { UnityState = WAIT_INPUT; }
__attribute__((weak)) void UnityObserveTick(unsigned core) { (void)core; }

static bool requested(const char *name)
{
    for (unsigned i = 0; i < sizeof(UnityRequest); ++i) {
        if (UnityRequest[i] != name[i]) return false;
        if (!name[i]) return true;
    }
    return false;
}

void AUTOBSW_CALLBACK(void)
{
    unsigned core = GetCoreID();
    ++UnityCycles[core];
    UnityObserveTick(core);
    if (core != 0) return;
    (void)UnityExpectedEvent;
    if (!UnityCases) UnityCases = (uint32_t)unity_get_test_count();
    if (UnityState != REQUEST) return;

    UnityState = RUNNING_CASE;
    used = 0;
    UnityLog[0] = 0;
    test_desc_t desc;
    for (int i = 0; unity_get_test_info(i, &desc); ++i) {
        if (!requested(desc.name) || desc.test_fn_count != 1) continue;
        const char *file = desc.file;
        for (const char *p = file; *p; ++p) {
            if (*p == '/' || *p == '\\') file = p + 1;
        }
        UnityBegin(file);
        UnityDefaultTestRun(desc.fn[0], desc.name, desc.line);
        int failures = UnityEnd();
        UnityState = !failures && Unity.NumberOfTests == 1 && !Unity.TestIgnores ? PASSED : FAILED;
        return;
    }
    UnityState = MISSING;
}
