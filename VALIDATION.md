# AutoBsw 0.1.0 联合工程

请安装 [Windows x64 工具](https://github.com/autoc-tool/autobsw-open-modules/releases/tag/ci-cli-v0.1.0) 和 Os、Can、Build 三个模块。解压到较短的工作路径。在含 autobsw.exe 和 examples 的目录执行以下命令。

## 校验配置

```powershell
.\autobsw.exe init --template examples/verified-scm7/AutoBsw.abp --out demo
.\autobsw.exe verify --project demo/AutoBsw.abp --all
$v = .\autobsw.exe verify --project demo/AutoBsw.abp --variant A --details | ConvertFrom-Json
if ($v.ok) { $v.targets.A.effective.Os.Task.PeriodMs }
```

`verify` 检查模块身份及依赖、变体、ARXML 定义、Choice、多重性、范围、引用、JSON 规则和 Rhai 脚本。加载已签模块时会核对签名和已声明文件的摘要。校验过程不执行生成模板，不产生文件，不调用编译器或仿真器。默认通过且无提示时输出 `OK`，有问题时每行显示变体、路径和原因。加 `--format json` 读取 `file` 和 `pointer`。加 `--details` 查看完整 JSON 诊断或通过后的生效配置。规则入口见模块的 `module.json`，摘要见生成清单的 `packages`。

## 生成源码

```powershell
$g = .\autobsw.exe generate --project demo/AutoBsw.abp --variant A --out out | ConvertFrom-Json
$g.diagnostics
if ($g.ok) {
    $g.targets.A.derived.Os.ticks
    $g.targets.A.derived.Can.controllers
    $g.manifest
}
```

生成会重新校验配置。通过后才为选定变体计算派生值，渲染模板并输出 C、头文件、汇编、运行时源码及清单。派生模板错误对应 MODULE_DERIVE，输出模板错误对应 TEMPLATE_RENDER。模块文件缺失或摘要不匹配会在包加载时失败。读取派生值的调用方应使用生成命令。Os、Can、Build 各自维护校验规则。

## 检查生成结果和运行行为

仅对可信工程、模块及脚本使用以下命令。它会执行指定的 PowerShell 脚本和模块的 CMake 构建逻辑。需要 PowerShell 7.4+、CMake、Ninja、arm-none-eabi-gcc、arm-none-eabi-gdb 和 Renode 1.17.0，命令应在 PATH 中可用。

```powershell
foreach ($board in 'scm7','mcm7') {
    $r = .\autobsw.exe check-target --project "examples/verified-$board/AutoBsw.abp" --all --out runs --run tools/verify-target.ps1 | ConvertFrom-Json
    if (-not $r.runtimeVerified) { $r.diagnostics; throw "Target check failed for $board" }
    $r.runs.A
    $r.runs.B
}
```

每个变体在独立目录中生成并编译。先从 ELF 读取任务、栈、节拍、调度表和 CAN 路由等字段，与有效配置逐项核对。再运行随附参考应用，检查各核周期、双向收发、标准帧与扩展帧的标识符和 8 字节数据、发送确认、接收指示及中断上下文。实际文件见每个 run 目录下的 build/os.elf、build/elf-fields.json、build/smoke/result.json 和 build/smoke/run.log。

| 工程 | 变体 | CAN 0 | CAN 1 | 周期 | 每核每 200 ms 预期回调 |
| --- | --- | --- | --- | --- | --- |
| SCM7 单核 | A | 轮询 | 中断 | 10 ms | 20 |
| SCM7 单核 | B | 轮询 | 轮询 | 20 ms | 10 |
| MCM7 四核 | A | 中断 | 轮询 | 10 ms | 20 |
| MCM7 四核 | B | 中断 | 中断 | 20 ms | 10 |

仅核 0 处理 CAN。检查脚本支持 1 至 1000 ms 周期，预热后检查两个连续窗口，每个窗口至少 200 ms 且覆盖至少 5 个完整周期。虚拟 CAN 使用一对测试邮箱，未模拟真实总线仲裁、物理层或故障恢复。结果仅适用于这次生成的固件、参考应用和观察窗口。客户回调的栈占用、最坏执行时间和实物板行为需独立验证。替换应用请参阅 [OS 构建说明](modules/OS_0.1.0/README.md)。对外分发前需确认板级源码及第三方许可。
