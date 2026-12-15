# 整段任务规划

在已配置离线 Qwen 的项目根目录执行

~~~powershell
python -X utf8 -B scripts/plan_review.py --text "把R7从10k改为12k，R2不要动，检查铜层连通"
~~~

单次推理接收整段请求。模型按顺序生成原句、任务类型和参数。程序用标点与有限连接词分段，约束本地输出结构与可引用词，再逐项独立核对位号、单位、新旧值、板名、顺序及覆盖率。支持 1 至 8 条、最多 500 字。多板改值和保护要求加“完整板名::”前缀。额外检查为工程级，可写“检查原理图DRC”“检查PCB变化”“检查铜层连通”“分析改版影响”。

draft 表示可复核的草案。clarify 表示需要补充，not_verified 表示无法验证。退出码 0 仅表示形成草案，2 表示未形成。该命令不读取工程，不执行任务或签发修改许可。仅支持明确表达的需求，不能推断任意电路优化目标。

## 只读调度

桌面从“验收工作台 → 智能规划”进入。先完成双工程取证，铜层任务需在取证时勾选附带 PCB。窗口只处理当前已绑定的本地记录，修改需求会清除先前计划。下列命令中三个变量分别为本机记录号、改前和改后完整工程文件。

~~~powershell
python -X utf8 -B scripts/agent_review.py --text "把R7从10k改为12k，R2不要动，检查铜层连通" --run $run --before $before --after $after
python -X utf8 -B scripts/agent_review.py --case board --packet return.json --run $run --before $before --after $after
~~~

按计划调度清单、PCB 变化、双层几何、原理图 DRC 记录和条件影响分析。清单规则统一复核清单外变动。改前数值、取证身份或计划不符时停止。状态 completed 仅表示选定任务完成，review 表示有差异或需复核，not_verified 表示证据不足或输入不合规。对应退出码 0、1、2。省略整组三个工程参数时只预览，退出 0 不表示完成验收。本入口不会启动 EDA 或重跑 DRC，也不会修改设计、变更原单项许可或生成写入批准。

## 模型接入

本地入口使用固定 Qwen。可用受信任的 Python Provider 通过 planner.plan(text, provider) 和 pipeline.evaluate 连接其他模型。跨机客户端仅需复制 src/eda_pair/relay.py 和 [操作卡](model-transfer.md)。回传记录仅含固定题目的受限结构结果及元数据，不能证明真实厂商身份。只有本地和模拟测试不能记作外部模型实测。

若用户明确选择在已授权的主机上直接在线测试，可以运行下列命令。平台可能收取费用。先将 MODEL_ID 替换为实际模型 ID。只会发送所选内置题，不接受自定义工程请求。用 --run、--before、--after 可在本机继续只读调度。

~~~powershell
python -X utf8 -B scripts/agent_review.py --external agy --model MODEL_ID --case board
python -X utf8 -B scripts/agent_review.py --external deepseek --model MODEL_ID --case value
~~~

Google 路线使用官方 Antigravity CLI 以及本机已有授权。DeepSeek 路线只在交互终端不回显地读取一次密钥，固定 HTTPS 官方地址，不保存到配置。未选在线入口时不会调用外部模型。模型回包不可信，禁止作为程序执行。
