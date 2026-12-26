# DeerFlow 审查经验

[独立自审](../../../../research-workflow.md#审查与复盘)后按改动类型选读。先用当前源码确定检查范围。历史反例只解释原则的来由，不限定模式、类型或测试组合。

## 检查方法

| 改动涉及 | 怎么找遗漏 | 怎么验证 |
|---|---|---|
| 数据表示与类型判断 | 从当前配置、写入方和读取方找出可达的数据表示，标出每次类型转换的位置。 | 用实际写入值走过匹配逻辑，对照原始数据和下游收到的内容。检查查询视图是否掩盖了类型差异。 |
| 状态恢复 | 从下游消费点倒推所需状态，追到产生这些状态的任务。逐项判断哪些应恢复、哪些应清空或由新输入覆盖。 | 分别断言主结果与关联状态。让关联状态缺失时，即使主结果正确，测试也能独立失败。 |
| 批量任务与重放 | 沿实际提交边界找出批次可能停下的位置，检查恢复入口是否会调度剩余任务。 | 对照全部完成与部分完成，分别核对恢复的结果、实际新增调用和外部效果。普通追问不应擅自执行未完成的操作。 |

## 历史反例与来源

- **数据表示与类型判断** · [#9740 维护者 Review](https://github.com/bytedance/deer-flow/pull/9740#discussion_r5046407304) · Full 的原始回执是字典，查询视图里已变成对象。只匹配 `ToolMessage` 的首版在 Delta 下通过，却漏掉了 Full 的回执。见 [p2red 对照](../explorations/pending-tool-results/experiments/review/README.md)。
- **状态恢复** · [#9740 Codex Review](https://github.com/bytedance/deer-flow/pull/9740#discussion_r5046041516) · 工具回执恢复了，同一任务的 `viewed_images` 却丢了，后续中间件取不到图片。见 [imageprobe 对照](../explorations/pending-tool-results/experiments/review/README.md)。
- **批量任务与重放** · [#9740 方案自审](../explorations/pending-tool-results/README.md#方案取舍) · 先调用 `invoke(None)` 再追问，四项都写入时看似可行。只有 A、B、D 写入时，恢复阶段会执行 C。见[最小图实验](../explorations/pending-tool-results/experiments/minimal-graph/README.md)。
