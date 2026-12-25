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

- Checkpoint：保存图在某个执行边界的状态和继续执行所需的信息。
- Writes：保存与具体任务关联的写入结果，使同一 Super-step 中已经完成的工作不必等其他任务一起完成才有机会落盘。

这两种记录共同构成了执行现场，而不是两份完全相同的消息历史。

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

这里省略了实际调度 Channel、任务信息及其版本记录，因此这份 JSON 不能直接用于恢复执行。CP27 也是我们给实验存档起的简称，不是真实 checkpoint_id。

- `v` 是 Checkpoint 格式版本，`id` 是存档 ID，`ts` 是生成时间。
- `channel_values` 保存各 Channel 的内容，例如三条消息、上传文件等，也可以包含内部调度信号。
- `channel_versions` 记录 Channel 的更新版本；`versions_seen` 记录各节点已经见过的版本。它们主要服务于 LangGraph 自身的调度，而不是业务数据。

为什么需要后两个字段？从最简单的调度器想起：如果只有 A → B，执行完 A 后查一张边关系表就能找到 B。但当多个节点并行执行、汇合或循环时，调度器还需要知道哪些输入已经更新、哪些更新已经被消费。LangGraph 用 Channel 统一表达业务数据和调度信号。

例如 `add_edge("A", "B")` 在编译时为 A 配置向 `branch:to:B` 写入信号的逻辑，并为 B 配置对应的触发条件。A 不需要直接调用 B，B 也不是一个独立运行的监听线程，而是由调度器检查触发条件。假设信号连续两次都是 None，仅比较值就无法区分两次写入；如果 Channel 版本从 2 增加到 3，而 B 的 `versions_seen` 仍是 2，就可以识别新更新。实际调度还会检查 Channel 是否可用等条件。

所以 Checkpoint 不仅保存业务 State，还保存恢复调度所需的信息。完整的节点调度机制参见[上一篇](../langgraph/execution.md)。

Checkpointer 还会保存 thread_id、父 Checkpoint ID 和 step 等关联信息，用于定位会话、历史存档及执行步骤；这些不一定都在上面的 JSON 内。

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

审批准备子任务和外层工具 Task 有各自的任务标识。审批流程下一篇再展开。

这些记录都关联 CP27。在 CP28 生成之前，它们就是 Pending Writes。CP28 生成后，旧记录仍可保留在 writes 表中，但从 CP28 继续执行时，它们不再是当前的 Pending Writes。

此时 CP27 仍然只有三条消息，A、B、D 的结果却已经保存到数据库。恢复执行时不必重新运行这三个工具来获取结果。


## 2. 从 CP27 到 CP28

上面已经看到了数据库里的 Writes，但执行循环真正合并状态时，使用的却是 Task.writes。两者之间还有一个内存列表 checkpoint_pending_writes。沿着一次审批恢复来看这三个位置分别什么时候写入、什么时候读取。

下面的代码是根据 [LangGraph 当前主分支 _loop.py](https://github.com/langchain-ai/langgraph/blob/main/libs/langgraph/langgraph/pregel/_loop.py) 提炼的示意，历史实验使用的 1.2.14 尚未逐行重新核对。为了突出外层四个工具 Task，暂时省略审批准备子任务、内部控制写入和异步落盘的时间差。

### 第一阶段：A、B、D 完成，C 等待审批

CP27 已经保存，调度器创建四个 Task。刚开始时，每个 Task 的 writes 都为空，当前 Checkpoint 的公共列表也为空。

假设 A 最先执行完毕，它产生一条 messages 写入：

```python
# Task A 自己的写入
task_A.writes = [("messages", msg_A)]

# loop 维护的公共列表
checkpoint_pending_writes = [
    ("A", "messages", msg_A)
]
```

数据库则保存关联 CP27、Task A 的记录。Task.writes 已经知道自己属于 A，所以不需要在每条记录中再保存 Task ID；公共列表汇集了不同任务的写入，因此需要 Task ID；数据库还需要 Checkpoint 等关联信息。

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

也就是说，公共列表不是等到恢复时才创建的，它在正常执行期间就随着任务结果更新。数据库的写入也由这一过程触发。

等 B、D 完成，C 触发 interrupt，三个位置的逻辑内容如下（不是运行时对象的逐字 dump）：

| 位置 | 内容 |
|---|---|
| Task.writes | A、B、D 各自的 ToolMessage；C 未完成 |
| checkpoint_pending_writes | (A, messages, msg_A)、(B, messages, msg_B)、(D, messages, msg_D)、(C, __interrupt__, request) |
| 数据库 writes | 上述记录关联 CP27，另有审批准备子任务记录 |

此时还不能推进到 CP28。公共列表也能被用来识别尚未回答的中断，例如当前主分支的 _pending_interrupts() 就通过 read_task_statuses 读取这个列表，返回仍在等待回答的 interrupt ID。

### 第二阶段：新 Run 恢复 C

原 Run 已结束，假设进程也重启了。原来的 Task 对象和公共列表都不再存在，数据库记录仍然保留。

用户批准 C 后，新 Run 加载 CP27 和它的 Pending Writes。这里才是公共列表在恢复中的关键用途：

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

prepare_next_tasks 根据 Checkpoint 和相关写入准备任务。随后 _reapply_writes_to_succeeded_nodes 读取公共列表，把已完成任务的输出恢复到各自的 Task.writes：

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

数据库没有因为这次加载而改变。公共列表在这里起到了从持久化记录到具体 Task 的桥梁作用。

为什么不直接从数据库恢复到 Task.writes？完全可以设计一个这样的引擎。但 LangGraph 的任务准备、中断状态判断、动态任务创建和结果复用都需要访问当前阶段的写入，因此维护一个公共列表，而不是让这些逻辑各自查询数据库。这个列表也能容纳不直接对应当前外层 Task 的记录。

### 第三阶段：C 完成，生成 CP28

C 执行成功后，产生 __resume__ 和 ToolMessage 等写入。对普通 Task，前面的 put_writes 会先移除公共列表中属于该 Task 的旧记录，再加入本次提交的写入。因此 C 旧的 __interrupt__ 不一定还在公共列表里；原始实验中，数据库却仍保留了中断记录，并新增了恢复和工具结果记录。

这说明公共列表是当前执行阶段的工作记录，不是数据库的逐条镜像。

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

apply_writes 读取的是 Task.writes，不是直接重新查询数据库，也不是直接把公共列表里的所有记录合并进 State。恢复阶段已经将可复用的任务结果填入 Task.writes，因此无论任务是本次执行完成还是从旧记录恢复，都可以通过同一套合并逻辑更新 Channel。

对于 messages，Reducer 将原来的三条消息和四条工具结果合并为七条。

为什么这里要清空公共列表，而不是清空 Task？下一次调度会通过 prepare_next_tasks 创建新的任务集合，替换 self.tasks；但 checkpoint_pending_writes 是跨 tick 存在的成员变量，下一次任务准备仍然会读取它。因此当前阶段结束时需要清空，让下一阶段从自己的写入记录开始。

这不是说不清空就必然重复合并旧结果：恢复时还有 Task ID 匹配等机制，具体故障没有做删除 clear 的对照实验。可以确定的是，清空是当前阶段结束时的生命周期管理，不会删除数据库中的历史 Writes。

| 时刻 | Task.writes | 公共列表 | 数据库 |
|---|---|---|---|
| C 完成 | 四个工具结果 | 当前阶段更新后的记录 | CP27 + 已保存 Writes |
| apply_writes | 用于合并状态 | 尚未清空 | 最新 CP 可能仍是 CP27 |
| clear | 不要求立即清空 | 空 | 历史 Writes 保留 |
| _put_checkpoint 完成持久化 | 下一阶段将替换任务集合 | 空 | CP28，7 条消息 |

这里的内存推进和数据库提交并不是同一个原子操作。异步持久化允许四个工具结果已经落盘，但 CP28 还没保存。这正是下一节的故障窗口。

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

这不是实际 API 签名，而是省略任务准备等细节的示意。关键是查询不会调用 _put_checkpoint。返回的是 StateSnapshot，而不是一份具有新 checkpoint_id 的 CP28。

因此查询得到七条消息，数据库最新 Checkpoint 仍然是 CP27。如果 C 还在等待审批，查询也可以呈现六条消息，而不意味着当前 Super-step 已经结束。

### 继续执行：Resume

```python
# 对尚待审批的任务提交决定
graph.invoke(Command(resume=decision), config)

# 对没有待回答中断、仅需继续已有执行的场景
graph.invoke(None, config)
```

这里需要区分两种情况：上一节 C 等待审批时才需要提供审批决定；本节四个工具都已完成，不应再假设需要批准 C。

继续已有执行的路径可以按上一节的机制加载 Pending Writes、恢复已完成 Task 的输出，并推进执行循环。四个成功结果不需要为了重新获得输出而再次执行工具，当前 Super-step 完成后即可生成 CP28。这里描述的是正常恢复机制，并非声称历史 DeerFlow Gateway 在这个崩溃窗口提供了对应的 Resume HTTP 接口，或已经针对该接口做了对照实验。

### 接收新消息：New Input

```python
graph.invoke({"messages": [new_message]}, config)
```

这是另一条执行路径，不等于继续旧任务。原始故障实验中，普通新输入未正确继承 CP27 下四个已完成的工具结果：模型后来收到的是 DanglingToolCallMiddleware 补出的错误占位消息，而不是实际成功结果。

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

查询和执行是独立调用。查询返回的七条消息不会自动成为下一次 Run 的初始状态。数据库里存在结果、查询可以还原结果、下一次执行正确继承结果，是三件不同的事。

这就是 [Issue #9738](https://github.com/bytedance/deer-flow/issues/9738) 和 [PR #9740](https://github.com/bytedance/deer-flow/pull/9740) 的出发点。具体故障定位和修复留给案例复盘。

## 4. Full 与 Delta

假设 CP27 有三条消息，CP28 增加四条工具消息，CP29 增加模型最终回答。

Full 模式每次保存完整的 messages；Delta 模式可以复用已有 Writes，只在部分 Checkpoint 中保存该 Channel 的完整快照。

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

这就是 writes 表的另一个用途：除了保存当前步骤的任务进度，还能作为 DeltaChannel 重建历史状态的增量来源。不需要为相同的业务更新再维护一套独立增量日志。这里说的是 DeltaChannel 对相应 Channel 写入的复用，并不是把审批、中断等所有记录都追加到 messages。

根据本次讨论对 LangGraph 当前主分支的源码核查，DeltaChannel 的默认快照间隔为 100 个有写入的 Super-step，另有 5000 个 Super-step 的兜底间隔。快照是以 Channel 为单位保存的，不是整个 Checkpoint 一起切换模式。参见 [DeltaChannel 源码](https://github.com/langchain-ai/langgraph/blob/main/libs/langgraph/langgraph/channels/delta.py)。这些阈值尚未针对历史实验使用的 LangGraph 1.2.14 重新核实，不能直接视为该版本的配置。

即使使用 Full 模式，也需要 Pending Writes：CP28 尚未生成时，已经完成的工具结果仍然需要单独保存。

上一节的故障实验在 Full 和 Delta 两种模式下均复现，因此不是 Delta 特有的存储缺陷。

下一篇回到工具 C，进一步讨论审批计划、interrupt、resume、节点重新执行，以及审批决定与实际工具执行之间的关系。四张数据库表的具体字段和完整业务时间线则放到独立的数据库文章中。

---

本文主要整理原始对话中的 CP27/CP28 实验、执行循环源码分析、查询状态还原讨论以及 Full/Delta 对照实验。研究版本为 [64c63b1](https://github.com/bytedance/deer-flow/commit/64c63b17dd4e060f3cb8dbc69d5476f9439329d1)。代码和存储示意均为讲解用途，未重新运行历史实验；通用持久化概念可参照 [LangGraph Persistence](https://docs.langchain.com/oss/python/langgraph/persistence)。
