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

## 53d6666 送审复核

[送审补丁](review-53d6666.patch)与第二版的生产代码相同。混合审批测试放宽普通拒绝的措辞断言，以便在原版上精确失败于 B 未报告未知。仅应用测试改动后运行 `-k 'reject_replayed or replayed_mixed'`，原版 5 失败、1 通过，候选版 6 通过。原版运行 `p1.py "$DF" not-executed` 获得[8 条对照](before-53d6666.jsonl)。候选版沿用前一节的 155 项审批测试，调整后重跑新增 6 项和 make lint。

[并发脚本](overlap.py)在同一个 Gateway 中暂停首个请求的 finish，提交同 ID 的第二份响应。[六条记录](overlap-53d6666.jsonl)中第二次都是 409，只有首次进入 finish。仅限单实例，不能证明跨 Worker 原子性。将脚本复制至仓库外，PROBE 指向复制后的文件，在已应用送审补丁的 backend 目录分别启动进程，模式不能在进程内切换。

```bash
for mode in full delta; do
  PYTHONPATH="$PWD/packages/harness:$PWD/packages/extension-api:$PWD:$PWD/tests" .venv/bin/python "$PROBE" "$mode"
done
```

## PR 9822 验证

2026-12-26 · [Issue #9821](https://github.com/bytedance/deer-flow/issues/9821) · [PR #9822](https://github.com/bytedance/deer-flow/pull/9822) · [提交 bb1187a](https://github.com/huwuhu6/deer-flow/commit/bb1187a492a7bf95824794ef8163e35f0bb0e080)。复测直接检出该提交，不再叠加候选补丁。沿用[双工具命令](../approval-controls/README.md#p1-与-p7-双工具复测)中启动 Python 的三条命令，基线与依赖同 53d6666。对照原版只移入该提交的测试文件，运行 -k 'reject_replayed or replayed_mixed'，普通拒绝通过，其余 5 项失败。正式版审批两套共 155 通过，1 条 Starlette 弃用警告。make lint 与 git diff --check 通过。[单工具 8 组](after-bb1187a.jsonl)和[双工具 8 组](../approval-controls/mixed-bb1187a.jsonl)通过。单实例重叠提交是送审版验证，未在正式版重跑。

## P2 原版审批与事件对照

2026-12-26，干净的 [53d6666](https://github.com/bytedance/deer-flow/commit/53d66663edba77954d1c006e9d9a656911928335)，Linux、Python 3.12.16，依赖按该提交的 backend/uv.lock 和[环境说明](../../../../workspace/environment.md)安装。复制本目录到仓库外，DF 为独立检出绝对路径。两条命令均使用模型替身、真实 Gateway TestClient、本地文件和 SQLite，run_events 设为 db。

```bash
set -eu
test "$(git -C "$DF" rev-parse HEAD)" = 53d66663edba77954d1c006e9d9a656911928335
test -z "$(git -C "$DF" status --porcelain)"
py="$DF/backend/.venv/bin/python"
"$py" audit.py "$DF" not-executed
"$py" journal_probe.py "$DF" not-executed
```

[原版快照](db-53d6666.jsonl)沿用上面的 audit.py，6 组通过。Full 和 Delta 各自的结果如下。事件列只看 middleware:tool_approval，各次采样按进程退出顺序排列。

| 场景 | 审批行 decision | 审批事件 | 文件 |
|---|---|---|---|
| normal 首次拒绝 | reject | reject | 无 |
| before 写前退出、重启拒绝 | approve → reject | 空 → reject | 无 |
| after-repeat 写后退出、拒绝后再退出、再次拒绝 | approve → reject → reject | 空 → 空 → reject | ok |

[缓冲探针](journal_probe.py)在临时副本的 record_decision 返回后检查所属事件循环、缓冲内的动作和 request_id。default 保留原行为，flush 仅在批准后、进入工具前等待 journal.flush()。两组都在写入并 fsync 后退出 72，随后重启拒绝并追问。每次退出后核对唯一 audit 行为同一请求、状态 consumed，并检查所有审批事件的请求 ID。每组工具只进入一次，文件均为 ok。

[4 组结果](journal-53d6666.jsonl)中 trace 的 2/20 为缓冲总条数与阈值。snapshots 每项为 [审批行决定, 已持久化的审批事件列表]。若批准只丢在未刷盘窗口，主动刷盘应保留批准事件，同时不改变审批行覆盖。Full、Delta 均符合预期。

| 处理 | 写后退出 | 重启拒绝并正常结束 |
|---|---|---|
| default | approve，事件空 | reject，事件仅 reject |
| flush | approve，事件有 approve | reject，事件有 approve、reject |

只测单 Gateway 进程退出。探针读取私有字段，依赖上述版本。主动刷盘用于定位时序，未测刷盘失败、并发和性能。
