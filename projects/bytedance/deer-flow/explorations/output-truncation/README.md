# T1｜输出截断恢复

触发现象已验证，策略未定；状态见 [Board](../../workspace/board.md)。

**实验入口**：[百炼三次请求](experiments/README.md)只验证直连供应商时有无正文。查截断批次是否被执行，另见 [T2 的模拟请求矩阵](../response-history/experiments/matrix.txt)。不要用这两组结果推算真实 Agent 的任务完成率。

- 来源：[MiniClaude](https://github.com/huwuhu6/mini-claude/blob/main/docs/evolution/output_limit_recovery.md)，MIPS 任务 8000→32768 仍耗尽思考预算。丢弃截断响应，从可信历史重新生成当前决策，保留已执行工具结果。
- 仅当前轮降档：36/37/40/42 轮高档截断、低档恢复，44 轮耗尽恢复次数。模拟：持续保留有效降档 8 请求/1 恢复/6 工具轮完成；仅当前轮降档 9 请求/4 恢复/4 工具轮失败。真实 MIPS 未通过；自动升档、先扩容还是降档未定。
- DeerFlow 普通/计划模式：第一轮正常执行一工具，第二轮注入。正常回答 2 请求，空 stop 3 请求，推理耗尽/正文截断/工具批次截断均 2 请求；末者累计执行 1 次（第一轮）。当前截断批次整批拦截，不能把前批执行误当本批部分执行。默认无截断自动恢复。[终止原因](../../knowledge/agent/model-termination.md)。
- 反例：同一道题分别降低思考强度或把输出上限提高四倍，仍无正文。尚不能选出默认重试策略。重查时需要同预算、多任务的完成率和额外调用成本。
- 历史 [#7605](https://github.com/bytedance/deer-flow/pull/7605) 涉及 Todo 额外请求成本，[#7726](https://github.com/bytedance/deer-flow/pull/7726) 涉及截断可见性；不证明维护者反对有界恢复。
- 后续：真实任务按推理耗尽/上下文挤压/正文截断分类；等预算比较终止、原参数重试、降档、扩容，记录完成率、额外 token、重复副作用；先确认无人值守需求与维护者成本约束。手动 Continue 派生 [T2](../response-history/README.md)。
