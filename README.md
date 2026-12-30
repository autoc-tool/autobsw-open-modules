# AutoBsw 公开模块

[autoc-tool/autobsw-open-modules](https://github.com/autoc-tool/autobsw-open-modules) 提供 Os、Can、Build、Mem、MemAcc 五个模块，包含工程示例、规则、模板、C 运行时、集成测试、Unity 测试框架、基准测试和 CI。自有代码、测试框架、文档与工作流采用 [Apache-2.0](LICENSE)。第三方组件保留各自的许可证和声明，见各包的 licenses 目录及源文件。

五个官方包均带有 `module.sig`，任意程序都能免登录和许可证使用。所有兼容的新模块和新版本经审核签发后可[独立更新](RELEASING.md)，无需重新编译引擎。修改工程参数不影响资格。混合工程仅检查未签名模块的商业权限。受信任的 AutoC 对所有模块免授权。签名损坏或已签资产被篡改时，所有调用都会拒绝加载。

[下载 Windows x64 CLI](https://github.com/autoc-tool/autobsw-open-modules/releases/download/ci-cli-v0.1.0/autobsw-0.1.0-windows-x64.zip) · [安装与升级](RELEASING.md) · [工程与模块](MODULES.md) · [配置和生成](CONFIGURATION.md) · [参与贡献](CONTRIBUTING.md)

[模块测试](tools/unity/README.md) 使用 `python -B tools/unity/run.py` 在 SCM7 和 MCM7 上运行 Can、Os、Mem 三个 Unity 套件。Build 生成测试工程，Mem 套件同时验证 MemAcc 路由。加 `--quality` 采集覆盖率和执行变异测试，打开每块板的 `quality.html` 查看报告。

[Mem 和 MemAcc 0.1.0](MEMORY.md) 支持异步 Flash 访问、独立镜像、BIN 持久化、Intel HEX 导入导出及掉电检查。

[可选 Build 0.1.0 模块](BUILD.md) 配合 OS 0.1.0 和 CAN 0.1.0，生成 SCM7 与 MCM7 的 CMake 工程，支持固件和静态库。

[OS 0.1.0 与 CAN 0.1.0 联合工程](VALIDATION.md) 提供 SCM7 和 MCM7 的双控制器示例。用 `verify` 检查配置，用 `generate` 计算派生值并生成源码。仅显式执行 `check-target` 时才调用给定脚本进行构建和运行检查。

[独立 OS 0.1.0](modules/OS_0.1.0/README.md) 随包提供裁剪后的 NuttX、rt_framework、SCM7 单核和 MCM7 四核移植及构建入口。只需一个 Os 模块即可生成和链接最小工程。

## SCM7 联合工程

基础工程面向单核 SCM7，使用 Os 和 Can。AutoBsw 读取模块清单、ARXML 定义、工程配置和只读系统描述，独立完成配置校验与 C 源码生成。这两步无需启动 AutoC，也无需安装 Python、编译器或仿真器。工程按包名和版本选择模块，平台用于检查兼容性。引擎使用内置公钥离线验签。

AutoBsw 校验器支持 [JSON 规则](modules/OS_0.1.0/rules.json) 和 [Rhai 代码](modules/OS_0.1.0/validation/counter.rhai)。脚本引擎随主程序交付。定制开发时使用副本，移除副本中的旧签名，再使用具备相应授权的工具执行 verify 或 generate。用 [规则编写说明](RULES.md) 查看变量、条件、诊断等级和锁定行为。

请先阅读 [模块安装、版本切换、回退与开发](MODULES.md)。本版使用工程格式 2。

[多实例示例](examples/multi/AutoBsw.abp) 展示两个 Mem 驱动实例、三个存储设备的独立配置和 MemAcc 的扇区组引用。Mem 和 MemAcc 提供虚拟设备运行时。见[操作与标准依据](MODULES.md#多个同类模块)。

## 快速使用

工程文件 `AutoBsw.abp` 和模块配置 `config/*.abc` 使用 UTF-8 JSON。变种定义保存在 `.abp` 的 `variants` 对象中，配置值和条件保存在各模块的 `.abc` 文件中。系统描述使用 ARXML。模块清单 `module.json`、校验规则 `rules.json` 和生成清单 `manifest.json` 使用 JSON。

[CAN 配置与验证](CONFIGURATION.md) 介绍 CAN 0.1.0、OS 0.1.0 和 Build 0.1.0 的四种配置方式，包含可在同一固件启动时切换配置的示例。默认无变体工程使用 CAN 0.1.0 的编译期配置。

从 Windows CLI 压缩包提取 `autobsw.exe` 到本仓库根目录，在该目录打开 PowerShell。仓库已包含示例所需的模块。单独安装模块时，请将 OS 和 CAN 两个包解压到工具旁的 `modules` 目录，保留各自的版本目录。创建工程时使用新目录。也可直接打开[无变体示例](examples/basic/AutoBsw.abp)。

```powershell
.\autobsw.exe init --template examples/basic/AutoBsw.abp --out demo
.\autobsw.exe verify --project demo/AutoBsw.abp
$r = .\autobsw.exe generate --project demo/AutoBsw.abp --out generated | ConvertFrom-Json
if ($r.ok) { Get-Content -LiteralPath $r.manifest }
```

新工程默认没有变体。工程入口省略 `variants` 字段即可。直接修改 `demo/config/Os.abc` 的 `Task.PeriodMs.value`。例如将周期从 10 改为 25，重新生成后周期为 25 ms。详细 JSON 的 `targets.default`、生成清单和输出目录使用 `default` 标识这次配置。

如需 A/B 变体，请显式选择[双变体模板](examples/scm7/AutoBsw.abp)。

```powershell
.\autobsw.exe init --template examples/scm7/AutoBsw.abp --out variants-demo
.\autobsw.exe verify --project variants-demo/AutoBsw.abp --all
.\autobsw.exe generate --project variants-demo/AutoBsw.abp --variant B --out generated
```

显式声明 `variants` 后，请用 `--variant 名称` 选择变体，或用 `verify --all` 校验全部变体。模板中 A 的周期为 10 ms，B 为 20 ms。修改 A 的周期时编辑 `Task.PeriodMs["&variantSlots"][0].value`。`variants` 必须是非空对象，键是变种名，值是该变种的绑定对象。

退出码 0 表示成功，2 表示校验、模板求值或目标检查失败，3 表示参数、输入解析或输出失败，4 表示登录或授权失败。对同一交付组的变体，可在入口加入 `"sharedTargets": [["A","B"]]`。任一成员无效都会阻止该组生成。在 `firmwareGroups` 明确同一固件包含的变种，例如 `[["A","B"],["C","D"]]`。未分组的变种独立构建。`generate --all` 每组输出一份清单，`--variant B` 只生成 B 所在组。通用输入文件无法解析时会阻止全部目标。

`verify` 通过且无提示时只输出 `OK`。每个问题占一行。例如将无变体工程的任务周期改为 0 时，输出如下。

```text
/Os/Task/PeriodMs/value = 0 - Expected an integer in 1..1000000
```

只有声明了变体的工程才显示方括号前缀，例如 `[B] /Os/Task/PeriodMs/&variantSlots/1/value`。路径使用 JSON Pointer，`~1` 代表 `/`，`~0` 代表 `~`。文本中的模块路径和关联路径都以工程实例名开头，保留大小写，例如 `/Os/Task` 和 `/Mem_External/MemInstance/0`。默认省略文件名和规则编号。绑定缺失时，路径指向工程内的变种，例如 `/variants/A/postBuildBindings/~1Variants~1Trim`。默认合并相同问题，错误优先，最多显示 10 条并提示剩余数量。长消息和字符串值分别保留前 200 和 80 个字符。

脚本可根据退出码判断结果。需要精简 JSON 时加 `--format json`，可读取文件名、规则编号与关联路径。加 `--details` 可获取完整 JSON 诊断或成功时的 `targets`。其他命令仍输出 JSON。

无变体工程的成果在 `<输出目录>/default-<内容摘要>/`，有变体时使用对应的变体名。只读取本次成功结果里的 manifest 路径。先在临时目录写入，再整体发布。同样输入已有同名结果时逐文件核对，已有文件被改动会报错并保留现场。

## 工程约定

| 文件 | 用法 |
| --- | --- |
| [AutoBsw.abp](examples/basic/AutoBsw.abp) | 声明工程格式、模块版本、实例根及数据文件。选用有平台约束的模块时须提供 platform。相对路径从入口文件所在目录解析 |
| [模块包](modules) | 自建 ECUC 定义。支持有界及无上限多重性、整数、字符串、布尔、引用、实例引用和 Choice 的当前子集 |
| [config](examples/basic/config) | 每个文件对应工作区 data.AutoBsw 下的一个实例。实例路径用 `&url`，定义路径从 ARXML 定义根和字段键形成 |
| [工程内的 variants](examples/scm7/AutoBsw.abp) | 可选。候选槽和实例条件使用显式绑定。支持示例中的 Post-Build 等值合取。未绑定、歧义和不支持的条件会报错 |
| [system.arxml](examples/basic/system.arxml) | 只读索引完整路径和具体类型。两条实例路径经 TYPE-TREF 指向相同的控制对象。重复包可合并，其他重名对象报冲突 |

重复节点按数组保存。Choice 用 `$choice` 和同名分支子树。未赋值引用不含 value，显式索引保存在 `$attr.$index`。实例引用用 `&context` 保存有序路径与类型。超过 JavaScript 安全范围的整数使用十进制文本。输出 references 保留所选引用及上下文。原始 JSON 保持不变。

## 生成和接入

| 项目 | 已提供 | 应用或平台提供 |
| --- | --- | --- |
| Os | 启动及周期任务、栈、软件计数器、调度表、SysTick、定制 NuttX 和两块虚拟板的移植 | 应用回调、实物板适配与验证 |
| Can | 两路经典 CAN 的 Can_Cfg.h、驱动 C/H、轮询或中断选择、句柄冲突检测 | 兼容的寄存器映射（基址 0x40010000、0x40011000）、NuttX 外部中断 0 和 1、canif_rx_indication、canif_tx_confirmation |
| Build | 固件或静态库的 CMake 工程 | CMake、Ninja、Arm GNU 工具链 |
| Mem | 虚拟 Flash 设备、异步读写与擦除 | 周期服务、实物存储驱动 |
| MemAcc | 地址区与扇区组的路由 | Mem 实例和相应的设备配置 |
| 清单 | 模块与工具版本、输入及输出哈希、源文件、模块清单摘要、包含顺序、外部依赖 | 使用清单中的文件和编译条件 |

生成目录的 `generated` 必须优先。驱动包排除了默认 Can_Cfg.h。初始化任务启动控制器、激活周期任务并启动调度表。周期任务等待并清除事件，再调用 `void App_Main(void)`。回调名可配置为 App_ 开头的 C 标识符。软件时钟要求 1 ms，平台保证 SysTick 仅由一条路径推进内核和 OS 计数器。OS 模块提供裁剪后的 NuttX 内核和板级启动代码，完整 RTE 由应用方提供。生成工具不执行编译、链接或仿真。

## 开发和验证

欢迎提交未签名的模块改动。PR 在公开测试环境中使用公开测试输入，不需要签名私钥。正式发布前需完成审核和签名。引入或修改第三方代码时请保留原许可证、版权和来源声明。详见[贡献指南](CONTRIBUTING.md)。

使用 Python 3.11+、`cryptography>=41`、Rust 1.88 和兼容的 AutoBsw CLI。可执行文件可放在仓库根目录，也可用绝对路径指定。以下命令从本仓库根目录执行。未签名改动可先运行单元测试和静态检查。

```powershell
$env:AUTOBSW_EXE = (Resolve-Path .\autobsw.exe).Path
$env:AUTOBSW_MODULES = (Resolve-Path modules).Path
python -B -m unittest discover -s tools/unity -p test_framework.py
python -B -m unittest discover -s tools -p 'test_*.py'
python -B tools/release.py --check
```

使用正式签名包时，执行完整免费集成测试和打包。

```powershell
python -B tools/test.py
python -B tools/release.py
```

Linux 使用 `export AUTOBSW_EXE="$PWD/autobsw" AUTOBSW_MODULES="$PWD/modules"`。本仓库中的测试通过命令行调用工具，无需引擎源码。默认的 `cargo test --locked` 只跑免费用例。`tools/test.py` 还逐一校验并生成示例，隔离本机凭据。合成包或修改包的用例在具备对应测试授权时使用 `cargo test --locked --features licensed`。不要把账号或签发材料放进仓库。板级测试的工具链和命令见 [Unity 说明](tools/unity/README.md)。

- [多实例 C 检查](tools/check-multi.c) 验证外部与内部驱动的路由。请使用生成的配置头和 Mem、MemAcc 运行时头文件。
- [C 接口检查](tools/check-abi.ps1) 使用 Arm GCC 和本机已有的 SCM7 NuttX 头。将 `VCOS_ROOT` 设为本机 VCOS 根目录，运行 `pwsh -File tools/check-abi.ps1 -Vcos $env:VCOS_ROOT -Exe $env:AUTOBSW_EXE`。它关闭参考配置中的可选钩子与跟踪，逐个编译源文件并做可重定位链接，检查生成头的依赖和残留符号。部分外部符号仍需板级、内核和应用提供。此项不证明内核启动或调度已运行。
- [AutoC 工作区互操作检查](tools/check-workspace.js) 以临时副本验证变体编辑和回读。在本仓库根目录执行 `$env:AUTOBSW_OPEN_MODULES_DIR = $PWD.Path`，并按上面的示例指定工具与模块目录。然后进入已安装依赖的 AutoC 仓库，运行 `bun -e (Get-Content -Raw "$env:AUTOBSW_OPEN_MODULES_DIR/tools/check-workspace.js")`。已经在导入时丢失的上下文、索引和整数精度不能凭旧 JSON 恢复。
- 运行时源码和头文件随对应的[模块包](modules)提供。来源和许可见 [OS 模块说明](modules/OS_0.1.0/README.md)和各模块的源文件。对外分发前请核实第三方组件授权。

**联合工程适用边界**　基础工程使用单核 SCM7。联合验证还覆盖四核 MCM7，每核运行一项周期应用任务，由核 0 处理两路经典 CAN。示例未覆盖完整 BSW 模块库、全部 ARXML/XSD、复杂变体表达式、系统变体分片及完整 RTE。
