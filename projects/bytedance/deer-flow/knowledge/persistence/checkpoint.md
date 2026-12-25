# Checkpoint 与状态恢复：已经执行的任务如何被记住？

## 目录

- [1. Checkpoint 与 Writes](#1-checkpoint-与-writes)
- [2. 从 CP27 到 CP28](#2-从-cp27-到-cp28)
- [3. 崩溃后的查询与执行恢复](#3-崩溃后的查询与执行恢复)
- [4. Full 与 Delta](#4-full-与-delta)

## 1. Checkpoint 与 Writes

在[LangGraph 执行机制](../langgraph/execution.md)中，我们已经知道图引擎如何调度 Task、通过 Channel 接收更新，并在 Super-step 的边界合并状态。

现在考虑一个问题：如果 Agent 运行到一半，进程退出了，重新启动之后怎样知道自己执行到了哪里？

仍然使用前面的例子。用户要求检查项目目录并修改配置文件，模型返回四个工具调用：

| 工具 | 操作 | 审批策略 |
|---|---|---|
| A | 查看目录 | 自动允许 |
| B | 查看目录 | 自动允许 |
| C | 写入文件 | 人工审批 |
| D | 查看目录 | 自动允许 |

假设 A、B、D 已经执行完成，C 正在等待用户批准。用户可能明天才回来，期间服务器甚至可能重启。

如果系统只保存了工具执行前的 State，那么重启后它知道模型要求执行四个工具，却不知道其中三个已经完成。如果必须等全部工具完成才能保存，又无法记录 C 等待审批期间的进度。

因此 LangGraph 需要两种不同粒度的持久化记录：

- **Checkpoint：保存执行边界的状态与调度信息。**
- **Writes：保存单个任务的写入结果。** A、B、D 不必等 C 完成才能落盘。

### CP27 里面有什么？

假设模型刚刚返回 A、B、C、D 四个工具调用，此时保存 CP27。下面用真实字段名展示一份简化的 Checkpoint JSON，消息内容、ID 和版本号均为教学示例，并非实验数据库原始记录。

```json
{
  "v": 4,
  "id": "CP27",
  "ts": "2026-12-24T10:00:00Z",
  "channel_values": {
    "messages": [
      {"type": "system", "content": "你是一个助手"},
      {"type": "human", "content": "检查目录并修改配置文件"},
      {"type": "ai", "tool_calls": ["A", "B", "C", "D"]}
    ],
    "uploaded_files": [],
    "thread_data": {},
    "background_tasks": []
  },
  "channel_versions": {
    "messages": 5
  },
  "versions_seen": {}
}
```

- `v`、`id`、`ts`：格式版本、存档 ID、生成时间。
- `channel_values`：各 Channel 的内容，包括业务数据和内部调度信号。
- `channel_versions`：各 Channel 的最新版本。
- `versions_seen`：各节点已经见过的 Channel 版本。

**为什么调度需要版本号？**

如果只有 X → Y，执行完 X 后查边关系表就能找到 Y。但在并行、汇合和循环中，调度器还需要知道哪些输入发生了新变化。LangGraph 用 Channel 统一表达业务数据和调度信号。

假设图中有两个节点 X → Y（与前面的四个工具 Task 无关）。编译 `add_edge("X", "Y")` 后，X 向 `branch:to:Y` 写入信号，Y 以该 Channel 为触发条件。

假设 X 已经触发过一次 Y，现在 X 再次写入 None：

| 字段 | 第一次写入后，Y 已运行 | 第二次写入后，Y 尚未运行 |
|---|---|---|
| 写入的信号 | None | None |
| channel_versions 中该 Channel 的版本 | 2 | 3 |
| versions_seen 中 Y 已见过的版本 | 2 | 2 |

**两次写入的值相同，但版本不同。**

调度器据此识别新更新，并结合 Channel 可用性决定是否调度 Y。**Checkpoint 保存这些版本信息，才能在重启后继续调度。**

Checkpointer 还保存 thread_id、父 Checkpoint ID 和 step 等关联信息。上面的 JSON 省略了内部调度字段，仅用于展示结构。

### CP27 到 CP28 之间的 Writes

当 A、B、D 完成、C 等待审批时，原始实验观察到了以下记录。这里沿用 CP27、A/B/C/D 等简化标识，省略真实 UUID、序列化内容及其他字段。

| checkpoint_id | 关联任务 | channel | value（简化） |
|---|---|---|---|
| CP27 | A 的审批准备任务 | __return__ | allow 审批计划 |
| CP27 | B 的审批准备任务 | __return__ | allow 审批计划 |
| CP27 | C 的审批准备任务 | __return__ | ask 审批计划 |
| CP27 | D 的审批准备任务 | __return__ | allow 审批计划 |
| CP27 | 工具 Task A | messages | ToolMessage A |
| CP27 | 工具 Task B | messages | ToolMessage B |
| CP27 | 工具 Task C | __interrupt__ | C 的审批请求 |
| CP27 | 工具 Task D | messages | ToolMessage D |

表中的 `channel` 不一定是业务 State 的字段：

- `__return__`：审批准备子任务的返回值，例如 C 的审批计划是 ask。恢复时可以复用该计划。
- `__interrupt__`：C 暂停时产生的审批请求信息。
- `messages`：工具执行完成后产生的 ToolMessage。

审批准备子任务与外层工具 Task 有各自的 Task ID。

**这些记录都关联 CP27。在 CP28 生成之前，它们就是 Pending Writes。** CP28 生成后，本例中的旧记录仍保留在 writes 表中，但不再是 CP28 的 Pending Writes。

此时 CP27 只有三条消息，A、B、D 的结果却已经落盘，恢复时可以直接复用。

## 2. 从 CP27 到 CP28

上面已经看到了数据库里的 Writes，但执行循环真正合并状态时，使用的却是 Task.writes。两者之间还有一个内存列表 `checkpoint_pending_writes`。沿着一次审批恢复来看这三个位置分别什么时候写入、什么时候读取。

以下代码根据 [LangGraph 当前主分支 _loop.py](https://github.com/langchain-ai/langgraph/blob/main/libs/langgraph/langgraph/pregel/_loop.py) 简化，省略审批子任务和异步落盘细节。历史实验使用 1.2.14。

### 第一阶段：A、B、D 完成，C 等待审批

CP27 已经保存，调度器创建四个 Task。刚开始时，每个 Task 的 writes 都为空，当前 Checkpoint 的 `checkpoint_pending_writes` 也为空。

假设 A 最先执行完毕，它产生一条 messages 写入：

```python
# Task A 自己的写入
task_A.writes = [("messages", msg_A)]

# loop 维护的 checkpoint_pending_writes
checkpoint_pending_writes = [
    ("A", "messages", msg_A)
]
```

三个位置的记录粒度不同：

- `Task.writes`：`(channel, value)`，所属 Task 已知。
- `checkpoint_pending_writes`：`(task_id, channel, value)`，汇集当前阶段的任务写入。
- 数据库 `writes`：额外关联 Checkpoint ID，用于持久化与恢复。

当前主分支的 put_writes 对普通 Task 的处理可以简化成：

```python
def put_writes(self, task_id, writes):
    self.checkpoint_pending_writes = [
        w for w in self.checkpoint_pending_writes
        if w[0] != task_id
    ]
    self.checkpoint_pending_writes.extend(
        (task_id, c, v) for c, v in writes
    )
    # 在常规持久化模式下提交该任务的 writes
    # 省略过滤、特殊任务和异步提交逻辑
```

**正常执行时，`put_writes()` 更新 `checkpoint_pending_writes`，并触发数据库写入。**

等 B、D 完成，C 触发 interrupt，三个位置的逻辑内容如下（不是运行时对象的逐字 dump）：

| 位置 | 内容 |
|---|---|
| Task.writes | A、B、D 各自的 ToolMessage；C 未完成 |
| checkpoint_pending_writes | (A, messages, msg_A)、(B, messages, msg_B)、(D, messages, msg_D)、(C, __interrupt__, request) |
| 数据库 writes | 上述记录关联 CP27，另有审批准备子任务记录 |

C 尚未完成，不能推进到 CP28。此时 `_pending_interrupts()` 读取 `checkpoint_pending_writes`，通过 `read_task_statuses()` 找出仍待回答的 interrupt ID。

### 第二阶段：新 Run 恢复 C

原 Run 已结束，假设进程也重启了。原来的 Task 对象和 `checkpoint_pending_writes` 都不再存在，数据库记录仍然保留。

用户批准 C 后，新 Run 加载 CP27 和它的 Pending Writes。这里才是 `checkpoint_pending_writes` 在恢复中的关键用途：

```python
self.checkpoint_pending_writes = saved.pending_writes

self.tasks = prepare_next_tasks(
    self.checkpoint,
    self.checkpoint_pending_writes,
    ...
)

# 在允许复用旧写入的恢复路径中
self._reapply_writes_to_succeeded_nodes(self.tasks)
```

prepare_next_tasks 根据 Checkpoint 和相关写入准备任务。随后 _reapply_writes_to_succeeded_nodes 读取 `checkpoint_pending_writes`，把已完成任务的输出恢复到各自的 Task.writes：

```python
writes = (
    w for w in self.checkpoint_pending_writes
    if w[0] in tasks
)
for tid, status in read_task_statuses(writes).items():
    tasks[tid].writes.extend(status.output)
```

这里保留了当前主分支的关键匹配逻辑。未完成的中断任务不会被当作成功任务填入输出。

| 任务 | 恢复后的 Task.writes | 接下来 |
|---|---|---|
| A | messages: msg_A | 复用结果 |
| B | messages: msg_B | 复用结果 |
| C | 未完成，尚无工具结果 | 恢复执行 |
| D | messages: msg_D | 复用结果 |

**`checkpoint_pending_writes` 的核心用途之一：将数据库中的写入恢复到对应的 Task.writes。** 此次加载不改变数据库。

为什么需要 `checkpoint_pending_writes`？除了恢复任务结果，任务准备、中断判断、动态任务创建也需要读取当前阶段的写入。统一维护一份内存记录，就不必让这些逻辑分别查询数据库。

### 第三阶段：C 完成，生成 CP28

C 执行成功后，产生 `__resume__` 和 ToolMessage。此时 `put_writes()` 会替换 `checkpoint_pending_writes` 中 C 的旧写入，而实验数据库仍保留原来的 `__interrupt__`，并新增恢复与工具结果记录。

**`checkpoint_pending_writes` 中 C 的旧写入已被替换，而数据库仍保留 C 的中断记录。**

四个任务均得到处理后，执行循环可以推进：

```python
while loop.tick():
    await runner.atick(tasks)
    loop.after_tick()
```

after_tick 的核心逻辑如下，省略输出事件、Delta 特殊处理和其他调度细节：

```python
def after_tick(self):
    apply_writes(
        self.checkpoint,
        self.channels,
        self.tasks.values(),
        ...
    )
    self.checkpoint_pending_writes.clear()
    self._put_checkpoint({"source": "loop"})
```

**`apply_writes()` 直接读取 Task.writes。** 无论工具结果来自本次执行，还是从数据库恢复，最终都进入 Task.writes，走同一套合并逻辑。

对于 messages，Reducer 将原来的 3 条消息与 4 条工具结果合并为 7 条。

**为什么清空 `checkpoint_pending_writes`，而不是 Task.writes？**

- `self.tasks`：下一次调用 `prepare_next_tasks()` 时，会直接被新的任务集合替换。
- `checkpoint_pending_writes`：跨 tick 存在的成员变量，下一次任务准备仍会读取，因此需要主动清空，隔离不同 Super-step 的写入记录。

这里清空的只是内存列表，**不会删除数据库中的历史 Writes。**

以下只展示四个工具的 messages 写入，省略审批相关写入。假设 CP28 落盘前尚未准备下一批 Task：

| 时刻 | Task.writes | checkpoint_pending_writes | 内存 messages Channel | 数据库最新 CP |
|---|---|---|---|---|
| C 完成 | A、B、C、D | A、B、C、D | 3 条 | CP27 |
| apply_writes 后 | A、B、C、D | A、B、C、D | 7 条 | CP27 |
| clear 后 | A、B、C、D | 空 | 7 条 | CP27 |
| CP28 落盘 | A、B、C、D | 空 | 7 条 | CP28 |

CP27 关联的历史 Writes 在本例中仍保留。

**故障窗口：** 异步持久化下，四个工具结果可能已经落盘，而 CP28 尚未保存。

## 3. 崩溃后的查询与执行恢复

假设四个工具都已执行成功，结果已持久化，但 CP28 尚未持久化时进程退出。

| 数据库记录 | 内容 |
|---|---|
| CP27 | System、Human、AI（3 条消息） |
| CP27 对应的 Writes | A、B、C、D 四个成功结果 |
| CP28 | 不存在 |

在原始 DeerFlow 实验中，服务器重启不会自动补跑原来的执行循环。此时查询会话却能看到七条消息，四个工具都显示成功。接下来分别看三种调用。

### 查询：get_state()

LangGraph 提供 graph.get_state(config) 和异步版本 graph.aget_state(config)。查询可以加载 CP27 及其 Pending Writes，在内存中还原状态。原始讨论中的逻辑示意是：

```python
state = load_checkpoint()
writes = load_pending_writes()
apply_writes(state, writes)
return state
```

**查询只在内存中还原 StateSnapshot，不生成新的 Checkpoint。** 上面是逻辑示意，实际实现还涉及任务准备。

因此查询能看到 7 条消息，数据库最新存档仍是 CP27。若 C 尚待审批，则可以看到 6 条。

### 继续执行：Resume

```python
# 对尚待审批的任务提交决定
graph.invoke(Command(resume=decision), config)

# 对没有待回答中断、仅需继续已有执行的场景
graph.invoke(None, config)
```

本节四个工具均已完成，因此使用 `invoke(None, config)` 表达继续执行，而不是再次批准 C。

**正常继续执行：** 加载 Pending Writes → 恢复 Task.writes → 合并状态 → 生成 CP28。已完成的工具不必重跑。

这里讲的是 LangGraph 的继续执行机制；历史 DeerFlow 实验验证的是下面的新输入路径。

### 接收新消息：New Input

```python
graph.invoke({"messages": [new_message]}, config)
```

**历史 Bug：新输入没有继承 CP27 下四个已完成的工具结果。** 模型后来收到的是 DanglingToolCallMiddleware 补出的错误占位消息，而非真实成功结果。

```mermaid
flowchart TD
    A["重启后：CP27（3 条）+ Writes（4 个结果）"]
    A --> B["get_state"]
    A --> C["继续已有执行"]
    A --> D["普通新输入：历史 Bug"]
    B --> E["还原 7 条消息，不保存 CP28"]
    C --> F["恢复 Task，合并结果并推进 Checkpoint"]
    D --> G["旧结果未继承，3 条旧消息 + 新消息"]
```

| 路径 | 四个工具结果 | 是否推进执行存档 |
|---|---|---|
| 查询 | 可读取 | 否 |
| 正常继续已有执行 | 可复用 | 是 |
| 历史异常的新输入路径 | 未继承 | 是，但状态缺失 |

**查询还原出的状态不会自动成为下一次 Run 的初始状态。** 这正是 [Issue #9738](https://github.com/bytedance/deer-flow/issues/9738) 与 [PR #9740](https://github.com/bytedance/deer-flow/pull/9740) 的出发点。

## 4. Full 与 Delta

假设 CP27 有三条消息，CP28 增加四条工具消息，CP29 增加模型最终回答。

**Full 与 Delta 的核心区别是全量快照的保存频率。**

- Full：每次保存完整的 messages。
- Delta：间隔若干步保存全量快照，中间复用 Writes 重建状态。

| Checkpoint | Full 保存的 messages | Delta 保存的 messages（示意） | 该 CP 关联的 messages Writes |
|---|---|---|---|
| CP27 | S、H、AI（3 条） | 全量：3 条 | A、B、C、D |
| CP28 | S、H、AI、A、B、C、D（7 条） | 不重复保存完整列表 | 最终回答 E |
| CP29 | 上述 7 条 + E（8 条） | 不重复保存完整列表 | 新消息 F |
| CP30 | 上述 8 条 + F（9 条） | 全量：9 条 | — |

S、H、AI 分别代表 SystemMessage、HumanMessage、AIMessage。这里假设每三次有写入的步骤保存一次全量快照，仅用于展示原理。

恢复 CP29 时，从 CP27 的全量 messages 开始，依次应用 CP27 的四条工具结果和 CP28 的最终回答，就能重建八条消息。CP29 自己关联的新消息 F 不属于 CP29 已完成的快照。

```mermaid
flowchart LR
    A[CP27 全量: 3 条] --> B[应用 CP27 Writes: ABCD]
    B --> C[应用 CP28 Writes: E]
    C --> D[重建 CP29: 8 条]
```

Delta 直接复用对应 Channel 的 Writes 重建历史状态，无须额外维护增量日志。

**Delta 的快照策略：**

- 每 100 个有写入的 Super-step 保存一次全量快照。
- 每 5000 个 Super-step 兜底保存一次。
- 以 Channel 为单位保存，而非整个 Checkpoint。

以上阈值来自 [LangGraph 当前主分支](https://github.com/langchain-ai/langgraph/blob/main/libs/langgraph/langgraph/channels/delta.py)。

**两种模式都需要 Pending Writes**，因为工具结果可能先于下一份 Checkpoint 持久化。

---

历史实验的 DeerFlow 版本： [64c63b1](https://github.com/bytedance/deer-flow/commit/64c63b17dd4e060f3cb8dbc69d5476f9439329d1)。参考： [LangGraph Persistence](https://docs.langchain.com/oss/python/langgraph/persistence)。
