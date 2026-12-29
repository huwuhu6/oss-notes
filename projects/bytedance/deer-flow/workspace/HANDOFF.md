# DeerFlow 项目共同约束

交接单项任务见[交接说明](handoffs/README.md)。从[研究看板](board.md)按编号或 PR 进入对应专题。准备另开研究时先看[任务关联](board.md#任务关联)。同一专题可并行推进多个问题。

## 项目定位与设计边界

[官方 README](https://github.com/bytedance/deer-flow#readme) 将 DeerFlow 2.0 定位为通用、可扩展的 Super Agent Harness，覆盖研究、编程、内容创作等任务。讲解时可以用读写文件举例。设计和修复时，先区分通用机制与特定工具的约定，不能从讲解示例推导出所有工具都具备的字段或行为。

涉及审批、上下文、Goal 等通用逻辑时，设想部署中只有业务工具，完全没有文件操作。通用逻辑应当仍然成立。文件路径、版本检查等专属语义留在确实依赖它们的功能里。见[审查方法](review-lessons.md#检查方法)。

## 审批恢复的共同约束

自 [P9 合并](../explorations/approval-recovery/README.md#p9-合并复盘)起，原始工具调用保留提议，匹配的工具结果可携带 `deerflow_approval_edit`。编辑详情可能省略，失败结果也可能有通知。核对执行成败和操作是否相同时，不能只看通知。复现旧版本时先确认是否包含 6c59fab。

- 授权、实际执行和结果持久化分开验证。曾获授权不能证明写入已发生，缺少回执也不能证明工具没有运行。判断能否重新执行时，对照[写入前后退出](../explorations/approval-recovery/README.md#p1-p2执行结果未知)和[等待与消费](../explorations/approval-recovery/README.md#p6-最小对照)。
- 区分当前有效授权与历史证据。变更审批记录时，检查[授权查询和拒绝后的行为](../explorations/approval-recovery/README.md#p2-保留什么)。复用实验前核对提交，区分原版、候选补丁和 PR 分支。
- 区分审批行的创建 Run 与拒绝结果所属的 Run。沿用旧实验前查看[P2 上游设计依据](../explorations/approval-recovery/README.md#p2-上游设计依据)和[接口复跑](../explorations/approval-recovery/experiments/single-tool/README.md#p2-拒绝结果归属)。
