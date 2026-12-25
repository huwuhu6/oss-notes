# 数据库流转：四张表如何记录一次完整的 Agent 任务

用户要求检查项目目录、修改配置文件并汇报结果。模型返回 A、B、C、D 四个工具调用：A、B、D 查看目录，C 写入文件，需要人工审批。

前面分别理解了 [Checkpoint](checkpoint.md) 和 [工具审批](tool-approval.md)，现在沿同一条业务时间线观察数据库。本文依据 DeerFlow 64c63b1 的历史 SQLite 实验，T1、R1、R2、CP27、CP28 和任务字母均为教学简写，表格展示解码后的关键记录，省略无关写入。

先看全程，再逐步展开代码和数据。下文伪代码是机制对照，不是可直接运行的源码；保留关键真实函数名，省略框架内部调度与其他中间件。

```mermaid
flowchart TD
    U[用户发起任务] --> R1[R1 running]
    R1 --> M1[M1 返回四个工具调用]
    M1 --> CP27[CP27：3 条消息]
    CP27 --> A[A 执行]
    CP27 --> B[B 执行]
    CP27 --> C[C interrupt]
    CP27 --> D[D 执行]
    A --> W[保存任务写入]
    B --> W
    C --> W
    D --> W
    W --> P[R1 waiting_for_input]
    P --> H[用户批准]
    H --> R2[R1 success / R2 running]
    R2 --> L[加载 CP27 和 Pending Writes]
    L --> X[复用 ABD，恢复 C]
    X --> Y[记录 approve，执行 C]
    Y --> Z[保存 C 的任务写入]
    Z --> CP28[CP28：7 条消息]
    CP28 --> M2[M2 最终回答]
    M2 --> F[R2 success]
```

## 目录

- [四张表与关联关系](#1-四张表与关联关系)
- [发起任务：R1 到 CP27](#2-发起任务r1-到-cp27)
- [并行执行：C 等待审批](#3-并行执行c-等待审批)
- [用户批准：创建 R2](#4-用户批准创建-r2)
- [C 执行完成：推进 CP28](#5-c-执行完成推进-cp28)
- [用户拒绝会改变什么](#6-用户拒绝会改变什么)
- [从数据库反查执行现场](#7-从数据库反查执行现场)

## 1. 四张表与关联关系

| 表 | 管理方 | 回答的问题 |
|---|---|---|
| runs | DeerFlow | 哪次运行正在执行、等待输入或结束？ |
| tool_approvals | DeerFlow | 哪项操作得到了什么审批决定？ |
| checkpoints | LangGraph | 图执行到哪个阶段，当时的 State 是什么？ |
| writes | LangGraph | 从这个 Checkpoint 出发的任务产生了哪些写入？ |

本次配置中四张表都在 deerflow.db 中。另有 run_events 保存运行事件。

| 表 | 关键标识及关联字段 | 其他关键字段 |
|---|---|---|
| runs | run_id、thread_id | status、stop_reason、metadata |
| tool_approvals | request_id、thread_id、run_id | fingerprint、kind、status、decision、payload |
| checkpoints | thread_id、checkpoint_ns、checkpoint_id | parent_checkpoint_id、checkpoint、metadata、type |
| writes | thread_id、checkpoint_ns、checkpoint_id、task_id、idx | channel、type、value |

SQLite Checkpointer 的 checkpoints 复合主键是 (thread_id, checkpoint_ns, checkpoint_id)，writes 的复合主键在此基础上增加 task_id、idx。同一个任务可以产生多条写入，所以仅有 task_id 不足以定位一条记录。DeerFlow 两张表此处列业务定位字段，物理主键尚未重新核验。

checkpoint_ns 区分图命名空间，以下固定为 T1 的根图。

```mermaid
flowchart TD
    T[T1] --> R1[R1]
    T --> R2[R2]
    T --> CP27[CP27]
    T --> CP28[CP28]
    CP28 -->|parent_checkpoint_id| CP27
    CP27 --> W[Writes: A B C D]
    W --> I[C 的中断载荷]
    I -->|request_id| P[C 的审批决定]
    I -->|tool_call_id| M[AIMessage 中的 C]
```

这是逻辑关联图，不是数据库外键约束图。C 的 tool_call_id（call_hitl_1）标识模型调用，request_id（tool_approval:pc）标识审批请求，task_id 标识 LangGraph 的执行任务。**不能直接将三个 ID 等值关联。** C 的中断载荷同时包含前两个 ID，可以借它找到对应审批，再按 task_id 查找其他 Writes。

## 2. 发起任务：R1 到 CP27

Gateway 接收用户请求，RunManager 创建 R1，Worker 驱动 Agent。

从 Gateway 到 Worker 的调用关系可以简化为：

```python
async def handle_request(thread_id, input):
    run = create_run(thread_id, input)  # INSERT runs: R1
    start_run(run)                     # UPDATE: running
    await execute(run)

async def execute(run):
    config = {"configurable": {"thread_id": run.thread_id}}
    await graph.ainvoke(run.input, config)
    state = await graph.aget_state(config)
    if state.interrupts:
        # UPDATE runs: waiting_for_input + 审批元数据
        mark_waiting_for_input(run, state.interrupts)
    else:
        mark_success(run)              # UPDATE: success
```

R1 和 R2 都可以走这个 Worker 执行入口。

runs 新增记录：

| run_id | thread_id | status | metadata.hitl_approval |
|---|---|---|---|
| R1 | T1 | running | 无 |

模型尚未返回工具调用，因此本批没有审批决定。模型返回 AIMessage[A,B,C,D]，经过 after_model 中间件，LangGraph 准备调度四个工具任务。期间产生多个 Checkpoint，这里截取工具阶段开始时的 CP27。

| thread_id | checkpoint_id | parent_checkpoint_id | checkpoint 中的 messages |
|---|---|---|---|
| T1 | CP27 | CP26 | SystemMessage、HumanMessage、AIMessage[A,B,C,D] |

```python
messages = [SystemMessage(...), HumanMessage(...)]  # 2 条
response = await model.ainvoke(messages)           # M1
messages = add_messages(messages, response)        # 3 条
# 经过相关中间件，保存 CP27
save_checkpoint(messages, ...)
tasks = prepare_next_tasks(...)                   # A、B、C、D
await runner.atick(tasks)                          # 并行调度
```

此时的消息历史可以展开为：

```text
CP27
messages (3 条)
├── SystemMessage：系统提示词
├── HumanMessage：检查目录并修改配置文件
└── AIMessage
    └── tool_calls
        ├── A: ls
        ├── B: ls
        ├── C: write_file
        └── D: ls
```

CP27 只有三条消息，四个工具调用都在同一条 AIMessage 中。LangGraph 依靠 State、通道版本等数据准备下一批 Task，而不是依靠 runs 表判断下一步执行哪个节点。

| 表 | 本阶段操作 |
|---|---|
| runs | INSERT R1，状态推进为 running |
| tool_approvals | 无本批决定 |
| checkpoints | INSERT 多份快照，推进至 CP27 |
| writes | 前序节点已有历史写入，本批尚无工具结果 |

## 3. 并行执行：C 等待审批

四个任务进入审批中间件，先通过带 @task 的 prepare() 生成并持久化审批计划，再进入 _decide()。假设 A、B、D 已执行完成，C 调用 interrupt() 暂停。

```mermaid
flowchart TD
    CP27 --> A[A prepare: allow]
    CP27 --> B[B prepare: allow]
    CP27 --> C[C prepare: ask]
    CP27 --> D[D prepare: allow]
    A --> AR[handler → ToolMessage A]
    B --> BR[handler → ToolMessage B]
    C --> CI[interrupt → 审批载荷]
    D --> DR[handler → ToolMessage D]
```

四个 Task 都进入同一套审批代码：

```python
async def awrap_tool_call(request, handler):
    @task(name="prepare_tool_approval")
    async def prepare():
        return await self._prepare(request)

    plan = await prepare()  # 首次生成并保存，恢复时复用
    decision = await self._decide(request, plan)
    if isinstance(decision, ToolMessage):
        return decision
    return await handler(decision)
```

_decide() 的核心路径（省略其他策略、身份校验及异常处理）：

```python
async def _decide(request, plan):
    if plan["outcome"] == "allow":
        await bridge.record_decision(plan, "allow")
        return request
    if plan["outcome"] == "deny":
        await bridge.record_decision(plan, "deny")
        return denial(request, plan["reason"])

    payload = self._payload(plan, context)
    response = interrupt(payload)  # R1 中断；R2 返回用户决定
    decision, args = self._validate_response(plan, response)
    await bridge.record_decision(plan, decision, arguments=args)
    if decision == "reject":
        return denial(request, "用户拒绝")
    return request.override(
        tool_call={**request.tool_call, "args": args}
    )
```

| 代码位置 | A、B、D | C |
|---|---|---|
| prepare() | 生成 allow 计划 | 生成 ask 计划 |
| _decide() | 记录 allow | 触发 interrupt |
| handler() | 执行 | 尚未到达 |
| Task 结果 | ToolMessage | 中断信息 |

### tool_approvals

| request_id（简写） | run_id | kind | status | decision |
|---|---|---|---|---|
| tool_approval:pa | R1 | audit | consumed | allow |
| tool_approval:pb | R1 | audit | consumed | allow |
| tool_approval:pd | R1 | audit | consumed | allow |

A、B、D 的 allow 在调用实际工具前记录。**此时没有 C 的审批记录，而不是存在一条 C 的 pending 记录。** 主 Agent 的等待信息保存在 LangGraph 中断载荷和 runs 的等待元数据中。

### writes

| checkpoint_id | task_id（简写） | channel | value（解码后） |
|---|---|---|---|
| CP27 | A 的 prepare 子任务 | `__return__` | tool_approval:pa，allow |
| CP27 | B 的 prepare 子任务 | `__return__` | tool_approval:pb，allow |
| CP27 | C 的 prepare 子任务 | `__return__` | tool_approval:pc，ask |
| CP27 | D 的 prepare 子任务 | `__return__` | tool_approval:pd，allow |
| CP27 | A | messages | ToolMessage A |
| CP27 | B | messages | ToolMessage B |
| CP27 | C | `__interrupt__` | C 的审批载荷 |
| CP27 | D | messages | ToolMessage D |

对应的任务写入提交过程如下（表示逻辑上的写入集合，不代表并行任务的实际完成顺序）。PA、PB、PC、PD 是 prepare 子任务的 Task ID 简写，与审批 request_id 不同。

```python
loop.put_writes(PA, [("__return__", plan_A)])
loop.put_writes(PB, [("__return__", plan_B)])
loop.put_writes(PC, [("__return__", plan_C)])
loop.put_writes(PD, [("__return__", plan_D)])

loop.put_writes(A, [("messages", result_A)])
loop.put_writes(B, [("messages", result_B)])
loop.put_writes(C, [("__interrupt__", payload_C)])
loop.put_writes(D, [("messages", result_D)])
```

prepare 子任务和外层工具任务具有不同 Task ID。以上八条是本次关注的写入，并非数据库全部记录。

### runs

Worker 收集待处理审批，将 R1 更新为 waiting_for_input，并在 metadata 中保存 hitl_approval。

| run_id | status | metadata.hitl_approval |
|---|---|---|
| R1 | waiting_for_input | tool_approval:pc，待审批 C |

审批载荷节选：

```json
{
  "version": 2,
  "kind": "hitl_approval",
  "request_id": "tool_approval:pc",
  "pending_tool_call_ids": ["call_hitl_1"]
}
```

Gateway 可以据此识别等待中的审批。此时 checkpoints 仍停在 CP27，messages 仍为三条。get_state() 可以结合 CP27 与已完成的 Writes 还原六条消息，但这不意味着 CP28 已生成。

| 表 | 本阶段变化 |
|---|---|
| runs | UPDATE R1 为 waiting_for_input，保存审批元数据 |
| tool_approvals | 新增 A、B、D 的 allow，无 C 记录 |
| checkpoints | CP27 不变 |
| writes | 新增四份审批计划、三个工具结果、一个中断 |

## 4. 用户批准：创建 R2

用户向原 Thread 提交恢复请求：

```json
{
  "command": {
    "resume": {
      "responses": [
        {
          "tool_call_id": "call_hitl_1",
          "request_id": "tool_approval:pc",
          "option_id": "approve"
        }
      ]
    }
  }
}
```

Gateway 校验等待状态、审批 ID、工具调用 ID 和决定是否合法，通过后消费 R1 的等待审批并启动 R2。

| run_id | thread_id | status | metadata.hitl_approval |
|---|---|---|---|
| R1 | T1 | success | 已移除 |
| R2 | T1 | running | 无待处理的 C 审批 |

这是对 R1 的 UPDATE 和对 R2 的 INSERT 完成后的状态，并不表示两者属于同一 SQL 事务。

为什么 C 还没执行，R1 就已经 success？因为 R1 的等待阶段已得到处理，后续工作交给 R2。消费旧审批也用于防止重复提交。

恢复请求的 Gateway 逻辑：

```python
async def handle_approval(thread_id, response):
    old_run = find_waiting_run(thread_id)  # SELECT runs
    validate_approval(old_run, response)
    mark_approval_answered(old_run)       # UPDATE R1: success
    new_run = create_run(
        thread_id=thread_id,
        input=Command(resume=response)    # INSERT R2
    )
    await execute(new_run)
```

R2 的 Worker 传入 Command(resume=...)。LangGraph 加载 CP27 和 Pending Writes，A、B、D 复用已保存的结果，C 重新进入工具任务，复用 prepare 子任务保存的审批计划。

恢复时，数据库中的记录重新进入内存：

```python
saved = await checkpointer.aget_tuple(config)  # SELECT checkpoints + writes
self.checkpoint = saved.checkpoint             # CP27
self.checkpoint_pending_writes = saved.pending_writes
self.tasks = prepare_next_tasks(...)           # 重建 A、B、C、D
self._reapply_writes_to_succeeded_nodes()       # 恢复已完成任务的 Task.writes
await runner.atick(self.tasks.values())        # 仅未完成的 C 需要执行
```

| Task | 恢复后的 Task.writes | 是否重新执行 |
|---|---|---|
| A | messages: ToolMessage A | 否 |
| B | messages: ToolMessage B | 否 |
| C | 无完成结果 | 是 |
| D | messages: ToolMessage D | 否 |

```mermaid
flowchart TD
    DB[(数据库 writes)] -->|加载| PW[checkpoint_pending_writes]
    PW -->|匹配 Task ID| A[A.writes]
    PW -->|匹配 Task ID| B[B.writes]
    PW -->|匹配 Task ID| D[D.writes]
    PW -->|复用 prepare 结果| PC[C 的原审批计划]
    PC --> C[C 重新进入 awrap_tool_call]
    C --> I[interrupt 返回 approve]
```

对照 C 两次进入同一套代码的过程：

```mermaid
flowchart TD
    subgraph R1["R1：首次执行 C"]
        A1["prepare()：生成计划"] --> A2["保存 ask 计划"]
        A2 --> A3["_decide()"]
        A3 --> A4["interrupt()：暂停"]
    end
    subgraph R2["R2：恢复执行 C"]
        B1["prepare()：复用计划"] --> B2["返回原 ask 计划"]
        B2 --> B3["_decide()"]
        B3 --> B4["interrupt()：返回 approve"]
        B4 --> B5["record_decision()：保存审批决定"]
        B5 --> B6["handler()：执行工具"]
    end
    A4 -. 用户批准后恢复 .-> B1
```

**两次执行走的是同一套代码，只是 LangGraph 恢复了之前的任务结果，并为 interrupt() 提供了用户的决定。**

C 再次执行到 interrupt() 时获得 approve。_decide() 校验决定，调用 record_decision()，随后才交给 handler 执行工具。

tool_approvals 新增：

| request_id | kind | status | decision |
|---|---|---|---|
| tool_approval:pc | audit | consumed | approve |

A、B、D 原记录不变。consumed 表示审批决定已处理，不代表工具执行成功。

### 批准已经落盘，工具尚未执行

此前实验专门在 C 的工具函数入口查询数据库：

| 记录 | 批准前 | C 即将执行 |
|---|---|---|
| R1 | waiting_for_input | success |
| R2 | 不存在 | running |
| C 的 tool_approvals | 无 | approve / consumed |
| 最新 Checkpoint | CP27 | CP27 |
| A、B、D 的 messages Writes | 存在 | 存在 |
| C 的 prepare 结果 | ask | ask |
| C 的 `__interrupt__` | 存在 | 存在 |
| C 的 `__resume__` | 无 | 无 |
| C 的 messages Writes | 无 | 无 |

**审批表已经保存 approve，但 LangGraph 的持久化执行现场仍停在原来的中断位置。** approve 已经在 R2 的内存中生效，尚未作为 C 的任务写入持久化。

正常运行会继续推进；如果进程此时退出，内存中的执行进度可能丢失。

## 5. C 执行完成：推进 CP28

### 从 Task.writes 到数据库

C 的 Task 已在恢复时重建，不需要再创建新 Task。现在观察它的写入如何从单个任务流向内存公共列表和数据库。

| 数据结构 | 位置 | 职责 |
|---|---|---|
| `Task.writes` | 内存，每个 Task 独立持有 | 保存该任务的写入，供 apply_writes() 汇总 |
| `checkpoint_pending_writes` | 内存，Loop 持有 | 汇集当前 Checkpoint 的任务写入 |
| `writes` 表 | 数据库 | 保存任务写入，供后续恢复 |

将审批中间件和 LangGraph 内部写入过程放在一起看（跨层伪代码，append 表示框架记录写入的效果，并非业务工具手动调用）：

```python
# ① 用户批准，已经获得 approve
response = interrupt(payload)

# LangGraph 内部记录到当前 Task 的 writes
task_C.writes.append(("__resume__", response))

# ② 持久化审批决定
await bridge.record_decision(plan, "approve")

# -------- 崩溃窗口 1 --------
# tool_approvals 已有 approve
# writes 尚无 C 的 resume 和执行结果

# ③ 实际执行工具
result_C = await handler(request)

# -------- 崩溃窗口 2 --------
# 文件已经修改
# 但工具结果尚未持久化

# LangGraph 将工具输出记录到当前 Task
task_C.writes.append(("messages", result_C))

# ④ Task 完成，提交该任务的写入
loop.put_writes(task_C.id, task_C.writes)

# -------- 崩溃窗口 3 --------
# C 的结果已经实际持久化
# 但尚未生成 CP28
```

窗口 3 以异步数据库写入实际完成为前提，并非调用 put_writes() 返回就一定已经落盘。


loop.put_writes() 的简化内部逻辑：

```python
def put_writes(self, task_id, writes):
    # 普通任务：移除内存列表中该任务的旧写入
    self.checkpoint_pending_writes = [
        w for w in self.checkpoint_pending_writes
        if w[0] != task_id
    ]
    # 将 (channel, value) 转成 (task_id, channel, value)
    self.checkpoint_pending_writes.extend(
        (task_id, channel, value)
        for channel, value in writes
    )
    # 提交 Checkpointer 持久化（可能异步）
    checkpointer.put_writes(config, writes, task_id)
```

这里省略特殊 channel 去重、过滤及异步调度。内存中替换 C 的旧写入，不等于删除数据库中的历史中断记录。

```mermaid
flowchart TD
    T["C 的 Task.writes：resume + messages"]
    T -->|loop.put_writes| P["checkpoint_pending_writes<br/>(A, messages, result_A)<br/>(B, messages, result_B)<br/>(C, __resume__, response)<br/>(C, messages, result_C)<br/>(D, messages, result_D)"]
    P -->|Checkpointer 持久化| DB[(CP27 的 writes 表)]
    T -->|保留供汇总| R[apply_writes]
    A[A.writes] --> R
    B[B.writes] --> R
    D[D.writes] --> R
    R --> M[add_messages]
    M --> CP28[CP28：7 条消息]
```

图中公共列表省略四份 prepare 子任务结果。C 的旧中断写入在内存列表中被替换，数据库中仍保留历史中断记录。

注意两条路径的区别：持久化走 put_writes()，更新 State 走 apply_writes()。后者读取各个 Task.writes，而不是直接拿数据库 writes 表做 reducer。

### 三个崩溃窗口

这里有三个先后发生的事件：

1. 审批决定落盘：tool_approvals 中 C 为 approve。
2. 实际工具执行：文件发生修改。
3. 工具结果落盘：writes 中出现 C 的 messages 和 __resume__，随后推进 Checkpoint。

**三个事件并不是一个跨数据库与文件系统的原子事务。** 文件已经修改，进程仍可能在工具结果持久化前退出；C 的结果已经持久化，也可能尚未生成 CP28。具体恢复故障留给案例文章展开。

| 持久化状态 | 窗口 1 | 窗口 2 | 窗口 3 |
|---|---|---|---|
| C 的 approve | 有 | 有 | 有 |
| 文件修改 | 未发生 | 已发生 | 已发生 |
| C 的 __resume__ | 无 | 无 | 有 |
| C 的 messages 写入 | 无 | 无 | 有 |
| 最新 Checkpoint | CP27 | CP27 | CP27 |

### 数据库记录变化

C 调用 write_file，文件发生实际修改，工具返回 ToolMessage C。正常路径中，LangGraph 将 C 的 __resume__ 和 messages 作为同一个任务的写入集合提交。原 __interrupt__ 仍保留在数据库中。

| task_id（简写） | channel | value | 相对等待阶段 |
|---|---|---|---|
| A、B、C、D 各自的 prepare 子任务 | `__return__` | 四份原审批计划 | 不变 |
| A | messages | ToolMessage A | 不变 |
| B | messages | ToolMessage B | 不变 |
| C | `__interrupt__` | 原审批载荷 | 不变 |
| C | `__resume__` | approve | 新增 |
| C | messages | ToolMessage C | 新增 |
| D | messages | ToolMessage D | 不变 |

四个外层工具任务均已得到结果，LangGraph 调用 apply_writes()，通过 messages 的 reducer 将四条 ToolMessage 合并到原有三条消息中。

```python
def after_tick(self):
    apply_writes(
        self.checkpoint,
        self.channels,
        self.tasks.values(),
        ...
    )
    # add_messages: 3 + 4 = 7 条消息
    self.checkpoint_pending_writes.clear()
    self._put_checkpoint(...)  # 保存 CP28
```

```mermaid
flowchart TD
    CP27[CP27：System / Human / AI] --> R[apply_writes + add_messages]
    A[ToolMessage A] --> R
    B[ToolMessage B] --> R
    C[ToolMessage C] --> R
    D[ToolMessage D] --> R
    R --> CP28[CP28：原 3 条 + 4 条工具消息]
```

checkpoints 新增 CP28：

| checkpoint_id | parent_checkpoint_id | messages 数量 | 内容 |
|---|---|---:|---|
| CP27 | CP26 | 3 | System、Human、AI[A,B,C,D] |
| CP28 | CP27 | 7 | 原三条 + ToolMessage A、B、C、D |

合并后的消息历史：

```text
CP28
messages (7 条)
├── SystemMessage
├── HumanMessage
├── AIMessage[A,B,C,D]
├── ToolMessage A
├── ToolMessage B
├── ToolMessage C
└── ToolMessage D
```

CP27 并没有被 UPDATE 成 CP28，而是新增了一份快照。内存中的 checkpoint_pending_writes 被清空，数据库中的 CP27 历史 Writes 不会因此 DELETE。

Agent 进入下一次模型请求前的中间件，模型获得完整工具结果并生成最终回答。后续节点继续产生 Checkpoint，Worker 正常结束后更新 R2 为 success。

```python
response = await model.ainvoke(messages)     # M2，输入 7 条消息
messages = add_messages(messages, response) # 假设直接回答：8 条
# 后续节点保存 Checkpoint
# Worker 更新 R2 为 success
```


### 从代码层面看整个循环

将前面的细节收起来，LangGraph 的核心调度过程可以理解为：

```python
while loop.tick():
    # 1. 准备当前阶段的 Task
    # 2. 恢复已经完成的 Task 结果
    # 3. 执行尚未完成的 Task
    await runner.atick(loop.tasks.values())

    # 4. 汇总 Task.writes
    # 5. 更新 State
    # 6. 清理当前 Pending Writes
    # 7. 保存下一份 Checkpoint
    loop.after_tick()
```

这是正常完成阶段的简化循环；遇到 interrupt 时当前阶段不会正常推进到下一份完整快照。

## 6. 用户拒绝会改变什么

从第 3 节同一个等待现场出发，仅将 option_id 从 approve 改为 reject。Gateway 同样消费 R1 并启动 R2，LangGraph 同样复用 A、B、D 的结果和 C 的审批计划。区别是 _decide() 记录 reject 后直接返回拒绝 ToolMessage，不调用实际工具。

| 位置 | approve | reject |
|---|---|---|
| tool_approvals 中 C | approve | reject |
| C 的实际文件修改 | 执行 | 不执行 |
| CP27 的 C.__resume__ | approve | reject |
| CP27 的 C.messages | 工具执行结果 | 拒绝 ToolMessage |
| CP28 的 messages | 7 条 | 7 条 |
| A、B、D 的原结果 | 复用 | 复用 |

拒绝不是让 C 永远停在中断状态，而是让它以一条拒绝结果完成本次工具任务。模型仍然能够继续推理。

## 7. 从数据库反查执行现场

假设接手一个故障现场，只知道 thread_id=T1。

先查 runs，发现 R1 success、R2 running；再查 tool_approvals，发现 C 已 approve；然后读取最新 Checkpoint CP27，检查对应 Writes，发现 A、B、D 有 messages，而 C 只有中断，没有 messages 或 __resume__。

此时能确定：

- Gateway 已消费原审批。
- C 的批准决定已经记录。
- A、B、D 的结果已经持久化。
- C 的工具结果尚未持久化，是否实际执行需要检查文件或外部回执。

如果 C 已有 messages、最新 Checkpoint 仍是 CP27，则 C 的结果已保存，但尚未看到下一份完整快照。不能仅凭 CP27 的三条消息认定四个工具都没有执行。

整个正常路径：

| 时间点 | runs | tool_approvals（C） | checkpoints | CP27 的关键 Writes |
|---|---|---|---|---|
| 工具开始前 | R1 running | 无 | CP27，3 条消息 | 尚无本批结果 |
| 等待审批 | R1 waiting_for_input | 无 | CP27，3 条消息 | 4 计划 + ABD 结果 + C 中断 |
| 批准并恢复 | R1 success，R2 running | approve | CP27，3 条消息 | 同上 |
| C 结果已持久化 | 同上 | approve | CP27，3 条消息（若尚未推进） | 再增加 C resume 和结果 |
| 工具阶段完成 | 同上 | approve | CP28，7 条消息 | CP27 历史写入保留 |
| 最终回答完成 | R1、R2 success | approve | 后续快照（假设直接回答：8 条消息） | 历史写入保留 |

整个教学场景共经历 **1 个 Thread、1 个用户任务、2 个 Run、2 次模型请求、1 个工具批次、4 个实际工具调用**（假设 M2 直接回答）。

正常路径主要发生 INSERT 和 UPDATE，没有因为完成工具阶段而删除旧 Checkpoint 或历史 Writes。异步持久化下，逻辑执行进度可能领先于数据库。

### 源码与实验

- [Worker 收集审批请求](https://github.com/bytedance/deer-flow/blob/64c63b17dd4e060f3cb8dbc69d5476f9439329d1/backend/packages/harness/deerflow/runtime/runs/worker.py#L1848-L1863)
- [Gateway 审批校验](https://github.com/bytedance/deer-flow/blob/64c63b17dd4e060f3cb8dbc69d5476f9439329d1/backend/app/gateway/hitl_approval.py#L299-L384)
- [RunManager 消费审批](https://github.com/bytedance/deer-flow/blob/64c63b17dd4e060f3cb8dbc69d5476f9439329d1/backend/packages/harness/deerflow/runtime/runs/manager.py#L1707-L1799)
- [审批决定记录](https://github.com/bytedance/deer-flow/blob/64c63b17dd4e060f3cb8dbc69d5476f9439329d1/backend/packages/harness/deerflow/approvals/runtime.py#L85-L104)
- [历史实验采集脚本](../../explorations/approval-recovery/experiments/crash-matrix/probe.py) · [实验矩阵](../../explorations/approval-recovery/experiments/crash-matrix/matrix.csv)

历史实验摘要过滤了 allow 决定，C 决定列表为空不能解释为整个审批表没有记录。
