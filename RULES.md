# AutoBsw 规则引擎

校验器随 AutoBsw 主程序交付。模块作者在包内维护 `rules.json` 和 `validation/*.rhai` 代码，编辑完成后下一次调用就能使用新规则。每个命令使用加载时的数据快照。已运行的命令不会中途切换规则。

## 试用

在含命令行工具、示例和模块的仓库根目录执行以下命令。此示例只需 Os 和 Can。

```powershell
.\autobsw.exe init --template examples/scm7/AutoBsw.abp --out demo
.\autobsw.exe verify --project demo/AutoBsw.abp --all
.\autobsw.exe generate --project demo/AutoBsw.abp --variant B --out out
```

修改规则时使用工作副本，移除副本中 Os 的旧签名，并通过 `--modules` 指向副本。使用具备相应权限的工具运行修改过的规则。未签名的改动可按[贡献指南](CONTRIBUTING.md)提交 PR，正式发布前需重新审核签名。

在副本的 `OS_0.1.0/rules.json` 数组末尾追加下面的对象。它只对 B 变体生效，并读取同工程的 Can 配置。示例 A 周期为 10 ms，B 为 20 ms。B 将报错，A 仍可生成。将 severity 改为 warning 后，B 仍有提示且可以生成。

```json
{
  "id": "DEMO_PERIOD",
  "pointer": "/Task/PeriodMs",
  "when": "variant == 'B' and effective.Can.Controller[0].Hth == 1",
  "assert": "value <= 15",
  "severity": "error",
  "message": "The current period of {{ value }} ms exceeds 15 ms"
}
```

## 模块文件

```text
modules/OS_0.1.0/
  module.json
  Os.arxml
  rules.json
  validation/counter.rhai
  validation/polling.rhai
  templates/derive.json.j2
  templates/Os_Cfg.c.j2
  src/rtfw_task.c
  include/Os.h
  licenses/
```

- `module.json` 用 `"rules": "rules.json"` 指向独立 JSON 数组。空数组表示无需自定义检查。使用 `"derive": "templates/derive.json.j2"` 可在生成阶段计算派生数据。两者均由 Rust 主程序执行。
- 规则文件独立于 `files`。编辑它无需更改清单。定义、模板、C 源码、头文件和声明文件仍由 `files` 中的 SHA-256 校验。修改这些文件需同步更新对应摘要。用 `runtime` 将包内 `src/`、`include/` 和 `licenses/` 下的相对路径映射到输出的 `runtime/` 路径。
- 生成清单的 `packages` 记录每个实例的 `rulesSha256` 和 `sha256`。后者是清单摘要、冒号及规则摘要拼接成小写十六进制文本后再次计算的 SHA-256。工程若指定模块 sha256，规则变更会触发锁定冲突。发布审核后同步更新工程锁，或另发模块版本。未锁定时，规则变化仍会改变生成清单和输出目录标识。
- 规则文件应来自可信来源。表达式采用严格模式，单次表达式或模板执行设置了指令预算。请对规则和模板执行代码审查。

## 代码校验

在 module.json 中按执行顺序登记脚本。可以只登记 scripts，或同时提供 rules 和 scripts。以下为 OS 的清单片段。

```json
{
  "rules": "rules.json",
  "scripts": ["validation/counter.rhai", "validation/polling.rhai"]
}
```

每个文件定义一个 `fn validate(ctx)`。宿主按目标变体和实例各调用一次，先执行 JSON 规则，再依次运行脚本。每个脚本拿到独立的数据副本，可在文件中定义辅助函数。下面的示例在 Os 实例内检查任务是否引用本实例的系统计数器。

```rhai
fn validate(ctx) {
    let target = ctx.resolvedRefs[ctx.current.Task.CounterRef];
    if target.instance != ctx["module"] || target.pointer != "/Counter" {
        return [#{
            ruleId: "OS_COUNTER_BINDING",
            pointer: "/Task/CounterRef",
            message: "The periodic task must reference the system counter of this instance"
        }];
    }
    []
}
```

- `ctx` 提供下表中除 value、parent、pointer 之外的工程数据。实例名用 `ctx["module"]` 读取。多实例时可用 `ctx.resolvedRefs[引用值]` 取得目标 instance 和 pointer，再从 `ctx.effective[目标实例名]` 读取配置。访问可选字段前用 `map.contains("字段名")` 判断是否存在。
- 返回诊断数组，通过时返回 `[]`。每条必须提供非空 ruleId、非空 message 和 pointer。可选 severity 取 error（默认）、warning 或 info，related 为路径数组。pointer 和 related 都必须指向当前实例有效数据中存在的位置，根用空字符串。宿主还原原始数组下标并填写 ruleFile。
- 单文件上限 256 KiB，单次执行上限 100 万次操作、24 层调用。禁用模块导入、eval、print 和 debug。仅加载可信脚本。语法错误、缺少入口或重复路径在加载时失败。运行异常、超限或无效返回值产生 SCRIPT_EXECUTION 并阻止生成。
- 使用 `module.json` 查看 scripts，通过生成清单核对规则总摘要。脚本不要放入 files。规则摘要以 JSON 文件内容的 SHA-256 为初值（无文件时取 `[]` 的摘要），依次对 `前一摘要:脚本相对路径:脚本内容摘要` 的 UTF-8 文本计算 SHA-256。顺序、路径和内容均参与工程锁定。

## JSON 规则字段

| 字段 | 用法 |
| --- | --- |
| id | 非空规则编号。同一包内 id 和 pointer 组合唯一 |
| pointer | 相对于当前实例有效数据的 JSON Pointer。空字符串选择整个实例。数组可使用下标或独立的 * 路径段，支持嵌套。加载时按模块定义检查路径 |
| assert | MiniJinja 布尔表达式，结果为 false 时形成诊断。省略双花括号 |
| unique | 与 assert 二选一。设为 true 时，在单个实例、当前变体、同一条规则匹配到的全部值中查重，related 指向第一处。要求使用 * |
| when | 可选的布尔条件。对每个匹配项分别求值，false 跳过该项 |
| enabled | 可选，默认 true。关闭后仍会检查语法和路径 |
| severity | 默认 error，阻止生成。warning 和 info 随结果返回，允许生成 |
| message | 非空诊断文字，支持 `{{ value }}`、`{{ module }}` 等表达式占位符，不支持模板语句 |

## 表达式可用数据

| 变量 | 含义 |
| --- | --- |
| value、parent、pointer | 当前匹配值、父节点、投影后的相对路径。投影会过滤当前变体不生效的行。诊断 pointer 和 related 会还原为源配置数组位置 |
| current、module、version | 当前实例的有效数据、实例名及模块包版本 |
| variant、bindings、platform | 所选变体、变体绑定和可选的工程平台。无变体工程的 `variant` 为 `default`，`bindings` 为空对象 |
| peers | 同一模块类型的全部实例有效数据，包含当前实例 |
| effective、instances | 全部实例有效数据及实例元数据，按实例名索引 |
| references、resolvedRefs | 按引用节点路径索引的引用记录，以及按目标路径索引的已解析 ECUC 引用。后者包含 instance 和有效数据 pointer |


可用比较、算术、逻辑、集合过滤和聚合。附加函数 `power_of_two(n)` 检查单比特掩码，`c_identifier(s)` 检查 ASCII 标识符的字符和首字符，`hex32(n)` 输出十六进制文本。大整数遵循工程数据约定，超过安全范围的值保留为十进制文本。

常见示例可直接查看模块包中的 rules.json。

- Os 在 `validation/counter.rhai` 中解析任务的计数器引用，检查周期与节拍是否匹配。
- Can 在 `/Controller/*/Hth` 检查唯一性，通过 `value["$choice"]` 读取 Mode 的选中分支。
- Mem 在每个驱动实例内检查设备编号的唯一性。
- MemAcc 用 `instances[resolvedRefs[value].instance].moduleType` 检查目标模块类型。

## 执行和诊断

给 AI 的诊断应简短、可操作。将 pointer 指向出错的参数，message 写清允许范围或依赖条件，例如“周期必须是 5 ms 的整数倍”。同一文件内的冲突位置放在 related。默认输出会补充标量实际值和生效槽位，消息中无需重复路径、变体或完整配置。

1. 加载包、解析规则并检查选择路径。语法错误、重复键、未知字段、错误选择路径及锁定冲突返回退出码 3。
2. 按目标变体投影数据并执行 ARXML 结构、类型、范围、多重性、Choice 和引用检查。结构错误会阻止该变体进入模块规则阶段。未选中的 Choice 分支和未出现的可选容器下的子节点不执行规则。检查可选容器本身时可以判断 `value is none`。
3. 按模块依赖顺序运行规则。断言和条件必须返回布尔值。求值失败或生成前的计算失败都阻止生成，退出码 2。`verify` 默认输出纯文本，每条诊断一行，合并同一位置的相同诊断，按错误、警告、提示排序，最多返回 10 条。`verify --format json` 输出精简 JSON。`verify --details` 提供全部诊断，包含实例名、变体、文件、逻辑路径和节点 JSON Pointer。
4. `verify` 到此结束。已签模块加载时会校验已声明文件的摘要，校验阶段不执行派生模板或输出模板，结果不含 `derived` 和 `external`。校验规则只能引用配置上下文。
5. `generate` 在全部必检变体通过后，仅对要生成的变体按依赖顺序求值派生模板。模板可通过 `derived` 访问上游模块的派生值，输出包含对象 `derived` 和可选字符串数组 `external` 的 JSON。成功后才渲染目标 C 文件。

当前执行器支持 Os、Can、Build、Mem、MemAcc 五个模块和自定义模块的规则。每个模块的实际 AUTOSAR 约束由其 ARXML 和规则包提供。可从 `module.json` 的 `rules` 和 `scripts` 查看规则和脚本入口。结构检查由引擎统一执行。
