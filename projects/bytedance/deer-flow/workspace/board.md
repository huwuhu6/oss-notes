# DeerFlow 研究看板

2026-12-25 · 研究状态按历史证据迁移，P11 合并状态已重新核实；其余故障未在本次迁移中复测。编号沿用原讨论，新增 T1–T4 用于其他分支。恢复时核对上游。

| 编号 | 问题 | 状态 | 当前进展 | 下一步 | 资料入口 |
|---|---|---|---|---|---|
| P1 | 已写文件却报告未执行 | 待推进 | after 已复现 | 区分普通拒绝、before、after 消息 | [证据](../explorations/approval-recovery/README.md#p1-p2执行结果未知) |
| P2 | Reject 覆盖 Approve | 待推进 | 表中已观察 | 查独立事件能否复原决策历史 | [审批](../explorations/approval-recovery/README.md) |
| P3–P5 | 残留暂停、双 409、拒绝解锁 | 待推进 | 接口复现，UI 未测 | 浏览器刷新后验证按钮及提示 | [阻塞](../explorations/approval-recovery/README.md#p3-p6-p10审批阻塞) |
| P6 | 消费等待与图进度不同步 | 研究中 | 已定位 admit/consume 差异 | 核对上游并复跑三组对照 | [下一步](../explorations/approval-recovery/README.md#p6-最小对照) |
| P7 | 多工具审批部分完成后崩溃 | 待探索 | 假设 | 两项审批分别记决定、执行次数和外部回执 | [审批](../explorations/approval-recovery/README.md) |
| P8 | 会话授权跨异常恢复 | 待探索 | 未验证 | 同一授权范围与变更参数各试一次 | [审批](../explorations/approval-recovery/README.md) |
| P9 | 编辑参数后批准再崩溃 | 待探索 | 未验证 | 比较原参数、授权参数、实际调用和恢复记录 | [审批](../explorations/approval-recovery/README.md) |
| P10 | 审批提前可见 | 待推进 | live 临时冲突、early 重启阻塞 | 查就绪信号，区分 UI 与接口可见 | [审批](../explorations/approval-recovery/README.md) |
| P11 | 普通追问丢失已持久化结果 | 已结束 | 修复合并 [#9740](https://github.com/bytedance/deer-flow/pull/9740)，2026-12-24 UTC | — | [独立专题](../explorations/pending-tool-results/README.md) |
| T1 | 截断自动恢复 | 待推进 | 已验证触发现象，策略未定 | 确认无人值守需求与成本约束，再扩充真实样本 | [截断](../explorations/output-truncation/README.md) |
| T2 | 响应 ID 续接（源自 T1） | 待推进 | 模拟载荷已验证，真实服务端未知 | 核对 #9312 关闭缘由、完整中间件链和供应商 | [历史](../explorations/response-history/README.md) |
| T3 | 等待前排队消息的恢复 | 待探索 | 实验设想 | 比对 [#8116](https://github.com/bytedance/deer-flow/pull/8116)，验证恢复 Run 是否接手 | [审批](../explorations/approval-recovery/README.md) |
| T4 | 并发审批 | 待探索 | 完成后重复提交不同于两客户端并发 | 验证同时提交 | [审批](../explorations/approval-recovery/README.md) |

研究从 T1/T2 转向工具可靠性与 P1–P10；P11 从审批崩溃实验衍生，关闭审批仍复现，因此独立建档。P11 修复不解决审批阻塞或执行结果未知。

[主线交接](HANDOFF.md) · [实验环境](environment.md)
