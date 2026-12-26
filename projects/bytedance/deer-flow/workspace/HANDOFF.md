# DeerFlow 交接｜P2 审批历史

2026-12-26 · [看板](board.md) · [结论和设计约束](../explorations/approval-recovery/README.md#p2-恢复证据与边界) · [复跑](../explorations/approval-recovery/experiments/single-tool/README.md#p2-恢复输入与历史)

48d4b7e 原版单 Gateway、SQLite，写后退出再拒绝时，普通批准在所查记录中不可还原。编辑后拒绝仍留编辑参数，撤销后拒绝仍留 revoked。带键重试、两次用户提交和框架重放的计数不同。P1 [#9822](https://github.com/bytedance/deer-flow/pull/9822) 单独跟进。已回复委派摘要的审查意见并推送 822736d，待复审。

下一步先与用户讨论要保留首次授权还是逐次决定，再定实现和验收。不能修改 live 答复的等值比较语义，不能把旧授权恢复成有效授权。本轮没有改上游实现或对外发帖。
