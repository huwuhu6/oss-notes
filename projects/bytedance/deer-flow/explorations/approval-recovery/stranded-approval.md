# 看得见审批，为什么不能批准？

**接口已复现，浏览器表现待验证。** 最初我们把所有 409 都归成同一个问题，直到在三个不同的时刻按下退出键。先读[双 409 的判断条件和逐表变化](../../knowledge/persistence/recovery.md)。

## 一个短暂竞争怎样变成持续阻塞

live 暂缓 R1 收尾。会话接口可以读到 C，立即批准却因为仍有运行中的任务而失败。放开收尾后重试就可以。这不等价于审批已被消费。

early 在同一个窗口直接退出。用户还没作决定。重启后失去执行者的 R1 被标成 error，图里仍有 C。新消息 409，首次批准也 409。恢复时不能假设每条残留审批都已被用户批准过。

## R2 已经存在，原等待就没了吗？

把 R2 都固定在 pending。admit 里 R1 还在等，重启能再次批准。consume 里 R1 已 success，重启只能靠拒绝清理。建立 R2 和消费 R1 是两件事。真正需要进一步检查的是，服务端能否可靠判断执行权是否已经移交。

## 为什么不直接允许再次批准

历史 [#7979 的早期审查](https://github.com/bytedance/deer-flow/pull/7979#discussion_r4504262981) 提出了消费等待与启动 Worker 之间的风险，[后续讨论](https://github.com/bytedance/deer-flow/pull/7979#discussion_r4506490154)涉及拒绝清理。[#8033](https://github.com/bytedance/deer-flow/pull/8033) 把工具级审批和独立存储引入这套流程。[#9421](https://github.com/bytedance/deer-flow/pull/9421) 调整测试等待时机，可以避免测到未就绪的 Run，不能由此推断线上已经消除了窗口。

若只看“有 interrupt、没等待 Run”就开放批准，[写入已发生的 after 反例](uncertain-execution.md)也会被放行。反过来，全部要求拒绝，early 又让从未作出决定的用户失去了批准机会。

## 还值得讨论的两套设计

一条路让审批表承担 pending 到决定的完整生命周期，图只存引用。另一条路把审批和执行拆成两个图节点，让授权结果先提交。二者都要处理并发消费和执行结果未知。交互上可以区分“拒绝授权”和“放弃恢复并继续会话”。这些属于建议，尚未改动上游。

[下一组实验](NEXT.md) · [历史数据](experiments/results.json)
