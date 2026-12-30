file(GLOB sources CONFIGURE_DEPENDS *.c)
target_sources(bsw_os PRIVATE ${sources})
