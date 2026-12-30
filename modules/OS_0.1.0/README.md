# AutoBsw OS 0.1.0

本包提供 SCM7 单核和 MCM7 四核两套 Cortex-M7 移植。两者使用定制 NuttX、rt_framework、1 ms SysTick 和 160 MHz 板级时钟。只需 Os 一个模块。最小示例不依赖 EcuC、Can、Python 解释器、VCOS 仓库或预编译内核。

## 构建

Windows x64 下使用 CMake、Ninja 和 Arm GNU 工具链。验证版本为 CMake 3.26.4、arm-none-eabi-gcc 10.3.1。把这些命令加入 PATH。独立模块压缩包请解压到 autobsw.exe 同级的 modules 目录，保留 OS_0.1.0 文件夹。请单独安装 AutoBsw 工具。

在含 autobsw.exe 的目录执行以下命令。建议使用较短的工作路径。

```powershell
$os = 'modules/OS_0.1.0'
cmake -S $os -B build/scm7 -G Ninja -DBOARD=scm7
cmake --build build/scm7 --parallel 8

cmake -S $os -B build/mcm7 -G Ninja -DBOARD=mcm7
cmake --build build/mcm7 --parallel 8
```

CMake 配置阶段调用 AutoBsw 执行校验和源码生成。编译使用本次生成的 runtime/os、generated 和示例应用。每个构建目录下的 firmware/os.elf 可直接用于对应虚拟板。链接映射见 os.map。使用源仓库中的主程序时，可追加 `-DAUTOBSW:FILEPATH=$PWD/target/release/autobsw.exe`。

## 配置自己的工程

```powershell
$os = 'modules/OS_0.1.0'
.\autobsw.exe init --template "$os/examples/mcm7/AutoBsw.abp" --out my-os
.\autobsw.exe verify --project my-os/AutoBsw.abp --all
cmake -S $os -B build/custom -G Ninja -DBOARD=mcm7 "-DPROJECT_FILE:FILEPATH=$PWD/my-os/AutoBsw.abp"
cmake --build build/custom --parallel 8
```

在 my-os/Os.abc 修改 Task.PeriodMs.value 后重新构建。默认 Demo 变体为 10 ms，可用 -DVARIANT 更换目标变体。用 -DOS_APP:FILEPATH 指向自己的 C 文件，包含 Os_Cfg.h 并实现 `void AUTOBSW_CALLBACK(void)`。MCM7 的各核会并发执行同一回调，用 GetCoreID() 区分当前核。共享资源需由应用同步。

## 检查启动和调度

可选检查需要 PowerShell 7.4+ 和 Renode，验证版本为 1.17.0。MCM7 的核释放脚本由仿真器内部执行。脚本使用随包提供的最小应用，通过符号读取各核计数及状态，不要求 UART。

```powershell
pwsh -File modules/OS_0.1.0/examples/check.ps1 -Board scm7 -Build build/scm7
pwsh -File modules/OS_0.1.0/examples/check.ps1 -Board mcm7 -Build build/mcm7
```

默认在 500、700、900 ms 读取 OsDemo_Count。连续两个 200 ms 窗口内每核应各增加 20 次，AutoBsw_Status 每核为 0。改为 20 ms 后追加 -PeriodMs 20，预期各增加 10 次。报告和原始日志见构建目录的 smoke/。启动阶段耗时与工具链及模拟器速度有关。

## 实现和边界

- src/nuttx 是按两个示例的实际链接和头文件依赖裁剪的 NuttX 源码。src/arch 为 ARMv7-M 相关代码。src/port/common 提供启动、中断、堆和系统时钟，src/port/scm7 和 src/port/mcm7 提供各自芯片头、内核配置和链接脚本。构建时只选择一个板型。包含汇编和分目标宏，编译以 src/CMakeLists.txt 为准。
- src/rt_framework 提供任务、事件、软件计数器、周期调度表及中断等。启动顺序为 __start、nx_start、board_early_initialize、StartOS。MCM7 使用 BMP 四核配置，同一 ELF 启动四个内核实例。各核拥有独立的初始化任务、周期任务、栈、事件、计数器、调度表和 SysTick 入口。四核共享一组周期和优先级配置。
- 本配置不提供通用跨核 IPI、跨核任务激活、任意任务拓扑或完整 RTE。MCM7 使用共享标志在各核下一次系统节拍处理关机请求，关机时延和故障恢复未验证。仅在随附虚拟板上检查了启动和周期调度，未验证实物芯片。
- 独立入口仅用于 Os 单模块工程。联合工程选用 Build 0.1.0 与 Can 0.1.0，从 `generated/build` 构建。OS 通过 `add_subdirectory` 调用 port、nuttx 和 rt_framework 下的 CMake，导出 `Bsw::Os`。仅核 0 负责 CAN 中断和轮询。默认应用见生成目录的 `generated/demo/Os_Demo.c.in`，替换应用时需提供相应回调。
- 本移植要求任务栈为 1024 到 65528 字节且按 8 字节对齐，回调名以 `App_` 开头且总长度为 5 到 63 个字符。应用需另外评估实际栈占用。
- 模块定义见 Os.arxml。普通规则见 rules.json，复杂校验见 validation/。可编辑规则单独计算摘要，内核、模板和构建文件由 module.json 校验。对这些文件做变更时需重新计算对应 SHA-256 并按版本发布。
- 来源为本地 VCOS 的定制 NuttX、rt_framework 和 AutoC 板级移植。移除了未使用组件，调整了独立启动、板级配置、链接布局和多核关机处理。许可和声明见 licenses/ 和源文件。对外分发前需核实板级代码和第三方组件的授权。
