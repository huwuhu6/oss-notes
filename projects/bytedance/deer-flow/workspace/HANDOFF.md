# DeerFlow 交接｜P1 双工具与授权撤销

2026-12-26 · [看板 P1](board.md) · [方案取舍](../explorations/approval-recovery/README.md#p1-p2执行结果未知) · [第二版与命令](../explorations/approval-recovery/experiments/single-tool/README.md#53d6666-第二版候选)。用 53d6666 干净检出加对应实验补丁，避免叠加 50aa5d2 的第一版。尚未向 DeerFlow 提交。

同一暂停需要一次交齐，允许不同决定。恢复只处理仍待决的项。双工具实验中同时批准后 A 已存回执，B 写完退出，恢复仍能保留 A 成功、B 未知。原先的异常回退在撤销线程授权后会误报未执行，已补图级回归。

**下一步**沿 Gateway 的 mark_approval_answered 和运行准入检查同一个 request_id 能否有两个并发写入者。区分同批各自独立的工具与同一请求的冲突。只为能复现的竞争扩大修改范围。准备 PR 前复核当前上游和异常提示范围。

P2 独立保留，未定位事件持久化缺口，不能从 P1 推断审计历史全部丢失。P6 见[三组对照](../explorations/approval-recovery/README.md#p6-最小对照)。[环境说明](environment.md)
