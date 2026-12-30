# AutoBsw 模块测试

从模块仓库根目录执行。请先准备 [Windows x64 CLI](https://github.com/autoc-tool/autobsw-open-modules/releases/tag/ci-cli-v0.1.0) 和 [modules.json](modules.json) 列出的 Os、Can、Build、Mem、MemAcc 五个模块。仓库已包含测试源码、配置和虚拟板模型。单独安装时需从完整模块 ZIP 获取测试附件，更新工具只安装引擎使用的签名内容和许可证。

默认使用根目录下的 `autobsw.exe`（Linux 为 `autobsw`）和 `modules` 目录。独立安装时可分别设置 `AUTOBSW_EXE` 和 `AUTOBSW_MODULES`，后者指向包含各版本模块文件夹的目录。以下示例使用外部工具和仓库中的模块。

```powershell
$env:AUTOBSW_EXE = 'D:\AutoBsw\autobsw.exe'
$env:AUTOBSW_MODULES = (Resolve-Path ./modules).Path
```

```powershell
python -B tools/unity/run.py --quality
python -B tools/unity/run.py
python -B tools/unity/run.py --board scm7 --module Can
python -B tools/unity/run.py --board mcm7 --module Os
python -B tools/unity/run.py --module Mem --out out/mem-check
```

默认在 SCM7 单核和 MCM7 四核上依次运行全部测试，每块板 35 个用例。`--module` 可选择 Can、Os、Mem 三个套件。Build 通过生成并编译各套件的测试工程接受检查，MemAcc 的路由由 Mem 套件验证。每次使用新输出目录。指定 `--out` 时，已有同名板级子目录会阻止运行，以免复用旧 ELF 或磁盘镜像。

## 环境

实测环境为 Windows x64、Python 3.12、Robot Framework 6.1、Renode 1.17.0、Arm GNU 10.3.1、CMake 3.26.4 和 Ninja 1.11.1。需要将 `renode.exe`、`arm-none-eabi-gcc`、`arm-none-eabi-nm`、CMake 和 Ninja 放入 PATH。可用 `python -m pip install robotframework==6.1` 安装主机测试框架。Renode 和编译工具需单独安装。使用支持 CANExternalControlBus 的 Renode。

## 执行方式

1. [模块清单](modules.json) 固定测试采用的包版本。入口读取所选模块下的测试配置，创建独立工程，执行 `generate`，用 Build 的 External 应用入口生成测试 ELF。单独选择 Can 或 Mem 时也会引入 Os 和 Build，但不会执行 Os 用例。
2. [suite.cmake](suite.cmake) 只在测试构建中加入 Unity 和所选模块的 C 用例。正常工程无需启用测试代码，`verify` 仍只校验配置。
3. 每个 Robot 套件启动独立 Renode 进程。主机通过 ELF 符号定位 RAM 中的 `UnityRequest`、`UnityState`、`UnityLog`。核 0 的周期任务按名称执行一个已注册的 Unity 用例。接收和掉电用例通过 `UnitySignalReady()` 通知主机注入事件。无需 NSH、串口、交互菜单或本地 VCOS 源码。
4. 测试端检查注册数量，主机检查 ELF 摘要、用例名称和执行结果。漏跑、重复、跳过、缺少 Unity 成功记录或主机断言失败均返回非零退出码。只重试建立连接，固件启动和测试失败不会自动重试。周期任务未触发时，主机报告核号、GetEvent 调用次数、返回码、实测与预期掩码。当前支持单函数 `TEST_CASE`。

## 模块内的用例

| 位置 | 用例 | 检查内容 |
| --- | ---: | --- |
| [CAN](../../modules/CAN_0.1.0/tests/Can.robot) | 14 | 初始化配置、轮询及中断确认的 PDU 句柄、忙、休眠唤醒、非法请求、8 字节扩展帧、控制器互发、外部收发 |
| [OS](../../modules/OS_0.1.0/tests/Os.robot) | 9 | 各核启动、任务、调度表停止及重启、计数器回绕、重复置位、应用状态、空指针、中断嵌套。连续两个 200 ms 窗口内，各核每个窗口应回调 20 次 |
| [Mem](../../modules/MEM_0.1.0/tests/Mem.robot) | 12 | 单个 Mem 的两个设备和 MemAcc 路由、空参数、对齐越界、最后一个字节、跨页写入不同数据、反向比对、非法覆写、取消、写入和擦除故障、超时、掉电、重启回读 |

Mem 套件按文件顺序执行。前面的写入会给掉电和重启检查准备数据。最后一例重启 Renode，重新挂载同一组 `Mem_0.bin`、`Mem_1.bin`，逐字节检查两个设备的数据。不同运行使用独立目录。用例适用于所附测试配置和 Renode 外设模型，不能据此推断任意客户工程或实物板都能通过。

## 质量检查

日常运行不带参数即可。发布前推荐 `--quality`，等效于同时指定 `--coverage --mutations`。两项均可单独运行，支持 `--board`、`--module`。直接打开每块板的 `quality.html` 查看用例、未覆盖源代码、变异结果及日志。主机框架自测可单独执行 `python -B tools/unity/test_framework.py`。

```powershell
python -B tools/unity/run.py --quality --out out/reference
python -B tools/unity/run.py --coverage --baseline out/reference --out out/candidate
```

- 各模块的 `tests/quality.json` 定义统计文件和故障。覆盖率依赖同一工具链的 Arm GCC 10 和 `arm-none-eabi-gcov`。通过暂停的虚拟机读取计数器，合并各套件和 Mem 重启前后的快照。只统计 Can.c、Mem.c、MemAcc.c、生成的 Os_Entry.c 及 rt_framework 目录的 C 文件，不包括 NuttX、芯片移植、测试框架、头文件或主机模型。MCM7 共享计数器的更新不保证原子性，四核数据仅供辅助分析。覆盖率插桩会改变时序。
- 默认不设固定百分比。可选的 `--baseline` 指向相同板型和模块组合的上次输出根目录。它会启用覆盖率，逐模块比较行、分支、函数命中比例。任一降低、缺文件或板型不符均返回非零退出码。基线请用经过确认的正常结果。
- 变异检查在独立副本中编译未插桩的对照固件，先跑完整套件。再逐一注入故障、增量构建，执行指定用例及其数据准备步骤。每轮恢复原文件，最后重新编译并检查对照 ELF 哈希。场景覆盖 CAN 忙、确认句柄和高四字节，OS 计时和事件，Mem 超时、源指针、页宽截断和取消。
- 指定用例与断言内容匹配，或出现指定的事件启动诊断才计入检出。错误代码仍通过即漏检，构建、连接、跳过、无关断言等归为执行异常。漏检及异常均令命令失败。变异目录内的用例失败可能是预期证据。CI 读取顶层 `junit.xml` 和命令退出码，避免递归导入故障运行的 XML。
- 覆盖率和故障检出结果仅代表所列范围。覆盖率报告内嵌源代码，原始输出还包含运行时内存和测试镜像，分享前确认分发范围。

## 报告和扩展

默认输出在 `out/unity/<运行编号>/<板名>/`。打开 `report.html` 查看统计，打开 `log.html` 定位断言和主机操作。CI 可读取 `junit.xml`、`summary.json` 及所选检查的 `coverage.json`、`mutations.json`。保留 `build.log`、`output.xml`、`target.json`、`build/os.elf` 和各套件的运行目录用于复查。

在模块的 `tests/test_*.c` 中添加独占一行开头的 `TEST_CASE("名称", "[标签]")`，名称使用全局唯一、最多 95 字节的 ASCII 文本。在同目录的 `*.robot` 增加同名测试并调用 `Run Unity Case`。需要主机注入时，参照 CAN 套件。配置文件按模块名命名。可选的 `peripherals.json` 指向生成目录中的外设，测试专用模型和连线放在同一目录下的 `*.cs`、`test.repl`、`connect.resc`。修改版本时同步调整清单。只从可信来源加载测试脚本和模型。

## 来源

CAN 的 `test_can.c` 源自 VCOS 的 `components/autoc_mcal/Can/test`。保留原有 10 个用例和 28 条 C 断言，增加 3 个用例及补充断言，将接收就绪提示改为内存通知。主机端保留同目录的 `can_external.py`，将原有六个主机交互场景整合进 Can.robot。OS 和 Mem 用例为本工程编写。

`vendor` 来自 VCOS 的 `tests/unity`，包含 Unity 2.6.1 和 Espressif 注册器。保留原文件声明及 [MIT](vendor/MIT.txt) 与 [Apache-2.0](vendor/Apache-2.0.txt) 许可文本。交付客户前需核对 VCOS 用例、客户端和运行时的分发授权。
