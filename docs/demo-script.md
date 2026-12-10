# 90 秒实测演示脚本

## 演示前起跑

按根 README 在解包目录完整运行一次原生矩阵。真实采集约需 12 分钟。记下终端打印的当次 acceptance.json 路径，将它填入下面的 $report。讲解时如只展示已跑完的结果，说明该轮是提前完成的实测。若现场从头启动，等待原生检查完成后再宣读结论。

~~~powershell
$report = '终端打印的本次 acceptance.json 相对路径'
$run = Get-Content -LiteralPath $report -Raw -Encoding utf8 | ConvertFrom-Json
$run.cases.PSObject.Properties | ForEach-Object {
    [PSCustomObject]@{
        用例 = $_.Name
        审查 = $_.Value.reportDecision
        原生DRC = $_.Value.nativeClassification
        检出 = $_.Value.detected.Count
    }
} | Format-Table -AutoSize
$run.cases.T2
$t2 = Get-Content -LiteralPath $run.cases.T2.eco -Raw -Encoding utf8 | ConvertFrom-Json
$t2.schematicNetworks.addedCrossPagePairs
$t2.pcbPhysicalCopper.mergedPairs
$t2.outsideScope | Where-Object { $_.ref -eq 'C12' -or $_.locator -eq 'C12' } |
    Select-Object side, area, field, before, after
~~~

| 时段 | 展示与口播 |
| --- | --- |
| 0–15 秒 | 展示这次终端运行和本地验收路径。说明只允许 R7 从 10k 改为 12k，同时保护端点连通及 BOM。 |
| 15–35 秒 | 展示 T1 原生 DRC 通过与 ECO 放行。指出原理图、PCB 和两侧 BOM 四处读回一致。 |
| 35–60 秒 | 展示 T2 原生 DRC 通过、ECO 拦截。指出 C12 的前后值，再指出 C12.2 和 R7.2 新增连通。原理图网表与 PCB 铜几何各有独立证据。 |
| 60–80 秒 | 展示 T3 的四对断连。切换 T2-short 显示原生 Safe Spacing 报警，让观众看到原生通过与原生已报警两类对照。 |
| 80–90 秒 | 打开报告中的复核路径并说明未验证范围。此演示使用自有试件与离线 EDA。 |

以下任一情况出现就读出实际状态及报告路径。依赖缺失或 SHA 不符时保留准备程序报错。原生 DRC 没跑完、数据不全或预期结果未出现时，展示失败或未验证条目。演示脚本不包含录屏。
