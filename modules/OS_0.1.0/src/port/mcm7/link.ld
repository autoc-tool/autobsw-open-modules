OUTPUT_FORMAT("elf32-littlearm", "elf32-littlearm", "elf32-littlearm")
OUTPUT_ARCH(arm)
ENTRY(__start)
MEMORY
{
  flash (rx) : ORIGIN = 0x00000000, LENGTH = 8M - 4K /* reserve final page for boot configuration */
  sram (rwx) : ORIGIN = 0x20000000, LENGTH = 2M
}
SECTIONS
{
  .vectors :
  {
    KEEP(*(.vectors))
  } > flash
  .text :
  {
    _stext = .;
    *(.text .text.*)
    *(.rodata .rodata.*)
    *(.gnu.linkonce.t.*)
    *(.glue_7)
    *(.glue_7t)
    *(.got)
    *(.gcc_except_table)
    *(.ARM.extab*)
    *(.gnu.linkonce.r.*)
    . = ALIGN(4);
    __init_array_start = .;
    KEEP(*(SORT_BY_INIT_PRIORITY(.init_array.*)))
    KEEP(*(.init_array))
    __init_array_end = .;
    _etext = .;
  } > flash
  .can_pb : { KEEP(*(.can_pb)) } > flash
  .ARM.exidx :
  {
    __exidx_start = .;
    *(.ARM.exidx*)
    __exidx_end = .;
  } > flash
  .data :
  {
    _sdata = .;
    *(.data .data.*)
    *(.gnu.linkonce.d.*)
    _edata = .;
  } > sram AT > flash
  _eronly = LOADADDR(.data);
  .bss :
  {
    _sbss = .;
    *(.bss .bss.*)
    *(COMMON)
    . = ALIGN(8);
    _ebss = .;
  } > sram
  _cpu_data_size = ((_ebss + 4096 + 63) & ~63) - _sdata;
  _cpu1_idlestack = _ebss + _cpu_data_size;
  _cpu2_idlestack = _ebss + _cpu_data_size * 2;
  _cpu3_idlestack = _ebss + _cpu_data_size * 3;
  ASSERT(_cpu3_idlestack + 4096 < ORIGIN(sram) + LENGTH(sram), "Insufficient RAM for four cores")
  _sram_end = ORIGIN(sram) + LENGTH(sram);
}
