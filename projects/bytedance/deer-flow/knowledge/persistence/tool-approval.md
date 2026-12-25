# 工具审批与中断恢复：用户批准后，程序从哪里继续？

沿用前面 CP27 的例子：模型一次返回四个工具调用，A、B、D 读取目录，C 修改配置文件。A、B、D 可以直接执行，C 需要用户批准。

我们已经知道，C 等待审批时，其他三个工具的执行结果可以先保存到数据库中。现在的问题是：**C 自己是怎么暂停的？用户批准后，程序是从 interrupt 那一行继续，还是重新执行 C 的 Task？**

## 目录

- [1. 审批发生在工具执行之前](#1-审批发生在工具执行之前)
- [2. interrupt 如何暂停和恢复](#2-interrupt-如何暂停和恢复)
- [3. 为什么审批计划需要单独持久化](#3-为什么审批计划需要单独持久化)
- [4. 从用户批准到工具执行完成](#4-从用户批准到工具执行完成)
- [5. 多个工具等待审批时怎么办](#5-多个工具等待审批时怎么办)

## 1. 审批发生在工具执行之前

四个工具调用由 LangGraph 分发为四个 Task，每个 Task 都会经过 DeerFlow 的 `ToolApprovalMiddleware`。中间件拦截的是已经确定名称和参数、但尚未实际执行的工具调用。

在进入工具 Task 之前，`after_model()` 会检查整个工具批次的 tool_call_id。如果 ID 缺失、为空或者重复，整个批次都会被丢弃。

假设模型返回两个工具调用，ID 都是 call_001，一个修改 a.txt，另一个修改 b.txt。用户批准 call_001 时，系统无法可靠确定批准的是哪一个操作，后续 ToolMessage 也无法可靠匹配工具调用。因此这个检查必须发生在任何工具执行之前。相关历史修复见 [#8069](https://github.com/bytedance/deer-flow/issues/8069) 和 [#8070](https://github.com/bytedance/deer-flow/pull/8070)。

通过检查后，每个工具分别进入 `awrap_tool_call()`：

```python
@task(name="prepare_tool_approval")
async def prepare():
    return await self._prepare(request)

plan = await prepare()
decision = await self._decide(request, plan)
return decision if isinstance(decision, ToolMessage) else await handler(decision)
```

这是省略异常处理后的源码。这里有两个主要步骤：

- `_prepare()`：根据工具、参数、权限配置、用户、Thread、已有授权及自动审核结果生成审批计划。
- `_decide()`：根据审批计划决定是否执行工具；需要人工审批时，在这里触发中断。

假设 C 的工具调用 ID 为 call_hitl_1，审批计划中的部分字段如下（教学示意，省略其他字段）：

```json
{
  "request_id": "tool_approval:pc",
  "tool_call_id": "call_hitl_1",
  "tool_name": "write_file",
  "args": {"path": "config.json", "content": "{}"},
  "fingerprint": "<操作指纹>",
  "policy_digest": "<策略摘要>",
  "owner": "user_1",
  "thread_id": "thread_1",
  "outcome": "ask"
}
```

`tool_call_id` 标识模型发出的工具调用，`request_id` 标识针对这个工具调用生成的审批请求。操作指纹将工具描述、参数和策略摘要绑定起来，恢复时可以检查待执行的操作是否还是原来审核的操作。

| 工具 | _prepare() 得到的 outcome | _decide() 的行为 |
|---|---|---|
| A | allow | 返回 request，进入 handler |
| B | allow | 返回 request，进入 handler |
| C | ask | 调用 interrupt，等待审批 |
| D | allow | 返回 request，进入 handler |

如果 outcome 为 deny，`_decide()` 直接返回错误 ToolMessage，不进入 handler。

**审批判断发生在各自的工具 Task 内部，而不是整个工具批次的统一入口。** 所以 C 等待审批不会阻止 A、B、D 执行。只有等四个 Task 都完成处理，LangGraph 才能汇总四条工具消息，推进到下一次模型请求。

## 2. interrupt 如何暂停和恢复

### 第一次执行 C

先把 C 的执行过程简化成下面这段伪代码：

```python
async def execute_c(request):
    plan = await prepare()
    response = interrupt(payload_from(plan))
    if approved(response):
        return await execute_tool(request)
    return rejected_tool_message(request)
```

第一次执行时，C 已经生成审批计划，但还没有修改文件。执行到 `interrupt()` 时，没有用户决定可供读取，LangGraph 会通过中断异常退出当前执行路径，将审批请求作为中断信息保存。

此时 Python 函数已经退出，**不会有一个线程一直停在 interrupt() 那一行等待用户点击批准。**

A、B、D 完成后，R1 进入 waiting_for_input。CP27 仍是当前执行边界，其关联 Writes 中已经有 A、B、D 的工具结果、C 的审批计划结果和中断信息。详细的 Task.writes 恢复过程见 [Checkpoint 与状态恢复](checkpoint.md)。

### 用户批准后再次执行 C

用户批准后，Gateway 创建 R2，在同一个 Thread 上恢复图执行。LangGraph 的恢复输入可以用以下简化代码理解：

```python
graph.invoke(Command(resume=approval_response), config)
```

这里的 config 指向原来的 Thread，approval_response 是用户提交的审批决定。这是 LangGraph 接口示意，不是 Gateway 完整调用代码。

LangGraph 加载 CP27 和 Pending Writes，恢复 A、B、D 的任务输出。C 尚未产生最终工具消息，因此 C 的 Task 需要重新进入执行流程。

```mermaid
flowchart TD
    A[第一次进入 C] --> B[prepare 生成审批计划]
    B --> C[interrupt 没有恢复值]
    C --> D[保存中断并退出]
    D --> E[用户批准 创建 R2]
    E --> F[重新进入 C]
    F --> G[prepare 复用已保存的计划]
    G --> H[interrupt 读取恢复值]
    H --> I[校验审批决定]
    I --> J[执行 C]
```

对比两次执行：

| 代码位置 | R1 第一次执行 C | R2 恢复 C |
|---|---|---|
| await prepare() | 生成审批计划 | 复用审批计划 |
| interrupt(payload) | 触发中断并退出 | 返回用户提交的决定 |
| 校验决定 | 尚未执行 | 校验通过 |
| handler | 尚未执行 | 执行工具 C |

**恢复的是图任务的执行状态，而不是原来的 Python 调用栈。** C 的 Task 从头重新进入，interrupt 在第二次调用时取得恢复值，后面的代码才得以执行。

## 3. 为什么审批计划需要单独持久化

如果 C 的 Task 从头重新执行，那么 interrupt 之前的代码也会重新进入。假设直接调用 `_prepare(request)`，第一次生成的审批请求 ID 是 tool_approval:pc，用户批准的也是这个 ID。

恢复时再次调用 `_prepare()`，其中的 uuid4() 会生成新的审批请求 ID。即使工具和参数完全相同，用户提交的旧审批请求 ID 也无法与新计划匹配。

| 阶段 | 直接重新调用 _prepare() | 使用持久化的 prepare Task |
|---|---|---|
| 第一次执行 | 生成 tool_approval:pc | 生成 tool_approval:pc |
| 用户批准 | 批准 tool_approval:pc | 批准 tool_approval:pc |
| 恢复执行 | 生成另一个 request_id | 读取原来的 tool_approval:pc |
| 校验 | 请求 ID 不匹配 | 请求 ID 匹配 |

因此 DeerFlow 将准备审批计划的过程包装成一个独立的 LangGraph Task：

```python
@task(name="prepare_tool_approval")
async def prepare():
    return await self._prepare(request)

plan = await prepare()
```

第一次执行 prepare 时，LangGraph 保存它的返回值。这个返回值在 CP27 关联的 Writes 中表现为准备任务的 `__return__` 写入。C 的外层工具 Task 虽然因为 interrupt 尚未完成，但内部 prepare Task 已经完成了。

恢复 C 时，再次执行到 await prepare()，LangGraph 可以复用已持久化的准备任务返回值，而不重新运行 _prepare()。这既保留原来的审批请求 ID，也避免重复调用自动审核模型。原始研究中，官方测试专门覆盖了审核模型在恢复时不被重复调用的行为。

这里存在两种不同粒度的恢复：

- A、B、D：外层工具 Task 已经完成，恢复整个工具 Task 的输出。
- C：外层工具 Task 尚未完成，需要重新进入；内部 prepare Task 已经完成，复用其返回值。

这也解释了为什么 CP27 的 Writes 除了四个工具 Task 的 messages 或 __interrupt__，还有四个准备任务的 __return__。

## 4. 从用户批准到工具执行完成

### 用户提交的是什么？

假设用户批准 C，提交的审批响应大致如下：

```json
{
  "responses": [
    {
      "tool_call_id": "call_hitl_1",
      "request_id": "tool_approval:pc",
      "option_id": "approve"
    }
  ]
}
```

Gateway 检查当前审批请求是否有效，恢复运行后，`_decide()` 通过 interrupt 获得这个响应。`_validate_response()` 根据 request_id 找到对应决定，再检查 tool_call_id、决定类型和参数。

此外，恢复时还会检查审批计划中的用户、Thread、策略摘要和操作指纹，防止把旧审批决定用于已经变化的操作。

用户的决定主要有以下几种：

| option_id | 后续行为 |
|---|---|
| approve | 使用原参数执行工具 |
| reject | 返回拒绝 ToolMessage，不执行工具 |
| edit | 校验修改后的参数，再进入工具执行及内部权限检查 |
| approve_thread | 对支持 Thread 授权的操作授予相应权限，并执行工具 |

### 批准决定什么时候保存？

用户批准 C 后，我们曾经讨论过一个问题：是不是执行完 C 之后，把 C 的执行结果和 C 的 approve 一起保存？

这里要区分 DeerFlow 自己的审批记录和 LangGraph 的任务写入。以下是原始实验确认的正常执行路径，省略 prepare Task 和其他工具的记录。

| 时刻 | tool_approvals 中 C 的决定 | CP27 关联的 C 工具 Task Writes |
|---|---|---|
| 等待审批 | 尚未批准 | __interrupt__ |
| 已批准、即将执行 C | approve | __interrupt__ |
| C 完成，任务写入落盘 | approve | __interrupt__、__resume__、messages |
| CP28 落盘 | approve | CP27 的历史 Writes 仍保留 |

DeerFlow 在实际工具执行之前，通过审批 bridge 的 record_decision() 持久化批准决定。此时 LangGraph 内存中已经取得 approve，但实验数据库中的 __resume__ 尚未写入。

C 执行完成后，LangGraph 将 __resume__ 和 C 的 messages 作为同一个工具 Task 的写入集合提交。随后才汇总四条工具消息并生成 CP28。

**审批决定已持久化，不等于工具已经执行，也不等于 LangGraph 已经持久化了恢复值。** 这三个时刻之间的故障窗口是后续崩溃恢复研究的重要起点。

### 如果用户拒绝 C 呢？

仍然使用相同的审批请求，只将 option_id 从 approve 改成 reject。

`_decide()` 会调用 denial() 构造错误 ToolMessage。下面是省略其他字段后的示意：

```json
{
  "tool_call_id": "call_hitl_1",
  "status": "error",
  "content": "The tool was not executed. The user rejected the operation."
}
```

C 没有修改配置文件，但它已经产生了一个有效的任务输出。LangGraph 仍然可以将四个 Task 的结果合并，生成包含七条消息的 CP28。

| 对比 | approve | reject |
|---|---|---|
| C 实际执行 | 是 | 否 |
| C 的 __resume__ | approve | reject |
| C 的 messages | 工具执行结果 | 工具被拒绝的结果 |
| CP28 消息数量 | 7 | 7 |
| A、B、D 的执行结果 | 保留 | 保留 |

原始实验中，拒绝后 C 的 __interrupt__、__resume__ 和 messages 同时存在于 CP27 的历史 Writes 中。C 已经产生任务输出，因此旧的 __interrupt__ 不再表示一个仍待处理的中断。

**拒绝也是一种任务处理结果。** 它不会撤销同批次中已经执行的其他工具。

## 5. 多个工具等待审批时怎么办

现在只改变审批策略，让 B 和 C 都需要人工审批。A、D 仍可直接执行。

如果用户批准 B、拒绝 C，Gateway 可以在同一次审批提交中携带两个决定，分别通过各自的 request_id 和 tool_call_id 匹配对应审批计划。正常提交需要覆盖当前待处理的审批，不能遗漏其中一个。

原始研究使用真实 ToolApprovalMiddleware、LangChain create_agent、SQLite Checkpointer、模拟模型和自定义工具，分别在两个 Python 进程中暂停和恢复。每个工具执行时向独立文件追加记录，以检查是否重复执行。

| 实验 | 需要审批 | 暂停时已执行 | 用户决定 | 恢复后新增执行 |
|---|---|---|---|---|
| E1 | C | A、B、D | 批准 C | C |
| E2 | C | A、B、D | 拒绝 C | 无 |
| E3 | B、C | A、D | 批准 B、C | B、C |
| E4 | B、C | A、D | 批准 B，拒绝 C | B |

四组实验均未发现已完成工具重复执行。这里验证的是正常保存状态后退出进程、再启动进程的恢复路径；工具产生副作用但结果尚未持久化的崩溃窗口属于另一个问题。

在 Gateway 层，原始研究还确认了重复提交已完成审批返回 409、同一提交包含重复审批 ID 返回 422。处于 waiting_for_input 的原 Run 在测试配置下调用取消接口返回 409，审批仍然有效，可以继续拒绝。取消 Run 与拒绝某个工具是不同的业务操作。

本文讨论主 Agent 的持久化 interrupt 路径。子 Agent 使用宿主提供的审批 bridge 等待决定，不能直接套用主 Agent 的 Task 重放过程。

源码与研究版本：

- DeerFlow [64c63b1](https://github.com/bytedance/deer-flow/commit/64c63b17dd4e060f3cb8dbc69d5476f9439329d1)：[ToolApprovalMiddleware](https://github.com/bytedance/deer-flow/blob/64c63b17dd4e060f3cb8dbc69d5476f9439329d1/backend/packages/harness/deerflow/approvals/middleware.py)、[Gateway 审批处理](https://github.com/bytedance/deer-flow/blob/64c63b17dd4e060f3cb8dbc69d5476f9439329d1/backend/app/gateway/hitl_approval.py)。
- 原始研究使用 LangChain 1.3.14、LangGraph 1.2.14；官方审批相关测试 149 项通过。本文复用历史实验结果。
- 前置知识：[LangGraph 执行机制](../langgraph/execution.md)、[Checkpoint 与状态恢复](checkpoint.md)、[系统架构](../architecture/overview.md)。
