# 如何从源码和证据复核结论

按问题定位函数和实验，源码链接固定到实验版本。

- [上游基线](https://github.com/bytedance/deer-flow/tree/6472fc7ce1ae18e720fa5574d8a477570821ec69) · [审批中间件](https://github.com/bytedance/deer-flow/blob/6472fc7ce1ae18e720fa5574d8a477570821ec69/backend/packages/harness/deerflow/approvals/middleware.py#L209-L265) · [Gateway 查找暂停](https://github.com/bytedance/deer-flow/blob/6472fc7ce1ae18e720fa5574d8a477570821ec69/backend/app/gateway/hitl_approval.py#L171-L218) · [消费等待与拒绝例外](https://github.com/bytedance/deer-flow/blob/6472fc7ce1ae18e720fa5574d8a477570821ec69/backend/app/gateway/services.py#L3521-L3554)
- [PR 的具体改动](https://github.com/huwuhu6/deer-flow/commit/6a6d0da9c27d75dd954dfaf870acc0b1d3c19a2c) · [Issue](https://github.com/bytedance/deer-flow/issues/9738) · [PR](https://github.com/bytedance/deer-flow/pull/9740)
- 从项目目录先打开 [matrix.csv](../cases/approval-recovery/matrix.csv)，再按 full-before、full-after、full-consume 等键查 results.json。C 列过滤了 allow，writes 列仅截取相关任务。复测证据见 recheck-6472fc7.jsonl。P11 的独立对照在 cases/pending-tool-results/。
- 历史矩阵为 64c63b1 的 30 组，各组保留一次有效记录。6472fc7 复测其中 12 组。强制终止和延时用于稳定命中窗口，不能换算成生产故障率。未实测前端 UI、PostgreSQL、多机部署、真实供应商或子 Agent 的审批恢复。

[项目索引](../README.md) · [术语](../glossary.md) · [实验与源码](sources.md)

## 版本与定位

1. 历史矩阵基线 `64c63b17dd4e060f3cb8dbc69d5476f9439329d1`。15 个场景 × full/delta，见 cases/approval-recovery/ 下的 matrix.csv、results.json、probe.py、run.py。看 before / after 时必须同时核对 bytes、runs、C 决定、writes 和模型输入。
2. 上游基线 `6472fc7ce1ae18e720fa5574d8a477570821ec69`。同目录 recheck-6472fc7.jsonl 包含 live、pause、admit、consume、before、after × 两种模式。12 组结构化结果逐组与历史记录相同。新会话要重新核验当前上游，不能把这份快照当永久状态。
3. P11 独立问题为“已落盘工具结果在普通追问后从上下文消失”。[Issue #9738](https://github.com/bytedance/deer-flow/issues/9738) 与 [PR #9740](https://github.com/bytedance/deer-flow/pull/9740) 在归档时均 Open。Fork [huwuhu6/deer-flow](https://github.com/huwuhu6/deer-flow) 的 fix/preserve-pending-tool-results，提交 6a6d0da。该补丁不会恢复丢失的等待资格。P11 的命令和对照在 cases/pending-tool-results/。新修复从上游单独开分支。
4. 查源码从 backend/app/gateway/hitl_approval.py 的 find_pending_interrupts、validate_resume_request 和 mark_approval_answered 开始，再看 backend/app/gateway/services.py 中消费等待到 create_task 的区域，接着查 backend/packages/harness/deerflow/approvals/middleware.py 的 _decide。查看最新版本时按符号找，避免沿用旧行号。
