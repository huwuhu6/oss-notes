# 从长度截断走到持久化

[项目首页](../README.md)按运行顺序组织。这里保留研究方向发生变化的原因。

```mermaid
flowchart TD
    M["模型耗尽输出额度"] --> A["是否值得自动恢复"]
    M --> B["用户手动继续时会引用谁的历史"]
    A --> C["转向可验证的工具可靠性"]
    C --> D["审批暂停后会不会重放"]
    D --> E["文件已写但没有回执"]
    D --> F["有暂停却无法批准"]
    E --> G["回执也落盘后再崩溃"]
    G --> H["追问丢失真实结果"]
```

1. 先用 MiniClaude 的恢复经验检验[DeerFlow 的停止策略](../explorations/output-truncation/README.md)。模型返回空正文可以有不同原因。检验继续生成时，意外走到[服务端历史](../explorations/response-history/README.md)。把用户手动追问和系统主动重试拆开，才重新对准问题。
2. 自动恢复需要额外预算，是否适合默认启用没有达成结论。此前抽样的 50 个未分配 bug 中，37 个有 active-pr 标签，另 8 个找到相关 PR，5 个有开发者跟进。这是当时选题的依据，不能推算新人成功率。转向从自己熟悉的暂停、恢复和幂等性主动提出假设。
3. [工具并行](../knowledge/agent/tool-execution.md)推翻了“第三项等人，第四项也得等”的预期。正常暂停后没有发现重放。改用异常退出，分出了[回执缺失](../explorations/approval-recovery/uncertain-execution.md)和[审批阻塞](../explorations/approval-recovery/stranded-approval.md)。
4. 继续推迟崩溃点才发现[回执已经保存也会丢失](../explorations/pending-tool-results/README.md)。关掉人工审批仍然复现，形成独立贡献。它不能解决前两项故障。

[待验证清单](backlog.md) · [当前交接](HANDOFF.md) · [怎样复核](sources.md)
