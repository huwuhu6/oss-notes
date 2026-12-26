# DeerFlow 交接｜P2 审批历史

2026-12-26 · [看板 P2](board.md) · [源码与结论](../explorations/approval-recovery/README.md#p2-审批行与事件) · [复跑](../explorations/approval-recovery/experiments/single-tool/README.md#p2-原版审批与事件对照)

53d6666 原版的单 Gateway、SQLite 实验中，批准事件在写后崩溃时未落库，重启拒绝又覆盖同一审批行。主动刷盘只保住事件。P1 [#9822](https://github.com/bytedance/deer-flow/pull/9822) 单独跟进。

下一步沿 journal_probe.py 的 default 场景，按同一 request_id 检查写后退出和重启拒绝后的恢复输入、Checkpoint 及其 writes，区分内部可恢复与接口可查询。只保存匹配结果，不归档原始输入。尚不能判定所有历史丢失。
