# DeerFlow 审查经验

[定方案前](../../../../research-workflow.md#审查与复盘)先扫下表，按行为和数据流选用。以当前源码为准，历史反例只解释检查方法的来由。

## 检查方法

| 改动涉及 | 怎么找遗漏 | 怎么验证 |
|---|---|---|
| 模型交互 | 从项目支持的配置和适配器出发，找出供应商、协议或 SDK 对本次行为有影响的差异。哪些信息会被转换、丢弃或从旧状态复用？ | 按不同机制选代表路径，对照最终请求和下游实际收到的内容。涉及状态复用时，切换配置后检查旧状态是否仍生效，同时验证正常续接。 |
| 跨工具通用逻辑 | 核对每个依赖的字段来自公共接口还是某个工具的 Schema。去掉文件工具后，哪些判断会失效？ | 选一个参数结构不同的业务工具做对照，如修改邮件收件人。验证同一规则无需新增工具名分支或专属字段就能生效。 |
| 数据表示与类型判断 | 从当前配置、写入方和读取方找出可达的数据表示，标出每次类型转换的位置。 | 用实际写入值走过匹配逻辑，对照原始数据和下游收到的内容。检查查询视图是否掩盖了类型差异。 |
| 状态恢复 | 从下游消费点倒推所需状态，追到产生这些状态的任务。逐项判断哪些应恢复、哪些应清空或由新输入覆盖。 | 分别断言主结果与关联状态。让关联状态缺失时，即使主结果正确，测试也能独立失败。 |
| 批量任务与重放 | 沿实际提交边界找出批次可能停下的位置，检查恢复入口是否会调度剩余任务。 | 对照全部完成与部分完成，分别核对恢复的结果、实际新增调用和外部效果。普通追问不应擅自执行未完成的操作。 |
| 信息转述、摘要与截断 | 沿原始结果追到各个消费者。原文退出上下文后，哪些事实会丢失？后续渲染会添加什么建议？ | 让两次操作返回相同结果、只改变关键参数，检查各消费者能否按权限区分。涉及截断时再移除原文检查。对照实际执行记录和授权状态，验证关键事实仍可辨认，行动建议与事实一致。 |

## 历史反例与来源

- **信息转述** · [P9 内置工具对照](../explorations/approval-recovery/README.md#发布后的内置工具验证)中，工具实际写入了新值，但只报告成功或字段名。单看执行结果会漏掉模型与评估器仍看不到新值的问题。

- **模型交互 · 远程响应链** · [#10013 的审查](https://github.com/bytedance/deer-flow/pull/10013#discussion_r5082672016)发现本地审批通知已省略邮箱，实际请求却仅发送新问题与上一轮的 `previous_response_id`。[复现与对照](../explorations/approval-recovery/README.md#p9-脱敏后的响应链)记录了四种脱敏配置组合。检查 Chat Completions 的本地历史和 Responses API 的远程续接时，隐藏旧值还要排除指向未脱敏历史的引用，并保留原始记录。

- **跨工具通用逻辑** · [P9 二轮候选](../explorations/approval-recovery/README.md#p9-二轮审查)只展示部分文件工具的批准路径。换成邮件工具后，模型只能知道参数改过。[三轮实验](../explorations/approval-recovery/README.md#p9-通用参数变更)用相同逻辑展示修改后的路径或收件人。

- **数据表示与类型判断** · [#9740 维护者 Review](https://github.com/bytedance/deer-flow/pull/9740#discussion_r5046407304) · Full 的原始回执是字典，查询视图里已变成对象。只匹配 `ToolMessage` 的首版在 Delta 下通过，却漏掉了 Full 的回执。见 [p2red 对照](../explorations/pending-tool-results/experiments/review/README.md)。
- **状态恢复** · [#9740 Codex Review](https://github.com/bytedance/deer-flow/pull/9740#discussion_r5046041516) · 工具回执恢复了，同一任务的 `viewed_images` 却丢了，后续中间件取不到图片。见 [imageprobe 对照](../explorations/pending-tool-results/experiments/review/README.md)。
- **批量任务与重放** · [#9740 方案自审](../explorations/pending-tool-results/README.md#方案取舍) · 先调用 `invoke(None)` 再追问，四项都写入时看似可行。只有 A、B、D 写入时，恢复阶段会执行 C。见[最小图实验](../explorations/pending-tool-results/experiments/minimal-graph/README.md)。
- **工具消息与持久摘要** · [#9822 维护者复现](https://github.com/bytedance/deer-flow/pull/9822#discussion_r5059541423) · 首版工具消息已提示执行结果未知，委派摘要却仍建议换方案重试。修复把执行提示和重新授权要求放在反馈前，用 `approval_denied` 区分审批拒绝与普通取消。[长反馈对照](../explorations/approval-recovery/experiments/single-tool/README.md#pr-9822-验证)在首版两例均失败，修复后通过，首次拒绝和重放拒绝的累计调用次数分别为 0 和 1。
