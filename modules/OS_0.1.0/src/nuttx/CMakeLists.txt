target_include_directories(bsw_environment SYSTEM INTERFACE include)
target_include_directories(bsw_os PRIVATE ../arch/arm/src/common ../arch/arm/src/armv7-m sched fs mm libs/libc drivers)
file(GLOB_RECURSE sources CONFIGURE_DEPENDS *.c *.S ../arch/*.c ../arch/*.S)
target_sources(bsw_os PRIVATE ${sources})
# User-space libc and allocator sources use the public NuttX API.
list(FILTER sources EXCLUDE REGEX "/nuttx/(libs|mm)/")
set_source_files_properties(${sources} TARGET_DIRECTORY bsw_os PROPERTIES COMPILE_DEFINITIONS __KERNEL__)
