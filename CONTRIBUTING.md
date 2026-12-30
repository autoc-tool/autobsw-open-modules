# 参与贡献

欢迎提交 Os、Can、Build、Mem、MemAcc 的修复、测试和文档。将仓库 fork 到个人账号，从最新默认分支创建工作分支，再向 [autoc-tool/autobsw-open-modules](https://github.com/autoc-tool/autobsw-open-modules) 提交 PR。未签名的模块也可参与双板测试，贡献者无需登录、许可证或发布私钥。

## 准备模块改动

在仓库根目录使用 Python 3.11 或更高版本。以下示例修改 Can。

```sh
python -m pip install "cryptography>=41"
python -B tools/prepare.py Can
```

1. 在自己的工作副本中修改模块，并补充能复现问题的测试。模块名区分大小写，目录和版本由 [modules.json](tools/unity/modules.json) 指定。请保留与改动无关的签名和文件。
2. 修改后再次运行 `python -B tools/prepare.py Can`。如果脚本提示签名失效，先确认改动符合预期，再手动移除工作副本中提示的旧 `module.sig`，重新运行同一命令。请把该签名的移除一并提交。只改文档或未列入清单的测试时，签名通常仍有效，应保留。
3. 检查输出的 `updated` 列表和 `git diff`。脚本只更新选中模块在 `module.json` 的 `files` 中声明的 SHA-256。增加或移除文件时，请同步维护清单和引用。规则与 Rhai 脚本通过 `rules`、`scripts` 声明，修改它们也会使原签名失效。

脚本不会签名、删除旧签名或覆盖已签名模块。遇到意外的签名或摘要错误，先核对文件来源和换行符。请勿在已安装的正式包上开发。模块结构见[模块协议](MODULES.md)，规则编写见[校验说明](RULES.md)。

## 检查和测试

先运行静态检查和单元测试。这些命令无需安装 AutoBsw CLI。

```sh
python -B tools/release.py --check
python -B -m unittest discover -s tools -p "test_*.py"
python -B -m unittest discover -s tools/unity -p test_framework.py
```

未签名的改动会列在 `unverified` 中。确认列表只包含预期模块。缺少文件、摘要不符或无效路径仍会导致检查失败。

双板测试需要 Rust 和 Cargo、Robot Framework、CMake、Ninja、Arm GNU 工具链和 Renode。版本及环境见 [Unity 说明](tools/unity/README.md)。使用仓库中的模块，避免将 `AUTOBSW_MODULES` 指向其他安装目录。

```sh
python -B tools/unity/run.py --source
```

`--source` 使用[固定公开测试输入](tools/unity/fixture/input.json)和工作副本中的模块，在 SCM7 和 MCM7 上运行所有套件。Can、Os、Mem 有独立用例，Build 生成测试工程，Mem 套件检查 MemAcc 路由。这个模式仅覆盖固定输入，不能证明任意工程的配置和生成结果正确。若修改了测试配置，请同步检查固定输入和预期结果。

使用已签名的全部模块时，可将 [Windows CLI](https://github.com/autoc-tool/autobsw-open-modules/releases/tag/ci-cli-v0.1.0) 放在仓库根目录，或用 `AUTOBSW_EXE` 指定可执行文件，再运行以下检查。

```sh
python -B tools/test.py
python -B tools/unity/run.py --compare-source
```

`tools/test.py` 执行免费集成用例，并对示例工程运行 `verify` 和 `generate`。`--compare-source` 对比两块板上固定输入与 CLI 生成的文件摘要，再用 CLI 产物运行测试。两种双板模式都需要完整的五模块组合，请勿添加 `--module`。

## 提交与发布

- 在 PR 中说明原问题、改动范围、兼容性和实际测试结果。未在本地运行的项目请注明原因，可查看[公开 CI](.github/workflows/ci.yml) 的双板结果。
- 错误、日志和校验诊断用英文，保留规则编号和诊断路径。新增第三方内容请注明来源、许可证和改动，保留原版权及许可声明。
- PR 通过 `pull_request` 触发只读检查。按当前仓库设置，首次贡献者需要维护者批准运行。工作流只访问公开仓库和公开工具。未签名改动直接进入双板测试，CLI 回归则使用已签名的公开基准。签名后，两类测试都使用本次改动。请勿提交账号、令牌、签名私钥、许可证凭据、客户数据或本地构建产物。
- 维护者在审核后确认版本并在受控环境签名。正式发布必须通过签名校验。通过 PR 测试不会自动授予发布资格或生成正式包。详见[发布流程](RELEASING.md)。
