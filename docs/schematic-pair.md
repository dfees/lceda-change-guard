# 双工程原理图比较

用于核对同一工程的两个本地版本是否只发生了一条许可改值。工具不会把变更写回所选工程。选择完整的独立版本，每个目录只放一个 .eprj3 及其原有的图页、配置等配套文件。不要把待测工程放入源码目录、网络共享、链接目录或正在编辑的目录。

## Windows 启动

在仓库根目录使用 Windows x64、Python 3.11+。桌面需要与 Python 匹配的 Tk，命令行无需 Tk。比较无需模型、账号或外部推理。

已有本仓库的离线运行环境可直接检查。新检出请先按 [运行环境说明](../README.md#Windows-起跑) 核对离线安装包和解包工具，在干净目录执行一次以下命令。文件由软件发布者提供，仓库不包含它们。

~~~powershell
$eda = Read-Host '嘉立创专业版 4.1.126 离线安装包'
$unpacker = Read-Host 'innoextract 1.9 发布者 ZIP'
python -X utf8 -B scripts/prepare_demo_runtime.py --eda-only --eda $eda --inno $unpacker
~~~

默认使用当前检出的离线环境。要复用另一个已初始化并运行过原生测试的可信本地环境，可在当前 PowerShell 设置 `$env:CG_PROJECT_ROOT = (Resolve-Path -LiteralPath (Read-Host '已有离线环境根目录')).Path`。仅接受匹配的程序指纹、隔离引导和离线设置，外部环境须已有会话锁。使用官方 Python 自带 Tk 或在当前进程配置匹配的 TCL_LIBRARY 与 TK_LIBRARY。

~~~powershell
python -X utf8 -B scripts/open_schematic.py --check
python -X utf8 -B scripts/open_schematic.py
~~~

检查只初始化窗口与核对依赖，不打开工程。若 Tk 缺失可改用下方 CLI。缺少离线 EDA 时桌面会禁用比较。已有会话或桥被占用时会安全停止，请等原任务结束。

1. 选择改前和改后版本，填写一个位号、旧值和新值，检查许可预览。电阻支持 10K、10 kΩ 等等值表示，其余器件按文本核对。
2. 多板同位号时填写完整板名。需要辅助定位时勾选附带读取同板 PCB，再点击“开始只读比较”。程序串行打开两个隔离副本，核对副本路径、会话和输入哈希。更改任一输入会立即清空旧结果并丢弃迟到的结果。
3. 查看越界字段、改前值和改后值，再查看两次原理图 DRC。**许可通过只表示所检原理图变更符合范围。PCB、整板与物理连通均未验证。** 原生 DRC 可能仍有违规。

## 命令行

~~~powershell
$a = Read-Host '改前 .eprj3 完整路径'
$b = Read-Host '改后 .eprj3 完整路径'
$ref = Read-Host '位号'
$old = Read-Host '旧值'
$new = Read-Host '新值'
python -X utf8 -B scripts/compare_schematic.py --before $a --after $b --ref $ref --old $old --new $new
~~~

退出码 0 表示符合许可，1 表示越界拦截，2 表示未验证或参数无效。桌面调用同一 CLI，再核对本机落盘报告和原生 DRC。工作副本与证据位于当前仓库的 `evidence/<记录号>/`。原生应用可能更新副本内部元数据。结果可能含工程数据或本机路径，请只留在本地，勿上传或随源码分发。

原生命令支持 `--board` 指定许可板卡及 `--locate-pcb` 附加只读 PCB 资料。后续可用[电路复核](circuit-review.md)和[模块分级](module-risk.md)。

## 验证边界

- 单板需有可对应的原理图和图页、唯一目标位号和可核实的原理图 BOM。多板可按板列出变化和越界，缺少完整单板等价证明时仍不能放行。核对引脚、网表交叉导出、数量、器件字段和原理图源记录。目标 BOM Comment 只有在两侧分别与 Value 同值且无独立注释证据时才可随值变化。
- 对 4.1.126 保存格式有一项严格限定的等价判定。在目标图页中，仅当版本记录的 client、时间和版本同时更新，且同一目标的四个隐藏空采购字段 Manufacturer、Manufacturer Part、Supplier、Supplier Part 全部从 null 转为空字符串，两侧原理图 BOM 四列仍为空，才允许这组伴随差异。报告将原始差异与等价判定分列，见 remainingSourceIdentical、remainingSourceEquivalent 和 sourceEncodingDifferences。保留其他文字、非空值、其他器件、几何和配置差异的拦截。源记录重排等情况可能保守拦截。
- 另支持受限的单记录继承值核查。只对单板、目标值与 BOM 一致、非目标无值器件的原始库定义和身份等可核实的情况检查额外证据。任何已有越界都不会由此改判通过。
- 缺证据、位号歧义或原生检查不完整时无法放行。许可通过不会产生批准、命令或写回权限。旧版整板 ECO、离线演示和人工确认流程独立运行。
- 合成测试无需工程或运行时。已知样例回归和自动化窗口操作不代表外部盲验或人工文件选择验收。

~~~powershell
python -X utf8 -B -m unittest discover -s tests -p test_schematic_pair.py -v
~~~
