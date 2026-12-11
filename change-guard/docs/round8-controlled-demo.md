# 第 8 轮 · 人工确认与受控改值演示

用项目自有的 P1 / PCB1 单页双层电路，演示「请将 R7 的阻值由 10k 改为 20k。」约束固定保护 LINK、RETURN 和两个 BOM 位号。Qwen 只解析中文。规则预检对照改前原理图、PCB 和两侧 BOM，并绑定快照和约束哈希。操作员在本机终端核对具体输出副本后手工输入一次性确认码。

本轮已有真实人工确认后的写回证据。下面的步骤用于独立生成新试件并复跑。

## 开始前

在新目录解压第 8 轮源码快照。使用 Windows x64、Python 3.11 或以上，以及经准备程序校验的嘉立创原厂离线安装包 4.1.126.e878aa07、innoextract 1.9 ZIP、llama.cpp b12977 Windows CPU ZIP、Qwen2.5-0.5B-Instruct Q4_K_M GGUF。本机依赖的版本与第 7 轮相同。

~~~powershell
$eda = '嘉立创原厂安装包路径'
$unpacker = 'innoextract ZIP 路径'
$llama = 'llama.cpp Windows CPU ZIP 路径'
$model = 'Qwen GGUF 路径'
python -X utf8 -B ./scripts/prepare_demo_runtime.py --eda $eda --inno $unpacker --llama $llama --model $model
python -X utf8 -B -m unittest discover -s change-guard/tests -p 'test_*.py'
python -X utf8 -B ./change-guard/tests/create_round8_fixture.py
$preflightOutput = python -X utf8 -B ./change-guard/tests/verify_round8_demo.py
$preflightExit = $LASTEXITCODE
$preflightOutput
if ($preflightExit -ne 0) { throw '确认前实测未通过。' }
$preflightPath = ($preflightOutput | Where-Object { $_ -like 'Acceptance: *' } | Select-Object -Last 1) -replace '^Acceptance: ', ''
$preflight = Get-Content -LiteralPath $preflightPath -Raw -Encoding utf8 | ConvertFrom-Json
~~~

原生生成器把自有设计导入为 EPRJ3，再用独立工作拷贝关闭重开，验证两类 DRC 和 R7 的四处 10k。预检实跑会递交中文请求，验证真实模型输入与回包。它还验证歧义指令、模型已解析但越权的 R2 指令、非交互确认拒绝及候选副本变动。拒绝对照的副本只用于测试。

## 现场人工确认

需要批准的内容仅为此自有 P1 / PCB1 试件的 R7 10k → 20k。准备命令为这次操作创建一个唯一的输出副本，并当场显示项目相对路径、变更、快照和计划 SHA。目录位于 fixture/.change-guard-controlled/<提案 ID>/output。核对后，由操作员在同一交互终端手动继续。

~~~powershell
python -X utf8 -B ./change-guard/change.py prepare --baseline $preflight.baseline --constraints $preflight.constraint --plan $preflight.plan
python -X utf8 -B ./change-guard/change.py apply '<刚才显示的提案 ID>'
python -X utf8 -B ./change-guard/tests/verify_round8_demo.py --applied '<同一个提案 ID>'
~~~

确认码有效期为 10 分钟。屏幕录制应在出现确认码前暂停或遮挡该区域。切勿将确认码保存到日志、截图或聊天。当准备命令的路径、位号、前后值或 SHA 不符时，停止并重新预览。通过的写回应在保存后关闭重开，读回原理图、PCB 与两侧 BOM，核对原生 DRC、ECO、原件和备份。最后一个命令会独立复核上述证据。

可选现场负例应另开测试提案。已成功的提案重新运行 apply，在看到同一 ID 及目标后，由操作员现场输入，预期 ALREADY_USED。另可在新提案的 output 下添加一个普通文本标记，然后由操作员现场尝试确认，预期 TARGET_CHANGED。两个负例均须以产品返回和哈希作为结果。确认前实跑中的目标漂移只是绑定检查，合成回归还覆盖过期、篡改与已使用确认。展示时标明证据来源。

## 录屏分镜

| 时间 | 画面与讲解 |
| --- | --- |
| 0–20 秒 | 展示自有单页试件和固定中文请求。显示模型的位号及前后值，以及规则绑定的源哈希。 |
| 20–45 秒 | 展示 R7 四处改前值、冻结网络、BOM 约束和具体输出副本。暂停录屏，完成现场手工确认。 |
| 45–80 秒 | 等待原生保存、关闭重开和 ECO 结束。可用已实际完成的报告快进，说明原生处理的实测耗时。展示四处改后值、两类原生检查和越界列表。 |
| 80–110 秒 | 展示真实拒绝对照及工作副本完整性。实际确认没有执行时，展示等待人工确认与拒绝证据，停在确认前。 |

下列 PowerShell 片段只展示已核验的确认前结果，不显示任何确认码。只有独立复核报告是 applied_verified 时，才在录屏展示实际写回结果。

~~~powershell
$preflight.model.change | Format-List
$preflight.preview.valueCheck.observedBefore | Format-List
$preflight.preview.protections | Select-Object type, net, status | Format-Table
$preflight.controls.noninteractive | Select-Object code, targetUnchanged
$preflight.controls.targetDrift | Select-Object code, status
$preflight.ambiguous | Select-Object status, modelAttempted
$preflight.outsidePolicy | Select-Object status, modelReturned
$preflight | Select-Object status, approvedWrite, sourceUnchanged
~~~
