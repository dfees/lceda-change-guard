# 第 7 轮 · 本地 Qwen 与真实 EPRJ3 审查

用同一中文改值请求审查三组自有 .eprj3 试件。Qwen 只解析位号、旧值和新值。板卡、冻结网络 LINK / RETURN、四个必需 BOM 位号和数量保护由验收脚本中的约束声明给出。解析成功后，审查器核对快照与约束 SHA-256，再采用该计划比较原理图、PCB、两侧 BOM、端点和双层铜几何。模型解析结果与规则结论分别记录。

## Windows 本地复跑

将第 7 轮源码快照解压到全新目录。也可在第 6 轮候选解包目录中仅补入 change-guard/tests/verify_round7.py。本机准备 Python 3.11 或以上、嘉立创原厂离线安装包 4.1.126.e878aa07、innoextract 1.9 发布者 ZIP、llama.cpp b12977 Windows CPU x64 发布者 ZIP 和 Qwen2.5-0.5B-Instruct Q4_K_M GGUF。准备程序校验全部依赖。

下列四个 PowerShell 变量分别设为对应依赖的本机路径。第 2 条命令结束后，将其打印的原生验收路径填给第 3 条命令。

~~~powershell
python -X utf8 -B ./scripts/prepare_demo_runtime.py --eda $eda --inno $unpacker --llama $llama --model $model
python -X utf8 -B ./scripts/run_change_guard_offline.py --case T1 --case T2 --case T3
python -X utf8 -B ./change-guard/tests/verify_round7.py --matrix $nativeReport
~~~

原生采集会生成独立试件、保存并关闭重开，完成逐页和逐板 DRC。第 3 条命令只读取这次原生证据和工程哈希，调用本地 Qwen 并在 evidence 下记录计划、原始回包和审查结果。第 7 轮验收将计划用于审查已生成的改后对照。真实产品写回仍需操作员核对具体计划、快照哈希和副本，再手工输入一次性确认码。

| 用例 | 中文入口 | 确定性审查 |
| --- | --- | --- |
| T1 | 请将 R7 的阻值由 10k 改为 12k | 原理图、PCB 与两侧 BOM 四处读回，放行 |
| T2 | 相同请求 | 定位 C12 误改及新增保护端点连通，拦截 |
| T3 | 相同请求 | 定位跨页分裂，同时报告四处 R7 改值未落实，拦截 |
| ambiguous | 把 R7 改大一点 | 缺旧值与新值，入口直接要求澄清 |
| outside-policy | 请将 C12 的容值由 100nF 改为 220nF | Qwen 实际解析，固定白名单拒绝且不产生计划 |

本轮板级适用范围沿用两铜层、焊盘、直线和贯通过孔。覆铜后的实际导通、盲孔和禁改区坐标未验证。

## 90 秒演示

采集完成后，把第 3 条命令打印的路径填到下面的 report 变量。现场先展示已完成的采集命令与真实原生 DRC 证据，再运行展示代码。

~~~powershell
$run = Get-Content -LiteralPath $report -Raw -Encoding utf8 | ConvertFrom-Json
$run.cases.PSObject.Properties | ForEach-Object {
    [PSCustomObject]@{
        用例 = $_.Name
        真实模型返回 = $_.Value.request.modelReturned
        中文入口 = $_.Value.request.status
        原生DRC = $_.Value.native
        确定性审查 = $_.Value.reviewDecision
    }
} | Format-Table -AutoSize
Get-Content -LiteralPath $run.cases.T1.invocation.raw.stdout.path -Raw -Encoding utf8
$run.cases.T1.request.change
$t1 = Get-Content -LiteralPath $run.cases.T1.eco -Raw -Encoding utf8 | ConvertFrom-Json
$t1.actual | Select-Object side, area, before, after
$t2 = Get-Content -LiteralPath $run.cases.T2.eco -Raw -Encoding utf8 | ConvertFrom-Json
$t2.outsideScope | Where-Object { $_.ref -eq 'C12' -or $_.locator -eq 'C12' } |
    Select-Object side, area, field, before, after
$t2.pcbPhysicalCopper.mergedPairs
$t3 = Get-Content -LiteralPath $run.cases.T3.eco -Raw -Encoding utf8 | ConvertFrom-Json
$t3.schematicNetworks.removedCrossPagePairs
$t3.pcbPhysicalCopper.splitPairs
$t3.missingExpected | Select-Object side, area, ref, before, after
$run.cases.ambiguous.request.reason
$run.cases.'outside-policy'.request.reason
~~~

- 0–20 秒展示中文请求、Qwen 的本地原始 JSON、固定保护约束。
- 20–40 秒展示 T1 的四处读回和放行。
- 40–65 秒展示 T2 的 C12 前后值及新增端点对，再展示 T3 跨页断连及未落实的改值。
- 65–90 秒展示一句不完整请求触发澄清，以及一句完整但未获准的请求被白名单挡下。说明模型审查流程不会生成写入确认码。

遇到模型失败或证据不全，保留真实退出状态和原始证据，展示未验证原因。演示代码使用本轮本机实际日志。
