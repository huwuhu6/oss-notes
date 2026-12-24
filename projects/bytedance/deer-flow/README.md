# DeerFlow｜工具执行、审批与故障恢复

**先记住一个反例。** 用户批准写入文件，数据库记下 approve，服务进程随即退出。重启后系统说还有审批，新消息发不出去，再点批准也失败。选择拒绝后，会话恢复，模型看见“没有执行”。我们做了两次几乎一样的实验，一次文件为空，另一次文件里已经有了 `ok`。从“批准过”到“执行过”再到“模型知道执行过”，中间有几次独立写入。

## 按问题阅读

| 你现在想弄懂什么 | 只读这一页 |
|---|---|
| 用户说的一轮，到底是几次 Run 和模型请求？ | [请求与工具并发](topics/execution.md) |
| 四张表怎么分工？CP28 是 CP27 加上 writes 吗？ | [快照与任务写入](topics/checkpoint.md) |
| interrupt 会保存程序现场吗？谁负责显示审批？ | [批准与恢复](topics/approval.md) |
| 为什么又说有审批、又说没审批？Reject 改了哪些数据？ | [重启决策树](topics/recovery.md) |
| 为什么工具干完了，模型却说被中断？ | [普通追问丢结果](topics/follow-up.md) |
| 哪些猜测被实验推翻？ | [排查过程](investigation.md) |
| 为什么 #9740 没碰审批逻辑？ | [ADR 0001](decisions/0001-preserve-results.md) |
| 想找术语、源码、实验入口 | [术语](glossary.md) · [源码](topics/sources.md) |

## 继续工作

[新对话交接](HANDOFF.md) · [审批恢复下一步](cases/approval-recovery/NEXT.md) · [P11 复现实验](cases/pending-tool-results/README.md)

基线为 2026-12-24 归档的主 Agent + SQLite 实验。Full、Delta 各有对照，未实测浏览器或多机部署。专题描述这一版本，当前上游进度以 GitHub 为准。
