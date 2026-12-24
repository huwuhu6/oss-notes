# 一条 AI 消息，为什么要跟四条工具消息？

用户说“检查目录并写入 ok”。模型返回的内容可能没有一句可见正文，却含有四条结构化指令。判断响应是否为空时，必须同时检查调用意图。

| 顺序 | 消息类型 | 本例信息 |
|---|---|---|
| 1 | SystemMessage | 约束 Agent 如何工作。此处为讲解而列出，系统提示也可能在请求时组装 |
| 2 | HumanMessage | 检查目录并写入 ok |
| 3 | AIMessage | tool_calls 中列出 A、B、C、D 的名称、参数和 ID |
| 4、5 | ToolMessage | A、B 的返回值 |
| 6 | ToolMessage | C 写入成功，或者返回被拒绝的原因 |
| 7 | ToolMessage | D 的返回值 |

## 两种 ID 分别回答什么

假设 C 的调用 ID 为 `call_hitl_1`。工具返回消息里的 `tool_call_id` 必须指向它，才能知道本条结果是在回答哪个调用。消息自己的 `id` 用于合并消息历史。沿用同一消息 ID 可能会更新旧消息。跨批次碰巧复用了调用 ID 时，要结合发起调用的那条 AI 消息判断，不能从会话开头随便挑一条同名结果。

## 看到 error，要再问它从哪儿来

拒绝、工具实际报错、框架发现结果缺失，都可以产生 error。前两者记录了一次真实处理。第三种是组装请求时补出的占位，用来补齐配对。实验中 C 的占位可简化成下面这样。

```json
{
  "type": "tool",
  "tool_call_id": "call_hitl_1",
  "status": "error",
  "content": "[Tool call was interrupted and did not return a result.]"
}
```

用户如果追问“刚才成功了吗”，这条占位在请求里会放在原 AI 消息和新 Human 消息之间。它只能说明组装上下文时没有找到配对结果。实际文件、持久化历史和发给模型的请求要分别查。

[连续追问三次的反例](../../explorations/pending-tool-results/README.md) · [工具批次如何执行](tool-execution.md)
