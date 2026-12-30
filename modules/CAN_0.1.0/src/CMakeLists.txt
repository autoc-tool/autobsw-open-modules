add_library(bsw_can OBJECT Can.c
    "${GEN}/generated/Can_Lcfg.c"
    "${GEN}/generated/Can_PBcfg.c"
    "${GEN}/generated/EcuM_Can.c")
add_library(Bsw::Can ALIAS bsw_can)
target_include_directories(bsw_environment INTERFACE ../include)
target_link_libraries(bsw_can PRIVATE bsw_environment)
