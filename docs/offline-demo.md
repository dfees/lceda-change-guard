# 离线只读演示

在仓库根目录用 Windows PowerShell 执行。需要 Python 3.11 或以上。第一条命令无需 EDA、Qwen 或 Tcl/Tk。

```powershell
python -X utf8 -B ./scripts/show_demo_evidence.py --case T2
```

默认显示 R8 公开说明中的历史对照。它未读取本机取证。T2 的展示重点是原生 DRC 通过时，Change Guard 仍能定位 C12 误改和保护端点合网。

有本机自有原生矩阵时，用终端生成的 `matrix-…` 编号显示该次保存证据的有限字段。编号以下仅为占位符。

```powershell
$matrix = '填入本机生成的 matrix-XXXXXXXX 编号'
python -X utf8 -B ./scripts/show_demo_evidence.py --case T2 --matrix $matrix
python -X utf8 -B ./scripts/show_demo_evidence.py --case T2 --matrix $matrix --json
```

命令只读取标准 Round 5 `acceptance.json`，报告其 SHA-256、改前改后 DRC 与该对照的固定命中项。矩阵校验不完整时退出 2，结果为未验证。新命令始终只输出到终端，未重新运行 EDA 或模型，未写入工程。

需要自行生成取证时，按[自有工程原生复跑](../change-guard/docs/round5-reproduce.md)准备本机的固定版本 EDA 和解包工具，再运行以下命令。生成环节会使用新建的自有试件与隔离副本。它与上面的纯只读展示分别执行。

```powershell
python -X utf8 -B ./change-guard/tests/verify_round5.py --case T2
```

正式发布只保留源码和说明。各方用有权使用的本机依赖，独立生成试件和证据。运行包、生成报告、工程、审批记录、原始日志和模型不随公开差异提交。独立外部盲验和现场真人写回不属于此演示。
