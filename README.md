# 不改坏 · Change Guard

嘉立创 EDA 改版验收工具，把“只改指定器件，其余保持不变”写成可核对的约束。当前发布第三轮源码，不含私人工程、原始日志或模型权重。

从仓库根目录在 PowerShell 复跑：

```powershell
New-Item -ItemType Directory -Force -Path fixture | Out-Null
python -X utf8 -B .\change-guard\dry_run.py --snapshot .\change-guard\examples\baseline-synthetic.json --constraints .\change-guard\examples\constraints.json --plan .\change-guard\examples\plan.json
python -X utf8 -B -m unittest discover -s change-guard/tests -v
```

预检用合成数据，单测只需空的 fixture 目录。真实改版需要另行准备嘉立创 EDA、登记过的独立试件与本地模型。第三轮验证了 T1 改值及失败回滚，不代表已验证实际 PCB 铜连通或 T2/T3 静默案例。

[开发记录](CHANGELOG.md) · [源码与本地操作说明](change-guard/README.md)
