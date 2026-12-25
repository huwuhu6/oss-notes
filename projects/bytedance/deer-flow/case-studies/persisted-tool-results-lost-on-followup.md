# 已经持久化的工具结果，为什么一追问就丢了？——DeerFlow PR #9740

> 这次问题从崩溃恢复实验中意外发现，最终形成 [Issue #9738](https://github.com/bytedance/deer-flow/issues/9738) 和已合并的 [PR #9740](https://github.com/bytedance/deer-flow/pull/9740)。我们要解决的不是“工具为什么失败”，而是**已经成功执行、已经落盘的结果，为什么在用户追问时又被当作失败**。
>
> 主要复现依据：DeerFlow `6472fc7`、Python 3.12、LangGraph 1.2.14、SQLite、真实 Gateway 与本地工具、脚本控制的模型。最终修复以 PR 合并提交 [`60b7852`](https://github.com/bytedance/deer-flow/commit/60b78525b50067bb487eea7f1b8be258e4980c8a) 中的 Worker 实现为准。全文沿用 CP27、CP28 和 A/B/C/D 的教学编号；它们不是数据库中的实际 UUID。

## 目录

- [1. 崩溃实验里出现的反常现象](#1-崩溃实验里出现的反常现象)
- [2. 把问题缩小到普通追问](#2-把问题缩小到普通追问)
- [3. 第一次修复：找回已经完成的结果](#3-第一次修复找回已经完成的结果)
- [4. 第一次提交与回归测试](#4-第一次提交与回归测试)
- [5. Codex Review：恢复了消息，却没恢复完整状态](#5-codex-review恢复了消息却没恢复完整状态)
- [6. 维护者 Review：有些消息根本没有被识别](#6-维护者-review有些消息根本没有被识别)
- [7. 最终验证与合并](#7-最终验证与合并)
- [8. 这次修复留下的认识](#8-这次修复留下的认识)

## 1. 崩溃实验里出现的反常现象

原本研究的是审批与崩溃恢复：工具已经修改文件，进程却来不及保存执行回执，重启后能否判断它到底执行过？后来我们将崩溃点往后移动——**等工具结果也确实写入数据库，但赶在下一份 Checkpoint 提交之前停止进程**。

先固定一个场景：模型在同一条 AIMessage 中发出四个工具调用 A、B、C、D。A、B、D 已完成，C 尚未完成。CP27 已经提交，CP28 还没有提交。为避免审批流程干扰，这一组正式复现实验**关闭人工审批**；它与前面“C 等待审批”的知识文章不是同一次实验。

| 存储位置 | 崩溃时的内容（简化） |
|---|---|
| `checkpoints`：CP27 | System、Human、AI（AI 包含 A/B/C/D 四个调用），共 **3 条消息** |
| `writes`：关联 CP27 的 Pending Writes | A、B、D 已完成的 `messages` 写入 |
| `writes`：工具 C | 尚无 C 的完成消息；本组无审批中断记录 |
| `checkpoints`：CP28 | **不存在** |

重启后查询 `GET /api/threads/{thread_id}`，居然能看到 A、B、D 三条真实结果；可同一会话再发一句“刚才怎么样了”，模型却收到 **A、B、C、D 四条“工具中断”**。

| 工具 | 数据库里实际有什么 | 新一轮模型请求里是什么 |
|---|---|---|
| A | 已保存真实结果 | 执行中断 |
| B | 已保存真实结果 | 执行中断 |
| C | 未保存完成结果 | 执行中断 |
| D | 已保存真实结果 | 执行中断 |

四条错误使用的内容是：

```text
[Tool call was interrupted and did not return a result.]
```

**问题不在于工具结果没有保存，而在于新一轮执行没有继承这些已经保存的结果。**

### 数据库记录与模型输入是两回事

查询会话状态与发送新消息走的是不同路径：

```mermaid
flowchart TD
    DB["CP27（3 条消息）+ 已落盘 Pending Writes（A/B/D）"]
    DB --> Q["查询当前会话：aget_state"]
    DB --> N["发起普通新输入"]
    Q --> V["在内存中合并 A/B/D，返回当前视图"]
    N --> C["以 CP27 的已提交状态作为新输入的基础"]
    C --> M["没有继承旧的 A/B/D 结果"]
    M --> D["DanglingToolCallMiddleware 补齐 A/B/C/D 四条中断占位"]
    V --> X["查询可见真实结果；并未提交 CP28"]
    D --> Y["模型看不到真实结果"]
```

`aget_state()` 可以把 CP27 与已经落盘的 Pending Writes 临时合并，形成当前会话视图；**这次读取并不会新建 CP28**。而普通新输入原来的路径从已提交的 CP27 开始，先前那批未进入下一快照的工具结果被落下了。

此时消息历史中，AI 声称调用了 A、B、C、D，却没有任何对应的工具回复。`DanglingToolCallMiddleware` 为了让模型收到合法的消息历史，按调用 ID 补出四条错误 ToolMessage。它在模型请求构造阶段通过 `request.override()` 处理，不是向 `writes` 表为 C 新插入一条真实执行结果。

[Checkpoint 的读取、正常 Resume 与 New Input 三条路径](../knowledge/persistence/checkpoint.md#3-崩溃后的查询与执行恢复)已有专门讲解。这里需要记住的是：**查询能看见，不等于普通追问就会自动继承。**

## 2. 把问题缩小到普通追问

单次失败还不足以确定原因，因此在真实 Gateway + SQLite 环境里，控制两个变量：**崩溃时机**和**下一份 Checkpoint 是否已经提交**。Full、Delta 两种模式分别验证，重启后连续追问三次。

| 崩溃时机 | 原版表现 |
|---|---|
| A、B、D 已落盘，C 未完成 | 四个都显示中断 |
| A、B、C、D 都已落盘，但 CP28 未提交 | 四个都显示中断 |
| CP28 已经提交 | 四个真实结果都保留 |

第二组尤其关键：四份工具结果都在 SQLite，重启后的 GET 也全部正确；**只要下一份快照没有提交，普通追问仍然能把它们全部丢掉**。第三组正常，进一步限定了故障窗口。

实验中还观察到两条独立事实：

- 旧的 Writes 记录仍留在 SQLite。新消息造成的是新执行分支的状态丢失，并不是把旧数据库记录删除了。
- 模型收到占位错误后，继续追问仍会保留错误历史；占位消息本身不能把真实执行结果恢复回来。

### 为什么不直接“继续上次执行”？

我们另外用一个最小 LangGraph 图比较了三种入口。假设四个任务中只有 A、B、D 完成：

| 入口 | 是否找回旧结果 | 对尚未完成的 C |
|---|---|---|
| 普通新消息 | 原版丢失 | 不主动执行 |
| 先 `invoke(None)` 继续，再追问 | 能恢复 | **可能重新执行 C** |
| `Command(update=...)` | 能合入旧结果，但顺序改变 | **可能重新执行 C** |

这里的 `Command(update=...)` 是**主动更新图状态的 API**，并非工具返回的 `Command(update={...})` 所代表的普通工具输出；两者不要混为同一操作。这组最小图用字母列表测试调度顺序，不将其结果直接推广为所有消息 Reducer 的固定排序。

我们需要的是：**普通追问只取回确定已完成的结果，不擅自继续执行尚未完成的工具。**

因为“没有 ToolMessage”不等于“工具没有执行”。例如 C 的外部动作可能已经把 `ok` 追加到文件，进程却在写入 ToolMessage 之前被杀掉。若为了恢复历史而自动重跑 C，文件就可能变成 `okok`。这属于外部副作用的不确定性，不能靠伪造一条成功或失败消息来解决。

因此选择了第三条修复路线：**在 Worker 接收普通追问时，补上已经被数据库证实的结果，而不是恢复原工具批次的执行。**

## 3. 第一次修复：找回已经完成的结果

Worker 在新 Run 开始前，原本就会读取当前会话视图和底层 Pending Writes，供失败回滚使用。修复直接复用这两份数据，不额外增加一次数据库查询。

两份数据的作用不同：

- **当前视图（`point.messages`）**：显示已经合并后的消息，知道当前批次实际有哪些工具结果、结果的排列顺序。
- **原始 Writes（`point.pending_writes`）**：知道哪些工具消息确实有任务写入支持，避免仅凭看似相似的消息就误恢复历史结果。

第一版方案使用一个集合 `pending`，从 `messages` Channel 的 Writes 中提取 `tool_call_id`：

```python
# 第一版核心思路（精简示意）
pending = set()
for task_id, channel, value in point.pending_writes:
    if channel != "messages":
        continue
    for message in value:
        if isinstance(message, ToolMessage):
            pending.add(message.tool_call_id)
```

接着定位 `point.messages` 末尾连续的 ToolMessage，找到它们前面的 AIMessage 工具批次；只保留**同时属于这批 AI 工具调用、又有 Pending Writes 支持**的结果。保留当前视图里的原顺序，并检查重复 ID，避免把历史批次或异常写入混进来。

例如：

```text
CP27：
  System
  Human
  AI(tool_calls=[A,B,C,D])

临时读到的当前视图：
  System / Human / AI / ToolA / ToolB / ToolD

Pending Writes 可核实的调用 ID：
  {A, B, D}
```

因此准备给普通追问的新输入不是重跑四个工具，而是把已完成的三条 ToolMessage 放在新 HumanMessage 前面：

```python
# Worker 给 LangGraph 的输入示意；旧历史由 CP27 提供
graph_input = {
    "messages": [ToolA, ToolB, ToolD, Human("刚才怎么样了")]
}
```

合并之后，本次模型请求中的相关消息顺序为：

```text
System
Human("原始问题")
AI(tool_calls=[A,B,C,D])
ToolA（真实）
ToolB（真实）
ToolC（仍缺失 → 中间件补“执行中断”）
ToolD（真实）
Human("刚才怎么样了")
```

**A、B、D 被恢复，只有缺少真实结果的 C 继续走原来的占位逻辑。** 如果四条结果都已落盘，就全部恢复；如果 CP28 本来已经提交，消息不属于这个“末尾仍有 Pending Writes”的修复窗口，无需重复补入。

范围也很明确：只处理**当前 Thread 头部的普通用户新消息**；显式指定旧 Checkpoint 的重放、编辑重跑、人工审批 Resume 等路径继续使用原有机制。真实的工具失败 ToolMessage 也会保留，不能因为它的 `status=error` 就把它误认成“没有结果”。

## 4. 第一次提交与回归测试

第一版修复提交为 [`6a6d0da`](https://github.com/bytedance/deer-flow/commit/6a6d0da9c27d75dd954dfaf870acc0b1d3c19a2c)，改动 Worker、回归测试及 API 说明。

这里要区分两类验证：**真实 Gateway 崩溃实验**证明用户可见的问题存在；**自动化回归测试**保证以后修改 Worker 时，这个故障不会悄悄回来。后者没有重复搭建完整的真实模型环境，而是用小型真实 LangGraph + Worker 来控制关键条件。

回归测试 `test_fresh_input_preserves_completed_tool_writes_without_restarting_tools` 的主要步骤：

1. 用 `InMemorySaver` 构建一个含并行工具 Task 的小图，工具 A、B 返回指定消息。
2. 在 `aput_writes` 中观察写入；用 `asyncio.Event` 确保部分完成场景里 A 的结果已经保存。
3. 在下一份 Checkpoint 的 `aput` 处注入异常，模拟“Writes 已有、下一快照未提交”；另一组让 B 在 A 写完后故意抛错。
4. 从**同一个 Checkpointer** 启动真正的 `run_agent()`，传入一条新 HumanMessage。
5. 检查新节点收到的消息、最终保存的历史、工具调用次数和 Run 状态。

```python
# 测试的核心断言（节选）
assert record.status == RunStatus.success
assert sorted(calls) == ["a", "b"]        # 旧工具没有重复执行
assert seen == [[*expected, "question"]] # 已完成结果出现在新问题前
assert _ids(await graph.aget_state(config)) == [
    *expected, "question", "answer"
]
```

首次测试使用 **Full / Delta × 部分完成 / 全部完成 = 四组**，四组在修复前失败、修复后通过。

真实 Gateway 的六组对照（两种存储模式 × 三种崩溃时机）也得到预期结果：

| 崩溃时机 | 修复前 | 第一次修复后 |
|---|---|---|
| A、B、D 已落盘，C 未完成 | A/B/C/D 全部中断 | **仅 C 中断** |
| A、B、C、D 已落盘，CP28 未提交 | 全部中断 | **四条真实结果** |
| CP28 已提交 | 四条真实结果 | **四条真实结果** |

每组连发三次追问，未观察到旧工具再次进入。第一版相关测试 **624 通过**，Ruff 检查通过；这还不是最终版本的完整验证数字。

## 5. Codex Review：恢复了消息，却没恢复完整状态

第一次修复只考虑了工具产生的 ToolMessage，却忽略了**一个工具可以同时修改 State 的多个字段**。

在当前的工具并行执行场景里，**一个 Tool Call 对应一个工具 Task；一个 Task 可以产生多个 Channel 的 Writes**。这是一组实际调度关系，不意味着所有 LangGraph 工作流都必须让 Tool Call 与 Task 一一对应。

```mermaid
flowchart LR
    A["Tool Call A"] --> T["Task A"]
    T --> M["messages：ToolMessage"]
    T --> V["viewed_images：图片元数据"]
```

以 `view_image` 为例，它通过 `Command` 同时返回两个 State 字段的更新：

```python
return Command(update={
    "messages": [ToolMessage(...)],
    "viewed_images": new_viewed_images
})
```

对应的 Pending Writes（任务名和图片名为教学简写）：

| task_id | channel | value |
|---|---|---|
| task_A | messages | ToolMessage A |
| task_A | viewed_images | 图片元数据 |
| task_B | messages | ToolMessage B |
| task_D | messages | ToolMessage D |

第一次修复只筛选了 `messages`，并把工具调用 ID 放进集合：

```python
pending = {"A", "B", "D"}
```

这能恢复 ToolMessage，却丢了 `viewed_images`。`view_image` 的成功回执告诉模型“图片已经读取”，但图片中间件真正构造模型图片输入时，需要从 State 的 `viewed_images` 找到图片信息。只恢复消息、不恢复对应字段，就会出现“显示读取成功，模型却没拿到图片”的矛盾。[Codex 的原始 Review](https://github.com/bytedance/deer-flow/pull/9740#discussion_r5046041516) 正是指出这一点。

解决方法直接沿用这条关系：**通过 Tool Call ID 找到已完成的 Task，再通过 Task ID 找到该 Task 在 Writes 表中对应的其他 Channel 修改记录。**

因此集合改为字典：

```python
pending = {
    "A": "task_A",
    "B": "task_B",
    "D": "task_D"
}
```

找到 `task_A` 后，便能知道除了 `messages`，还应恢复 `viewed_images`；其他工具若写了 `artifacts` 等字段，同样可以从对应 Task 的 Writes 找出。

最终代码并不是把所有原始写入一股脑重放。它先选出当前批次里**确实已经完成**的 Task，再选这些 Task 写过、并且图允许写入的非消息字段，然后取当前视图里**已经合并好的字段值**：

```python
completed = {pending[message.tool_call_id] for message in results}
fields = {
    key for task, key, _ in point.pending_writes
    if task in completed and key != "messages"
}

writable = graph_writable_channels(graph) or frozenset()
reducers = graph_reducer_channels(graph) or frozenset()
updates = {"messages": results}

for key in fields & writable & point.state_values.keys():
    value = copy.deepcopy(point.state_values[key])
    updates[key] = Overwrite(value) if key in reducers else value
```

**取已经合并好的值，而不是将旧增量再合并一遍。** 假设某个列表字段原来是 `[old]`，工具新增 `[new]`，当前视图已经是 `[old, new]`。若把整个 `[old, new]` 再交给“追加型” Reducer，旧数据可能重复。`Overwrite` 明确表示用这个完整值覆盖；不是再次追加一份增量。这里是解释该保护措施的教学例子，不代表 `viewed_images` 本身一定使用列表追加规则。

Worker 形成的输入可以简化为：

```python
{
    "messages": [ToolA, ToolB, ToolD, Human("继续")],
    "viewed_images": 已合并的图片信息
}
```

与 CP27 合并后，消息历史中仍保留原来的 System、Human、AI 工具批次。图片中间件随后读取恢复好的 `viewed_images`，在**构造模型请求时**载入图片数据；不会把图片的 Base64 内容永久当作普通 State 消息存起来。新输入中用户明确提供的其他非消息字段优先于恢复值。

### 补充：工具返回 `Command(update=...)` 后，State 立刻更新了吗？

这段代码里的 `update` 是**工具提交更新内容**，不等于“这个 Task 一完成，就通过 Reducer 提交整个 Super-step 的新 State”。

- **A 执行完成时**：产生 `messages`、`viewed_images` 等 Channel 的 Writes；这些 Writes 可以先持久化为 Pending Writes。CP27 仍然是最后提交的 Checkpoint。
- **整个 Super-step 完成时**：LangGraph 汇总各 Task 的写入，按各 Channel 的规则合并 State，再保存下一份 Checkpoint。
- **中途查询 `aget_state()`**：可以读取 CP27 与已落盘 Writes，**临时还原**包含 A 结果的 State；查询本身不会提交 CP28。

这就解释了本次 Bug 的关键反差：**任务结果可以已经落盘，查询也可以看到它，却仍然尚未进入下一份已提交的 Checkpoint。**

Codex 指出的修复又经过三类真实工具的针对性验证：

- `view_image`：恢复后由图片中间件组装的载荷，与原始 PNG 字节一致。
- `present_files`：旧文件与新增文件都保留，且不重复。
- `tool_search`：恢复工具搜索状态后，原有的“只在当前用户轮次可用”限制仍然生效；新用户轮次的中间件照常清理上轮的临时授权。

## 6. 维护者 Review：有些消息根本没有被识别

伴随状态的修复已经能通过 Task ID 找到其他 Channel，但维护者 [WillemJiang 的 Review](https://github.com/bytedance/deer-flow/pull/9740#discussion_r5046407304) 又发现了另一个独立问题：**我们有时连“哪个工具完成了”都没有识别出来。**

一个真实的 `ToolNode` 可以通过 `Command` 返回两种写法：

```python
ToolMessage(content="ok", tool_call_id="A")
```

```python
{"role": "tool", "content": "ok", "tool_call_id": "A", "id": "result-a"}
```

它们表达相同类型的工具结果，但 Python 中一个是 `ToolMessage` 对象，一个是 `dict`。此前恢复代码直接判断：

```python
if isinstance(message, ToolMessage):
    pending[message.tool_call_id] = task_id
```

如果 Pending Writes 里保存的是字典，这条记录就被跳过了。即便我们已经改成“工具调用 ID → Task ID”的字典映射，**映射的来源仍然只有被成功识别的消息**：Tool A 若以对象保存，可以恢复；Tool B 若以字典保存，仍可能被当作缺失，连伴随状态一起漏掉。

### 差异发生在崩溃前，修复发生在崩溃后

沿用同一个故障窗口，假设 A 的工具结果以字典形式返回：

| 时间 | 发生的事 |
|---|---|
| T1 | CP27 已提交，工具 A 开始执行 |
| T2 | A 返回字典形式的工具消息 |
| T3 | LangGraph 处理输出并保存 Pending Writes |
| T4 | 进程崩溃，CP28 尚未提交 |
| T5 | 重启，用户发送新消息 |
| T6 | Worker 读取 Pending Writes，尝试恢复 |

**在 T3，Full 和 Delta 对这份消息写入的保存处理不同**：本次测试的 Full 路径保留字典表示；DeltaChannel 的保存逻辑会通过 `ensure_message_ids()` 将其中的消息字典规范化为 ToolMessage。

```mermaid
flowchart TD
    T["T2：工具返回 dict"]
    T --> F["T3：Full 保存写入"]
    T --> D["T3：Delta 保存写入"]
    F --> FD["Pending Writes：dict"]
    D --> DD["ensure_message_ids() → Pending Writes：ToolMessage"]
    FD --> C["T4：进程崩溃，CP28 未提交"]
    DD --> C
    C --> R["T5/T6：重启后 Worker 读取"]
    R --> N["convert_to_messages()：统一成 ToolMessage"]
    N --> I["提取 tool_call_id → 匹配 Task ID"]
```

这里的“保存成 dict / ToolMessage”指**读取并还原后的 Python 数据类型**；数据库底层使用序列化编码保存数据，并不是 SQL 表直接放一个活的 Python 对象。我们不需要研究字节编码格式，恢复逻辑只要兼容两种读取结果即可。

当前视图之所以可能已经显示正常，是因为消息字段的合并规则在还原 State 时能够把字典形式处理成 ToolMessage；**原始 Pending Writes 与已经合并好的 State 不是同一种数据表示**。不能只根据查询接口看到 ToolMessage，就认定底层写入里也一定是 ToolMessage。

修复不需要改变 Full/Delta 的持久化方式，只在 T6 读取后统一处理：

```python
for raw in value if isinstance(value, (list, tuple)) else [value]:
    try:
        (message,) = convert_to_messages([raw])
    except (KeyError, TypeError, ValueError, NotImplementedError):
        continue

    if isinstance(message, ToolMessage) and message.tool_call_id:
        if message.tool_call_id in pending:
            return {}
        pending[message.tool_call_id] = task_id
```

这里逐条转换，格式错误的记录只影响它自己，不让一条坏数据遮住同一批次其他有效工具结果；重复的调用 ID 则不能随意猜测归属。

维护者用真实 `ToolNode + Command` 复现的两组失败，也在最终八组合测试中得到覆盖：

| 原始工具消息形式 | Checkpoint 模式 | 部分完成 | 全部完成 |
|---|---|---|---|
| ToolMessage 对象 | Full | 通过 | 通过 |
| ToolMessage 对象 | Delta | 通过 | 通过 |
| dict | Full | **失败 → 通过** | **失败 → 通过** |
| dict | Delta | 通过 | 通过 |

只有 Full + dict 的两组在类型修复前失败。最终八组全部通过，并新增了格式错误的 Pending Writes 测试。

## 7. 最终验证与合并

两条 Review 都集中在同一段 Worker 恢复逻辑，因此最后放进**第二次 Commit** [`14e0a04`](https://github.com/bytedance/deer-flow/commit/14e0a04c407983d906e820b9015127eeaccfe2df)：既恢复同一 Task 的其他 State 更新，也兼容字典形式的工具消息。整个 PR 的主要改动只有两次代码提交，不应把“Codex Review 修复”和“维护者 Review 修复”误认为各自独立的一次提交。

最终的 Worker 在普通追问前调用 `_pending_tool_updates(rollback_point, agent)`。它的关键顺序是：

```mermaid
flowchart TD
    A["Worker 已读取：当前 State 视图 + 原始 Pending Writes"]
    A --> B["定位末尾工具批次"]
    B --> C["逐条转换消息类型；建立 Tool Call ID → Task ID"]
    C --> D["只保留当前批次中已完成、可核实的工具结果"]
    D --> E["按已完成 Task 找其他可写 State 字段"]
    E --> F["使用当前视图已合并的值；必要时 Overwrite"]
    F --> G["把恢复结果放在新 Human 输入前"]
    G --> H["未完成工具仍由原中间件按缺失结果处理"]
```

对照最终源码，最关键的入口确实是：

```python
if updates := _pending_tool_updates(rollback_point, agent):
    graph_input = {
        **updates,
        **graph_input,
        "messages": [*updates["messages"], *incoming],
    }
```

这里 `**graph_input` 让普通新输入中的显式字段优先；`messages` 单独按“已完成工具结果在前、新 Human 在后”合并。此前读取回滚点已经拿到的 `aget` 视图与 `aget_tuple` 原始写入被复用，未添加单独的数据库查询。

最终验证包括：

| 范围 | 结果 |
|---|---|
| Gateway + SQLite，Full/Delta × 三种崩溃时机 | 修复前后对照符合预期，连续三次追问无旧工具重跑 |
| 首次四组 Worker 回归 | 修复前失败、修复后通过 |
| 真实 ToolNode + Command，8 种消息与存储组合 | 全部通过；两组 Full/dict 从失败变为通过 |
| 异常消息处理 | 单独回归通过 |
| 图片、文件展示、工具搜索 | 两种存储模式下的针对性恢复测试通过 |
| 扩展相关测试 | **1,186 通过、87 跳过** |
| Ruff / 格式 | 通过 |

另有四项 `test_gateway_health_ssl.py` 证书信任测试失败，未修改的 Worker 基线也出现相同失败；**完整后端 `make test` 没有全部跑完**。这属于验证范围，不改变已经完成的针对性复现与回归结论。

维护者评论已收到处理回复：[消息类型问题](https://github.com/bytedance/deer-flow/pull/9740#discussion_r5046630850)、[伴随状态问题](https://github.com/bytedance/deer-flow/pull/9740#discussion_r5046631011)。PR 于 **2026-12-24 22:46 UTC** 合并到上游，合并提交为 [`60b7852`](https://github.com/bytedance/deer-flow/commit/60b78525b50067bb487eea7f1b8be258e4980c8a)。

## 8. 这次修复留下的认识

这次贡献不是靠大范围重构解决问题，而是把**同一份执行历史在不同阶段究竟保存在哪里、读出来是什么、被谁使用**逐一核实。

- **“执行成功”“写入已经落盘”“下一份 Checkpoint 已提交”是三个不同阶段。** 工具结果落盘，不代表普通新输入必然继承。
- **恢复工具结果不只是恢复 ToolMessage。** 本次调度中 Tool Call 可以定位 Task，而同一 Task 可能写多个 Channel；从 Task ID 找回同一任务的完整状态，才能避免“回执成功、图片却没恢复”。
- **查询视图不等于底层 Writes 原样。** 视图已经经过合并与类型处理，恢复代码面对的原始写入却可能是字典，不能只支持一种 Python 类型。
- **恢复数据和重新执行是两回事。** 当工具可能有外部副作用时，普通追问只恢复已经确认的结果，不拿“没有回执”当作重新执行的许可。

这次 PR 解决的是**崩溃后普通追问丢失已持久化工具结果**，并没有解决“文件可能已经写入但完全没有回执时，究竟如何保证只执行一次”。后者仍属于另一项审批与不确定执行研究，不应当混进本次修复的结论。

---

## 资料与源码

- [原始 Issue #9738](https://github.com/bytedance/deer-flow/issues/9738) · [已合并 PR #9740](https://github.com/bytedance/deer-flow/pull/9740)
- [第一次提交 6a6d0da](https://github.com/bytedance/deer-flow/commit/6a6d0da9c27d75dd954dfaf870acc0b1d3c19a2c) · [最终修复提交 14e0a04](https://github.com/bytedance/deer-flow/commit/14e0a04c407983d906e820b9015127eeaccfe2df)
- [合并版本 Worker：`_pending_tool_updates`](https://github.com/bytedance/deer-flow/blob/60b78525b50067bb487eea7f1b8be258e4980c8a/backend/packages/harness/deerflow/runtime/runs/worker.py) · [回归测试](https://github.com/bytedance/deer-flow/blob/60b78525b50067bb487eea7f1b8be258e4980c8a/backend/tests/test_run_worker_delta_resume.py)
- [Codex Review](https://github.com/bytedance/deer-flow/pull/9740#discussion_r5046041516) · [维护者 Review](https://github.com/bytedance/deer-flow/pull/9740#discussion_r5046407304)
- 本仓库的[探索过程与最小图](../explorations/pending-tool-results/README.md)、[方案取舍](../explorations/pending-tool-results/decision.md)、[原始 Gateway 六组对照](../explorations/pending-tool-results/experiments/README.md)
- 前置知识：[LangGraph 执行机制](../knowledge/langgraph/execution.md)、[Checkpoint 与 Writes](../knowledge/persistence/checkpoint.md)、[四张表](../knowledge/persistence/data-model.md)。
