# 不改坏 · Change Guard

## 双工程只读比较与电路复核

在 Windows 本地选择同一设计的两个完整 .eprj3 版本，填写单条许可，查看器件、原理图 BOM 和网表差异。原理图 DRC 与许可结论分别展示。可选读取同板 PCB 器件及焊盘网名供定位。此入口没有写回操作，不评定整板或铜线导通。

已有离线环境可运行 `python -X utf8 -B scripts/open_schematic.py`。首次准备见[双工程操作卡](docs/schematic-pair.md)。

1. 选择改前、改后的完整工程和许可改值。多板同位号请指定板名。
2. 查看许可结论，双击差异[定位原理图或复用历史取证](docs/schematic-replay.md)。
3. 打开“电路复核”，按[模块与排查顺序](docs/module-risk.md)查看依据，沿[网络路径](docs/network-trace.md)逐脚核对，或生成[本地图文报告](docs/circuit-review.md)。

功能模块来自规则推断，排查优先级不代表实际故障。原始数据、取证记录和生成的报告仅留本机。

## 第 8 轮 · 人工确认后的自有试件写回

操作者已为自有 EPRJ3 输出副本确认 R7 10 kΩ → 20 kΩ。嘉立创原生同步后保存并关闭重开，原理图、PCB 和两侧 BOM 的 R7 均读到 20 kΩ。R2 保持 22 kΩ，冻结网络和 BOM 保护核对一致。改前后两类原生 DRC 均通过，ECO 只记录四项预期变化。

现场复跑使用本机依赖、专用 20 kΩ 约束和新生成的测试副本。生成提案后，需要操作员当场确认具体输出副本及新旧值，再在本机交互终端手动输入一次性码。

[20 kΩ 复跑与分镜](change-guard/docs/round8-controlled-demo.md) · [录屏验收清单](ROUND8-RECORDING.md)

第 7 轮加入本地 Qwen 中文改值计划到真实 .eprj3 只读审查。这个版本已包含第 6 轮的 EDA 起跑、原生矩阵入口和全部五个中文验收用例。直接使用本轮仓库即可。

真实中文验收使用 Windows Python 3.11 及以上版本，并在干净目录准备本机嘉立创原厂离线安装包、innoextract ZIP、llama.cpp Windows CPU ZIP 和 Qwen GGUF。将四个变量设为对应的本机依赖。第二条命令打印的原生验收路径用于第三条命令。

```powershell
$eda = '嘉立创原厂安装包路径'
$unpacker = 'innoextract 发布者 ZIP 路径'
$llama = 'llama.cpp Windows CPU 发布者 ZIP 路径'
$model = 'Qwen GGUF 路径'
python -X utf8 -B ./scripts/prepare_demo_runtime.py --eda $eda --inno $unpacker --llama $llama --model $model
$nativeOutput = python -X utf8 -B ./scripts/run_change_guard_offline.py --case T1 --case T2 --case T3
$nativeExit = $LASTEXITCODE
$nativeOutput
if ($nativeExit -ne 0) { throw '原生矩阵未完整通过。' }
$nativeReport = ($nativeOutput | Where-Object { $_ -like 'Acceptance: *' } | Select-Object -Last 1) -replace '^Acceptance: ', ''
python -X utf8 -B ./change-guard/tests/verify_round7.py --matrix $nativeReport
```

Qwen 负责解析一条含位号和前后值的中文请求。审查器核对哈希并独立评估冻结网络和 BOM。T1 放行，T2 与 T3 在原生 DRC 前后通过时定位越界。歧义指令要求澄清，完整但越权的指令被白名单拒绝。真实工程写回仍需绑定到具体副本的一次性手工确认。

[本地 Qwen 复跑与五用例](change-guard/docs/round7-offline-qwen.md)

## 纯原生离线矩阵

用自有双层两页电路生成真实 .eprj3，复跑改版 ECO 验收。原生 DRC 检查当前工程，ECO 另外对照用户批准值、原理图端点、PCB 铜几何和两侧 BOM。测试生成器在独立副本中构造越界样例。

## Windows 起跑

1. 将交付 ZIP 解压到有写权限的新目录。预留约 2 GB 本机空间。使用 Windows x64 和 Python 3.11 或以上。
2. 准备自有的嘉立创原厂离线安装包 **4.1.126.e878aa07** 和 **innoextract 1.9** 发布者 ZIP。准备程序核对下列 SHA-256。安装包和解包工具由各自发布者提供。
3. 在解包根目录打开 PowerShell，填入两个本机文件的路径，再运行命令。

| 本机依赖 | SHA-256 |
| --- | --- |
| 嘉立创原厂安装包 | 37d7aaf239cdb4397309c20d21aeaa0d5e214973b941aa384fc35fc5883fce36 |
| innoextract 发布者 ZIP | 6989342c9b026a00a72a38f23b62a8e6a22cc5de69805cf47d68ac2fec993065 |

~~~powershell
$eda = '嘉立创安装包的本机路径'
$unpacker = 'innoextract 发布者 ZIP 的本机路径'
python -X utf8 -B .\scripts\run_change_guard_offline.py --eda $eda --inno $unpacker
~~~

程序在本目录建立 .local 离线运行时、fixture 测试副本及 evidence 证据目录。全量先跑 30 项 Change Guard 回归，再生成并验收四例，原生矩阵通常需要约 12 分钟。终端打印本次 acceptance.json 的相对路径。已有运行时的目录直接运行下面的复跑命令。

~~~powershell
python -X utf8 -B .\scripts\run_change_guard_offline.py
~~~

追加 --case T2 --case T3 可只复跑指定用例。若安装 SHA 不符，换成对应版本的本机发布包。若初次运行中断并留下不完整运行时，用新解包目录重跑。若报告为 not_verified，打开对应矩阵的 errors、原始 DRC 与关闭会话记录确认具体环节。

## 离线只读演示

没有本机运行时也可先查看历史对照。有自有矩阵时可提取固定字段。[操作与证据口径](docs/offline-demo.md)

## 验收矩阵

| 用例 | 允许条件 | 预期证据 |
| --- | --- | --- |
| T1 | R7 10k → 12k，其余保持 | 两侧元件及 BOM 一致、原生 DRC 通过、ECO 放行 |
| T2 | 相同的 R7 许可，跨页端点成员保持 | 原生 DRC 通过，ECO 定位 C12 100nF → 220nF 及四对新增连通 |
| T3 | 跨页端点成员保持 | 原生 DRC 通过，ECO 分别定位四对逻辑与铜几何断连 |
| T2-short | 相同的 R7 许可及端点保持 | 原生 PCB DRC 报 Safe Spacing，ECO 另行定位误值及几何合并 |

矩阵使用真实原生 EDA 和确定性 ECO，不需要模型。既有 Qwen 验收独立记录。复杂铜形状、覆铜后实际导通、盲孔和禁改区坐标仍未验。候选内含白名单源码、自有生成器、复跑说明与演示脚本。52 项既有回归属于内部项目测试，部分依赖已有的本地验收快照。

[演示脚本](docs/demo-script.md) · [试件来源与详细复跑口径](change-guard/docs/round5-reproduce.md) · [源码来源](SOURCE-ORIGIN.json)

[开发记录](CHANGELOG.md) · [源码与本地操作说明](change-guard/README.md)

#嘉立创EDA AI生态热身赛
