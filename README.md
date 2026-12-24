# oss-notes
Research notes, experiments and contribution history across open-source projects.

这里记录遇到的技术问题、曾经相信的解释、推翻它的证据，以及最后为什么选择某个修复。以 GitHub 上的 Issue 和 PR 跟踪交付，以这里的记录保留推理和实验。

| 项目 | 我想学原理 | 我想接着做 | 我想看方案取舍 |
|---|---|---|---|
| [DeerFlow](projects/bytedance/deer-flow/) | [从一次工具调用开始](projects/bytedance/deer-flow/topics/execution.md) | [审批恢复交接](projects/bytedance/deer-flow/HANDOFF.md) | [为什么只补回已完成的结果](projects/bytedance/deer-flow/decisions/0001-preserve-results.md) |

## 怎样使用

- 新对话可以直接指定项目的 HANDOFF.md，按其中的链接补充上下文。已有明确问题时直接查项目首页的问答索引。
- 新项目沿用 `projects/<owner>/<repo>/`。先有一份短索引和一个问题页。后续遇到相同概念再提炼专题。
- [如何选择文档](writing.md) · [问题模板](templates/case.md) · [决策模板](templates/adr.md) · [给协作 Agent 的说明](AGENTS.md)

修复代码由对应 Fork 管理。需要凭据的工作流留在隔离的实验仓库。这里只收录可分享的脱敏记录、脚本及必要证据。
