add_library(bsw_memacc OBJECT MemAcc.c "${GEN}/generated/MemAcc_Cfg.c")
add_library(Bsw::MemAcc ALIAS bsw_memacc)
target_include_directories(bsw_environment INTERFACE ../include)
target_link_libraries(bsw_memacc PRIVATE bsw_environment)
