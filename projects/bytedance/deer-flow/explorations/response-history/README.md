# T2｜截断后响应 ID 续接

## 主链复测

288f311 上，本地丢弃截断的工具调用后，下一次请求仍可能续接该响应。见[复现步骤](experiments/README.md#288f311-主-agent-中间件链)和[请求摘要](experiments/chain-288f311.txt)。未观察到工具执行，真实服务端是否拒绝或继续使用旧内容未知。

[长度中间件](https://github.com/bytedance/deer-flow/blob/288f311ed710fc68ca91f5f7945a3ed4d93c4895/backend/packages/harness/deerflow/agents/middlewares/model_length_finish_reason_middleware.py#L188-L215)在长度耗尽时清理工具，却只在流中断时移除响应 ID。langchain-openai 1.2.1 的 _get_last_messages 从后往前找 resp_，只发送命中消息之后的内容。

| 同线程追问 | 原版 | 临时扩大清理条件至 interrupted or contains_tool_call |
|---|---|---|
| 无更早 ID，自动续接开启且命中前缀 | 单工具、三工具各两种流式设置均只发追问，引用 resp_length | 4 例无续接 ID，input 各 5 项 |
| 已有 resp_prior，再发生截断 | 两例引用 resp_capped，只发追问 | 两例退回 resp_prior，4 项输入包含原任务、截断提示和追问 |

另 12 个截断对照、4 个正常调用或纯文本截断对照、66 个上游用例均通过。验收应检查续接目标和实际载荷，不能要求所有场景都没有 ID。

[同方向 PR #9312](https://github.com/bytedance/deer-flow/pull/9312) 关闭未合并，覆盖本条件及更多工具改写路径。[审查](https://github.com/bytedance/deer-flow/pull/9312#pullrequestreview-6349049451)认可方向，公开评论未说明关闭原因。暂缓重复提 PR。[#9845](https://github.com/bytedance/deer-flow/issues/9845) 涉及历史工具结果缩短，本例在工具执行前即触发。

## 早期最小链

基线 adce4bf；模拟请求载荷已验证，真实供应商行为未知。源自 [T1](../output-truncation/README.md)，状态见 [Board](../../workspace/board.md)。

**实验入口**：[复现说明](experiments/README.md) · [16 组请求矩阵](experiments/matrix.txt) · [测试](experiments/test_followup.py)。层级为真实 Agent 与模拟 HTTP 服务，先看第二次请求的 previous_response_id，再看 input 和工具次数。

- 本地历史清除工具调用不保证服务端历史同步：适配器可能发送 previous_response_id，仅发送新增 input。resp_length 是模拟 ID，不是终止原因。
- 初测只看 input 与工具次数，遗漏完整请求；自动续接需开关开启且 ID 以 resp_ 开头，resp-length 不符合。

| 模拟 ID | 自动续接 | 第二次请求带回旧 ID | input 项数 |
|---|---|---|---:|
| resp-length | 关闭或开启 | 否 | 4 |
| resp_length | 关闭 | 否 | 4 |
| resp_length | 开启 | 是 | 1 |

[原始矩阵](experiments/matrix.txt) 每行最后一列都是零次执行。一个工具和三个工具、流式和非流式分别都命中同一个组合。三个工具时刻意让前两个完整、最后一个缺参数。在这组模拟中本批没有任何工具执行。旧响应 ID 只在 16 组中的 4 组被带回。

- 候选：仅截断且必须清除工具调用时移除旧响应 ID，正常文本/调用不变。上游 66 项 + 正常对照 4 项 + 新增 16 项，[原版 4 失败](experiments/baseline-summary.txt)，[候选全通过](experiments/candidate.txt)。
- 限制：MockTransport 局部验证，完整主 Agent 清理链及真实供应商报错未验证。继续前核对 [#9312](https://github.com/bytedance/deer-flow/pull/9312) 和后续处理。
- 反例：用 resp-length 测到的阴性结果只覆盖未命中续接前缀的路径。更换适配器时，先证明正常响应能够续接，再用截断响应做对照。工具执行次数为零不能证明服务端历史已经清除。
