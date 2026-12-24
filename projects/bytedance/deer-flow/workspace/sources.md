# 如何从源码和证据复核结论

按问题定位函数和实验，源码链接固定到实验版本。

- [上游基线](https://github.com/bytedance/deer-flow/tree/6472fc7ce1ae18e720fa5574d8a477570821ec69) · [审批中间件](https://github.com/bytedance/deer-flow/blob/6472fc7ce1ae18e720fa5574d8a477570821ec69/backend/packages/harness/deerflow/approvals/middleware.py#L209-L265) · [Gateway 查找暂停](https://github.com/bytedance/deer-flow/blob/6472fc7ce1ae18e720fa5574d8a477570821ec69/backend/app/gateway/hitl_approval.py#L171-L218) · [消费等待与拒绝例外](https://github.com/bytedance/deer-flow/blob/6472fc7ce1ae18e720fa5574d8a477570821ec69/backend/app/gateway/services.py#L3521-L3554)
- [PR 的具体改动](https://github.com/huwuhu6/deer-flow/commit/6a6d0da9c27d75dd954dfaf870acc0b1d3c19a2c) · [Issue](https://github.com/bytedance/deer-flow/issues/9738) · [PR](https://github.com/bytedance/deer-flow/pull/9740)
- 先打开 [matrix.csv](../explorations/approval-recovery/experiments/matrix.csv)，再按 full-before、full-after、full-consume 等键查 results.json。C 列过滤了 allow，writes 列仅截取相关任务。复测证据见 recheck-6472fc7.jsonl。P11 的独立对照在 explorations/pending-tool-results/experiments/。
- 历史矩阵为 64c63b1 的 30 组，各组保留一次有效记录。6472fc7 复测其中 12 组。强制终止和延时用于稳定命中窗口，不能换算成生产故障率。未实测前端 UI、PostgreSQL、多机部署、真实供应商或子 Agent 的审批恢复。

[项目索引](../README.md) · [术语](../glossary.md)


## 按问题定位

以下路径相对于 [6472fc7 的 backend](https://github.com/bytedance/deer-flow/tree/6472fc7ce1ae18e720fa5574d8a477570821ec69/backend)，harness 指 packages/harness/deerflow。

| 要核实的问题 | 入口和关键动作 |
|---|---|
| 新任务和恢复请求从哪进 | app/gateway/routers/thread_runs.py，接着看 services.py 对 resume 与新消息的分流 |
| 谁判断暂停 | app/gateway/hitl_approval.py 的 find_pending_interrupts、validate_resume_request |
| 谁消费等待，重启时谁清理孤儿 | harness/runtime/runs/manager.py 的 mark_approval_answered、reconcile_orphaned_inflight_runs |
| 用户决定在哪记录 | harness/approvals/middleware.py 的 _decide，跟到 runtime.py 的 record_decision 和 store.py 的 finish |
| 哪份状态可用于回滚 | harness/runtime/runs/worker.py 的 _capture_rollback_point，接着看 runtime/checkpoint_state.py |
| 缺失结果怎样补齐 | harness/agents/middlewares/dangling_tool_call_middleware.py 的请求覆盖逻辑 |

早期响应协议实验用 adce4bf，审批矩阵首次用 64c63b1，后续 12 组及 P11 贡献基线为 6472fc7，补丁对照为 6a6d0da。不要把两个基线混成同一次复测。LangGraph 1.2.14 可沿 [执行循环](https://github.com/langchain-ai/langgraph/blob/1.2.14/libs/langgraph/langgraph/pregel/_loop.py) 的 _first、after_tick 和 _put_checkpoint 核对输入与提交。历史动机仅引用已有讨论，未在此次整理中重新核验全部上游状态。
