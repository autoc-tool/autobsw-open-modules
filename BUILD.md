# AutoBsw Build 0.1.0

Build 0.1.0 依赖 Os，支持 SCM7 单核与 MCM7 四核。以下固件和静态库示例使用 Os、Can、Build 三个模块。Build 负责生成构建工程。编译时需将 CMake 3.21+、Ninja、Arm GNU 工具链加入 PATH。实测使用 CMake 3.26.4 和 arm-none-eabi-gcc 10.3.1。

## 从示例生成固件

解压到较短路径，在含 autobsw.exe 的目录执行以下 PowerShell 命令。要用四核板，将 build-scm7 改成 build-mcm7。改用 static-mcm7 可直接生成四核静态库工程。

```powershell
.\autobsw.exe init --template examples/build-scm7/AutoBsw.abp --out demo
.\autobsw.exe verify --project demo/AutoBsw.abp --all
if ($LASTEXITCODE -ne 0) { throw "Configuration validation failed" }
$g = .\autobsw.exe generate --project demo/AutoBsw.abp --variant A --out out | ConvertFrom-Json
if (-not $g.ok) { $g.diagnostics; throw "Source generation failed" }
$gen = Split-Path -Parent $g.manifest
cmake -S "$gen/generated/build" -B firmware -G Ninja
cmake --build firmware --parallel 8
```

输出位于 firmware 目录，包括 os.elf、os.map、os.bin 和 compile_commands.json。生成目录按内容摘要区分。切换变体或修改配置后应重新生成，并使用新的构建目录。也可进入本次生成的 generated/build 目录运行 `cmake --preset default` 和 `cmake --build --preset default`，产物位于清单同级的 .build 目录。

## 选项

在 config/Build.abc 中修改 Profile 下的参数值。板型来自 AutoBsw.abp 的 platform 字段。使用同一个工程字段可避免移植层与目标配置不一致。

| 参数 | 可选值 | 默认 |
| --- | --- | --- |
| Compiler | GCC | GCC |
| BuildType | Debug、Release | Debug |
| Optimization | O0、O1、O2、Os | O0 |
| Output | Elf、Static | Elf |
| Application | Demo、External、None | Demo |
| LinkerScript | Board、External、None | Board |

- 对于 Elf，Application 选 Demo 或 External，LinkerScript 选 Board 或 External。仅外部模式读取本地路径。在 CMake 配置命令中相应追加 `-DBSW_APP:FILEPATH=D:/app/main.c` 或 `-DBSW_LINKER_SCRIPT:FILEPATH=D:/app/link.ld`。应用应提供 OS 与 CAN 的回调，可参考 generated/demo/Os_Demo.c.in。文件存在性由 CMake 检查。
- 对于 Static，Application 和 LinkerScript 均设为 None。输出 libautobsw.a，包含所选移植的启动、内核、调度和驱动目标文件。应用、最终链接、入口符号、链接脚本和工具链运行库由使用方提供。
- 优化等级单独设置。两种构建类型都保留调试符号以便核对 ELF，当前 OS 移植沿用内核 NDEBUG 定义。
- 不使用 Build 时，从工程 modules 移除 Build 项即可继续校验和生成源码。独立 OS 入口见 modules/OS_0.1.0/README.md。

## 模块接入

1. 模块在 module.json 的 runtime 中将 src/CMakeLists.txt 声明为 runtime/小写包名/src/CMakeLists.txt，其他运行时文件也归在相同的包目录下。
2. Build 从工程实例获取包名并去重，检查清单中的构建入口摘要后调用 add_subdirectory。每个包创建 OBJECT 库，提供 Bsw::包名 别名。模块通过 bsw_environment 共享编译参数和公开的头文件路径。示例见 modules/CAN_0.1.0/src/CMakeLists.txt。
3. OS 0.1.0 提供默认示例、公共类型和板级参数，分别调用 src/port、src/nuttx、src/rt_framework 下的 CMake。CAN 0.1.0 自己加入 Can.c。两块虚拟板都由核 0 负责 CAN 中断和轮询。
4. 当前示例使用 Os 0.1.0 的 GCC Cortex-M7 移植。其他内核需提供相应的板级参数、入口和示例接口，不能仅凭编译通过判断运行兼容。

## 运行检查

仅对可信脚本与模块执行。需 PowerShell 7.4+、arm-none-eabi-gdb 和 Renode 1.17。检查使用 Elf、Demo、Board 配置。

```powershell
.\autobsw.exe check-target --project examples/build-mcm7/AutoBsw.abp --all --run tools/verify-target.ps1 --out runs
```

执行器从生成的顶层构建工程开始，校对 ELF 字段，并在虚拟板上检查各核调度以及双向 CAN 收发。测试邮箱仅模拟示例所需功能。实物板、业务回调、总线时序和故障恢复需要独立验证。对外分发前请核实板级和第三方代码授权。
