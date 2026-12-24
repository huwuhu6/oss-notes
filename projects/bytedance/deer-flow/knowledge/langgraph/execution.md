# LangGraph 的执行机制：从模型节点到并行任务

## 目录

- [1. Agent 为什么需要图执行引擎](#1-agent-为什么需要图执行引擎)
- [2. State、Node 与 Task](#2-statenode-与-task)
- [3. 四个工具如何进入同一个 Super-step](#3-四个工具如何进入同一个-super-step)
- [4. Channel 与 Reducer：并行结果如何汇总](#4-channel-与-reducer并行结果如何汇总)
- [5. 当一个任务暂停时，整个图如何继续](#5-当一个任务暂停时整个图如何继续)

## 1. Agent 为什么需要图执行引擎

在[系统架构](../architecture/overview.md)中，我们已经区分了 LangChain 和 LangGraph 的职责：前者组装模型、工具和中间件，后者负责推进 Agent 的执行过程。

前面几篇文章中，我们一直使用同一个例子：模型返回 A、B、C、D 四个工具调用，其中 A、B、D 是读取目录，C 是需要人工批准的文件写入操作。我们已经知道四个调用可以并行执行，C 等待审批并不阻止其他三个工具完成。

但这还留下了几个问题：谁负责把一条模型消息拆成四个任务？四个任务各自返回结果之后，谁负责把结果汇总到消息历史？为什么 C 暂停后，系统可以记住另外三个工具已经完成？

这些问题不是单纯的模型调用问题，而是执行引擎需要解决的问题。

```mermaid
flowchart TD
    W[Worker 驱动 Agent] --> G[LangGraph]
    G --> M[模型节点]
    M --> O[输出中间件]
    O --> Q{是否存在有效工具调用}
    Q -->|有| T[工具任务调度]
    Q -->|无| F[结束或按中间件决定继续]
    T --> A[工具 A]
    T --> B[工具 B]
    T --> C[工具 C]
    T --> D[工具 D]
    A --> J[状态汇总]
    B --> J
    C --> J
    D --> J
    J --> M
```

这是一张简化的逻辑图，不是 DeerFlow 编译后完整的节点列表。真实图中还有模型调用前后的多个中间件节点。

## 2. State、Node 与 Task

先区分图的三个组成概念。State 是图执行过程中维护的数据；Node 是图中定义的一段处理逻辑；Task 是一次具体被调度的节点执行实例。

例如，模型节点根据当前消息历史组织请求，返回新的 AIMessage。工具节点根据工具调用执行操作，返回 ToolMessage 等状态更新。它们不是直接互相传递整个 Python 进程，而是通过图的状态和调度机制协作。

在原始实验中，工具执行前的 Checkpoint 中观察到了这些状态字段：

| 字段 | 含义 |
|---|---|
| messages | 消息历史 |
| thread_data | 会话相关信息 |
| uploaded_files | 上传文件信息 |
| durable_context_snapshot | 持久化上下文 |
| background_tasks | 后台任务 |
| __pregel_tasks | 已调度的图任务相关内部信息 |

这里列的是实验中观察到的状态和内部调度字段，并不是要求业务代码自行定义的完整 State schema。

假设模型已经返回四个调用，当前 messages 可以简化为：

```text
HumanMessage: 检查目录并修改文件
AIMessage: tool_calls=[A, B, C, D]
```

系统提示及其他状态字段在这里省略。此时图中并不需要定义四个名为 A、B、C、D 的不同 Node。它可以使用同一个 tools 节点，为四个不同的输入分别创建任务。

| 概念 | 在本例中的含义 |
|---|---|
| Node | tools 节点的处理逻辑 |
| Task A | 使用 A 的参数执行 tools 节点 |
| Task B | 使用 B 的参数执行 tools 节点 |
| Task C | 使用 C 的参数执行 tools 节点 |
| Task D | 使用 D 的参数执行 tools 节点 |

这也是为什么节点数量与实际执行次数不能混为一谈。一个节点可以在同一轮图调度中产生多个任务，也可以在后续模型轮次中再次执行。

## 3. 四个工具如何进入同一个 Super-step

原始研究使用 LangChain 1.3.14、LangGraph 1.2.14。在当时的 Agent 工厂中，工具调用的分发逻辑如下：

```python
return [
    Send("tools", [tool_call])
    for tool_call in pending_tool_calls
]
```

Send 指定目标节点及其输入。这里不是将四个工具依次交给一个循环执行，而是为每个调用分别生成发往 tools 节点的任务。

```mermaid
flowchart TD
    M[完整模型响应] --> S[任务分发]
    S --> A[工具任务 A]
    S --> B[工具任务 B]
    S --> C[工具任务 C]
    S --> D[工具任务 D]
    A --> AA[审批通过]
    B --> BA[审批通过]
    C --> CA[需要人工审批]
    D --> DA[审批通过]
    AA --> AE[执行 A]
    BA --> BE[执行 B]
    CA --> I[interrupt 暂停 C]
    DA --> DE[执行 D]
    AE --> W[(保存中间结果)]
    BE --> W
    I --> W
    DE --> W
```

这张图沿用原始讨论中的调度图。它展示的是任务之间的逻辑关系，而不是线程数量或固定的执行顺序。

原始实验中记录到 B、D、A 依次进入工具，随后 D、B、A 依次完成，最后 Run 进入等待审批状态。模型输出的排列顺序既不保证工具启动顺序，也不保证完成顺序。如果 D 必须读取 C 写入后的文件，就不能依赖 D 在 tool_calls 中排在 C 后面。

这里引出 Super-step（超级步）。可以把它理解为图执行引擎的一次批量推进：选出当前可以运行的任务，让它们执行，收集更新，再推进下一批任务。

```mermaid
flowchart TD
    S1[模型节点] --> S2[输出中间件]
    S2 --> S3[工具调度]
    S3 --> A[A]
    S3 --> B[B]
    S3 --> C[C]
    S3 --> D[D]
    A --> J[汇总工具结果]
    B --> J
    C --> J
    D --> J
    J --> S5[下一次模型请求]
```

A、B、C、D 可以属于同一个 Super-step。这个概念与[模型请求和 Run](../agent/execution-model.md)不同：一次模型请求前后可以经过多个图步骤，而一个 Run 可以包含多次模型请求和许多图步骤。

原始实验从数据库中读取了以下部分记录，CP 序号为讲解方便重新标注：

| Checkpoint | 接下来准备执行的节点 | 消息数量 |
|---|---|---:|
| CP2 | KnowledgeScopeMiddleware | 1 |
| CP3 | ThreadDataMiddleware | 1 |
| CP5 | SandboxMiddleware | 1 |
| CP7 | LoopDetectionMiddleware | 2 |
| CP10 | ToolApprovalMiddleware.before_model | 2 |
| CP13 | model | 2 |
| CP14 | ClarificationMiddleware.after_model | 3 |
| CP16 | ModelLengthFinishReasonMiddleware | 3 |
| CP24 | ToolApprovalMiddleware.after_model | 3 |
| CP27 | 四个工具任务 | 3 |
| CP28 | 下一次模型请求前的中间件 | 7 |

可以看到，模型返回之后并没有立刻执行工具。多个中间件先后检查模型响应，直到 CP27 才进入四工具任务阶段。CP28 的消息数量增加了四条，正好对应四个工具处理结果。

## 4. Channel 与 Reducer：并行结果如何汇总

原始讨论已经观察到了四个工具向 messages 写入结果，但没有单独展开 Channel 和 Reducer 的定义。这里补充理解该实验所必需的 LangGraph 通用机制，不将下面的教学代码当作 DeerFlow 源码。

如果四个任务都读取同一份消息历史，各自追加自己的结果，然后分别把整份历史覆盖回去，会发生什么？

```text
原始历史 H = [Human, AI[A,B,C,D]]

A 返回 H + [ToolA]
B 返回 H + [ToolB]
D 返回 H + [ToolD]
```

如果简单采用最后一次写入覆盖前面的写入，就可能只留下 D 的结果。这不是我们希望看到的行为。

LangGraph 通过 Channel 管理状态值及其更新规则。Reducer 则用于定义同一个状态字段收到多个更新时如何合并。对于消息历史，常见的方式是使用 add_messages：

```python
from typing import Annotated, TypedDict
from langgraph.graph.message import add_messages
from langchain_core.messages import AnyMessage

class ExampleState(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
```

这是最小教学示例，不是完整的 DeerFlow State 定义。add_messages 通常会追加具有新消息 ID 的消息，并按消息 ID 更新已有消息。这里的消息 ID 与模型生成的 tool_call_id 不同，具体区别见[消息历史](../agent/messages.md)。

于是工具任务不需要各自返回完整历史，只需要提供自己的更新：

| 任务 | 对 messages 的更新（示意） |
|---|---|
| A | [ToolMessage A] |
| B | [ToolMessage B] |
| C | [ToolMessage C] |
| D | [ToolMessage D] |

图引擎在汇总时依据相应规则将这些更新合并到已有状态中。并不是每个字段都必须使用消息追加规则；不同 Channel 可以有不同的更新语义。普通单值字段也不能默认接受同一 Super-step 中任意多个并发写入。

更重要的是，任务完成顺序和状态汇总顺序是两个问题。原始实验观察到 D 比 A 更早完成，但最终历史可以按照 A、B、C、D 展示工具结果。不能仅根据最终消息排列推断工具实际执行顺序，也不能把这个实验观察推广成所有图的固定排序保证。

## 5. 当一个任务暂停时，整个图如何继续

回到 C 需要审批的情况。此时 A、B、D 已经完成，但 C 还没有返回工具处理结果。整个工具 Super-step 尚未完成，下一次模型请求也尚未开始。

那么已经完成的三个任务怎么办？原始实验发现，CP27 对应的 writes 中已经存在 A、B、D 的结果以及 C 的中断信息。简化如下：

| Checkpoint | 任务 | Channel | 内容 |
|---|---|---|---|
| CP27 | A | messages | A 的工具结果 |
| CP27 | B | messages | B 的工具结果 |
| CP27 | C | __interrupt__ | C 的审批请求 |
| CP27 | D | messages | D 的工具结果 |

这不是完整的数据库记录，省略了审批准备任务及其他状态写入。

这时有三个不同的观察角度：

- 工具执行层：A、B、D 已经完成。
- 图的执行进度：当前工具阶段仍等待 C。
- 状态读取：可以结合 CP27 和已保存的中间写入呈现 A、B、D 的消息。

所以，看到会话接口已经显示三个工具结果，并不意味着图已经推进到下一次模型请求。

C 调用 interrupt 后也不是一直占用一个 Python 线程等待用户。LangGraph 可以保存暂停现场，把控制权交还外层。用户批准后，DeerFlow 创建新的 Run，继续同一个 Thread 中尚未完成的图任务。正常恢复实验中，已经保存结果的 A、B、D 不需要重新执行。

C 最终执行成功或者被拒绝，都可以产生对应的 ToolMessage。拒绝虽然意味着工具没有执行，但仍然是一种已经处理完毕的任务结果。四个任务具备汇总条件之后，图才推进到 CP28，并进入下一次模型请求前的处理阶段。

到这里，State、Node、Task、Super-step、Channel 和 Reducer 已经可以串成一条完整的执行主线。但还有一个关键问题：如果进程不是正常暂停，而是在工具执行或状态写入期间崩溃，图引擎究竟能记住哪些结果？

这需要进一步理解 Checkpoint 与 Pending Writes，以及逻辑状态和实际持久化记录之间的区别。下一篇将专门展开这些机制。

---

本文主要整理 2026 年 12 月 23—24 日原始对话中的四工具实验、LangChain Send 调度逻辑和 CP27/CP28 数据库观察。研究版本为 [64c63b1](https://github.com/bytedance/deer-flow/commit/64c63b17dd4e060f3cb8dbc69d5476f9439329d1)。Channel 与 Reducer 部分为必要的通用机制补充，可对照 [LangGraph Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api)；未在本次整理中重新运行实验。
