# Checkpoint 与状态恢复：已经执行的任务如何被记住？

## 目录

- [1. 为什么只保存 State 还不够](#1-为什么只保存-state-还不够)
- [2. Checkpoint 和 Pending Writes 分别保存什么](#2-checkpoint-和-pending-writes-分别保存什么)
- [3. CP28 是怎样生成的](#3-cp28-是怎样生成的)
- [4. 为什么查询能看到结果却没有新 Checkpoint](#4-为什么查询能看到结果却没有新-checkpoint)
- [5. Full 与 Delta 的区别](#5-full-与-delta-的区别)
- [6. 恢复执行和接收新输入不是一回事](#6-恢复执行和接收新输入不是一回事)

## 1. 为什么只保存 State 还不够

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

## 2. Checkpoint 和 Pending Writes 分别保存什么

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

为什么需要后两个字段？简单举个独立于 CP27 的例子：定义 `add_edge("A", "B")` 后，编译器为 A 配置向 `branch:to:B` 写入信号的逻辑，并为 B 配置对应的触发条件。假设该 Channel 当前版本为 3，而 B 上次见到的是 2，调度器就能识别出新的触发信号。即使两次写入的值都是 None，也能区分两次更新。实际调度还会检查 Channel 是否可用等条件。这里不展开编译器和调度器的完整实现。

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

## 3. CP28 是怎样生成的

假设用户批准 C，C 正常执行完成。原始实验观察到 C 的工具结果和 __resume__ 写入随后出现在 CP27 对应的 Writes 中，原有的 __interrupt__ 记录也仍然存在。

现在四个工具都已经得到处理，图引擎可以完成当前 Super-step 的收尾工作。

在原始讨论中，我们曾专门追问生成 CP28 之前到底执行了什么代码。LangGraph 执行循环可以简化为：

```python
while loop.tick():
    await runner.atick(tasks)
    loop.after_tick()
```

runner 负责推进当前阶段的任务，after_tick 负责在具备推进条件时完成状态汇总等收尾工作。下面是原始源码分析中提炼的逻辑示意，不是可直接运行的 LangGraph 源码：

```python
def after_tick(self):
    # 收集当前阶段的任务写入
    writes = collect_writes(self.tasks)

    # 根据 Channel 的更新规则合并状态
    apply_writes(
        self.checkpoint,
        self.channels,
        self.tasks.values()
    )

    # 清理当前内存中的待处理写入
    self.checkpoint_pending_writes.clear()

    # 生成并提交下一份 Checkpoint
    self._put_checkpoint({"source": "loop"})
```

结合上一节的 Channel 和 Reducer，就能理解 apply_writes 的作用：它不是把四个任务的结果随便拼到某个字符串后面，而是按照对应 Channel 的更新规则应用状态变化。

对于 messages，结果是原有三条消息加上四条工具消息。

| 阶段 | 执行状态中的消息 | 数据库最新 Checkpoint |
|---|---|---|
| 工具阶段开始 | 3 条 | CP27 |
| A、B、C、D 结果均已保存 | 原有 3 条，另有 4 份待合并结果 | CP27 |
| 执行循环完成状态合并 | 7 条 | CP27（若新快照尚未落盘） |
| 新 Checkpoint 持久化完成 | 7 条 | CP28 |

这几个动作不是天然具有同一个数据库事务边界。原始实验配置下存在异步持久化，因此内存状态推进和实际数据库提交可能有时间差。

```mermaid
flowchart TD
    A[CP27 已持久化] --> B[四个工具产生结果]
    B --> C[Writes 已持久化]
    C --> D[apply_writes 合并状态]
    D --> E[生成并持久化 CP28]
    E --> F[准备下一次模型请求]
```

CP28 的 messages 逻辑上变成：

```text
SystemMessage
HumanMessage
AIMessage [A, B, C, D]
ToolMessage A
ToolMessage B
ToolMessage C
ToolMessage D
```

C 即使被拒绝，也可以产生表示拒绝的 ToolMessage。图任务已经得到处理与工具实际执行成功不是同一个概念。

还有一个容易误解的地方：清空内存中的 checkpoint_pending_writes，并不等于 DELETE 数据库中 CP27 对应的 Writes。原始实验中这些旧记录仍然保留。新 Checkpoint 的推进和历史数据清理是不同的操作。

## 4. 为什么查询能看到结果却没有新 Checkpoint

### 一个真实的崩溃窗口

现在把故障注入到上图中的 Writes 已持久化之后、CP28 持久化之前。

四个工具都执行成功了，结果也已经落盘，但进程突然退出。此时数据库仍然是：

| 存储位置 | 内容 |
|---|---|
| 最新 Checkpoint CP27 | System、Human、AI |
| CP27 对应的 Writes | Tool A、Tool B、Tool C、Tool D 的成功结果 |
| CP28 | 尚未持久化 |

服务器重新启动后，会不会自动生成 CP28？

在我们测试的 DeerFlow 路径中，不会。重启初始化了 Gateway、数据库连接等组件，但原来推进 LangGraph 的执行循环已经消失，并不会仅因为数据库存在这些结果就自动补跑 after_tick。

然而原始实验中，重启后查询会话却能看到七条完整消息，而且四个工具都显示成功。

这不是矛盾，因为查询和执行是两条不同的路径。

### 查询时还原的是状态视图

原始讨论中，查询逻辑被简化成下面几步：

```python
# 示意代码，不是实际 API
state = load_checkpoint()
writes = load_pending_writes()

apply_writes(state, writes)
return state
```

查询可以读取 CP27、结合已经保存的 Writes，在内存中还原当前状态。但它没有因此调用 _put_checkpoint 提交新的执行存档。

```mermaid
flowchart LR
    CP[(CP27: 3 条消息)] --> R[读取并合并]
    W[(Writes: 4 条结果)] --> R
    R --> V[查询视图: 7 条消息]
    V --> U[返回给调用方]
```

我们当时提出过一个很自然的理解：是不是相当于生成了 CP28，只不过它在内存里，没有持久化？

这个理解有助于入门，但严格来说，查询还原的是 StateSnapshot，即当前状态的视图，而不是正式生成一份拥有新 checkpoint_id 的 Checkpoint。两者的消息内容可以相同，但执行进度和存档身份并不相同。

| 操作 | 是否合并已有 Writes | 是否推进并提交新 Checkpoint |
|---|---|---|
| 正常执行循环完成当前步骤 | 是 | 是 |
| 查询当前会话状态 | 可以 | 否 |

同样，当 C 仍然等待审批时，CP27 的原始 messages 有 3 条，结合 A、B、D 的写入后可以呈现 6 条。读取视图并不意味着整个工具阶段已经完成。

这就是原始快照与读取时物化状态的区别。所谓物化，在这里指根据已有持久化记录计算出可供读取的状态，而不是一定要创建新的数据库记录。

## 5. Full 与 Delta 的区别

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

原始研究对 Full 和 Delta 都进行了故障注入。四个工具结果已经持久化、CP28 尚未保存时，两种模式均能在重启后的查询中读取结果，也均出现普通新输入未继承这些结果的问题。因此该实验中的问题并非 Delta 特有的存储缺陷，完整实验留给案例复盘。

## 6. 恢复执行和接收新输入不是一回事

有了 Checkpoint 和 Writes，是否就意味着任何后续调用都会自动从还原出的最新状态继续？

原始实验恰好说明不能这样理解。LangGraph 对恢复已有执行和处理普通新输入有不同的执行语义。

```python
# 恢复暂停的执行
graph.invoke(Command(resume=decision), config)

# 接收新的用户输入
graph.invoke({"messages": [new_message]}, config)
```

第一种调用的目标是继续尚未完成的图任务，例如恢复等待审批的 C。第二种调用则表示新的输入到达。两者可以使用同一个 Thread，但不能因此认为它们会以完全相同的方式处理旧任务和 Pending Writes。

在原始故障实验中，四个工具已经成功，CP27 对应的 Writes 也都存在。重启后查询能还原七条消息，但提交普通新输入时，新的执行状态没有继承这四条工具结果。

| 消息 | 查询还原状态 | 普通新输入后的异常状态 |
|---|---|---|
| System、Human、AI | 存在 | 存在 |
| Tool A/B/C/D | 存在 | 缺失 |
| 新 HumanMessage | 尚无 | 存在 |

这是特定研究版本中的实际异常行为，不是所有 LangGraph 应用都必然具有的行为。旧 Writes 仍然存在于数据库中，也不代表后续 Checkpoint 一定继承了它们。

这里先记住三件不同的事：任务结果已经持久化、读取时可以还原结果、后续执行正确继承结果。前两件事成立，并不能自动证明第三件事成立。

这也是我们后来研究 [Issue #9738](https://github.com/bytedance/deer-flow/issues/9738) 和 [PR #9740](https://github.com/bytedance/deer-flow/pull/9740) 的出发点。具体故障定位与修复不在本篇重复展开。

下一篇回到工具 C，进一步讨论审批计划、interrupt、resume、节点重新执行，以及审批决定与实际工具执行之间的关系。四张数据库表的具体字段和完整业务时间线则放到独立的数据库文章中。

---

本文主要整理原始对话中的 CP27/CP28 实验、执行循环源码分析、查询状态还原讨论以及 Full/Delta 对照实验。研究版本为 [64c63b1](https://github.com/bytedance/deer-flow/commit/64c63b17dd4e060f3cb8dbc69d5476f9439329d1)。代码和存储示意均为讲解用途，未重新运行历史实验；通用持久化概念可参照 [LangGraph Persistence](https://docs.langchain.com/oss/python/langgraph/persistence)。
