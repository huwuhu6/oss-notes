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

[822736d](https://github.com/huwuhu6/deer-flow/commit/822736d4cdbf5cf0924c1a5be7d1066066ce2dd6) 用名为 task 的测试工具记录调用，分别走首次拒绝和批准执行一次、恢复中断快照后拒绝两条路径。用 1800 字符反馈触发截断，检查 DurableContextMiddleware 捕获的记录和最终渲染文本。将本版 tests/test_tool_approval.py 放到 bb1187a，运行 pytest tests/test_tool_approval.py -k task_denial，两例均失败。修复后两例通过，调用次数分别为 0、1。审批、委派、持久上下文及子任务状态共 291 项通过，含普通取消对照。make lint 与 git diff --check 通过。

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

## P2 恢复输入与历史

2026-12-26 · [原版 48d4b7e](https://github.com/bytedance/deer-flow/tree/48d4b7eaa8ffa85875fedf03dabb4c23038b2984) · Linux、Python 3.12.16、LangGraph 1.2.14、checkpoint 4.3.0、checkpoint-sqlite 3.1.2、SQLAlchemy 2.0.49。使用[锁定环境](../../../../workspace/environment.md)，复制本目录到仓库外，DF 指向独立源码。模型替身、真实 Gateway TestClient、SQLite、db 事件和本地文件。各组使用独立临时目录，无外部模型调用。

```bash
set -eu
test "$(git -C "$DF" rev-parse HEAD)" = 48d4b7eaa8ffa85875fedf03dabb4c23038b2984
test -z "$(git -C "$DF" status --porcelain)"
py="$DF/backend/.venv/bin/python"
unset P2_CASES
"$py" recovery_probe.py "$DF" not-executed
"$py" resume_control.py
(cd "$DF/backend" && "$py" -m pytest -q \
 tests/test_hitl_approval_api.py::test_live_child_approval_endpoint_fences_owner_run_and_answer \
 tests/test_tool_approval.py::test_parallel_approval_uses_each_interrupt_identity_without_replaying_sibling \
 tests/test_tool_approval.py::test_auto_approved_parallel_sibling_is_not_reexecuted_on_human_resume \
 tests/test_tool_approval.py::test_exact_thread_grant_is_reused_then_revoked \
 tests/test_thread_run_idempotency.py::test_resume_idempotency_fingerprint_is_typed_and_order_independent)
```

[恢复探针](recovery_probe.py)复用 audit.py 的参数和环境，在临时 check.py 中追加观测。not-executed 是导入参数，此处不验模型文案。按 [JSONL](recovery-48d4b7e.jsonl) 的 case 取证，可设 `P2_CASES="full-edit delta-edit"` 单跑。预期若审批答复在工具执行前已写入 writes，退出 72 后应能按相同 request_id 找到 option_id。正常完成组校验探针能识别已保存答复。

| case 后缀 | 注入与恢复 | 审批行变化 | 解码出的 __resume__ |
|---|---|---|---|
| approve-plain | 正常批准 | approve | approve |
| approve-complete | 正常结束后同一幂等键重发，返回同一 run_id | approve，只记录一次 | approve |
| approve | 追加 ok 并 fsync 后退出 72，重启拒绝 | approve → reject | 空 → reject |
| approve-repeat | 同上，第一次拒绝保存后再退出 73，再次提交拒绝 | approve → reject → reject | 空 → 空 → reject |
| edit | 将 ok 改为 edited，写后退出 72，重启拒绝 | edit → reject，参数始终为 edited | 空 → reject |
| approve_thread | 写后退出 72，重启先撤销授权再拒绝 | consumed/approve_thread → revoked/approve_thread | 空 → reject |

Full、Delta 各 6 组。每组只进入工具一次，文件仅含对应的 ok 或 edited。崩溃组重启后先查接口，再提交拒绝，成功后追问。SQL 在每次子进程退出后采样。

- states 中 row 为状态、决定和固定测试参数。events 只看 middleware:tool_approval。cp、writes、runs、completed 分别查快照及元数据、写入、Run 的四个 JSON 字段、完成快照。两列依次表示含请求 ID、同时含 ID 和 option_id 的字段所在表或通道。仅匹配未压缩明文字节，另对 __resume__ 用 ormsgpack 解码并核对同一对象的 ID 和选择。keyed 为含 resume 身份摘要的 Run 数量。
- api 中 pre_* 为各次重启后提交前，revoked 为撤销后，post_reject 为拒绝完成后，final 为结束时。thread、runs、approvals、history 分别查线程、运行列表、审批列表、线程历史，记录是否见 ID 和同一对象的 option_id。历史不足一页。granted 单查授权列表。events 汇总各 Run 的审批事件。不能推断未查接口、其他存储或真实模型行为。
- trace 的 sent 表示测试发起的答复，record 表示进入记录方法，decision 表示调用返回。撤销组的 reject 有 record 无 decision。两次 reject 分别来自两次请求。上游五个测试入口共 6 例通过，一条 Starlette 弃用警告。

[独立重放对照](resume_control.py)在同一 LangGraph Task 中依次中断 A、B。只给 B 提交 reject 时，节点从头执行，A 再返回一次先前的 approve。[输出](replay-48d4b7e.json)只证明框架能重放，未在上述 DeerFlow 单工具请求中观察到这种自动重复。

## P2 授权类型与 Run 归属

2026-12-27 · [PR #9822 的 75d84ee](https://github.com/bytedance/deer-flow/pull/9822/commits/75d84ee2dc9eb65016a12196f8460b7cef4f7ef2)，基于 288f311，审批代码与 822736d 相同。沿用上节 Linux、Python 3.12.16 与相同 uv.lock 的独立环境，复制本目录到仓库外。以下 DF 指向 PR 的干净检出。

```bash
set -eu
test "$(git -C "$DF" rev-parse HEAD)" = 75d84ee2dc9eb65016a12196f8460b7cef4f7ef2
test -z "$(git -C "$DF" status --porcelain)"
"$DF/backend/.venv/bin/python" authorization_scope.py "$DF" unknown
```

[脚本](authorization_scope.py)复用 recovery_probe.py 与 check.py 的 Gateway 及 SQLite 夹具。在相同追加操作下选择 approve、edit 原样提交或 approve_thread。原样编辑用于隔离选择类型，实际改参数见上节。写入 ok 并 fsync 后退出 72，不显式撤销授权，重启后直接拒绝。repeat 在保存拒绝后再退出 73，再次重启拒绝。若历史标记能区分授权类型，恢复后应至少有一个观测字段随首次决定变化。

[结果](scope-75d84ee.jsonl)按 case 查。states 按进程退出顺序排列。prior 表示 response 是否为仅含 prior_authorization=true 的对象。row_run 是审批行 run_id 对应的序号，events 每项为 [Run 序号, 审批动作]。仅给调用 record_decision 的 Run 编号，从首次答复 1 开始。resumes 是同请求的 __resume__ 答复。grants 为审批接口是否仍列出该请求的会话授权，依次取每次重启提交前、最终拒绝完成后、追问后。每个临时目录只运行一个场景。

8 组通过，两模式对应记录一致。每组只追加一次，恢复和追问时模型均收到执行结果未知提示。普通三组最终均为 reject、prior=true、row_run=1，事件仅有 Run 2 的 reject，__resume__ 仅含 reject。会话授权在恢复拒绝前可见，拒绝后不可见。repeat 组首次拒绝后标记已保留，事件与答复仍为空。再次拒绝后只有 Run 3 的 reject 事件。这里验证的是授权列表，未重新执行同参工具来测试授权复用。

## P2 拒绝结果归属

2026-12-27 · 检验 [#8073](https://github.com/bytedance/deer-flow/pull/8073) 的消息历史约定在写后崩溃时是否仍成立。使用上节相同环境和锁文件，分别在 main 288f311ed710fc68ca91f5f7945a3ed4d93c4895 与 P1 75d84ee2dc9eb65016a12196f8460b7cef4f7ef2 的独立检出执行。复制本目录到仓库外，每次 DF 指向对应干净检出。

```bash
"$DF/backend/.venv/bin/python" history_owner.py "$DF" unknown
```

[探针](history_owner.py)复用 audit.py 的环境参数，unknown 仅为导入参数，结果直接从接口分类。单 Gateway、测试模型、SQLite 和 db 事件。批准追加 ok，写后 fsync 并退出 72，重启拒绝，带固定反馈再追问。按调用 record_decision 的顺序标记 Run 1 和 2，最初发起暂停的 Run 不编号。row 按 request_id 查审批行，reject_events 按同一 ID 查 middleware:tool_approval。thread 与 by_run 分别读线程和每个 Run 的 /messages，按本组唯一 tool_call_id 查 llm.tool.result。

| 基线 | 审批行 | 拒绝事件 | Run 1 / Run 2 / 线程结果数 | 结果文案 |
|---|---|---|---|---|
| [main](history-288f311.jsonl) | 1，reject | 2 | 0 / 1 / 1 | 未执行 |
| [P1](history-75d84ee.jsonl) | 1，reject | 2 | 0 / 1 / 1 | 此前执行结果未知 |

两版本 Full 和 Delta 共 4 组，均只执行一次，文件为 ok，结果保留反馈。结果 content 未匹配 request_id，单工具场景可用 tool_call_id 对照。未测重复调用 ID、压缩后分页或其他存储后端。消息归属正确不能证明旧授权存在完整历史。

## T3 排队消息对照

[queue_probe.py](queue_probe.py) · [三组结果](queue-288f311.jsonl) · [上游基线](https://github.com/bytedance/deer-flow/commit/288f311ed710fc68ca91f5f7945a3ed4d93c4895)。Linux、Python 3.12.16、该版 uv.lock、Full、SQLite。按[环境说明](../../../../workspace/environment.md)同步依赖，将脚本复制到检出外的临时目录。进入 backend 后运行，PROBE 指向脚本绝对路径。

```bash
export PYTHONPATH="$PWD/packages/harness:$PWD/packages/extension-api:$PWD:$PWD/tests"
for mode in direct approve reject; do
  .venv/bin/python "$PROBE" "$mode" || exit 1
done
```

复用上游 test_hitl_approval_api 的隔离 Gateway 与假模型。阻塞第一次模型调用，通过 HTTP 排队 Then summarize it，确认原 Run 的 run_inputs_json 已写入再放行。direct 关闭审批，其余等 write_file 暂停再答复。无崩溃、无浏览器、无真实模型请求。

若恢复接管队列，成功后应出现第三个 Run。实际 approve 和 reject 在暂停时就变为 not_applied，恢复成功再等 3 秒仍只有两个 Run。GET 仍可见，手动 retry 后第三个 Run 成功。direct 自动产生第二个 Run。

queued / pause / auto / final 分别为入队、暂停、观察自动派发、目标 Run 成功后的快照。runs 为线程 Run 数，seen 为假模型收到含该追问的用户消息的调用次数。auto 看到目标 ID 就停止等待，此时 applied 只证明已派发。三组 final 均核对目标 ID 且 seen=1。writes 统计内容为 ok 的目标文件数，不代表调用次数。

## P9 编辑参数与模型输入

[基线 ecea155](https://github.com/bytedance/deer-flow/commit/ecea15578e2ff6256b4ac761eaeefe10130a9813)，Linux、CPython 3.12.16、该提交 backend/uv.lock。按[环境说明](../../../../workspace/environment.md)同步依赖。复制 [edit_probe.py](edit_probe.py)、[edit_control.py](edit_control.py)、[recovery_probe.py](recovery_probe.py)、[audit.py](audit.py)、[check.py](check.py) 到独立临时目录，令 PROBES 为该目录的绝对路径。在 backend 运行以下命令。末尾参数仅供 audit.py 导入，未用于预设结果。

```bash
.venv/bin/python "$PROBES/edit_probe.py" .. not-executed
.venv/bin/python "$PROBES/edit_control.py" .. not-executed
```

[六组轨迹](edit-ecea155.jsonl)使用 Gateway TestClient、SQLite、真实本地追加工具和脚本模型。原提议 ok，审批改为 P9_VALUE_0742。plain 正常完成。before 在工具入口退出 71，after 在文件 fsync 后、返回前退出 72。崩溃组重启后拒绝再追问，模型不再调用工具。states 每项依次记录审批行的 decision、payload.arguments.content 以及文件内容列表，空列表表示未找到目标文件。

- enter 用函数签名绑定实参。history 读取模型输入中同一调用 ID 的提议。visible 检查当次全部消息的 content 和 tool_calls 是否包含编辑值。mentions_edited 只检查对应工具回执。other 仅表示未命中两种拒绝文案。
- [两组正常对照](edit-control-ecea155.jsonl)只用 Full，分别原样批准和编辑为 edited，直接取下一轮同一调用的提议内容和工具回执。仅比较这两个字段，不推断完整请求逐字相同。
- 模型替身能证明输入中有哪些信息，不能证明真实模型会如何回答。未测试浏览器、其他工具或 P1 分支。

## P9 改路径与回执

[399b0f1](https://github.com/bytedance/deer-flow/commit/399b0f1881f0317c8a08b7831021b670cdf57bc7)，Linux、CPython 3.12.16、该版 uv.lock。沿用上节的独立环境和临时目录，另复制 [path_probe.py](path_probe.py)、[receipt_probe.py](receipt_probe.py)、[goal_edit_control.py](goal_edit_control.py)。在 backend 执行。

```bash
.venv/bin/python "$PROBES/path_probe.py" .. not-executed
.venv/bin/python "$PROBES/receipt_probe.py" .. not-executed
.venv/bin/python "$PROBES/goal_edit_control.py"
```

- [路径四组](path-399b0f1.jsonl)。Full、Delta 各直接批准或只改路径，正文 ok。Gateway、SQLite 和文件工具真实运行。写入后先按模型历史提议读 hitl-test-1.txt，再由脚本指定 P9-B.txt 作对照。target_visible 检查首次读取前的消息正文和工具调用。读取会产生独立的 allow 事件，按原 request_id 查写入行。未模拟模型自主选路。
- [回执四组](receipt-399b0f1.jsonl)。复用以上读写断言，从下一轮写入结果的 additional_kwargs 取 deerflow_tool_receipt，用上游 make_tool_receipt 分别对照原始调用和仅改路径的调用。original、changed 表示摘要匹配。末组只关闭 resolve_handles_in_args。未测浏览器、崩溃或真实模型。
- [Goal 三组](goal-edit-399b0f1.jsonl)。独立构造消息对，先记一次写 A 成功，再换调用 ID，固定 OK 和相同正文，分别改变提议与回执。只跑 observe_goal_operations，未启动完整 Goal。

## P9 四文件 Goal

Linux、CPython 3.12.16、各版 backend/uv.lock。按[环境说明](../../../../workspace/environment.md)同步依赖，将 [goal_path.py](goal_path.py) 和 [effective_path.py](effective_path.py) 复制到同一个独立临时目录，PROBES 为其绝对路径。进入相应检出的 backend，每组单独启动进程。

```bash
export PYTHONPATH="$PWD/packages/harness:$PWD/packages/extension-api:$PWD:$PWD/tests"
# 399b0f1881f0317c8a08b7831021b670cdf57bc7
for c in full-direct full-edit full-off delta-direct delta-edit; do
  .venv/bin/python "$PROBES/goal_path.py" "$c" || exit 1
done
# e7340a2398c88f1a0fae432a7d5a7552a4750025
for c in full-direct full-edit full-fixed delta-fixed; do
  .venv/bin/python "$PROBES/effective_path.py" "$c" || exit 1
done
```

[初测五组](goal-path-399b0f1.jsonl) · [新基线四组](goal-path-e7340a2.jsonl)。使用上游 TestClient、SQLite、真实审批、文件工具和 Worker。模型每轮写一次 ok，再说同一句话。评估器固定前三轮未完成、第四轮满足，独立断言文件名和内容。没有外部模型请求。每次等待审批或 Run 结束后读取 Goal。new 为评估时用同一观察函数采集的历轮新增操作数，count 和 reason 来自 Goal 接口。第 0 步尚未批准。

- direct 逐次提议 A、B、C、D。edit 始终提议 A，首次批准，后续审批按轮次改成 B、C、D。off 仅额外关闭文件引用解析。
- fixed 复用 edit 的输入，在异步审批处理器返回的 ToolMessage 上附带本次实际路径，仅在原逻辑已判定操作成功后，用替换路径的调用副本计算操作标识。实验字段只用于这些合成路径。未改原 AI 消息、阈值、评估器或续跑策略。
- 399b0f1 的 Full 直接批准组在成功时立即查询仍见 active，不能据此判断清理失败。第二版脚本在第四次评估成功后最多等 5 秒确认 Goal 已清除。第三次结束的组保留 active 和 no_progress_detected。

## P9 反向去重与操作标识

[317f7af](https://github.com/bytedance/deer-flow/commit/317f7affa32da3d861b20790e6eaaae2c0441a05)，Linux、CPython 3.12.16、该版 uv.lock。按[环境说明](../../../../workspace/environment.md)同步。将 [goal_path.py](goal_path.py)、[reverse_goal.py](reverse_goal.py)、[operation_control.py](operation_control.py)、[operation_checks.py](operation_checks.py) 复制到同一独立临时目录，PROBES 为其绝对路径。在 backend 运行。

```bash
export PYTHONPATH="$PWD/packages/harness:$PWD/packages/extension-api:$PWD:$PWD/tests"
for c in full-read-same full-read-base full-read-trial delta-read-base delta-read-trial full-write-base full-write-trial; do
  .venv/bin/python "$PROBES/operation_control.py" "$c" || exit 1
done
.venv/bin/python "$PROBES/operation_checks.py"
```

[七组 Gateway 轨迹](operations-317f7af.jsonl)。使用 TestClient、SQLite、真实文件工具与 Worker，模型和评估器采用脚本。每行记录一次等待或 Run 结束，new 为评估时逐轮观察到的新增操作数。写入组沿用[四文件条件](#p9-四文件-goal)，以已写文件和续跑次数为准，成功后未等待 Goal 清理。

- read 先写 A，再连续三次读取。same 每次提议 A。base 和 trial 依次提议 A、B、C，后两次都改回 A。只有 A 存在，每次读到 ok。评估器始终返回未完成。在第三次读取后截断观测，waiting_for_input 表示又发起一轮审批，未批准下一轮。初始写入和首次读取各算一次新操作。
- trial 仅在实验进程包装异步审批和进度计算。审批返回后，用原提议和交给处理器的参数各计算一次成功操作标识，附在同一个 ToolMessage。统计时先走原逻辑，仍能认出原操作才使用编辑后标识。新增字段只含两个标识。未修改模型提议、停止条件或原始回执。
- [六项函数对照](operation-checks-317f7af.jsonl)使用模拟处理器和真实操作标识函数。检查编辑、未改参数、只改描述、失败、结果正文变化和旧消息。changed_output 与 legacy 验证回退到原行为，不能证明输出转换后仍按实际参数计数。

## P9 分开记录参数和输出

[317f7af](https://github.com/bytedance/deer-flow/commit/317f7affa32da3d861b20790e6eaaae2c0441a05)，Linux、CPython 3.12.16、该版 uv.lock。[实验补丁](args-317f7af.patch)只在独立 harness 副本应用。[Gateway 轨迹](args-317f7af.jsonl)在每行加 probe 标明脚本和参数。[回归与对照](test_edited_output.py)复用上游测试夹具。

按[环境说明](../../../../workspace/environment.md)准备独立检出。复制以上补丁和测试、[goal_path.py](goal_path.py)、[reverse_goal.py](reverse_goal.py) 至临时目录 PROBES。设 LAB 为另一个空临时目录的绝对路径，在 backend 执行。

```bash
cp -r packages/harness/deerflow "$LAB/"
git -C "$LAB" apply -p4 "$PROBES/args-317f7af.patch"
export PYTHONPATH="$LAB:$PWD/packages/extension-api:$PWD:$PWD/tests"
uv run python -c 'import deerflow; print(deerflow.__file__)'
for c in full-edit delta-edit full-off; do
  uv run python "$PROBES/goal_path.py" "$c" || exit 1
done
for c in full-edit delta-edit; do
  uv run python "$PROBES/reverse_goal.py" "$c" || exit 1
done
uv run python -m pytest tests/test_goal_operation_progress.py tests/test_goal_operation_progress_worker.py tests/test_tool_approval.py tests/test_tool_receipt.py tests/test_tool_receipt_middleware.py "$PROBES/test_edited_output.py" -q --tb=short
```

- 五组 Gateway 保留[四文件](#p9-四文件-goal)和[反向读取](#p9-反向去重与操作标识)输入。模型和完成判定由脚本控制。按写入文件及是否再次要求审批验证，未以第四轮成功瞬间的 active 判定清理结果。
- 大输出对照使用合成 ls 消息与真实 _patch_tool_message。最初用 read_file 时正文未发生变化，该工具默认豁免，已排除这组。测试先断言预览替换成功，再比较提议、实际参数、原始输出和调用编号变化。没有执行真实 ls 或远端存储。序列化组使用 model_dump，不等同于压缩恢复。
- 旧方案按 operation_control.py 的前后标识规则做函数级复算。无回执或回执无关且存在输出转换标记时，沿用上游逻辑，不认定新成功。普通旧消息没有审批摘要，保留原有行为。

回归结果为 234 项通过（上游 212 项、实验 22 项），1 条 Starlette TestClient 弃用提示。未跑全量后端测试。

## P9 候选补丁复核

[补丁](review-317f7af.patch) · [五组 Gateway 和两组跨进程记录](review-317f7af.jsonl) · [跨进程脚本](restart_edit.py)。基线 [317f7af](https://github.com/bytedance/deer-flow/commit/317f7affa32da3d861b20790e6eaaae2c0441a05)，Linux、CPython 3.12.16、上游 uv.lock。只应用本节补丁，不叠加上一版实验。已在原始七个文件上验证 git apply，逐文件比对与检出一致。

在独立检出根目录运行。PROBES 指向复制到检出外的临时目录，需包含补丁、跨进程脚本、[goal_path.py](goal_path.py) 和 [reverse_goal.py](reverse_goal.py)。使用[独立依赖环境](../../../../workspace/environment.md)。

```bash
git apply --check "$PROBES/review-317f7af.patch"
git apply "$PROBES/review-317f7af.patch"
cd backend
uv run python -m pytest tests/test_goal_operation_progress.py tests/test_goal_operation_progress_worker.py tests/test_tool_approval.py tests/test_tool_receipt.py tests/test_tool_receipt_middleware.py tests/test_goal_runtime.py tests/test_goal_worker.py tests/test_goal_checkpoint_resume.py tests/test_hitl_approval_api.py -q --tb=short
export PYTHONPATH="$PWD:$PWD/tests"
for c in full-edit delta-edit full-off; do
  uv run python "$PROBES/goal_path.py" "$c" || exit 1
done
for c in full-edit delta-edit; do
  uv run python "$PROBES/reverse_goal.py" "$c" || exit 1
done
uv run python "$PROBES/restart_edit.py"
```

- 先仅在原版添加同步和异步审批回归测试，两项均实际执行编辑值，但 Goal 操作标识与直接调用编辑值的标识不同。候选版两项通过。
- Gateway 各组沿用[四文件目标](#p9-四文件-goal)和[重复读取](#p9-反向去重与操作标识)。脚本模型和固定评估器控制输入。实际通过 Gateway 提交审批，检查文件、计数和后续审批。第四轮成功后 Goal 的清理时间不在断言范围。
- 跨进程验证分两段。写入进程走真实审批图，将其消息交给 Worker 测试夹具，调用真实压缩中间件并保留最后一对调用与回执，用 SQLite 保存后退出。读取进程重新建图，确认编辑摘要存在，再依次评估已存操作、直接调用编辑值、直接调用原值。Full、Delta 计数均为 0、1、0。这里用假模型生成摘要，未做线上模型验证，也未模拟压缩中强杀。
- 阻塞 I/O 套件分组执行。整套预检在飞书 SDK 导入处停滞，预加载 lark_oapi 后飞书文件和转换两模块 11 项通过。其余 553 通过、1 跳过、4 失败。用未改的 317f7af harness 重跑 test_gateway_health_ssl.py，12 通过，同样 4 项失败，涉及代理加载和 NO_PROXY。未跑全量后端测试。

上列 9 个测试模块共 421 通过，1 项 Starlette TestClient 弃用提示。修改的 6 个 Python 文件通过 Ruff 检查及格式校验。

## P9 提议和执行

在已同步依赖的 DeerFlow backend 目录运行，PROBES 指向本目录的绝对路径。前两个脚本使用 e70dd912f6ebf0ff35fa0b04689d34bdc35621a1 的未修改 harness，第三个使用 317f7af 加 review-317f7af.patch。使用 Python 3.12.16，保留本目录里的辅助脚本。

```bash
export PYTHONPATH="$PWD/packages/harness:$PWD/packages/extension-api:$PWD:$PWD/tests"
uv run python "$PROBES/edit_views.py"
uv run python "$PROBES/paired_views.py"
# 切换至候选补丁环境后在其 backend 下重新设置上述 PYTHONPATH
uv run python "$PROBES/view_gateway.py" .. not-executed
```

- [edit_views.py](edit_views.py) 的 [26 条结果](edit-views-e70dd91.jsonl) 包括 SQLite 新旧快照、LangGraph 并发写回、离线 Responses 请求和 Goal 操作去重。带 previous_response_id 续接时，本地把调用全改成 B 也不会重发调用。取消续接并回放才发送 B。只修改本次结果副本可以随续接发送说明。对于不同提议改成同一 B，直接把说明混入结果会影响去重，除非已有与 B 匹配的原始结果凭据。
- [paired_views.py](paired_views.py) 的 [8 条结果](paired-views-e70dd91.jsonl) 用合成路径元数据测试按次配对、逆序返回、混合审批、未编辑对照和同一 Run 的循环检测。split 在测试中替换观察函数，保留提议哈希，按执行路径记写入。
- [view_gateway.py](view_gateway.py) 的 [4 条结果](view-gateway-317f7af.jsonl) 使用 TestClient、SQLite、真实文件工具和脚本模型。模型按编辑提示读回文件，没有提示时读原路径。候选补丁计数正确，但只返回 OK 时读 A 失败。实验在工具结果中附加测试路径信息，仅对请求副本渲染，Full 和 Delta 均读 B 成功。Goal 原始对话格式化结果仍缺 B，显式传入副本才可见。这里只检查格式化文本和离线写入路径推断，没有调用线上模型或执行完整 Goal 判定。

## P9 批量恢复

使用上节 Gateway 的 317f7af 加候选补丁环境，从 backend 分别执行下列脚本。每次创建隔离的 SQLite 和工作目录。真实调用 Gateway 与文件工具，模型使用测试替身，前端只核对源码。实验仅覆盖原生审批、固定两条调用和路径编辑，不处理跨轮 ID 复用。

```bash
uv run python "$PROBES/batch_probe.py" .. not-executed
uv run python "$PROBES/batch_boundary.py" .. not-executed
uv run python "$PROBES/batch_notice.py" .. not-executed
```

- [批量提交](batch_probe.py) 的 [16 条记录](batch-317f7af.jsonl) 用 raw、pre、post、view 对照原候选、恢复时统一更新、结果返回后统一更新和仅展示编辑。batches 是构造两条中断映射的次数。stored 来自线程 API，model 和 notes 来自下一次脚本模型输入，files 来自文件系统。
- [边界实验](batch_boundary.py) 的 [4 条记录](boundary-317f7af.jsonl) 观察循环检测使用的作用域和已有记录。stop 在第二条获批后用错误回执替代写入。顶层 status 表示 Run 结束状态，单个工具状态见 results。
- [批准参数与状态分开展示](batch_notice.py) 的 [2 条记录](notice-317f7af.jsonl) 中，模型收到 B 成功和 D 错误，实际只有 B 文件。注入的错误回执是普通文本，不能直接按 JSON 解析，夹具在没有结构化封装时保留原文作为 content。未测试多模态、无回执或进程崩溃。

## P9 设计定稿

在上游 d6ca62b70695162439704a87f40e581da43cab0f 应用现有 review-317f7af.patch，复用已同步的 Python 3.12 环境。PROBES 指向本目录的绝对路径。从 backend 运行。

```bash
export PYTHONPATH="$PWD/packages/harness:$PWD/packages/extension-api:$PWD:$PWD/tests"
python -m pytest -q tests/test_{goal_operation_progress,goal_operation_progress_worker,tool_approval,tool_receipt,tool_receipt_middleware,tool_result_meta}.py
python "$PROBES/design_probe.py"
```

计数候选补丁 361 项通过，1 项 Starlette 弃用提示。[展示实验](design_probe.py) 和 [12 条输出](design-d6ca62b.jsonl) 独立于上述测试。用合成消息调用真实计数、工具结果封装、Goal 格式化和消息 JSON 往返。实验手动添加展示字段，未接入正式中间件。参数 47、200037、500037 字节时提示均为 87 字节，只计算提示对象。普通错误和结构化错误均计 0。4000 字符结果把末尾提示挤出 Goal 的 600 字符窗口，前置后可见。正式实现应独立渲染提示，勿把展示文本混入操作指纹。此轮未跑全量后端、在线模型或正式展示实现的 Gateway 测试。

## P9 回执与审批顺序

上游 5a117df92f96cffc05b338947c775e1b77ad0f56，CPython 3.12，沿用已同步环境。从 backend 执行，PROBES 指向本目录。前两条用未改的上游，后两条在独立干净检出依次应用两个补丁。审批 Gateway 使用脚本模型、TestClient、SQLite 和实际文件写入。

```bash
export PYTHONPATH="$PWD/packages/harness:$PWD/packages/extension-api:$PWD:$PWD/tests"
python "$PROBES/receipt_order.py" .. not-executed
python "$PROBES/receipt_budget.py"
git -C .. apply "$PROBES/review-317f7af.patch"
git -C .. apply "$PROBES/compact-view-5a117df.patch"
python "$PROBES/compact_checks.py"
python "$PROBES/compact_gateway.py" .. not-executed
python -m pytest -q tests/test_{tool_approval,goal_operation_progress,goal_operation_progress_worker,tool_result_meta,tool_output_budget_middleware,tool_receipt,tool_receipt_middleware,goal_runtime}.py
```

- [回执顺序](receipt_order.py) · [2 组结果](order-5a117df.jsonl)。在模型下一轮输入上核对实际回执摘要。
- [输出变换](receipt_budget.py) · [11 组结果](budget-5a117df.jsonl)。按两种顺序构造回执，对 ToolMessage 和 Command 执行真实磁盘外部化、内联截断，检查附加字段和原始 Goal 的提前退出。最后三行只测 JsonPlusSerializer 单条消息大小，compact_extra 是最小示意对象，不是原型开销。
- [增量补丁](compact-view-5a117df.patch) · [原型对照](compact_checks.py) · [12 组结果](checks-5a117df.jsonl)。在变换后的消息上挂载原型编辑记录，比较操作键与未变换的直接调用。另测普通错误、content_analysis、文本块、50 万字节写入参数。extra_bytes 是原型本身的消息增量。
- [Gateway 对照](compact_gateway.py) · [3 组结果](compact-5a117df.jsonl)。模型输入直接取自下一轮，Goal 使用线程 API 读回的消息运行格式化与计数函数，未实际调用评估模型。Gateway 对照后微调了评估说明换行和文本块重复渲染，后两处由独立检查及回归覆盖。

首次七个模块 661 通过、1 项空白行耗时测试失败，Goal runtime 另跑 76 项通过。最终八个模块一起重跑 738 通过，1 项 Starlette 弃用提示。未跑全量后端。

## P9 回执能否替代审批信息

沿用上节环境和两个补丁。BASE_HARNESS 指向未打补丁的 5a117df 中包含 deerflow 目录的 packages/harness，PROBES 指向本目录。用打过补丁的 backend 运行。基线只替换 harness，Gateway 与测试夹具相同。

```bash
export PYTHONPATH="$PWD/packages/harness:$PWD/packages/extension-api:$PWD:$PWD/tests"
BASE_HARNESS=/absolute/path/to/clean/backend/packages/harness python "$PROBES/receipt_off.py" .. not-executed
env -u BASE_HARNESS python "$PROBES/receipt_off.py" .. not-executed
python "$PROBES/ledger_compare.py"
```

- [关闭回执](receipt_off.py) · [两版各两组结果](receipt-off-5a117df.jsonl)。脚本模型、Full、TestClient、SQLite 和真实文件写入。读取线程消息后运行 Goal 操作识别函数。首轮试过同一批两次写 D，第二条没有提供可比的成功样本，改用独立线程，逐条断言成功且正文为 OK。
- [回执比较](ledger_compare.py) · [6 个对照](ledger-5a117df.jsonl)。人为给真实回执中间件传入批准参数，比较原始回执的工具名、参数摘要、结果摘要和字节数与原型生成的操作键。另用合成拒绝检查提前返回的覆盖范围。这里未替换上游实际中间件顺序，也未进行线上模型测试。

## P9 合并版审查

在干净的 [801ae95](https://github.com/bytedance/deer-flow/commit/801ae95b98fd2b16163cd41056fb7abc30aeb66a) 根目录应用[完整补丁](review-801ae95.patch)，不要叠加旧版。PROBES 为本目录的绝对路径。以下命令使用已同步的 Python 3.12 后端环境。

```bash
git apply --check "$PROBES/review-801ae95.patch"
git apply "$PROBES/review-801ae95.patch"
export PYTHONPATH="$PWD/backend/packages/harness:$PWD/backend/packages/extension-api:$PWD/backend:$PWD/backend/tests"
uv run --no-sync --project backend python -m pytest -q backend/tests/test_{tool_approval,goal_operation_progress,goal_operation_progress_worker,tool_result_meta,tool_output_budget_middleware,tool_receipt,tool_receipt_middleware,goal_runtime,gateway_services,hitl_approval_api}.py
uv run --no-sync --project backend python "$PROBES/compact_gateway.py" . not-executed
uv run --no-sync --project backend python "$PROBES/review_readback.py" . not-executed
```

[批量审批](compact_gateway.py) 和 [按提示读回](review_readback.py) 共 [6 组](review-801ae95.jsonl)，均用真实 TestClient、SQLite 和文件工具。[读回实验](review_readback.py) 复用 view_gateway 的执行框架，移除旧版的人工编辑字段注入。脚本模型从最终请求解析批准路径，未编辑时回退到提议路径。普通批准读 A，Full 与 Delta 编辑都读 B。批量审批的 Goal 结果是用线程消息调用格式化和计数函数得到的。子代理用独立事件循环与实时审批桥测试，未启动线上子代理服务。

最终 10 个测试模块 1277 项通过，1 项 Starlette TestClient 弃用提示。11 个 Python 文件通过 Ruff 检查和格式校验。补丁在从基线导出的 12 个原始文件上重新应用后逐个比对一致。未跑全量后端、线上模型和跨版本历史重放。

## P9 二轮审查

使用上一节的干净基线和环境，PROBES 为本目录绝对路径。以下是[完整补丁 v2](review-v2-801ae95.patch)，无需先应用首版。

```bash
git apply --check "$PROBES/review-v2-801ae95.patch"
git apply "$PROBES/review-v2-801ae95.patch"
export PYTHONPATH="$PWD/backend/packages/harness:$PWD/backend/packages/extension-api:$PWD/backend:$PWD/backend/tests"
uv run --no-sync --project backend python -m pytest -q backend/tests/test_{tool_approval,goal_operation_progress,goal_operation_progress_worker,tool_result_meta,tool_output_budget_middleware,tool_receipt,tool_receipt_middleware,goal_runtime,tool_error_handling_middleware}.py
uv run --no-sync --project backend python -m pytest -q backend/tests/test_{gateway_services,hitl_approval_api}.py
uv run --no-sync --project backend python "$PROBES/order_review.py" . not-executed
uv run --no-sync --project backend python "$PROBES/notice_compare.py"
```

[顺序实验](order_review.py) 使用 Gateway TestClient 和脚本模型，仅在第二组调整审批位置。[可见性实验](notice_compare.py) 手工构造编辑记录，比较离线请求，不访问模型服务。[四行输出](review-v2-801ae95.jsonl) 按上述脚本顺序排列。补丁在基线导出的 15 个文件上重新应用，逐个比对一致。14 个 Python 文件通过 Ruff 和格式检查。

两组测试分别通过 816 和 519 项，共 1335 项，各有一条相同的 Starlette TestClient 弃用提示。未跑全量后端和线上模型。

## P9 通用参数变更

在干净的 801ae95 根目录应用[完整 v3 补丁](review-v3-801ae95.patch)，不叠加旧版。PROBES 指向本目录的绝对路径。沿用上一节的 Python 环境。

```bash
git apply --check "$PROBES/review-v3-801ae95.patch"
git apply "$PROBES/review-v3-801ae95.patch"
export PYTHONPATH="$PWD/backend/packages/harness:$PWD/backend/packages/extension-api:$PWD/backend:$PWD/backend/tests"
uv run --no-sync --project backend python -m pytest -q backend/tests/test_{tool_approval,goal_operation_progress,goal_operation_progress_worker,tool_result_meta,tool_output_budget_middleware,tool_receipt,tool_receipt_middleware,goal_runtime,tool_error_handling_middleware,goal_pii,goal_continuation_pii,pii_redaction_middleware}.py
uv run --no-sync --project backend python -m pytest -q backend/tests/test_{gateway_services,hitl_approval_api}.py
uv run --no-sync --project backend python "$PROBES/generic_readback.py" . not-executed
uv run --no-sync --project backend python "$PROBES/compact_gateway.py" . not-executed
uv run --no-sync --project backend python "$PROBES/generic_email.py"
```

[原始输出](review-v3-801ae95.jsonl) 按脚本顺序排列。前 3 行是 [Gateway 读回](generic_readback.py)，再 3 行是[批量审批](compact_gateway.py)。末 4 行是[模拟发件](generic_email.py)，在内存中记录调用，重读图状态并离线组装 OpenAI Chat Completions 请求，检查工具原文、修改说明和评估证据。只挂载审批中间件测试开关，不覆盖完整 PII 链路。无真实发件或线上推理。

两组回归分别通过 934 和 519 项，共 1453 项。各有一条相同的 TestClient 弃用提示。14 个 Python 文件通过 Ruff 和格式检查。从基线导出 15 个文件重新应用补丁后逐个比对一致。未跑全量后端。

## P9 内置非文件工具对照

沿用上节 v3 补丁和 PYTHONPATH，在 DeerFlow 根目录运行以下命令。

```bash
uv run --no-sync --project backend python "$PROBES/native_nonfile.py"
```

[脚本](native_nonfile.py)显式为待测工具开启审批，每个用例使用独立内存检查点和脚本模型。真实工具接收框架注入的运行上下文，调度宿主与后台任务查询服务使用内存替身。断言宿主调用次数与参数、原始提议、模型副本、评估证据和 Goal 操作键。[结果](native-nonfile-v3.jsonl)按每个工具直接批准 A、编辑为 B、直接批准 B 排列。没有访问实际任务、创建定时任务或调用线上模型。

## P9 v3 独立自审

[审查报告](review-v3.md)基于上一节的 801ae95 + v3，无需叠加其他补丁。沿用本页的 PROBES 和 PYTHONPATH，在 DeerFlow 根目录运行。

```bash
uv run --no-sync --project backend python "$PROBES/review_matrix.py"
uv run --no-sync --project backend python "$PROBES/review_recovery.py"
uv run --no-sync --project backend python -m pytest -q backend/tests/test_{tool_approval,run_worker_delta_resume,goal_operation_progress_worker,goal_operation_progress,tool_result_meta}.py
```

- [审批图脚本](review_matrix.py)的[输出](review-matrix-v3.jsonl)有 22 个调用对照、1 个循环与评估比较、2 个摘要对照。mode 表示权限模式，checkpoint 表示存储模式。outer 和 inner 描述回执相对审批的位置。model、evaluator 判断有没有带指定新值的编辑通知。goal 用相同结果的直接调用反查操作身份。异常用例故意抛出 Unavailable，标准错误会有日志。进程成功表示完成观测，具体错误见报告。
- [中断脚本](review_recovery.py)只在内存中扩展该基线的 #9740 测试，在 ToolNode 模拟确定批准的参数并调用 v3 写入函数，不经过交互审批。[输出](review-recovery-v3.jsonl)的 raw 表示字典形式，partial 表示部分完成。before、followup、after 依次为中断后首次读取、普通追问输入和追问后状态，数组两项表示标记存在与投影包含变更详情。保留原测试的调用次数与关联状态断言。
- 本轮既有回归 374 项通过，1 条 TestClient 弃用提示。这个数字与之前的测试有重叠，不相加。

## P9 自审修复

在干净的 [dda5a2c](https://github.com/bytedance/deer-flow/commit/dda5a2c9a4d8e3df9f846a38ac18eb3563697e02) 根目录应用[完整 v4](review-v4-dda5a2c.patch)，后端按该版本锁文件同步。另有[相对 v3 的两文件增量](review-v3-to-v4.patch)，供在旧基线 v3 上复核，两份补丁不要叠加。PROBES 是本目录绝对路径。

```bash
git apply --check "$PROBES/review-v4-dda5a2c.patch"
git apply "$PROBES/review-v4-dda5a2c.patch"
export PYTHONPATH="$PWD/backend/packages/harness:$PWD/backend/packages/extension-api:$PWD/backend:$PWD/backend/tests"
uv run --no-sync --project backend python -m pytest -q backend/tests/test_{tool_approval,goal_operation_progress,goal_operation_progress_worker,tool_result_meta,tool_output_budget_middleware,tool_receipt,tool_receipt_middleware,goal_runtime,tool_error_handling_middleware,goal_pii,goal_continuation_pii,pii_redaction_middleware,run_worker_delta_resume}.py
uv run --no-sync --project backend python -m pytest -q backend/tests/test_{gateway_services,hitl_approval_api}.py
for probe in review_matrix recovery_v4 native_nonfile generic_email generic_readback compact_gateway order_review
do
    uv run --no-sync --project backend python "$PROBES/$probe.py" . not-executed || exit 1
done
```

[59 行输出](review-v4-dda5a2c.jsonl)按脚本顺序拼接，包含观测和已知限制，不能全部计作通过的测试。前 25 行沿用上节的审批图及摘要格式。接下来 16 行使用[新中断夹具](recovery_v4.py)，增加 rollback 维度，三次采样均断言标记和通知存在。其余为 6 组内置工具、4 组模拟邮件、3 组文件读回、3 组批量审批和 2 组回执顺序对照。脚本模型不访问线上推理服务。中断夹具使用内存存储，输出有未知 tools 节点的 pending sends 日志，状态与调用次数断言通过。

Python 3.12.16 按 dda5a2c 的 uv.lock 同步后，两组回归分别通过 1010 和 519 项，各有一条 TestClient 弃用提示。14 个 Python 文件通过 Ruff 和格式检查。完整补丁重新应用后 15 个文件与候选逐一相同。两文件增量叠加旧基线 v3 后，修改的两个文件与 v4 一致。

## P9 单独验证审批变更可见性

在 eb72216472fd4331d278995efaff8acc977d22c9 上仅应用 [PR2 候选](visibility-eb72216.patch)，不要叠加旧版 v4 或 PR1。使用锁定的后端环境，PROBES 指向本实验目录，运行：

```bash
git apply --check "$PROBES/visibility-eb72216.patch"
git apply "$PROBES/visibility-eb72216.patch"
export PYTHONPATH="$PWD/backend/packages/harness:$PWD/backend/packages/extension-api:$PWD/backend:$PWD/backend/tests"
uv run --no-sync --project backend python -m pytest -q backend/tests/test_{tool_approval,tool_result_meta,tool_error_handling_middleware,goal_runtime,goal_pii,goal_continuation_pii,pii_redaction_middleware,tool_receipt,tool_receipt_middleware,run_worker_delta_resume,goal_operation_progress,goal_operation_progress_worker,tool_output_budget_middleware}.py
uv run --no-sync --project backend python -m pytest -q backend/tests/test_{gateway_services,hitl_approval_api,serialization,share_snapshots,shares_router,interrupt_serialization}.py
uv run --no-sync --project backend python "$PROBES/visibility_recovery.py"
```

[恢复脚本](visibility_recovery.py)沿用 #9740 的内存夹具，在 ToolNode 模拟 A 改为 B，跳过交互审批。每个[结果](visibility-recovery-eb72216.jsonl)的 before、followup、after 分别表示读取中断状态、追问输入和追问后状态。每一对布尔值表示标记存在、模型视图含变更。16 组通过，夹具仍输出 8 条 unknown node name tools in pending sends 日志。此实验覆盖已有结果，结果未落盘时的回放拒绝由 test_reject_replayed_approval_reports_uncertain_execution 对照。

## P9 离线邮件输入

补存历史[采集脚本](visibility_capture.py)。在 eb72216 的原版和只应用 [PR2 候选](visibility-eb72216.patch) 的两个独立检出中，沿用[可见性验证](#p9-单独验证审批变更可见性)的锁定环境和 PYTHONPATH。分别从仓库根目录执行对应一行。PROBES 指向实验副本，OUT 指向新的临时输出目录。脚本固定首轮调用，经过真实审批中断，模拟工具成功或失败，离线构造下一轮 Chat Completions 输入，不发邮件或请求模型。

```bash
uv run --no-sync --project backend python "$PROBES/visibility_capture.py" base "$OUT/base.json"
uv run --no-sync --project backend python "$PROBES/visibility_capture.py" fixed "$OUT/fixed.json"
```

迁移时核对了现存输入文件，dda5a2c 实验输入与 eb72216 复核输入逐字节一致。原版 SHA-256 为 `6c5573789c6525d6ef8a383321d3ff6f8b2e89767c71664e0b878ac03507dc10`，候选版为 `a7e568a9d622fff3085c2c1dc1a8da284f68233f9d44ad9ae5abfbd69c61779f`。这是旧输入的校验值，未重跑采集。线上回答的[历史统计与限制](../../README.md#p9-审批编辑可见性提交前验证)另见专题。

## 审批编辑与内置工具实际写入

[脚本](visibility_builtin.py)使用测试环境中的脚本模型触发审批，临时目录中的 FileAgentStore 和 LocalSandbox 实际执行写入。只替换路径和存储、沙箱的获取入口，不调用线上模型。分别在 bb78b6d65 和 95022ed 的仓库根目录运行，PROBES 为本实验目录的绝对路径。

```bash
export PYTHONPATH="$PWD/backend/packages/harness:$PWD/backend/packages/extension-api:$PWD/backend:$PWD/backend/tests"
# bb78b6d65 使用 base，95022ed 使用 fixed
uv run --no-sync --project backend python "$PROBES/visibility_builtin.py" base
```

[输出](visibility-builtin.jsonl)每版四行。edit 为真时由 Weekly briefing 改为 Monthly briefing（B），否则原样批准。disk 是读回的值，raw 是原始返回，最后两列表示下一轮序列化请求和评估输入是否含 B。原样批准时不应出现 B。

### P14 判重对照

[7691782](https://github.com/bytedance/deer-flow/commit/7691782931d70c034069436aabec411895463c84)，Linux、Python 3.12.16、backend/uv.lock。[结果](p14-7691782.jsonl)前八行按 scenario 和 case 查 Gateway，后十二行按 tool 和 outer_receipt 查审批图。[结论](../../README.md#p14-审批编辑后的-goal-进度判重)。

按[环境说明](../../../../workspace/environment.md)同步。在本目录将下列脚本复制到空临时目录，REPO 指向独立上游检出。补丁只改实验断言和中间件组合。

```bash
export PROBES=$(mktemp -d)
cp p14.py goal_path.py reverse_goal.py native_nonfile.py "$PROBES/"
patch -o "$PROBES/nonfile.py" "$PROBES/native_nonfile.py" < p14-nonfile.patch || exit 1
cd "$REPO/backend" || exit 1
export PYTHONPATH="$PWD/packages/harness:$PWD/packages/extension-api:$PWD:$PWD/tests"
for s in full delta; do
  for c in goal_path-direct goal_path-edit reverse_goal-same reverse_goal-edit; do
    .venv/bin/python "$PROBES/p14.py" "${c%-*}" "$s-${c#*-}" || exit 1
  done
done
.venv/bin/python "$PROBES/nonfile.py"
```

[p14.py](p14.py) 复用写入与重复读取脚本，记录提议、审批回复对应的路径和沙箱函数入口，断言批准路径与实参一致。固定写入 content 为 ok、append 为 true，读操作只传路径。归档将各轮 JSON 合入同组 steps，new 为截至该轮的新增数序列。proposed 可多出尚未审批的一次。模型和评估使用替身，真实 Gateway 处理续跑与审批。

[非文件对照](p14-nonfile.patch)在内存审批图切换回执层位置。每组三行依次直接 A、A 改 B、直接 B。断言服务替身收到批准值，核对回执摘要与 Goal 操作键。脚本断言当前缺陷，修复后应改成编辑组与直接 B 一致。

### P14 回执顺序与提前返回

同上 7691782、Linux、Python 3.12.16 和锁文件。将 receipt_order.py、batch_probe.py、recovery_probe.py、audit.py、check.py、receipt_budget.py 复制到独立 PROBES 目录。沿用上一节 backend 工作目录和 PYTHONPATH。

```bash
.venv/bin/python "$PROBES/receipt_order.py" "$PWD/.." unknown
.venv/bin/python "$PROBES/receipt_budget.py" | head -8
```

[十组结果](p14-order-7691782.jsonl)前两行来自 Full Gateway。开启回执和工具产物，只切换 resolve_handles_in_args，对照两次编辑后的实际文件和下一轮回执。unknown 供 audit.py 初始化，未触发崩溃实验。后八行由合成消息经过真实输出预算中间件和原版 Goal 函数，分别测试磁盘外置和内联截断、ToolMessage 和 Command、提议与批准回执。metadata_kept 指实验参数字段仍在，reaches_args_key 由是否返回操作键判定。两组独立，未跑完整大输出 Gateway，也未安装候选补丁。

### P14 单字段与句柄

[八组结果](p14-one-7691782.jsonl)均为 7691782、CPython 3.12.16、锁定依赖、Full Gateway。将 [实验脚本](p14_matrix.py)、[单字段原型](p14-one.patch)和[顺序对照](p14-ordering.patch)复制到空目录 PROBES。在干净的独立上游检出根目录执行。

```bash
git apply --unidiff-zero "$PROBES/p14-one.patch" || exit 1
cd backend || exit 1
export PYTHONPATH="$PWD/packages/harness:$PWD/packages/extension-api:$PWD:$PWD/tests"
for c in on-small off-small on-large off-large edit-handle alias-handle literal-handle; do
  .venv/bin/python "$PROBES/p14_matrix.py" "$c" || exit 1
done
git -C .. apply --unidiff-zero "$PROBES/p14-ordering.patch" || exit 1
.venv/bin/python "$PROBES/p14_matrix.py" off-large
```

汇总每组工具入口、评估时的操作键及末轮状态。on/off 切换 resolve_handles_in_args。模型始终提议 A，批准 A 后依次改到 B、C、D。测试模型与评估器固定，工具实际写文件，large 在成功后将返回值替换为一万字符触发真实外置。reordered 仅增加 [#9317 的 agent.py 插入位置改动](https://github.com/bytedance/deer-flow/blob/0a8092308e70e0efcd85ab328eb77b747d8e1e54/backend/packages/harness/deerflow/agents/lead_agent/agent.py)，未测试整个 PR。

句柄组三个独立线程各一次调用，注入句柄映射，沿用原解析器。edit 从 A 的句柄改到 B 路径，alias 直接传 B 的句柄，literal 直接传 B 路径。核对入口、落盘、相同输出下的键，不能把独立线程各自的 new 相加推算同一 Goal 的续跑次数。原型仅检验判重分支，未处理客户端字段过滤、无审批链和重载等正式实现要求。

### P14 结果来源与恢复

[937aeed](https://github.com/bytedance/deer-flow/commit/937aeed19c8ae730518a59ccf30e05a02a1d47db)，Linux、Python 3.12.16，锁文件与 7691782 相同。使用两个干净独立检出，在仓库外准备 PROBES，复制本节的补丁、[专项测试](test_p14.py)、p14.py、goal_path.py、reverse_goal.py。按环境说明准备 backend/.venv。以下两组从各自检出根目录开始。

**独立候选。** [补丁](p14-independent.patch)在工具结果进入时清理同名字段，审批返回时按调用 ID 写入，隔离客户端输入和公共序列化。依次运行专项、上游相关组及人工审批接口。

```bash
git apply --unidiff-zero "$PROBES/p14-independent.patch" || exit 1
cd backend || exit 1
export PYTHONPATH="$PWD/packages/harness:$PWD/packages/extension-api:$PWD:$PWD/tests"
.venv/bin/python -m pytest "$PROBES/test_p14.py" -q
.venv/bin/python -m pytest tests/test_goal_operation_progress{,_worker}.py tests/test_tool_approval.py tests/test_tool_receipt{,_middleware}.py tests/test_goal_runtime.py tests/test_goal_worker.py tests/test_goal_checkpoint_resume.py tests/test_tool_result_meta.py tests/test_tool_error_handling_middleware.py tests/test_gateway_services.py tests/test_serialization.py -q
.venv/bin/python -m pytest tests/test_hitl_approval_api.py -q
```

**复用 P9。** [基底](p14-base-10013.patch)为 [#10013](https://github.com/bytedance/deer-flow/pull/10013) 在 17c49c5fa00d57e43d211e15e99fe98a42fbc776 的代码与测试差异应用到本基线后的快照，未包含其他分支历史。再应用[增量](p14-on-p9.patch)和[测试差异](p14-tests-on-p9.patch)。

```bash
git apply --unidiff-zero "$PROBES/p14-base-10013.patch" || exit 1
git apply --unidiff-zero "$PROBES/p14-on-p9.patch" || exit 1
patch -o "$PROBES/test_stack.py" "$PROBES/test_p14.py" < "$PROBES/p14-tests-on-p9.patch" || exit 1
cd backend || exit 1
export PYTHONPATH="$PWD/packages/harness:$PWD/packages/extension-api:$PWD:$PWD/tests"
.venv/bin/python -m pytest "$PROBES/test_stack.py" tests/test_goal_operation_progress{,_worker}.py tests/test_tool_approval.py tests/test_tool_result_meta.py tests/test_gateway_services.py tests/test_serialization.py -q
```

[Gateway 结果](p14-gateway-937aeed.jsonl)按 candidate 区分。两组都在 backend 重用 [P14 判重对照](#p14-判重对照)的 Full / Delta 循环。独立版运行全部四种场景，复用版只运行 goal_path-edit 和 reverse_goal-edit。归档只保留提议、批准路径、执行入口和末轮状态。共 12 组。模型与评估器固定，实际写读文件。未叠加 #9317。SQLite 重开测试关闭连接后由新图读取同一文件，未模拟进程崩溃。

专项先用外部输入与工具自带字段检查原型。最初 12 项中 5 项失败，涉及客户端输入、两种序列化表示和无审批时两种返回类型。只清理对象后，另加的四组字典 Command 仍全部失败。真实工具图验证顶层和 additional_kwargs 里的同名字段都会进入历史。独立版在 normalize_tool_result 清除它们，再按匹配 ID 写入。复用版保持 P9 的失败提示，审批记录存在仍需验证操作键为空。另测开启和关闭脱敏。两版回归集合不同，数量不能合并。

本次结果为独立版专项 28 项、相关上游测试 1086 项、审批接口 70 项全部通过。复用版含 30 项专项和 P9 测试在内共 908 项通过。没有运行整个后端套件。独立版的业务工具失败不写操作摘要；复用版的摘要描述已批准的参数，失败时由 Goal 的成功校验排除。验证后者时，最初沿用独立版的“失败时没有编辑记录”断言会误报，改为同时核对审批信息与操作键为空。

## P9 合并后独立复现

Windows，CPython 3.12.1，DeerFlow 5ee04537c66bdcddfeb24e49f38f6aaef71a02b6，uv sync --locked，langchain 1.3.14、langgraph 1.2.14、langgraph-checkpoint-sqlite 3.1.2。复制[探针](p9_probe.py)与[离线候选](p9_candidate.py)至独立检出根目录，在 backend 用 PowerShell 分两次运行。

~~~powershell
$env:PYTHONPATH="$pwd/tests;$pwd"
$env:DEER_FLOW_HOME="$pwd/.p9"
.venv/Scripts/python ../p9_probe.py
.venv/Scripts/python ../p9_probe.py --candidate
~~~

[结果](p9-5ee0453.txt)各列为场景、保存的 changes 紧凑 JSON 字节数、模型请求副本、目标评估输入。bytes 表示无法编码。真实审批中断，模拟工具和模型，不发网络请求。结果取自 graph.get_state，分别调用 _model_request 与 format_visible_conversation。原提议始终 A，工具入口为 B，返回 OK。候选只在本进程替换函数，读取时不改数据库。

同步和异步各测原样、清空、追加 5000 个 x。原版两处均跟随列表变化，候选均保持 B。另十组在 SQLite 用 update_state 替换同一工具结果的详情，关闭后重开。原版二进制值令两处报 TypeError，5027、1025 和 1026 字节（333 个中文字符加结构）的详情均被展示，字符串路径也被接受。候选均提示省略，混合超长记录同样整组隐藏。两版均保留 1024 字节、删除和仅路径省略，无标记均无通知。历史数据为人工构造，未证明正常写入会产生二进制值。
