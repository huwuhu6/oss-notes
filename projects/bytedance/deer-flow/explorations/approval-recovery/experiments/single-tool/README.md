# DeerFlow 审批后崩溃复现

Linux，Python 3.12，DeerFlow 64c63b17dd4e060f3cb8dbc69d5476f9439329d1。请使用该版本的独立源码目录。依赖清单来自实验虚拟环境。无需模型密钥。

在解压目录执行

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
bash run.sh /path/to/deer-flow
```

使用上游 test_hitl_approval_api 的模型替身、真实 Gateway TestClient、本地文件工具与 SQLite。首次模型请求只产生一个追加写调用。批准后在真实写入前退出 71，或在写入并 fsync 后、结果返回框架前退出 72。第二个进程复用同一临时目录，直接拒绝旧审批，再提交新消息。恢复后的模型替身不发起工具调用。delta 模式在首次创建配置时设置，重启沿用同一配置。

results.txt 为实测摘要。脚本成功表示复现当前行为。写前对照无文件，写后两组文件都等于 ok，但三组同一调用的工具消息均声称未执行。修复后应调整脚本中的消息断言。脚本退出时清理临时数据库、测试会话与原始日志。仅测试进程崩溃，不模拟整机断电，也不推断真实模型会如何重试。

## P1 与 P2：复测 50aa5d2

2026-12-26。使用 [50aa5d2](https://github.com/bytedance/deer-flow/commit/50aa5d2b91004af5021894b69558e3394dd8a222) 的独立干净检出和[后端环境](../../../../workspace/environment.md)。上面的 requirements.txt 对应旧版。此次 Python 3.12.16、langgraph 1.2.14、langgraph-checkpoint 4.3.0、langchain 1.3.14、langchain-core 1.4.9、SQLAlchemy 2.0.49、pytest 9.0.3。

复制本目录到仓库外运行。以下命令会在独立检出上应用[实验补丁](candidate-50aa5d2.patch)，仅供复核，已有补丁的工作区不要重复应用。先设 DF 为该检出的绝对路径。

```bash
set -eu
test "$(git -C "$DF" rev-parse HEAD)" = 50aa5d2b91004af5021894b69558e3394dd8a222
test -z "$(git -C "$DF" status --porcelain)"
py="$DF/backend/.venv/bin/python"
unset P1_DB
"$py" p1.py "$DF" not-executed
git -C "$DF" apply --check "$PWD/candidate-50aa5d2.patch"
git -C "$DF" apply "$PWD/candidate-50aa5d2.patch"
"$py" p1.py "$DF" unknown
"$py" audit.py "$DF" unknown
(cd "$DF/backend" && "$py" -m pytest tests/test_tool_approval.py tests/test_hitl_approval_api.py -q)
```

| 证据 | 参数与读法 | 观测 |
|---|---|---|
| [原版](before-50aa5d2.jsonl) / [候选](after-50aa5d2.jsonl) | [p1.py](p1.py) 每版 Full、Delta 各 4 组。normal 直接拒绝，before/after 继承上面的退出点，after-repeat 在拒绝记录返回后、生成拒绝消息前再退出 73 | normal 始终未执行。其余组模型两次看到的未执行都变为未知。after 两类文件均为 ok，工具进入一次 |
| [候选版数据库快照](db-50aa5d2.jsonl) | [audit.py](audit.py) 将 run_events 改为 db。每次进程退出后按顺序采样，approval 为决定与历史授权标记，events 只筛 middleware:tool_approval，event_count 是全部事件数 | 6 组通过。after-repeat 的标记从 null 变为 1 后保持，事件最终只见 reject。未打补丁的对照命令为 `"$py" audit.py "$DF" not-executed`，待跑 |

[check.py](check.py) 观察模拟模型输入中的工具消息，崩溃组分别记录恢复轮和普通追问。恢复模型固定只读，不能推断真实模型重试概率。脚本内的 decision 轨迹来自测试探针，与数据库审计事件分开读。每组临时数据自动清理。

仅将补丁中的 tests/test_tool_approval.py 改动放回原版，运行 `-k reject_replayed`，approve、edit、approve_thread 三组在未知消息断言处失败，reject 通过。完整补丁下四组通过。两份审批测试合计 153 通过，含这四组，另有一条 Starlette 弃用警告。图测试恢复中断快照，独立进程实验验证真实退出窗口。

## 53d6666 第二版候选

[实验补丁](candidate-53d6666.patch) · [单工具结果](after-53d6666.jsonl) · [命令、双工具注入点和逐组结果](../approval-controls/README.md#p1-与-p7-双工具复测)。单工具 8 组模型分类、进入次数、最终文件与第一版一致。审批服务异常时保留当前拒绝和禁止未经授权重试的行为，说明无法确认更早的执行。图级测试在 approve_thread 执行后撤销授权，再重放相同暂停。第一版在 unknown 断言失败，第二版校验 revoked 状态不变且没有新增调用。仅用图快照模拟该撤销场景。

两份审批测试最终 155 项通过，1 条 Starlette 弃用警告。Ruff check、format --check 与 git diff --check 通过。
