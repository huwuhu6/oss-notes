# DeerFlow 交接｜P1 恢复拒绝后的工具消息

2026-12-26 · 先读[看板 P1](board.md)和[审批专题](../explorations/approval-recovery/README.md#p1-p2执行结果未知)。本阶段固定在 50aa5d2。原版写入 ok 后崩溃，重启拒绝旧审批，恢复轮和下一轮模型输入都称未执行。候选补丁在两种存储模式下均保留普通拒绝语义，曾批准的调用返回结果未知。未向上游提交。

**下一步**先审查同一请求的 audit.response 读写方。用[实验目录](../explorations/approval-recovery/experiments/single-tool/README.md#p1-与-p2复测-50aa5d2)的补丁恢复现场，查 ApprovalStore.finish、审批 API 和调用方是否依赖原 response 内容，判断保留标记是否会覆盖数据。对照必须包含 after-repeat，单看上一次 decision 会在第二次重启时失效。继续开发前核对上游变化和重复 PR。

P2 只有候选版的数据库事件快照，尚未定位事件缺失阶段。P6 恢复入口仍在[三组对照](../explorations/approval-recovery/README.md#p6-最小对照)，不要据残留审批自动重放。有关环境见[环境说明](environment.md)。
