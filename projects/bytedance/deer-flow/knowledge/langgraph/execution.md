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

### 从手写 Agent Loop 到 create_agent

如果不使用框架，我们需要自己编写工具的 JSON Schema、调用模型 API、解析工具参数、执行工具并维护消息历史。LangChain 首先帮我们封装这些组件。例如：

```python
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, ToolMessage

@tool
def ls(directory: str) -> str:
    """列出指定目录的内容。"""
    return "a.py, config.json"  # 教学用模拟结果

model = ChatOpenAI(model="gpt-4o-mini")
bound_model = model.bind_tools([ls])
```

这里的 @tool 是 Python 装饰器。LangChain 可以根据函数名、类型注解和文档字符串生成工具定义，而不必手写完整的 Tool Schema。但封装了组件，不代表已经有人负责执行流程。我们仍然可以自己写循环：

```python
messages = [HumanMessage(content="检查项目目录")]

while True:
    response = bound_model.invoke(messages)
    messages.append(response)
    if not response.tool_calls:
        break
    for call in response.tool_calls:
        result = ls.invoke(call["args"])
        messages.append(ToolMessage(
            content=result, tool_call_id=call["id"]
        ))
```

什么时候调用模型、什么时候执行工具、什么时候结束、怎么更新 messages，都是这个循环负责的。

如果引入 LangGraph，就可以把循环拆成节点和路由：

```python
from typing import Annotated, TypedDict
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langchain_core.messages import AnyMessage

class State(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]

def model_node(state):
    return {"messages": [bound_model.invoke(state["messages"])]}

def tool_node(state):
    results = []
    for call in state["messages"][-1].tool_calls:
        results.append(ToolMessage(
            content=ls.invoke(call["args"]),
            tool_call_id=call["id"]
        ))
    return {"messages": results}

def route(state):
    return "tools" if state["messages"][-1].tool_calls else END

graph = StateGraph(State)
graph.add_node("model", model_node)
graph.add_node("tools", tool_node)
graph.add_edge(START, "model")
graph.add_conditional_edges("model", route)
graph.add_edge("tools", "model")

app = graph.compile()
app.invoke({"messages": [HumanMessage(content="检查项目目录")]})
```

```mermaid
flowchart TD
    S[START] --> M[model_node]
    M --> Q{有工具调用吗}
    Q -->|有| T[tool_node]
    T --> M
    Q -->|无| E[END]
```

现在我们只定义节点做什么、节点之间怎么走、状态如何合并，实际执行由 LangGraph 负责。节点内部仍然可以使用 LangChain 的组件。这段教学代码为了简洁串行执行工具，尚未配置持久化或审批。

但 LangChain 还提供了更上层的封装：

```python
from langchain.agents import create_agent

agent = create_agent(model=model, tools=[ls])
agent.invoke({"messages": [HumanMessage(content="检查项目目录")]})
```

create_agent 内部使用 LangGraph 构建执行图，连手动定义模型节点、工具节点和路由的工作也被封装起来了。DeerFlow 在此基础上提供自己的工具、中间件和 Checkpointer。

因此两者不是互不相干的框架：LangChain 既封装模型、工具等组件，也提供建立在 LangGraph 之上的 Agent 构建接口；LangGraph 则提供通用的图执行、状态管理和恢复基础设施。即使没有大模型，LangGraph 也可以用于普通业务工作流。

## 2. State、Node 与 Task

先区分图的三个组成概念。State 是图执行过程中维护的数据；Node 是图中定义的一段处理逻辑；Task 是一次具体被调度的节点执行实例。

例如，模型节点根据当前消息历史组织请求，返回新的 AIMessage。工具节点根据工具调用执行操作，返回 ToolMessage 等状态更新。模型节点写入 AIMessage，工具节点读取调用信息并写入 ToolMessage，两者通过图的状态和调度机制协作。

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

可以用我们讨论时提出的函数类比来理解：**Node 类似函数定义，Task 类似一次具体的函数调用实例。**

```python
# 简化示意：同一个节点逻辑
def tools(tool_call):
    result = execute_tool(tool_call["name"], tool_call["args"])
    return {"messages": [result]}

# 四个独立的执行实例（不是实际调度代码）
# Task A: tools(call_A)
# Task B: tools(call_B)
# Task C: tools(call_C)
# Task D: tools(call_D)
```

它们共享节点逻辑，但有独立的输入、Task ID 和任务结果。仅凭节点名称 tools，无法判断 A 已完成还是 C 正在等待审批。

工具的分发由上游路由完成，Tool Node 负责处理传入的调用。一个工具调用对应一个 Task 是本次 DeerFlow 调度方式的特点，并非 LangGraph 的强制规定；上一节的串行教学代码就是一次节点执行处理多个工具的例子。恢复时也可能重新进入节点函数，但逻辑上仍在继续原来的任务。

这也是为什么节点数量与实际执行次数不能混为一谈。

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

原始实验中有四个特别适合观察的时间点。CP 序号为讲解方便重新标注；其余中间件步骤省略。

| Checkpoint | 接下来要做什么 | 原始快照中的 messages（简化） | 数量 |
|---|---|---|---:|
| CP13 | 调用模型 | System、Human | 2 |
| CP14 | 处理模型输出 | System、Human、AI | 3 |
| CP27 | 执行四个工具任务 | System、Human、AI | 3 |
| CP28 | 准备下一次模型请求 | System、Human、AI、Tool A/B/C/D | 7 |

这里的数量是 State 中 messages 列表的元素数量，不是模型请求次数。模型返回四个工具调用时，它们仍然属于同一条 AIMessage，因此只增加一条消息。四个工具分别返回处理结果时，才增加四条 ToolMessage。

表中记录的是接下来准备执行的工作，而不是已经完成的工作。例如 CP13 尚未执行模型节点，CP14 才包含模型响应。CP14 到 CP27 之间还有多个中间件步骤，因此不能将这四行理解为四个连续的 Super-step。

## 4. Channel 与 Reducer：并行结果如何汇总

前面我们已经知道 LangGraph 要维护一份图级 State。它不是单个运行状态值，而是类似字典的结构，包含多个字段。例如：

```python
state = {
    "messages": [...],
    "thread_data": {...},
    "uploaded_files": [...],
    "background_tasks": [...]
}
```

多个节点都可能修改其中某个字段，一个节点也可能同时修改多个字段。而且每个字段需要的更新规则可能不同。这正是我们在讨论中提出的两个问题：

1. 怎么标识修改是从谁过来的？
2. 怎么把不同来源的修改正确应用到 State 上？

第一个问题依靠具体的 Task 身份来区分；第二个问题涉及 Channel 和 Reducer。

Channel 是 LangGraph 管理状态值及其更新的底层组件。通常 State 中的业务字段有相应的 Channel，但图引擎也有内部调度 Channel。Reducer 则是用于合并状态更新的函数，并非所有 Channel 都需要自定义 Reducer。

假设不同任务提交了如下更新（教学示例，不是实验数据库记录）：

| 来源任务 | 目标 Channel | 提交的更新 |
|---|---|---|
| 会话初始化任务 | thread_data | 会话信息 |
| 文件处理任务 | uploaded_files | 文件信息 |
| 模型任务 | messages | AIMessage |
| 工具 Task A | messages | ToolMessage A |
| 工具 Task B | messages | ToolMessage B |
| 后台任务管理任务 | background_tasks | 后台任务信息 |

这里的来源任务就是上一节所说的节点执行实例。Task 与 Channel 是多对多的关系，一个 Task 可以向多个 Channel 写入，同一个 Channel 也可以收到多个 Task 的更新。表中任务不一定属于同一个 Super-step。

```mermaid
flowchart LR
    T[会话初始化 Task] --> TD[thread_data Channel]
    F[文件处理 Task] --> UF[uploaded_files Channel]
    M[模型 Task] --> MS[messages Channel]
    A[工具 Task A] --> MS
    B[工具 Task B] --> MS
    TD --> S[State]
    UF --> S
    MS --> S
```

为什么还需要 Reducer？假设 A、B 都读取同一份历史 H，并分别提交 H + ToolA、H + ToolB。如果采用普通覆盖，后一次写入会覆盖前一次写入，导致丢失一个工具结果。

LangGraph 的默认单值 Channel 会拒绝同一步中的多个并发写入。messages 则需要一种能够合并多个更新的规则。

因此消息字段可以采用专门的合并规则：

```python
from typing import Annotated, TypedDict
from langgraph.graph.message import add_messages
from langchain_core.messages import AnyMessage

class ExampleState(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    count: int
```

这是教学用 State，不是 DeerFlow 的完整定义。messages 使用 add_messages 合并更新：新消息 ID 对应追加，已有消息 ID 对应更新。消息 ID 与 tool_call_id 的区别见[消息历史](../agent/messages.md)。count 则采用默认单值更新规则，不允许同一步内多个任务任意并发写入。

于是各个工具只需要返回自己的更新，而不是修改一份共享历史：

```text
旧 messages = [System, Human, AI[A,B,C,D]]

Task A -> {"messages": [ToolA]}
Task B -> {"messages": [ToolB]}
Task C -> {"messages": [ToolC]}
Task D -> {"messages": [ToolD]}

汇总后 messages =
[System, Human, AI[A,B,C,D], ToolA, ToolB, ToolC, ToolD]
```

其他未收到更新的业务字段保持不变。正常完成的 Super-step 中，LangGraph 在步骤边界应用这些更新；尚未完成的任务阶段也可以保存中间写入，供恢复和状态读取使用。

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

具体到消息数量，CP27 原始快照仍有 3 条消息，结合 A、B、D 的 Pending Writes 还原后可以看到 6 条，C 得到处理后 CP28 才有 7 条。所以，看到会话接口已经显示三个工具结果，并不意味着图已经推进到下一次模型请求。

C 调用 interrupt 后也不是一直占用一个 Python 线程等待用户。LangGraph 可以保存暂停现场，把控制权交还外层。用户批准后，DeerFlow 创建新的 Run，继续同一个 Thread 中尚未完成的图任务。正常恢复实验中，已经保存结果的 A、B、D 不需要重新执行。

C 执行成功或被拒绝后，都可以产生对应的 ToolMessage。四个 Task 均得到处理后，LangGraph 合并它们的写入，生成 CP28，并进入下一次模型请求前的处理阶段。

到这里，State、Node、Task、Super-step、Channel 和 Reducer 已经可以串成一条完整的执行主线。但还有一个关键问题：如果进程不是正常暂停，而是在工具执行或状态写入期间崩溃，图引擎究竟能记住哪些结果？

这需要进一步理解 Checkpoint 与 Pending Writes，以及逻辑状态和实际持久化记录之间的区别。下一篇将专门展开这些机制。

---

本文主要整理 2026 年 12 月 23—24 日原始对话中的四工具实验、LangChain Send 调度逻辑和 CP27/CP28 数据库观察。研究版本为 [64c63b1](https://github.com/bytedance/deer-flow/commit/64c63b17dd4e060f3cb8dbc69d5476f9439329d1)。Channel 与 Reducer 部分为必要的通用机制补充，可对照 [LangGraph Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api)；未在本次整理中重新运行实验。
