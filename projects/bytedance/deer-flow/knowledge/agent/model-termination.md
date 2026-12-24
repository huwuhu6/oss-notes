# 模型没有输出正文，Agent 该继续吗？

假设工具刚返回了一份长日志，下一次模型请求结束，正文是空字符串。判断这次请求有没有正常完成，先看是否生成了工具调用，再看结束原因和用量。这三种证据不能互相替代。

## 三种限制分别限制什么

“报告不超过一千字”是对内容长度的要求。接口按模型分词后的 Token 计量，字数和 Token 之间没有固定换算。上下文窗口约束一次请求能容纳多少输入和生成内容，输出上限则约束这次最多生成多少。长历史挤占空间时，即使设置很高的输出上限，也未必能实际用满。

有些模型的推理与正文共享输出预算。例如实际返回的 128 个输出 Token 中，推理占了 128 个。账单有输出用量，用户却看不到一个字。仅凭可见正文长度无法判断这次请求消耗多少，也无法判定重发同样的请求会不会有效。

## 结束原因在哪里

历史版本的 [长度检测入口](https://github.com/bytedance/deer-flow/blob/adce4bf83bef86ed0aa902bf9f615c62a2d6f34e/backend/packages/harness/deerflow/agents/middlewares/model_length_finish_reason_middleware.py) 把不同接口的信号归为长度限制。下表列举当时研究过的字段。实际是否被识别还取决于适配器保留了哪些元数据、启用了哪些检测器，以及前一层有没有提前重试。

| 接口 | 相关信号 |
|---|---|
| Chat Completions 兼容接口 | finish_reason 为 length |
| Responses | status 为 incomplete，incomplete_details.reason 为 max_output_tokens |
| Anthropic | stop_reason 为 max_tokens |
| Gemini | finish_reason 为 MAX_TOKENS |

## 用第二次请求验证判断

让模拟供应商第一次给出要测试的异常，只要收到第二次请求就成功。对空正文且无工具意图的 stop，实验观察到自动重试。换成已识别的 length，运行记录 model_length_capped，预设好的第二次成功始终没有机会返回。

正文写了一半的 length 可以保留已有文本。若涉及工具调用，即使前两个参数合法、第三个残缺，也会清空这一响应中的调用，避免让不完整的批次产生副作用。之前其他模型请求已完成的工具结果属于已有历史。

## 检测器存在，为什么仍可能走错路径

如果空响应判断只读取 finish_reason 或 stop_reason，只有 incomplete_details 的推理耗尽响应就可能先进入空回复重试。历史讨论见 [#9439](https://github.com/bytedance/deer-flow/issues/9439) 和 [#9441](https://github.com/bytedance/deer-flow/pull/9441)。调查供应商差异时，应记录适配器实际交给中间件的字段，并确认哪个判断先执行。

[截断后是否值得自动恢复](../../explorations/output-truncation/README.md) · [用户主动继续时的历史](../../explorations/response-history/README.md)
