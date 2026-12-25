# DeerFlow 的消息历史：模型如何知道工具执行了什么？

一次模型响应可以没有任何可见正文，却要求 Agent 执行四个工具。工具执行结束以后，Agent 又要把结果交给模型，让它决定下一步。这里传递的不是一段普通聊天文本，而是一组有明确角色、身份和关联关系的消息。

理解这组消息，是理解工具审批、Checkpoint 和崩溃恢复的前提。

## 目录

- [1. 从一次工具调用看消息历史](#1-从一次工具调用看消息历史)
- [2. 两种 ID 分别解决什么问题](#2-两种-id-分别解决什么问题)
- [3. 工具结果何时进入历史](#3-工具结果何时进入历史)
- [4. 为什么模型看到失败，文件却已经修改](#4-为什么模型看到失败文件却已经修改)

## 1. 从一次工具调用看消息历史

沿用[架构概览](../architecture/overview.md)中的例子：用户要求检查目录并向文件写入 ok。模型决定调用 A、B、C、D 四个工具，其中 A、B、D 可以直接执行，C 需要人工审批。

第一次模型请求可以包含系统提示和用户消息。模型返回一条 AIMessage，其中的 tool_calls 包含四项调用意图。这里的 AIMessage 不是四条消息，也不要求必须包含自然语言回答。

下面是工具全部处理完成之后的逻辑消息序列（系统提示也可能在请求时动态组装，并不一定作为独立消息持久化）：

| 消息 | 内容 | 产生者 |
|---|---|---|
| SystemMessage | Agent 的工作约束 | 框架 |
| HumanMessage | 检查目录并写入 ok | 用户 |
| AIMessage | A、B、C、D 的工具名称、参数和调用 ID | 模型 |
| ToolMessage | A 的结果 | 工具执行层 |
| ToolMessage | B 的结果 | 工具执行层 |
| ToolMessage | C 的结果 | 工具执行层 |
| ToolMessage | D 的结果 | 工具执行层 |

如果把两次模型请求分别展开，就能看到消息历史是如何增长的：

```mermaid
sequenceDiagram
    participant U as 用户
    participant G as Agent
    participant M as 模型
    participant T as 工具执行层
    U->>G: 检查目录并写入 ok
    G->>M: M1：系统提示、用户消息、工具定义
    M-->>G: AIMessage：A、B、C、D
    G->>T: 分发四个调用
    T-->>G: A、B、D 的结果，C 暂停
    U->>G: 批准 C
    G->>T: 恢复 C
    T-->>G: C 的结果
    G->>M: M2：用户消息、原 AIMessage、四个结果等
    M-->>G: 最终 AIMessage
```

第一次请求中，模型只能根据用户目标和工具定义决定读哪些目录、写什么文件。第二次请求中，模型才有机会依据工具结果判断这些操作是否成功。批准 C 本身不是一次新的模型决策，也不需要模型重新生成 C 的调用。

这里展示的是逻辑上下文，而不是供应商接口的原始 JSON。框架可能在每次请求时重新组装系统提示，也可能压缩历史；某些接口还支持引用服务端保存的响应。因此不能把 LangGraph 中的 messages 直接等同于网络请求中的全部字段。

为什么不直接把四个结果拼成一段文字？因为模型接口需要知道哪一个结果对应哪一个调用。特别是同一个工具可能被调用多次，名称本身不足以建立关联。

## 2. 两种 ID 分别解决什么问题

假设 C 的调用 ID 是 `call_hitl_1`。以下是简化的逻辑结构，不是数据库中的原始序列化格式：

```json
{
  "type": "ai",
  "id": "message_3",
  "tool_calls": [
    {"id": "call_hitl_1", "name": "append_file", "args": {"text": "ok"}}
  ]
}
```

C 执行完成后，框架可以产生：

```json
{
  "type": "tool",
  "id": "message_6",
  "tool_call_id": "call_hitl_1",
  "content": "ok written"
}
```

这里的名称、消息 ID 和结果文本是教学示例；调用 ID 沿用原研究中的示例。

**`tool_call_id` 用来匹配工具调用与工具结果。** 上面的 AIMessage 发出 call_hitl_1，ToolMessage 通过相同的 tool_call_id 表明自己是该调用的结果。

**`id` 用来标识消息本身。** 假设 State 中已有以下两条消息（教学示例）：

| id | content |
|---|---|
| msg_1 | 帮我读取文件 |
| msg_2 | hello |

现在向 messages 提交一条内容为 hello world 的新消息。分别从同一初始列表出发，观察 Reducer `add_messages` 如何处理：

| 输入的新消息 | 处理规则 | 合并后的 messages |
|---|---|---|
| msg_3：hello world | ID 不存在，追加 | msg_1、msg_2（hello）、msg_3（hello world） |
| msg_2：hello world | ID 已存在，替换 | msg_1、msg_2（hello world） |

两种情况只改变新消息的 id。更新已有 ToolMessage 时，仍应保留正确的 tool_call_id，使它与原工具调用对应。

例如 A 和 B 都是读取目录的调用，假设分别使用 call_a 和 call_b。即使 B 比 A 更早完成，也不能因为 B 的结果先返回就把它交给 A：

| 发起调用 | 参数（示意） | 返回消息的 tool_call_id |
|---|---|---|
| call_a | path: /a | call_a |
| call_b | path: /b | call_b |
| call_hitl_1 | text: ok | call_hitl_1 |
| call_d | path: /d | call_d |

调用 ID 还会影响审批安全。如果同一 AIMessage 中两个不同操作使用同一个 ID，用户批准该 ID 时就无法可靠区分授权对象。研究版本的审批中间件会检查缺失、空白或重复的调用 ID，遇到这种情况丢弃整个批次，而不是随意选择一个操作。相关历史修复见 [#8070](https://github.com/bytedance/deer-flow/pull/8070)。

如果不同批次复用了调用 ID，还必须结合发起调用的 AIMessage 所在位置匹配结果。

## 3. 工具结果何时进入历史

在原始实验中，A、B、D 可以先执行完成，而 C 暂停等待审批。此时不能简单地认为四个工具都没有结果，也不能认为整个工具批次已经结束。

以研究中的 CP27 和 CP28 为例：

| 阶段 | Checkpoint 中的逻辑消息 | 已产生的工具结果 |
|---|---|---|
| CP27 刚建立 | 用户消息、AIMessage（四个调用）等 | 无 |
| C 等待审批 | CP27 尚未推进到下一完整步骤 | A、B、D |
| C 获准并完成 | 四个任务的结果可以汇总 | A、B、C、D |
| CP28 建立 | 包含四条 ToolMessage | A、B、C、D |

中间阶段的结果可以作为 Pending Writes 持久化。读取会话时，也可能通过物化状态看到 A、B、D 的消息，即使最新完整 Checkpoint 仍然是 CP27。

**工具结果已经落盘，不等于最新 Checkpoint 或下一次模型请求已经包含这些结果。**

将这几个观察视角放到同一时间线上，更容易理解为什么会话接口与模型输入可能不同：

```text
CP27 建立：     Human → AI[A,B,C,D]
A、B、D 完成：  CP27 + A/B/D 的待合并结果
C 等待审批：    会话读取可呈现 A/B/D；M2 尚未发生
C 完成：        四个结果具备汇总条件
CP28 建立：     Human → AI[A,B,C,D] → Tool[A,B,C,D]
M2：           依据汇总后的历史组织模型请求
```

这里省略系统提示及其他状态字段。CP27 和 CP28 沿用原实验编号，不代表每次运行都使用相同编号。异步持久化还可能让逻辑步骤完成与数据库落盘存在时间差，判断崩溃恢复能力时需要检查实际写入记录。

具体持久化机制见 [Checkpoint](../persistence/checkpoint.md)。

用户拒绝 C 时，框架也可以生成一条对应的 ToolMessage，说明拒绝原因。模型仍然需要知道这个调用如何结束，而不是永远等待一个不会到来的成功结果。

## 4. 为什么模型看到失败，文件却已经修改

原研究中出现过一个更反直觉的情况：C 已经实际修改文件，四个工具结果也已写入持久化存储，但在下一完整 Checkpoint 建立前崩溃，恢复后的模型请求却包含错误占位。

其中一条占位消息可以简化为：

```json
{
  "type": "tool",
  "tool_call_id": "call_hitl_1",
  "status": "error",
  "content": "[Tool call was interrupted and did not return a result.]"
}
```

这条消息不是工具实际执行时返回的错误，而是框架在组装消息历史时发现缺少配对结果后补出的占位。

这就产生了三种外观相似、含义不同的 error：

| 来源 | 实际含义 |
|---|---|
| 用户拒绝 | 工具未获准执行 |
| 工具报错 | 工具执行过程报告失败，是否产生部分副作用仍需检查 |
| 缺失结果占位 | 当前组装出的消息历史没有找到对应结果 |

如果用户随后问“刚才成功了吗”，模型可能根据占位消息回答失败，但实际文件仍然包含写入的内容。此时应分别检查工具执行记录、实际文件、持久化结果和发送给模型的消息，而不是只看模型的回答。

这也是后续 [Pending Tool Results 研究](../../explorations/pending-tool-results/README.md) 所关注的问题。

下一篇：[工具批次如何执行](tool-execution.md)。

---

本文依据原始讨论中的四工具审批实验、CP27/CP28 状态分析及崩溃恢复研究整理。示例调用参数和消息 ID 为教学示意，未重新运行实验。
