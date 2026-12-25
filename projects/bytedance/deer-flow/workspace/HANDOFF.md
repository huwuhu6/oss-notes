# DeerFlow 交接｜P6 审批等待被消费后的崩溃窗口

2026-12-25 · 从[看板 P6](board.md)回到[三组最小对照](../explorations/approval-recovery/README.md#p6-最小对照)。本轮只核对存档。6472fc7 的 12 条复测轨迹与 64c63b1 对应记录一致，尚未确认最新上游行为。

R1 是等待批准的旧 Run，R2 是新建的恢复 Run。admit 和 consume 都在 R2 挂接 Worker 之前退出，重启后 R2 都被清理。admit 仍能批准，consume 中 R1 已变为 success，图仍显示 C 待审批。新消息得到 approval_pending，批准得到 no_pending_approval，全拒绝后才能继续。现场知道 C 未进入，生产恢复代码未必知道。after 中同样出现双 409，文件却已写入。

**下一步只做一件事**：对照 [#7979 的讨论](https://github.com/bytedance/deer-flow/pull/7979#discussion_r4504262981)和最新上游，沿 mark_approval_answered 到 Worker 挂接查清哪些持久化证据能证明 C 尚未开始。先记录版本与证据缺口，再按看板决定是否复跑。不要据此自动重放工具。

从审批实验分出的 [P11](../explorations/pending-tool-results/README.md) 已合并。普通追问丢回执、图片状态和字典消息的证据见 [Review 记录](../explorations/pending-tool-results/experiments/review/README.md)，与审批解锁分开处理。[实验环境](environment.md)
