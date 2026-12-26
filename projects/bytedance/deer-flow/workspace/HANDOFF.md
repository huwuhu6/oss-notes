# DeerFlow 项目交接

从[研究看板](board.md)按编号或 PR 进入对应专题。准备另开研究时先看[任务关联](board.md#任务关联)。同一专题可并行推进多个问题。

## 审批恢复的共同约束

- 授权、实际执行和结果持久化分开验证。曾获授权不能证明写入已发生，缺少回执也不能证明工具没有运行。判断能否重新执行时，对照[写入前后退出](../explorations/approval-recovery/README.md#p1-p2执行结果未知)和[等待与消费](../explorations/approval-recovery/README.md#p6-最小对照)。
- 区分当前有效授权与历史证据。变更审批记录时，检查[授权查询和拒绝后的行为](../explorations/approval-recovery/README.md#p2-保留什么)。复用实验前核对提交，区分原版、候选补丁和 PR 分支。
- 区分审批行的创建 Run 与拒绝结果所属的 Run。沿用旧实验前查看[P2 上游设计依据](../explorations/approval-recovery/README.md#p2-上游设计依据)和[接口复跑](../explorations/approval-recovery/experiments/single-tool/README.md#p2-拒绝结果归属)。
