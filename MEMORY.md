# Mem 和 MemAcc 0.1.0

[多实例配置示例](examples/multi/AutoBsw.abp)只需 Mem 和 MemAcc。以下两块虚拟板的联合检查还需 Os 和 Build，四个模块均使用 0.1.0。示例在 SCM7 和 MCM7 上由核 0 的 10 ms 周期任务驱动两块 Flash。两个实例的设备 ID 都是 0，运行时按实例和设备分别保存状态。

## 运行联合检查

解压至较短路径，在含 autobsw.exe 的目录运行。配置校验和生成无需安装 Renode。运行检查需 PowerShell 7.4+、CMake 3.21+、Ninja、Arm GNU 工具链（含 GDB、nm 和 objcopy）与 Renode 1.17，均需在 PATH 中。仅执行可信模块、脚本和固件。

```powershell
.\autobsw.exe init --template examples/mem-scm7/AutoBsw.abp --out demo
.\autobsw.exe verify --project demo/AutoBsw.abp --all
$r = .\autobsw.exe check-target --project demo/AutoBsw.abp --variant Demo --run tools/verify-memory.ps1 --out runs | ConvertFrom-Json
if (-not $r.runtimeVerified) { $r.diagnostics; throw "Runtime verification failed" }
$build = Split-Path -Parent $r.runs.Demo.elf
Get-Content "$build/result.json"
Get-ChildItem "$build/images"
```

四核工程选择 examples/mem-mcm7/AutoBsw.abp。每次 check-target 创建独立测试目录，在该目录执行两次 Renode，冷启动写入后由新的仿真进程重读。不会自动复用其他测试目录。测试仅适用于随附的两设备配置与 MemDemo.c。

- 阶段 100 已通过路由、越界、对齐、忙状态、双页编程、比较、禁止 0 写回 1、扇区擦除、空白检查、读取和取消。
- 阶段 101 至 103 分别检查注入的编程失败、擦除失败和超时。随后在擦除完成前对虚拟设备断电，检查寄存器和已写入数据。
- 阶段 200 表示新进程读取了预期数据。脚本另行核对整幅 BIN、HEX 回转内容及重启前后文件摘要。原始日志在 Cold.log 和 Restart.log。
- 用 `pwsh -File tools/mem/Test-MemStorage.ps1` 单独检查四种存储模式、跨 64 KiB 边界转换及错误输入拒绝。

## 应用集成

选用 Build 的 External 应用模式。示例 C 代码在 tools/mem/MemDemo.c，可据此编写自己的应用。给设备调用 Mem_Init 后通过 Mem_Read、Mem_Write、Mem_Erase、Mem_BlankCheck 和 Mem_Compare 提交异步请求。也可用 MemAcc_GetRoute(area, subArea) 找到引用的扇区组，通过 MemAcc_Read、MemAcc_Write 和 MemAcc_Erase 访问。所有偏移和长度单位为字节。

```c
const MemAcc_RouteType *r = MemAcc_GetRoute(0, 1);
static uint8_t data[256];
if (r && Mem_Init(r->device)) {
    bool accepted = MemAcc_Read(r, 0, data, sizeof data);
    /* Record accepted and service the device from the periodic task. */
    (void)accepted;
}
```

每个设备只初始化一次，由同一任务串行提交与服务。每周期调用一次 `Mem_MainFunction(r->device, elapsedUs)` 并检查 `Mem_GetJobResult(r->device)`。返回 true 表示请求已接受，结果为 MEM_OK 后才能使用读取数据。等待期间缓冲区须保持有效，写缓冲区不可修改。每设备仅支持一个挂起任务。多页和多扇区操作逐项完成，取消、失败和断电均不撤销已完成的部分。写入按整页对齐，擦除按整扇区对齐，读、比较、空白检查允许任意非空范围。

## 持续复用同一镜像

```powershell
$g = .\autobsw.exe generate --project demo/AutoBsw.abp --variant Demo --out out | ConvertFrom-Json
if (-not $g.ok) { $g.diagnostics; throw "Source generation failed" }
$gen = Split-Path -Parent $g.manifest
cmake -S "$gen/generated/build" -B firmware -G Ninja "-DBSW_APP:FILEPATH=$PWD/tools/mem/MemDemo.c"
cmake --build firmware --parallel 8
.\tools\mem\Invoke-Mem.ps1 -Manifest $g.manifest -Elf firmware/os.elf -Images state -DurationMs 600
```

重复最后一条命令并指定相同的 state 目录可复用文件。普通运行命令返回日志路径，不判断自定义应用的业务结果。请对客户镜像使用副本。示例对空白测试区执行写入和擦除，不能用于有价值的原始数据。切换板型、配置或固件时，建议单独分配构建和镜像目录。

| 实例 | 数据基址 | 容量 | 页 | 扇区 | 示例使用的扇区组 |
| --- | --- | --- | --- | --- | --- |
| Mem_Internal | 0x10000000 | 256 KiB | 8 B | 4 KiB | 0，从偏移 0 开始 |
| Mem_External | 0x11000000 | 2 MiB | 256 B | 4 KiB | 1，从偏移 4096 开始 |

每块设备的 BIN 文件名为实例名、下划线、设备 ID 和 .bin。设备配置在 config/Mem_*.abc 中。Persistence 可设置为以下值。

| 模式 | 行为 |
| --- | --- |
| Persistent | 启动加载已有 BIN，完成一页或一个扇区后通过同目录临时文件替换 BIN |
| Snapshot | 加载已有 BIN，仅在显式指定 -Snapshot 时在运行结束后执行 SaveSnapshot，设备须空闲 |
| Volatile | 全新启动和模拟掉电后恢复全 0xFF，不创建 BIN |
| ReadOnly | 需要容量匹配的现有 BIN，写入和擦除返回 MEM_PROTECTED |

## Intel HEX

BIN 文件从设备偏移零开始。转换工具默认使用相对地址，传入 BaseAddress 使用总线地址。联合检查输出的 HEX 使用总线地址。导入和导出应采用同一个基址。未覆盖区域补 0xFF，校验和错误、越界、重叠、缺少 EOF 或目标已存在时拒绝转换。

```powershell
.\tools\mem\Convert-MemImage.ps1 -From state/Mem_Internal_0.bin -To internal.hex -BaseAddress 0x10000000
.\tools\mem\Convert-MemImage.ps1 -From internal.hex -To restored.bin -BaseAddress 0x10000000 -Size 262144
```

## 范围和约束

模块配置支持多实例、每实例最多 16 个设备，单块 4 KiB 至 16 MiB。扇区组按顺序连续排列，容量总和须匹配。每块数据区末尾另占 8 KiB 寄存器和编程缓冲区，全部位于 [0x10000000, 0x18000000) 且不得互相重叠。单页写入时间 WriteTimeUs、单扇区擦除时间 EraseTimeUs 采用虚拟时间。TimeoutUs 是单次硬件操作仍处于 Busy 时的驱动超时预算。掉电按页或扇区提交边界模拟，不模拟编程过程中部分位损坏、磨损和 ECC。Persistent 每次提交整幅镜像，适合功能验证，重负载测试可用 Snapshot。

这是 AutoBsw 的虚拟 Flash 驱动及扇区组路由子集，未实现 Fee、NvM 或完整 AUTOSAR Mem/MemAcc 规范。默认运行脚本适配示例板和内存外设，未接入其他虚拟外设。对外分发前应核实板级代码和第三方组件授权。
