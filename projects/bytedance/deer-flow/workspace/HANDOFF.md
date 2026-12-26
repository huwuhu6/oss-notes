# DeerFlow 交接｜P2 审批历史

2026-12-27 · [看板](board.md) · [方案边界](../explorations/approval-recovery/README.md#p2-保留什么) · [复跑](../explorations/approval-recovery/experiments/single-tool/README.md#p2-授权类型与-run-归属)

[PR #9822](https://github.com/bytedance/deer-flow/pull/9822) 的 75d84ee 在恢复拒绝后保留曾授权标记。单 Gateway、SQLite 同参对照无法从最终记录区分批准类型。行的 run_id 指向创建它的 Run。保持当前 decision 为拒绝可避免会话授权继续有效。

下一步讨论是否有具体需求查明被覆盖的动作和首次恢复拒绝的 Run。仅为模型提示无需扩展。如需逐次历史，先定义记录对象和去重边界。未改上游，未发帖。P1 复审独立跟进。
