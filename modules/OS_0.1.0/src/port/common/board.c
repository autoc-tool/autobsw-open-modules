#include <nuttx/config.h>
#include <nuttx/board.h>
#include <nuttx/arch.h>

extern void StartOS(void);

/* Called by NuttX on each CPU after IRQ and timer initialization. */
void board_early_initialize(void)
{
    StartOS();
}

int autoc_init_main(int argc, char **argv)
{
    (void)argc;
    (void)argv;
    return 0;
}

/* Retain a small per-CPU diagnostic buffer for a debugger, no UART required. */
static volatile char console[CONFIG_RT_FRAMEWORK_NCORES][256];
static unsigned int position[CONFIG_RT_FRAMEWORK_NCORES];
void up_putc(int ch)
{
    unsigned int cpu = up_cpu_index();
    console[cpu][position[cpu]++ & 255u] = (char)ch;
}
