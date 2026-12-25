# DeerFlow 学习与探索

第一次读，跟着同一个场景走。用户让 Agent 查看项目并写入文件。模型一次提出 A、B、C、D 四个调用，三个读目录，C 写文件。读到哪一步有疑问，就从那里进入。

## 按运行顺序读

| 想弄懂什么 | 入口 |
|---|---|
| 一个 HTTP 请求交给谁，什么时候才算完成 | [三层架构](knowledge/architecture/overview.md) → [一次请求的完整流程](knowledge/architecture/request-lifecycle.md) |
| 一轮到底多长，模型输出如何变成工具指令 | [执行粒度](knowledge/agent/execution-model.md) → [消息与配对](knowledge/agent/messages.md) → [模型终止](knowledge/agent/model-termination.md) |
| C 卡住了，排在它后面的 D 会执行吗 | [并行工具](knowledge/agent/tool-execution.md) → [审批机制](knowledge/approval/mechanism.md) → [批准后的恢复](knowledge/approval/lifecycle.md) |
| 同一份审批为什么会出现在多个地方 | [四张表](knowledge/persistence/data-model.md) → [Checkpoint 与 Writes](knowledge/persistence/checkpoint.md) |
| 重启后，为什么批准和发消息都失败 | [故障决策树与逐表变化](knowledge/persistence/recovery.md) |

## 按疑问读

- [模型用完预算却一个字都没写，是否应该重试？](explorations/output-truncation/README.md)
- [清空本地工具调用，为什么还会引用旧响应？](explorations/response-history/README.md)
- [用户已批准，重启后还要点拒绝？](explorations/approval-recovery/stranded-approval.md)
- [文件里明明有 ok，模型为什么说没执行？](explorations/approval-recovery/uncertain-execution.md)
- [GET 看到成功，追问却四个都失败？——PR #9740 完整案例](case-studies/persisted-tool-results-lost-on-followup.md) · [原始探索与实验](explorations/pending-tool-results/README.md)

## 接着研究

[短交接](workspace/HANDOFF.md) · [探索分支](workspace/research-map.md) · [未解问题](workspace/backlog.md) · [术语](glossary.md) · [源码与实验版本](workspace/sources.md) · [实验环境](workspace/environment.md)

本文档描述各次实验固定版本的主 Agent 路径。CP27、CP28 是讲解用编号。不同实验有不同的工具、消息和审批配置。
