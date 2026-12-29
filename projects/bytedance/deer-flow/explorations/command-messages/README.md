# P15 工具返回字典时为什么没有执行回执

在 [937aeed](https://github.com/bytedance/deer-flow/commit/937aeed19c8ae730518a59ccf30e05a02a1d47db) 上，预约工具通过 Command 返回相同内容。对象和字典最后都成为 ToolMessage，但中间件只给对象记录状态与回执。关闭审批也能复现。建议在工具结果进入中间件时，只转换当前调用匹配的字典。先保留为研究原型。

[对照脚本](experiments/probe.py) · [原版与原型输出](experiments/result.txt) · [P11 历史写入对照](../pending-tool-results/experiments/review/README.md) · [P14 结果来源](../approval-recovery/README.md#p14-审批编辑后的-goal-进度判重)

## 为什么错过

[上游 #4977](https://github.com/bytedance/deer-flow/pull/4977) 已处理 Command 包裹的 ToolMessage。锁定的 langgraph-prebuilt 1.1.0 在 ToolNode._validate_tool_command 中调用 convert_to_messages 校验局部列表，并未把列表写回 Command。此时中间件仍可收到字典。

- [状态归一化](https://github.com/bytedance/deer-flow/blob/937aeed19c8ae730518a59ccf30e05a02a1d47db/backend/packages/harness/deerflow/agents/middlewares/tool_result_meta.py#L219-L249) 遍历时跳过字典。
- [工具进度](https://github.com/bytedance/deer-flow/blob/937aeed19c8ae730518a59ccf30e05a02a1d47db/backend/packages/harness/deerflow/agents/middlewares/tool_progress_middleware.py#L190-L205) 与 [回执](https://github.com/bytedance/deer-flow/blob/937aeed19c8ae730518a59ccf30e05a02a1d47db/backend/packages/harness/deerflow/agents/middlewares/tool_receipt_middleware.py#L77-L95) 分别筛选对象。最终消息转换不会补跑它们。
- P11 在[恢复时读取历史写入](https://github.com/bytedance/deer-flow/blob/937aeed19c8ae730518a59ccf30e05a02a1d47db/backend/packages/harness/deerflow/runtime/runs/worker.py#L3867)，不经过新结果入口。后端 git grep 'def _message_type(' 找到 7 处，部分只读 type，部分还映射 user 和 assistant。用途不同，不能据此认定七处缺陷。

## 实验与限制

固定模型，真实 create_agent 和预约工具，仅挂回执与错误处理中间件。每版按同步或异步、成功或错误、对象或 role/type 字典跑 12 组。输出依次是异步标志、表示、内容、状态、提取出的回执状态。原版 4 组对象正确，8 组字典均为 None 和空列表。原型 12 组对齐。另以同步 web_search 模拟请求串接工具进度和错误处理，连续问题次数从对象 1、两种字典无记录变为全部 1。此计数属于 ToolProgress，不能推导 Goal 判重已修复。

仅在进程内替换错误处理中间件引用的 normalize_tool_result。第一版无条件复制列表型 Command，原有 37 项中 3 项要求保留对象身份。改成仅发生转换才复制，五个文件 318 项通过，3 条警告。未测完整 Gateway 或全套后端。没有确认内置工具默认产生这种字典。

提交前验证混合调用 ID、已有元数据、状态和路由保留、异常行与非列表容器。与 P9、P14 合跑，检查提前返回和未经过该入口的路径。不能据此删除审批兼容逻辑。

## 复现

按[环境说明](../../workspace/environment.md)同步基线依赖。在 backend 下将 PROBE 设为上方脚本绝对路径，使用 Bash。

```bash
export PYTHONPATH=tests:.
.venv/bin/python "$PROBE"
.venv/bin/python "$PROBE" --tests tests/test_{command_tool_result_semantics,tool_receipt_middleware,tool_progress_middleware,tool_result_meta,tool_error_handling_middleware}.py
```
