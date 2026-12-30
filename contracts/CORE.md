# AutoBsw 模块包协议 v1

主程序版本、模块接口版本、模块业务版本和工程格式分别管理。AutoBsw 0.1.0 支持 API 1，工程格式 2。模块作者可以单独发布 Can、Os 或新模块。客户只需安装已发布的模块，无需 Rust 编译环境。

本版提供 Os、Can、Build、Mem、MemAcc 五个模块。引擎执行各包声明的 [JSON 规则和 Rhai 脚本](../RULES.md)。模块包独立维护 ARXML、规则、模板和所需的运行时源码。工程按精确版本选择包。请在工程副本中更新目标模块版本后运行 verify。

| 示例 | 所需模块 |
| --- | --- |
| [独立 Os](../modules/OS_0.1.0/examples/scm7/AutoBsw.abp) | Os |
| [基础工程](../examples/basic/AutoBsw.abp)、[双变体](../examples/scm7/AutoBsw.abp) | Os、Can |
| [联合验证](../examples/verified-scm7/AutoBsw.abp)、[固件构建](../examples/build-mcm7/AutoBsw.abp) | Os、Can、Build |
| [多实例](../examples/multi/AutoBsw.abp) | Mem、MemAcc |
| [存储联合验证](../examples/mem-scm7/AutoBsw.abp) | Os、Build、Mem、MemAcc |

## 用户如何更新一个模块

模块目录结构为 `modules/<模块名>_<版本>/module.json`。程序优先使用 `--modules DIR`，其次使用 AUTOBSW_MODULES，默认使用可执行文件同级的 modules。开发环境可设置 AUTOBSW_OPEN_MODULES_DIR 指向公开仓库根目录。每次命令启动重新加载项目选中的包，不在运行中替换内存中的规则。

目录名中的模块名转为大写，版本保持清单原值。示例中 `Can` 和 `0.1.0` 对应 `CAN_0.1.0`。每个包只占一层，目录下直接放 module.json、ARXML 和配套资产。

```text
modules/
  BUILD_0.1.0/module.json
  CAN_0.1.0/module.json
  CAN_0.1.1/module.json
  MEM_0.1.0/module.json
  MEMACC_0.1.0/module.json
  OS_0.1.0/module.json
```

当前五个模块均从 0.1.0 起步，CAN_0.1.1 仅用于说明多版本共存。建议优先使用[更新工具](../RELEASING.md)完成验签和版本切换。手动更新方式如下。

1. 将独立包解压到 modules，保留原目录。同一版本不得混入另一个构建的文件。
2. 查看 `modules` 目录内各包的 `module.json`。程序根据工程中的包名和精确版本打开唯一目录，不根据平台切换包，也不自动升级或降级。
3. 仅在需要升级的工程中修改 `modules.Can.version`，如设置了 sha256，一并更新。执行 verify 检查所需模块、配置引用与实际能力。
4. 运行 verify 和 generate。回退时恢复原工程清单和配套配置，保留的旧包会重新生效。

```powershell
.\autobsw.exe verify --project demo/AutoBsw.abp
.\autobsw.exe generate --project demo/AutoBsw.abp --out out
```

从各包的 `module.json` 读取版本及定义路径。已签模块必须保留 `module.sig`。`verify` 和 `generate` 都会验签并检查已声明文件，只有生成时才执行模板。生成清单记录工具版本、模块版本、规则摘要及模块摘要。各包清单列出定义、模板和 C/H 文件的逐项摘要。签名绑定发布者批准的模块内容，附带的示例、文档和测试需另外核对 ZIP 摘要。应把模板、生成的 C 源码和打包脚本当作代码审查。

## 多个同类模块

[多实例工程](../examples/multi/AutoBsw.abp) 只需 Mem 和 MemAcc 两个独立包。请先将这两个包解压到 modules。

```powershell
.\autobsw.exe init --template examples/multi/AutoBsw.abp --out drivers
.\autobsw.exe verify --project drivers/AutoBsw.abp --all
.\autobsw.exe generate --project drivers/AutoBsw.abp --variant Demo --out out
```

| 层次 | 示例 | 含义 |
| --- | --- | --- |
| 模块类型 | Mem | 由 ARXML 的 ECUC-MODULE-DEF 短名确定 |
| 实现包 | MEM_0.1.0 | 工程的 package 和 version 选包。可独立安装多个实现，如另行发布的 Mem_Spi 包可声明 moduleType 为 Mem |
| 工程实例 | Mem_Internal、Mem_External | modules 的键是实例短名。每个实例分别指定 config、root、版本及可选的 sha256。省略 package 时按实例名找包 |
| 驱动内的设备 | Mem_External 下的 Flash0、Flash1 | 同一份配置中重复的 MemInstance 容器。不同驱动可各自使用设备编号 0 |

工程实例名以英文字母开头，仅含字母、数字和下划线，忽略大小写后必须唯一。root 是配置根路径，末段和配置根的短名等于实例名。定义根由包内 ARXML 提供。相同定义路径下的实例总数须符合模块多重性。当前单例模块保留定义短名。可重复定义支持有界上限和 UPPER-MULTIPLICITY-INFINITE。

[Memory Driver，ECUC_Mem_00001、00003、00007](https://www.autosar.org/fileadmin/standards/R24-11/CP/AUTOSAR_CP_SWS_MemoryDriver.pdf#page=50) 分别描述驱动、设备实例和编号。示例在每个驱动内部检查 MemInstanceId 唯一性。[Memory Access，ECUC_MemAcc_00023](https://www.autosar.org/fileadmin/standards/R24-11/CP/AUTOSAR_CP_SWS_MemoryAccess.pdf#page=96) 的 MemAccSectorBatchRef 指向 MemSectorBatch，示例路径为 /AutoBsw/Mem_External/Flash1/Batch0。

以上按 AUTOSAR CP R24-11 的部分关系设计。JSON 字段、包目录、输出宏及版本策略由 AutoBsw 定义。示例提供 Mem、MemAcc 的配置和虚拟设备运行时。实物硬件需要相应驱动。

## 包的组成

| 字段 | 作用 |
| --- | --- |
| name、version、apiVersion | name 对应目录的模块名前缀，version 与工程锁定值一致，apiVersion 与宿主 API 一致 |
| moduleType | 可选，默认为 name。须与 ARXML 模块定义短名一致 |
| platforms | 可选的兼容性约束。列表非空时，工程 platform 必须匹配其中一项，忽略大小写。所有选定模块都没有此约束时可省略工程 platform |
| dependencies | 模块类型名称数组，如 `["Mem"]`。该类型至少需要一个实例，所有实例均先执行。模块间不比较版本。具体设备由配置引用确定 |
| capabilities | 可选的功能名称数组。联合构建需要 Can 的 cmake 入口，Post-Build 联合启动需要 Os 的 canPostBuild 能力 |
| definition | 包内自建 ARXML 的相对路径，每包一个模块定义。工程的 root 指向对应的数据实例 |
| rules | 模块规则 JSON 文件的相对路径，每次执行命令时重新加载 |
| scripts | 可选的 .rhai 文件路径数组，按清单顺序执行。可独立使用或与 rules 共用，均不列入 files |
| derive | 可选的派生计算模板，输出 JSON。使用时须声明 rules 或至少一个脚本 |
| runtime | 将 src、include、licenses 下的文件映射到 runtime 输出目录 |
| templates | 包内 MiniJinja 文件到 generated/ 下相对路径的映射，输出路径中的 `{instance}` 按实例名展开，展开后重名会报错。同一包同一版本的 runtime/ 文件仅输出一次 |
| files | 包内文件和 SHA-256。可编辑规则由引擎另算摘要。禁止路径越界和重名 |
| include、defines、external | 模块提供的包含目录、宏及外部依赖，合并进生成清单 |

示例见 [Can 模块](../modules/CAN_0.1.0/module.json)。Can 清单不限定平台。当前驱动需要两路控制器、对应的寄存器映射和 NuttX 中断接口。Os 和 Build 支持 SCM7 和 MCM7。示例由核 0 负责 CAN 中断和轮询。Build 依赖 Os，MemAcc 依赖至少一个 Mem 实例。

## 快速验证

将 Windows 工具解压到本仓库根目录。单独安装模块时，基础工程只需将 Can、Os 两个压缩包解压到可执行文件同级的 `modules` 目录。创建工程时使用新目录。也可直接打开[无变体示例](../examples/basic/AutoBsw.abp)。

```powershell
.\autobsw.exe init --template examples/basic/AutoBsw.abp --out demo
.\autobsw.exe verify --project demo/AutoBsw.abp
$r = .\autobsw.exe generate --project demo/AutoBsw.abp --out generated | ConvertFrom-Json
if ($r.ok) { Get-Content -LiteralPath $r.manifest }
```

新工程默认没有变体。工程入口省略 `variants` 字段即可。直接修改 `demo/config/Os.abc` 的 `Task.PeriodMs.value`。例如将周期从 10 改为 25，重新生成后周期为 25 ms。详细 JSON 的 `targets.default`、生成清单和输出目录使用 `default` 标识这次配置。

如需 A/B 变体，请显式选择[双变体模板](../examples/scm7/AutoBsw.abp)。

```powershell
.\autobsw.exe init --template examples/scm7/AutoBsw.abp --out variants-demo
.\autobsw.exe verify --project variants-demo/AutoBsw.abp --all
.\autobsw.exe generate --project variants-demo/AutoBsw.abp --variant B --out generated
```

显式声明 `variants` 后，请用 `--variant 名称` 选择变体，或用 `verify --all` 校验全部变体。模板中 A 的周期为 10 ms，B 为 20 ms。修改 A 的周期时编辑 `Task.PeriodMs["&variantSlots"][0].value`。`variants` 必须是非空对象，键是变种名，值是该变种的绑定对象。

退出码 0 表示成功，2 表示配置校验失败，3 表示参数、输入解析或输出失败，4 表示登录或授权失败。对同一交付组的变体，可在入口加入 `"sharedTargets": [["A","B"]]`。任一成员无效都会阻止该组生成。需要共用固件的变体使用 [firmwareGroups](../CONFIGURATION.md) 分组。通用输入文件无法解析时会阻止全部目标。

`verify` 通过且无提示时只输出 `OK`。每个问题占一行。例如将无变体工程的任务周期改为 0 时，输出如下。

```text
/Os/Task/PeriodMs/value = 0 - Expected an integer in 1..1000000
```

只有声明了变体的工程才显示方括号前缀，例如 `[B] /Os/Task/PeriodMs/&variantSlots/1/value`。路径使用 JSON Pointer，`~1` 代表 `/`，`~0` 代表 `~`。文本中的模块路径和关联路径都以工程实例名开头，保留大小写，例如 `/Os/Task` 和 `/Mem_External/MemInstance/0`。默认省略文件名和规则编号。绑定缺失时，路径指向工程内的变种，例如 `/variants/A/postBuildBindings/~1Variants~1Trim`。默认合并相同问题，错误优先，最多显示 10 条并提示剩余数量。长消息和字符串值分别保留前 200 和 80 个字符。

脚本可根据退出码判断结果。需要精简 JSON 时加 `--format json`，可读取文件名、规则编号与关联路径。加 `--details` 可获取完整 JSON 诊断或成功时的 `targets`。其他命令仍输出 JSON。

无变体工程的成果在 `<输出目录>/default-<内容摘要>/`，有变体时使用对应的变体名。只读取本次成功结果里的 manifest 路径。先在临时目录写入，再整体发布。同样输入已有同名结果时逐文件核对，已有文件被改动会报错并保留现场。
