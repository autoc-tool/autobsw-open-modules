# AutoBsw CAN 0.1.0

SCM7 和 MCM7 共用此模块。示例板有两个经典 CAN 邮箱，固定编号 0 和 1。驱动按编号映射地址和中断线，核 0 负责初始化、中断和轮询。HTH 与 HRH 在两个控制器之间共用编号 0 至 3，各编号只能使用一次。若从旧工程升级，请同时更新应用中的句柄引用。

## 配置与生成

工程的 modules.Can.configurationVariant 支持 preCompile、linkTime、postBuildSelectable 和 postBuildLoadable。省略时使用 preCompile。联合工程推荐 OS 0.1.0 和 Build 0.1.0。完整命令及镜像格式见 [配置说明](../../CONFIGURATION.md)。

- Id、Hth、Hrh、Mode、分区引用以及实例数量在同一固件内固定。控制器分别选择 Polling 或 Interrupt。省略 EcuC 时固定使用核 0。使用 EcuC 0.1.0 时，两路控制器和 OS 任务需绑定同一核 0 分区。
- CanControllerBaudRate 可选 125、250、500、1000 kbit/s，默认 500。虚拟设备记录寄存器值，不模拟物理位时序。
- CanHwFilterCode 和 CanHwFilterMask 必须成对出现，范围均为 0 至 0x1FFFFFFF。接收条件为 ((id ^ code) & mask) == 0，省略时接收全部。两项和波特率的值均可在 Post-Build 配置集间变化，参数是否存在需保持一致。

## 变种与配置集

独立加载只需要一个配置集。未声明变种时，生成 Can_PBcfg.bin。多个变种默认独立构建，在 AutoBsw.abp 声明 firmwareGroups 后按组共用固件。组内顺序决定从 0 开始的索引。多配置启动时，虚拟板从 0x40012000 读取索引，单配置直接使用第 0 项。

Loadable 的每个配置集占 36 字节，从 0x007FF000 起按索引连续存放。第二个字为固件兼容标识加索引，按 uint32 取模。镜像须与同一清单配套，组内换序或更改固定参数须重新生成。4 KiB 配置区上限 113 项。Selectable 使用链接的只读表。

## 接入

src/CMakeLists.txt 导出 Bsw::Can。手工集成时包含 generated 与 runtime/can/include，编译 runtime/can/src/Can.c 及 generated 下的 Can_Lcfg.c、Can_PBcfg.c 和 EcuM_Can.c。应由应用提供 canif_rx_indication 和 canif_tx_confirmation 回调，参考 generated/demo/Os_Demo.c.in。

编译期和链接期调用 Can_Init(NULL)。Post-Build 启动时先调用 EcuM_DeterminePbConfiguration()，判空后将返回对象的 Can 指针传给 Can_Init。无效配置不会启动控制器。初始化后控制器处于停止状态，需要请求启动。重新初始化前先停止所有控制器并调用 Can_DeInit()。

模块定义在 Can.arxml，校验在 rules.json 和 validation/routing.rhai，生成模板在 templates，驱动在 src，板端用例在 tests。此版本仅适配随附虚拟设备。实物芯片需要独立实现时钟、位时序、寄存器和中断映射。
