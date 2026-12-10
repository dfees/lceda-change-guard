# 不改坏 · Change Guard

把 PCB 改版时的「只改这几处，其余保持不变」写成可核对的约束。拟在嘉立创 EDA 专业版 v4.1.118 或以上的离线环境中，用原理图网表、PCB 物理连通和 BOM 对照改前与改后，生成有定位和证据的 ECO 报告。

#嘉立创EDA AI生态热身赛

## 当前可复跑

第一周版提供约束示例和 Python 只读预检。预检接收已采集的标准快照、约束和结构化计划，核对快照 SHA-256、改值白名单，以及原理图、PCB 和两侧 BOM 中的四个改前值。示例用合成数据演示 R7 从 10k 改为 12k。

~~~powershell
python -X utf8 -B .\dry_run.py --snapshot .\examples\baseline-synthetic.json --constraints .\examples\constraints.json --plan .\examples\plan.json
python -X utf8 -B -m unittest discover -s tests -v
~~~

从本目录运行，建议 Python 3.11 或以上。预检只读三个 JSON，结果输出到标准输出。返回码 `0` 表示该计划具备进入后续核对的条件，`1` 表示越界或改前值与计划冲突，`2` 表示输入无效或证据不足。结果中的 `eligible` 是预检结论。人工确认、实际修改、原生 DRC 与 ECO 验收都属于后续阶段。

[约束示例](examples/constraints.json) 声明需要冻结的网络、商城 C 号、以毫米表示的 PCB 禁改区域及 BOM 不变量，并列出本次允许的改值。预检验证这些声明的结构。网络成员身份、商城 C 号内容、铜皮几何与 BOM 改后不变量仍待核验。示例的商城号与禁改坐标仅用来展示格式。

## 后续验收

| 用例 | 计划核验 |
| --- | --- |
| T1 | 仅将 R7 从 10k 改为 12k。原理图、PCB 与 BOM 完成改后对照 |
| T2 | 额外改动相邻 C12 并将网络误合并。报告分别定位器件与网络的越界变化 |
| T3 | 跨页标签改名造成网络分裂。独立确认该用例的原生 DRC 结果，再核对端点级检出 |
| 扩展 | 误换封装或商城 C 号，误动电源或地铜皮 |

后续先把中文要求解析为结构化计划，再做改前快照和人工确认，仅修改隔离副本。ECO 将记录预期、实际与越界变化，并复跑原生检查。真实 `.eprj3` 的回归结果、各类检出、漏报、误报、耗时，以及跨模型比较均在取得对应实测后登记。

## 本机 EDA 计划与预览

以下命令从项目根目录运行，复用项目内嘉立创离线版和已核验的 Qwen CPU 运行环境。采集、模型计划和只读预览各有一个入口。

~~~powershell
$line = python -X utf8 -B .\change-guard\baseline.py --fixture resistor-eprj2 |
    Where-Object { $_ -like 'Baseline: *' }
if ($LASTEXITCODE -ne 0 -or !$line) { throw '改前基线采集未完成' }
$baseline = $line.Substring('Baseline: '.Length)
$snapshot = Join-Path (Split-Path -Parent $baseline) 'snapshot.json'
$constraints = '.\change-guard\examples\resistor-eprj2-constraints.json'
$request = python -X utf8 -B .\change-guard\request_plan.py --request '请将 R1 的阻值从 10k 改为 12k' --snapshot $snapshot --constraints $constraints |
    ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or $request.status -ne 'planned') { throw $request.reason }
python -X utf8 -B .\change-guard\preview.py --baseline $baseline --snapshot $snapshot --constraints $constraints --plan $request.plan
~~~

官方本地 `.eprj3` 对照可将采集选项换成 `--fixture official-eprj3`，并用 `official-eprj3-constraints.json` 和「把 R7 的阻值由 16k 改为 12k」。这份官方工程的 R7 旧值为 16k。合成 R7 的 10k→12k 可以交给本地模型验证计划结构，合成数据不足以核实实际工程的保护条款。

预览返回 `eligible`（0）、`blocked`（1）或 `clarify`（2）。`eligible` 表示可继续核对单条计划，仍需独立的人为确认和改后检查。冻结网显示可观察的原理图端点和 PCB 焊盘网标，PCB 铜、过孔和走线的实际物理连通仍待核实。保护项的 `baseline_observed` 仅指改前证据，`not_verified` 需要补证。零写入预览只输出 JSON 到标准输出。

## 确认并执行副本改值

仍从项目根目录执行。先取得上一节的 `$baseline`、`$constraints` 和 `$request.plan`，并检查预览。然后在可交互的 PowerShell 终端运行：

~~~powershell
python -X utf8 -B .\change-guard\change.py prepare --baseline $baseline --constraints $constraints --plan $request.plan
python -X utf8 -B .\change-guard\change.py apply '<第一条命令显示的 id>'
~~~

核对命令展示的具体改动和输出副本路径，再手动输入这次的一次性确认码。确认有效期为 10 分钟，使用后即消耗。计划、约束、基线或输出副本变化时需重新准备。确认码只在终端显示，请勿复制进日志。

执行器只打开单独的暂存副本。保存后关闭再重开，核对原理图、PCB、两侧 BOM、ECO 和原生 DRC。ECO 附预期、实际、越界、未验证项及定位。通过才将已核验的目录交付至所显示的输出路径。失败时保留备份，可能也留有暂停交付的暂存数据，可通过该次 `result.json` 和 `eco.json` 复核。受支持的 PCB 物理连通范围和降级条件见下节。

只支持本机已登记的独立验收试件。模型产生的计划只能用于预览。只有操作员的现场确认才能触发副本写回。

真实 T1 使用已登记的独立 `t1-eprj3`，可将采集选项换成 `--fixture t1-eprj3`，使用 `t1-eprj3-constraints.json` 和「请将 R7 的阻值从 10k 改为 12k」。[第三轮受控改版记录](../CHANGELOG.md)

## PCB 铜几何与多页对照

受控改值的 ECO 增加了两铜层几何分区。已核验的接触以原生焊盘、走线和贯通过孔的尺寸和坐标计算，并与逻辑网标分开。几何缺证、未支持的铜图元或接触歧义会明确降级。可用已登记的两页测试板复跑 C12 误改、物理短接、跨页标签分裂与同步合并对照。[第 4 轮实测范围](../CHANGELOG.md) · [公开试件复跑](docs/round5-reproduce.md)

## 自有试件验收

独立源码包内提供自有试件生成器。新 Windows 目录只需 Python 和本机原厂 EDA 依赖，即可生成真实 .eprj3 并运行 T1、T2、T3 与原生短接告警对照。归档中的每例原始 DRC、检出统计和耗时用于复核。[干净目录复跑与结果口径](docs/round5-reproduce.md)
