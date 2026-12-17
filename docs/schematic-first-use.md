# 双工程原理图比较 · 首次使用卡

**用途**　在 Windows 上核对同一设计两个版本是否只改了获准的一项器件值。只读比较不会修改选中的工程。请在仓库根目录打开 PowerShell。

### 1　检查环境

使用 Windows Python 3.11 或以上，桌面需要配套 Tk。若已在当前仓库准备好离线 EDA，可直接运行后两行。复用其他可信、已运行过原生测试的离线环境时，先运行第一行，输入包含 `.local` 和 `fixture` 的项目根目录。

~~~powershell
$env:CG_PROJECT_ROOT = (Resolve-Path -LiteralPath (Read-Host '已有离线环境根目录')).Path
python -X utf8 -B scripts/open_schematic.py --check
python -X utf8 -B scripts/open_schematic.py
~~~

看到“窗口初始化成功”后再启动桌面。依赖检查不会运行工程审查。

### 桌面快捷方式（可选）

在带 Tk 的 Windows Python 环境中，可用同目录下的 `pythonw.exe` 打开 [open_schematic.pyw](../scripts/open_schematic.pyw)。右击该文件，选择「发送到 → 桌面快捷方式」，确认 .pyw 已关联到正确的 Python。只在 PowerShell 里配置的环境变量不会随快捷方式生效，复用外部环境时需给本机启动器单独配置。启动不成功时先执行上面的环境检查。

- 打开 PCB 读取开关后，可在比较结束后进入「PCB 对照 → 铜层与禁改区」，直接选择顶层或底层。切换层会清除上一次区域结论。
- 在差异表中选行，或用深色对照栏的左右按钮逐条查看。长值会省略中段，完整证据以本地报告为准。「智能规划」打开输入页，仍需主动规划和执行。
- 配置了本机样例的版本可点「回放」重新核对历史记录。回放不启动 EDA，返回时保留输入、清除旧结论。仓库不附带工程或取证文件，默认只显示工程比较。

### 2　选文件，核对许可，开始比较

1. 点击「改前工程」旁的「选择工程…」，进入旧版的**完整工程目录**，选择其中的 `.eprj3`，点击「打开」。再从「改后工程」选择另一个独立目录里的新版文件。保留所有原有图页及配套文件。两个版本可以同名，务必核对目录。不要选择压缩包、单张图纸或同一文件。
2. 多板同位号时先填板名。需要焊盘网名对照可勾选附带读取同板 PCB。输入位号、旧值和新值，例如 `R7`、`10k`、`12k`。确认预览只允许这项变化，再点「开始只读比较」。等待两个隔离副本采集完毕。
3. 文件框中按 Esc 取消，原输入和结果应保留。改选不同路径或编辑任一输入后，原结果立即清空。改动后需重新比较。
4. 先看「原理图变更许可」和越界行，再看「本次原理图 DRC」。即使改前、改后 DRC 都通过，多改了器件仍会拦截。「未验证」表示证据不足或尚未运行。记录在本机 `evidence/<记录号>/`，请勿上传。

5. 双击差异可以定位原图。点击“电路复核”查看[排查顺序](module-risk.md)，按需进入网络追踪或生成报告。报告含本地工程内容，请勿上传。

### 3　启动不成功时

- **找不到 python**　用 `py -3 --version` 确认版本，再把命令中的 `python` 换为 `py -3`，或使用已安装的解释器完整路径。
- **缺 EDA**　核对根目录和离线环境是否已初始化。首次准备请按 [完整操作说明](schematic-pair.md) 在干净目录使用原厂 4.1.126 安装包和 innoextract 1.9 执行 `prepare_demo_runtime.py --eda-only`。如果使用当前仓库的环境，请在未设置上述变量的新 PowerShell 中检查。不要结束别人的会话。
- **缺 Tk**　使用自带 Tk 的 Python，或在当前 PowerShell 设置与解释器匹配的 Tcl/Tk 脚本位置。例如已有配套脚本时运行下列两行，再执行 `--check`。只有 Tk 不可用时，仍可用 `python -X utf8 -B scripts/compare_schematic.py --help` 查看无界面比较命令。

~~~powershell
$env:TCL_LIBRARY = (Resolve-Path "$env:CG_PROJECT_ROOT\.local\stage5-ui\tcl8.6").Path
$env:TK_LIBRARY  = (Resolve-Path "$env:CG_PROJECT_ROOT\.local\stage5-ui\tk8.6").Path
~~~

**范围**　许可只覆盖原理图及其 BOM。可选 PCB 对照不等于验证物理导通或整板。自有演示工程属于已知答案，外部盲验还需要独立来源、明确授权的匿名版本对和分开保管的真值。
