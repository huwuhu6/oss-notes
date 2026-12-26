# DeerFlow 交接｜P2 设计边界

2026-12-27 · [看板](board.md) · [历史讨论与结论](../explorations/approval-recovery/README.md#p2-上游设计依据) · [接口复跑](../explorations/approval-recovery/experiments/single-tool/README.md#p2-拒绝结果归属)

main 288f311 与 PR #9822 的 75d84ee 均把拒绝结果归到处理拒绝的 Run。审批行保留创建 Run，不能当作逐次历史。P1 修正文案并保留曾授权标记，未保留原授权类型。未找到逐次审计约定。

未找到依赖原批准类型的内置历史读取方。建议暂缓，若要推动逐次审计，先和维护者确认需求。暂不改 run_id 或全局刷盘策略。未对外发帖。
