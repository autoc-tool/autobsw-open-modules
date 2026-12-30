# MemAcc 0.1.0

与 Mem 0.1.0 配套。生成的 MemAcc_Cfg.c 把每个区域和子区域的索引映射到目标驱动、设备、扇区组偏移及长度。MemAcc_GetRoute 使用投影后数组的从零开始的索引。MemAcc_Read、MemAcc_Write 和 MemAcc_Erase 先检查请求是否在该扇区组内，再交给 Mem 处理。通过 route->device 对相同物理设备执行初始化、周期服务及结果查询。引用同一设备的路由共享 Busy 状态。使用示例见 Mem 0.1.0 的 README.md。
