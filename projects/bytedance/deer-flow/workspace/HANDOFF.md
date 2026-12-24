# 接手 DeerFlow｜审批恢复

2026-12-24 · 当前只查一个窗口：**R1 已消费等待，R2 尚未挂接 Worker 就崩溃。**

下一页只读 [三组最小对照](../explorations/approval-recovery/NEXT.md)。先核对最新上游与相关 Issue、PR，再复跑 pause / admit / consume。目标是确认生产代码能否可靠区分“确定未执行”和“执行结果未知”。先讲证据和边界，暂不发帖或改远端。

已知对照中，前两组重启后还能批准，consume 则新消息和批准都 409，全拒绝可解除。不能据此重跑所有工具。需要解释两次 409 再读 [故障恢复](../knowledge/persistence/recovery.md)。

[PR #9740](https://github.com/bytedance/deer-flow/pull/9740) 处理普通追问丢结果，独立跟踪。若讨论它，直接读 [P11](../explorations/pending-tool-results/README.md)。

[专题索引](../README.md) · [环境](environment.md)。用一个例子讲清每张表和用户可见的变化，区分观测、推断和建议。

[切换分支](research-map.md) · [P1–P11](backlog.md)
