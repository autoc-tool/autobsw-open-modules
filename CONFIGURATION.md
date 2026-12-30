# CAN 的编译期、链接期与构建后配置

示例使用 CAN 0.1.0、OS 0.1.0 和 Build 0.1.0。每个模块实例在 AutoBsw.abp 的 `modules.<实例名>.configurationVariant` 中独立选择配置方式。省略时默认为 `preCompile`，无变体工程省略 `variants` 字段。

| configurationVariant | 示例 | CAN 波特率和滤波码存放位置 | 修改后的操作 |
| --- | --- | --- | --- |
| preCompile | [can-precompile](examples/can-precompile/AutoBsw.abp) | Can_Cfg.h 的宏 | 重新编译相关源文件 |
| linkTime | [can-link](examples/can-link/AutoBsw.abp) | Can_Lcfg.c 的常量 Can_LinkConfig | 编译配置对象并重新链接 |
| postBuildSelectable | [can-selectable](examples/can-selectable/AutoBsw.abp) | Can_PBcfg.c 内的多套常量配置 | 已包含的配置可在启动前按索引选择。增改配置需重新链接 |
| postBuildLoadable | [can-loadable](examples/can-loadable/AutoBsw.abp) | 各配置集的 Can_PBcfg_*.bin | 固定参数未变时，只需替换兼容的配置镜像并重启 |

## 变种与固件分组

变种记录每款产品的配置条件。模块的 configurationVariant 决定配置数据如何交付。AutoBsw 工程用可选的 firmwareGroups 指定哪些产品共用一份固件。该字段属于工程格式，未经 AUTOSAR 定义。

| 工程 | 固件构成 | 配置数据 |
| --- | --- | --- |
| [无变种](examples/can-single/AutoBsw.abp) | 单份 | 一个 Can_PBcfg.bin，启动时无需选择 |
| [分开构建](examples/can-separate/AutoBsw.abp) | A、B 各一份 | 每份仅交付自己的配置 |
| [共用固件](examples/can-loadable/AutoBsw.abp) | A 和 B 共用一份 | A 和 B 的镜像同时放入配置区 |
| [部分共用](examples/can-grouped/AutoBsw.abp) | A、B 共用一份，C、D 共用另一份 | 两组的 OS 周期分别为 10 ms 和 20 ms |

例如在 AutoBsw.abp 中加入以下两个字段。

```json
{
  "variants": {
    "A": {"systemConstBindings": {"/Variants/Family": "0"}, "postBuildBindings": {"/Variants/Trim": "0"}},
    "B": {"systemConstBindings": {"/Variants/Family": "0"}, "postBuildBindings": {"/Variants/Trim": "1"}},
    "C": {"systemConstBindings": {"/Variants/Family": "1"}, "postBuildBindings": {"/Variants/Trim": "0"}},
    "D": {"systemConstBindings": {"/Variants/Family": "1"}, "postBuildBindings": {"/Variants/Trim": "1"}}
  },
  "firmwareGroups": [["A", "B"], ["C", "D"]]
}
```

每组按数组顺序编号，首项为第 0 项和清单主视图。组内选择任何成员都生成同一份清单。未列出的变种各自生成一份。每组至少包含一个变种，成员必须存在且全局唯一。同一组的名字不允许只差大小写。未声明 variants 时省略 firmwareGroups。如需 A/B 共用固件，请显式加入 `"firmwareGroups": [["A","B"]]`。工程有多个固件组或显式声明了唯一变种时，使用 --variant 或 --all。

```powershell
$p = "examples/can-grouped/AutoBsw.abp"
.\autobsw.exe verify --project $p --variant B
.\autobsw.exe generate --project $p --all --out out
.\autobsw.exe check-target --project $p --all --run tools/verify-target.ps1 --out runs
```

第一条检查 A 和 B。后两条分别生成、验证两套固件。批量生成结果的 manifests 字段以每组首项为键，单份输出另有 manifest 字段。任一组配置校验失败都会阻止本次批量生成。若只修订其中一组，用 --variant 指定该组任一成员。旧的 sharedTargets 仍只扩展联合校验范围，不合并生成结果。输入文件无法解析时整个工程无法加载。

## 运行示例

将 `autobsw.exe` 放在本仓库根目录，在该目录打开 PowerShell，按需替换示例名。生成的 manifest.json 记录源文件、输入摘要、配置集和各输出文件的 SHA-256。

```powershell
.\autobsw.exe init --template examples/can-loadable/AutoBsw.abp --out ecu
.\autobsw.exe verify --project ecu/AutoBsw.abp
.\autobsw.exe generate --project ecu/AutoBsw.abp --out out
.\autobsw.exe check-target --project ecu/AutoBsw.abp --run tools/verify-target.ps1 --out runs
```

前三步只需 AutoBsw 与模块包。最后一步需 PowerShell 7.4+、CMake、Ninja、Arm GNU 工具链和 Renode，详见 [构建说明](BUILD.md)。在 ecu/AutoBsw.abp 将 platform 改为 mcm7 即可验证四核版。不同板型各自生成固件和镜像。

- `verify` 仅检查配置，独立校验选中的每个组。组内固定参数、出现次数和 Choice 分支须一致。当前固定参数包含 OS 任务周期、控制器编号、HTH、HRH 和收发处理方式。组间允许有不同固定参数。
- `generate` 在校验成功后计算派生参数并渲染模板。组内各成员须产生相同的公共代码和完整的一套配置文件。清单中 firmwareVariants 记录组员，configurationSets 记录 Post-Build 选择索引和数据。变更组员或顺序后必须同步更新固件、配置和选择映射。
- `check-target` 每组编译一次，按索引分别冷启动，检查 ELF 摘要、OS 周期、CAN 寄存器、收发与中断计数。多项 Selectable 另测非法索引，Loadable 另测损坏镜像。错误输入须触发启动错误，CAN 保持未启动。

A 将两路波特率设为 500 kbit/s 并放行全部帧。B 设为 250 kbit/s，控制器 1 使用 0x322 和 0x1FFFFFFF 精确匹配。因此 B 会过滤示例帧 0x321，控制器 0 仍接收扩展帧 0x18DAF110。两个配置的 OS 周期保持 10 ms。虚拟设备执行 ID 滤波，波特率只检查寄存器写入，不验证物理总线位时序。

## 启动接口与镜像

编译期和链接期调用 `Can_Init(NULL)`。Post-Build 由核 0 调用 `EcuM_DeterminePbConfiguration()`，检查返回值，再向 `Can_Init(const Can_ConfigType *Config)` 传递配置指针。示例在 generated/EcuM_Can.c 提供可覆盖的弱函数。接入客户工程时应使用项目自己的 EcuM 类型和启动流程，避免重复定义。详见 [驱动说明](modules/CAN_0.1.0/README.md)。

SCM7、MCM7 虚拟板在多配置集时通过 0x40012000 的选择寄存器指定组内索引。单配置集固定索引 0，不访问该寄存器。索引越界时返回空指针。

- Selectable 将所有配置表链接到同一份固件。启动时由索引选出表项。
- Loadable 将配置集按索引同时放入预留的 4 KiB 区域。地址为 `0x007FF000 + 36 × index`，上限 113 项。无变种时文件名为 Can_PBcfg.bin，有变种时为 Can_PBcfg_名称.bin。启动时只改变选择寄存器，无需改写配置区。
- 每个镜像包含 9 个小端 uint32。前两个字为 0x43414E01、兼容标识加索引（按 32 位取模）。接着依次为控制器 0 和 1 的波特率、滤波码和掩码。最后一字为前 32 字节的 CRC-32/ISO-HDLC。加载时检查 CRC 与槽位，驱动在访问外设前检查标识与参数范围。

兼容标识由板型、实例名、组内有序成员、各模块包摘要、配置模式及固定配置计算，取 SHA-256 的前 32 位。CRC 与兼容标识用于发现传输错误和配置错配，不提供来源认证。该布局和地址是 AutoBsw 虚拟板约定。实物产品需要另行设计分区、完整性与更新策略。

## 模块开发与规范范围

R26-11 §10.2.6 的 SWS_BSW_00226 将变种与配置类别分开。SWS_BSW_00227 涉及预置多个构建后配置集并免刷写选择。SWS_BSW_00228 涉及由 EcuM 决定配置及传递模块指针。虚拟板以弱函数和 OS 启动任务验证接口，完整 EcuM 生命周期仍需集成。分组位置、选择寄存器和镜像布局均为本实现约定。

引擎解析模块的 SUPPORTED-CONFIG-VARIANTS、参数的 VALUE-CONFIG-CLASSES 和 MULTIPLICITY-CONFIG-CLASSES，分别限制值与出现次数。只有当前类别为 POST-BUILD 且模块声明相应能力和可变标记时，才允许对应差异。同一固件预装多个 Loadable 配置集时，还需声明相应的可选择能力。缺少声明的旧模块保持固定。AutoBsw 当前使用自建 ECUC 定义子集，POST-BUILD-LOADABLE-* 用于表达独立加载能力，未做完整 AUTOSAR XSD 互操作认证。

模块模板获得 configurationVariant、configurationSets 和 compatibility。对 Loadable 模式，目标名以 .bin 结尾的模板按配置集渲染，set 表示当前配置集。模板输出非空 uint32 JSON 数组，引擎按小端编码并追加 CRC。模块自行提供数据结构、初始化和板级加载逻辑。仅修改工程的模式字段无法让未适配的驱动支持 Post-Build。

本次范围是配置分类、生成和 CAN 初始化。参考 [BSW General R26-11 §10.2](https://www.autosar.org/fileadmin/standards/R26-11/CP/AUTOSAR_CP_SWS_BSWGeneral.pdf#page=90) 中 SWS_BSW_00056、00057、00158、00160、00226 至 00228，以及 [CAN Driver R26-11](https://www.autosar.org/fileadmin/standards/R26-11/CP/AUTOSAR_CP_SWS_CANDriver.pdf) 的 SWS_Can_00223 和 CAN 参数配置类别。启动接口参考 [ECU State Manager R26-11](https://www.autosar.org/fileadmin/standards/R26-11/CP/AUTOSAR_CP_SWS_ECUStateManager.pdf#page=124)。当前未覆盖完整 EcuM、BswM、DET、MemMap 或全部 CAN Driver 一致性要求。
