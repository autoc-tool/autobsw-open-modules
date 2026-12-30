# 模块发布

Os、Can、Build、Mem 和 MemAcc 各自编号、测试和发布。当前模块 API 为 1，工程格式为 2。版本发布后保持原包内容不变。更新模块目录名、`module.json` 的版本和文件摘要，以及相应示例与测试配置。提交前核实第三方许可和来源，保留原许可证、版权及随附声明。新版本和新模块由维护者在受控环境审核签发。引擎使用专用公钥验证 `module.sig`，不需要重新编译。公开仓库和 CI 不持有发布私钥。

## 安装与升级

在工具分发目录或公开仓库根目录使用 Python 3.11+ 和 `cryptography>=41`。更新工具支持本地 ZIP 或从指定 GitHub 仓库按版本下载。第一条命令从本地 ZIP 安装 Os 0.1.0。第二条查找已发布的最新稳定版，并在验证通过后为指定工程切换版本。

```powershell
python -B tools/update.py Os 0.1.0 --archive dist/OS_0.1.0.zip --modules ./modules
python -B tools/update.py Os latest --repository autoc-tool/autobsw-open-modules --project demo/AutoBsw.abp
```

`latest` 使用 [GitHub Releases](https://docs.github.com/en/rest/releases/releases#list-releases) 查询指定模块带有 ZIP 的最高稳定版本，忽略草稿、预发布和其他模块。可将该命令用于自动更新，项目不自动降级或改写同一版本的不同摘要锁。也可用精确版本替代 `latest`。

默认并排安装到 `AUTOBSW_MODULES` 或当前工具集的 `modules`。可用 `--modules` 指向已安装扩展的模块目录。更新工具核对包名、版本、API、签名和已声明文件，只安装引擎使用的签名内容及本地许可证。示例、测试等附件可从核对过 ZIP 摘要的发布包获取。不会覆盖同版本的其他构建，也不会自动改动已有工程。

传入 `--project` 后，工具在临时入口上运行 `verify --all`，通过后才替换指定工程的版本和已有摘要锁。多实例工程用 `--instance Mem_Internal` 明确单个实例。可用 `--exe` 或 `AUTOBSW_EXE` 指定 CLI。校验失败时保留原工程及已安装的版本。回退时用相同命令指定原版本。此过程不改写任何 `.abc`。

### 手动安装

1. 下载 [Windows x64 CLI](https://github.com/autoc-tool/autobsw-open-modules/releases?q=ci-cli-v) 和所需的模块 ZIP，核对 SHA-256。解压工具，将模块分别解压到工具旁边的 `modules` 目录，保留 `CAN_0.1.0/module.json` 和 `CAN_0.1.0/module.sig` 这样的路径。也可设置 `AUTOBSW_MODULES` 指向共享模块目录。
2. [基础工程](examples/basic/AutoBsw.abp)和 [SCM7 双变体工程](examples/scm7/AutoBsw.abp)使用 Os、Can。两个 `verified-*` 工程还需 Build。独立 Os 示例只用 Os，[存储多实例工程](examples/multi/AutoBsw.abp)使用 Mem 和 MemAcc。所需版本见对应 `.abp` 文件。使用其他示例前按工程中各实例的 package 或名称和 version 安装模块。
3. 例如升级 CAN 时，把 CAN_0.1.1 和旧包并排安装，在目标工程中只修改 `modules.Can.version` 和可选的 sha256 锁。工程锁是加载后的包摘要，和 ZIP 摘要用途不同。执行 verify 和 generate，再做目标验证。回退时恢复工程及配置副本。
4. 依赖只按模块类型声明，如 Build 的 `["Os"]`。引擎检查依赖是否存在、执行顺序和环路。跨模块规则可检查实际能力与配置关系。各模块独立选择版本。

## 本地检查和打包

开发新版本时从副本移除旧签名。`--check` 只做静态检查，报告未签名或签名失效的目录，不生成 ZIP。将审核过的版本交给签发方，按原字节保留返回的 `module.sig`。打包和发布要求目标版本签名有效。

```bash
python -B tools/release.py --check
python -B tools/test.py --exe /path/to/autobsw
python -B tools/release.py
python -B tools/release.py --tag bsw-CAN-v0.1.0 --out dist/selected
```

每个 ZIP 含对应模块的版本目录。下载后核对同名 `.zip.sha256`。标签格式为 `bsw-<大写包名>-v<版本>`。普通分支和 PR 只跑 CI。推送匹配标签时，发布流程等待检查通过，核对签名和 ZIP 摘要后只发布指定模块。

## 公开 CI

[公开工作流](.github/workflows/ci.yml) 在分支推送、PR 和正式 CLI 发布时运行五个模块的测试。每次运行从[公开 Release](https://github.com/autoc-tool/autobsw-open-modules/releases?q=ci-cli-v) 中选出版本号最高的 `ci-cli-vX.Y.Z`，忽略模块标签、草稿和预发布。同一次运行中的各任务共用这个版本。下载 ZIP 后先检查同名 `.sha256` 文件和包内容，再安装唯一的 `autobsw.exe`。最新版本缺件或校验失败时检查会报错。外部贡献者无需访问私仓或提供凭据。

在本地 PowerShell 可使用相同的[下载工具](tools/ci/cli_release.py)，选择一个新的安装目录。

```powershell
$tag = python -B tools/ci/cli_release.py resolve
if ($LASTEXITCODE -ne 0) { throw "CLI lookup failed" }
$env:AUTOBSW_EXE = python -B tools/ci/cli_release.py install $tag "out/$tag"
if ($LASTEXITCODE -ne 0) { throw "CLI installation failed" }
```

- 运行静态检查、测试框架自测和免费集成用例，对示例工程执行真实的 `verify` 和 `generate`。
- 在 SCM7 和 MCM7 两块虚拟板上运行 [Unity 测试](tools/unity/README.md)。Can、Os、Mem 分别有独立套件。Build 负责生成测试工程，Mem 套件验证 MemAcc 的路由。

可按[贡献指南](CONTRIBUTING.md)提交未签名的改动。此时两块板都用 PR 的源码和固定测试输入构建，CLI 回归单独使用[已签名的公开基准](https://github.com/autoc-tool/autobsw-open-modules/tree/25cb6c43b4d0db6107398b16b31b755a9e60973b)。维护者签名后，CI 对当前版本运行 CLI 集成测试并逐文件比对双板产物。通过 CI 不会授予正式模块的免授权资格。正式发布必须通过签名校验，贡献者无需持有发布私钥。
