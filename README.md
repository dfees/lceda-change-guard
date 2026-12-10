# 不改坏 · Change Guard

嘉立创 EDA 改版验收工具，把“只改指定器件，其余保持不变”写成可核对的约束。第 5 轮发布自有试件生成器与真实 .eprj3 验收矩阵。

在 Windows PowerShell 从仓库根目录运行合成预检与单测。需要 Python 3.11 或以上。

```powershell
New-Item -ItemType Directory -Force -Path fixture | Out-Null
python -X utf8 -B ./change-guard/dry_run.py --snapshot ./change-guard/examples/baseline-synthetic.json --constraints ./change-guard/examples/constraints.json --plan ./change-guard/examples/plan.json
python -X utf8 -B -m unittest discover -s change-guard/tests -p 'test_*.py'
```

真实矩阵使用本机已准备的嘉立创原厂离线安装包 4.1.126.e878aa07 与 innoextract 1.9 发布者 ZIP。准备程序核对两份依赖 SHA-256。将变量设为对应依赖的本机路径。

```powershell
$eda = '嘉立创原厂安装包路径'
$unpacker = 'innoextract 发布者 ZIP 路径'
python -X utf8 -B ./scripts/prepare_demo_runtime.py --eda-only --eda $eda --inno $unpacker
python -X utf8 -B ./change-guard/tests/verify_round5.py
python -X utf8 -B ./change-guard/tests/verify_round5_extensions.py
```

试件生成器使用自有线路、符号与焊盘定义，在本机离线导入生成工程。T1 验证获准改值。T2、T3 分别验证合网和跨页分裂。另有原生间距告警、封装与商城字段、覆铜边界对照。覆铜后实际导通、盲孔和禁改区坐标仍未验证。公开源码包只提供生成器、设计声明和复跑说明。

[试件与逐例复跑](change-guard/docs/round5-reproduce.md) · [开发记录](CHANGELOG.md) · [源码与本地操作说明](change-guard/README.md)

#嘉立创EDA AI生态热身赛
