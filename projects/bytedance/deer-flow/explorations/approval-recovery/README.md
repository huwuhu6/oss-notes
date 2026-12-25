# 经过哪些反例，我们才把问题拆开

最初想找的是“批准后崩溃会不会重复写文件”。正常暂停后分进程恢复没有重写 A、B、D，于是我们把退出点移到 C 写完的那一刻。沿着这个问题分出了三条线。

- [文件已写，为什么工具消息说没执行？](uncertain-execution.md)
- [审批已经出现，为什么却无法继续？](stranded-approval.md)
- [结果已经保存，为什么仍会消失？](../pending-tool-results/README.md)

[运行故障矩阵](experiments/README.md) · [下一步实验](NEXT.md)

以下推理来自实验和代码，不代表上游作者的设计动机。

## 1. “看得见审批框，所以一定有一条等待记录？”

如果成立，读到暂停后立刻批准就应该能成功。live 中先延迟 R1 的收尾，GET 已能读到中断，批准却返回 409；放开收尾后再次批准成功。我们只验证了接口。实际浏览器有没有在这个间隙显示按钮还不知道。

这个反例把“暂停已经可见”和“服务端已经可以消费等待”分成两件事。下一步把进程退出插到两者之间，early 重启后短暂的竞争变成持续的双 409。

## 2. “是不是只要启动 R2 就会丢失恢复资格？”

admit 和 consume 都已建立 R2，而且退出时都还 pending。差异是前者 R1 仍在等，后者 R1 已 success。恢复后只有前者能再次批准。于是下一题缩小到消费等待和挂接 Worker 之间。实验能判断故障点，不代表生产恢复代码也有足够证据识别它。

## 3. “没写入工具结果，重试一次就行了？”

before 和 after 的查询都看到 approve 和旧 interrupt，也都没有 C 的结果。前者文件未写，后者文件里有 ok。两者都可以通过全拒绝解除，后者会让模型听到与文件不符的“没有执行”。

因此多存一次批准状态只能证明授权。要判断能否重试，还需要外部回执、幂等约束或能证明执行尚未开始的记录。此次没有观察到实际重复写入。

## 4. “工具结果消失肯定也与审批相关？”

关掉人工审批仍复现。把退出点从任务写入之后移到下一快照提交之后，错误消失。GET 能读到结果，后续模型却读不到，排查方向从审批表转向普通新输入如何继承历史。只改错误占位文案仍然拿不回真实输出。

这才有了 [P11 的选择](../pending-tool-results/decision.md)。最初关于长度截断的疑问属于另一条线，不能用这里的进程崩溃实验来证明。

## 查证

[历史矩阵](experiments/matrix.csv) · [两版对照](NEXT.md) · [不含审批的实验](../pending-tool-results/README.md) · [源码与证据定位](#源码与证据定位)

## 来源与转向

此前从 MiniClaude 的截断恢复经验出发，研究 [自动恢复](../output-truncation/README.md) 和 [服务端历史](../response-history/README.md)。自动恢复的预算与默认启用价值未定；当时抽样 50 个未分配 bug，37 个有 active-pr 标签、8 个找到相关 PR、5 个有开发者跟进。这是选题依据，不是新人成功率。转向暂停、恢复和幂等性。[工具并行](../../knowledge/agent/tool-execution.md) 推翻了第三项等待会阻塞第四项的预期，正常暂停未发现重放，才改用异常退出。

当前主线 P6 的恢复入口是 [NEXT.md](NEXT.md)；其他任务见 [看板](../../workspace/board.md)。

## 源码与证据定位

- [上游基线 6472fc7](https://github.com/bytedance/deer-flow/tree/6472fc7ce1ae18e720fa5574d8a477570821ec69) · [审批中间件](https://github.com/bytedance/deer-flow/blob/6472fc7ce1ae18e720fa5574d8a477570821ec69/backend/packages/harness/deerflow/approvals/middleware.py#L209-L265) · [Gateway 查找暂停](https://github.com/bytedance/deer-flow/blob/6472fc7ce1ae18e720fa5574d8a477570821ec69/backend/app/gateway/hitl_approval.py#L171-L218) · [消费等待与拒绝例外](https://github.com/bytedance/deer-flow/blob/6472fc7ce1ae18e720fa5574d8a477570821ec69/backend/app/gateway/services.py#L3521-L3554)
- 先读 [matrix.csv](experiments/matrix.csv)，按 full-before、full-after、full-consume 等键查 [results.json](experiments/results.json)。C 列过滤 allow，writes 列只截取相关任务。[复测](experiments/recheck-6472fc7.jsonl)。
- 历史矩阵 64c63b1 共 30 组，各组一次有效记录；6472fc7 复测 12 组。强制终止与延时用于命中窗口，不代表生产故障率。未实测 UI、PostgreSQL、多机、真实供应商或子 Agent 审批恢复。

以下路径相对于 [6472fc7 的 backend](https://github.com/bytedance/deer-flow/tree/6472fc7ce1ae18e720fa5574d8a477570821ec69/backend)，harness 指 packages/harness/deerflow。

| 问题 | 入口 |
|---|---|
| 新任务与恢复 | app/gateway/routers/thread_runs.py、services.py |
| 判断暂停 | app/gateway/hitl_approval.py：find_pending_interrupts、validate_resume_request |
| 消费等待与孤儿清理 | harness/runtime/runs/manager.py：mark_approval_answered、reconcile_orphaned_inflight_runs |
| 用户决定 | harness/approvals/middleware.py：_decide，runtime.py：record_decision，store.py：finish |
| 回滚状态 | harness/runtime/runs/worker.py：_capture_rollback_point，runtime/checkpoint_state.py |
| 缺失结果 | harness/agents/middlewares/dangling_tool_call_middleware.py 请求覆盖逻辑 |

LangGraph 1.2.14 [执行循环](https://github.com/langchain-ai/langgraph/blob/1.2.14/libs/langgraph/langgraph/pregel/_loop.py) 的 _first、after_tick、_put_checkpoint 可核对输入与提交。P11 独立证据见 [专题](../pending-tool-results/README.md)。历史动机不代表已重新核验全部上游状态。
