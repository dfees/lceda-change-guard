# 不改坏 · Change Guard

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
