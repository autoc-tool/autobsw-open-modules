/* GCC 10, 32-bit Arm. Keep the gcov chain in RAM for a paused Renode
 * snapshot. No target filesystem, libc I/O, or exit handler is required. */
#include <stdint.h>
struct coverage_unit {
    uint32_t version;
    struct coverage_unit *next;
};
struct coverage_unit *UnityGcovHead;

void __gcov_init(struct coverage_unit *unit)
{
    unit->next = UnityGcovHead;
    UnityGcovHead = unit;
}

void __gcov_exit(void) {}
void __gcov_merge_add(int64_t *values, unsigned n)
{
    (void)values;
    (void)n;
}
