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

### Checkpoint 不只是聊天记录

Checkpoint 保存的是图执行状态，不只是 messages。原始实验中观察到了 messages、thread_data、uploaded_files、durable_context_snapshot、background_tasks 等业务状态，以及内部调度信息。

从理解恢复机制的角度，可以把一份 Checkpoint 及其存储元数据拆成以下几类信息：

| 信息 | 用途 |
|---|---|
| Channel 的状态值 | 还原消息历史和其他业务状态 |
| Channel 版本与节点已见版本 | 帮助判断哪些更新已经被处理、哪些节点需要调度 |
| 待执行任务相关信息 | 还原下一阶段的工作 |
| Checkpoint ID、父 Checkpoint ID | 定位存档及其历史关系 |
| 执行步骤等元数据 | 描述该存档的执行位置 |

这是一份逻辑结构说明，不是 SQLite 的完整列定义。部分信息属于 Checkpoint 内容，部分由 Checkpointer 作为关联元数据保存。

我们把工具执行前的 Checkpoint 称为 CP27。这个编号来自原始实验中的讲解标记，不是数据库实际使用的 checkpoint_id。

此时 messages 中有三条消息：

| 顺序 | 类型 | 内容 |
|---|---|---|
| 1 | SystemMessage | 系统提示 |
| 2 | HumanMessage | 检查目录并修改配置文件 |
| 3 | AIMessage | tool_calls = [A, B, C, D] |

CP27 记录的是即将进入工具阶段的状态。四个工具调用已经存在，但还没有任何工具结果合并进这份快照。

### 为什么已经持久化的 Writes 仍然叫 Pending？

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

这里有两类值得区分的任务：外层工具任务，以及审批中间件通过 LangGraph @task 包装的审批准备工作。后者的返回值也可以被保存，以便恢复时复用审批计划。具体审批逻辑留到下一篇。

回到 Writes。上一节讲过 Task ID 与 Channel 的关系：Task ID 标识哪次执行产生了更新，Channel 标识更新的目标。这里正好能看到它们在持久化中的用途。

```mermaid
flowchart TD
    CP[CP27: 工具执行前状态] --> A[Task A]
    CP --> B[Task B]
    CP --> C[Task C]
    CP --> D[Task D]
    A --> WA[保存 ToolMessage A]
    B --> WB[保存 ToolMessage B]
    C --> WC[保存 interrupt]
    D --> WD[保存 ToolMessage D]
    WA --> W[(CP27 对应的 Writes)]
    WB --> W
    WC --> W
    WD --> W
```

**Pending 指尚未完成当前步骤的状态汇总，不是指数据尚未写入数据库。** 一条 Pending Write 完全可以已经持久化。

也就是说，此时 CP27 原始快照仍然只有三条消息，但数据库已经保存了另外三个工具的结果。系统不必通过重新执行 A、B、D 来重新获取这些结果。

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

前面用 CP27 和 CP28 的完整消息列表讲解，是为了理解逻辑状态。但逻辑上的完整状态不代表每份存档在物理存储中都必须重复保存所有内容。

Full 与 Delta 是原始实验使用的两种 Checkpoint 存储模式。这里先解释它们的基本区别，不把教学示例当成 DeerFlow 的实际序列化格式。

假设一个消息 Channel 连续经历三次更新：

| 逻辑存档 | 完整消息状态 |
|---|---|
| CP27 | System、Human、AI |
| CP28 | System、Human、AI、Tool A/B/C/D |
| CP29（教学示例） | System、Human、AI、Tool A/B/C/D、AI final |

如果每次都保存完整状态，那么前面已经存在的消息会被反复存储。如果采用增量方式，就可以在适当的基准快照基础上保存变化，读取时再还原完整状态。

```mermaid
flowchart TD
    subgraph Full[完整快照思路]
        F1[CP27: S H AI]
        F2[CP28: S H AI + ABCD]
        F3[CP29: S H AI + ABCD + Final]
        F1 --> F2 --> F3
    end
    subgraph Delta[增量存储思路]
        D1[基准状态: S H AI]
        D2[变化: ABCD]
        D3[变化: Final]
        D1 --> D2 --> D3
    end
```

Delta 的价值在于减少不断增长的状态被重复存储的开销，代价是读取时可能需要重建状态。具体哪些 Channel 使用增量、基准快照如何选择以及记录如何编码，取决于实现；原始讨论没有提供足够细节来还原完整物理格式。

尤其要区分两种看起来都像“增量”的东西：

| 概念 | 解决的问题 |
|---|---|
| Delta Checkpoint | 已有执行存档中的状态怎样更高效地保存与还原 |
| Pending Writes | 当前执行步骤还没完成时，怎样记住各个任务已经产生的更新 |

即使使用 Full 模式，也需要 Pending Writes。即使使用 Delta 模式，也不能把尚未完成的任务阶段直接视为已经提交的下一份 Checkpoint。

原始研究对 Full 和 Delta 都进行了故障注入。在四个工具结果已经持久化、下一份 Checkpoint 尚未保存的场景下，两种模式均能在重启后的会话查询中读取结果，也均出现了后续普通新输入未继承这些结果的问题。

因此，至少在该实验中，问题并非 Delta 特有的存储缺陷。完整实验矩阵和修复过程留给案例复盘。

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
