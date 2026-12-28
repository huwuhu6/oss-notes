# P9 第三版独立审查

**建议修改后再审。** [完整补丁](review-v3-801ae95.patch)基于 [801ae95](https://github.com/bytedance/deer-flow/tree/801ae95b98fd2b16163cd41056fb7abc30aeb66a)。本轮未改候选代码。以下行号均为应用补丁后的位置。[复现与输出说明](README.md#p9-v3-独立自审)。

用预约工具 reserve 做对照。模型始终提议 A，审批人改成 B 或 C，成功时统一返回 OK。真实审批图驱动脚本模型，捕获下一轮收到的 ToolMessage。Goal 计数用相同结果的直接调用作对照，评估端检查实际格式化文本。没有请求线上模型。

## 合并前应修复

### 1. Command 字典结果导致成功操作归到错误参数

[对照记录](review-matrix-v3.jsonl)中看 dict、dict_named 与 object。工具实际只调用一次，收到 B。返回 Command 时，以下两种结果最终都能成为 ToolMessage。

- messages 中放 ToolMessage 对象，主模型和 Goal Evaluator 看见 B，Goal 操作键等于直接调用 B。
- messages 中放字典，例如 `{"role":"tool","tool_call_id":"booking","content":"OK"}`，编辑标记缺失，两端都看不到 B，Goal 操作键等于直接调用 A。显式补上 name 仍会失败。回执关闭、在审批外层或内层均可复现无名字典的问题。

原因在 approvals/middleware.py:95 的 _record_edit。它只处理 ToolMessage 实例。此时 Command 里的字典还没有成为图状态里的消息对象。之后读取状态已经能看到对象，单看恢复后的类型会错过原因。

沿用 [#9740](https://github.com/bytedance/deer-flow/pull/9740) 的中断夹具，在 ToolNode 中注入已经确定的 A 改 B，覆盖 Full/Delta、整批写完/部分写完、对象/字典共八组。[结果](review-recovery-v3.jsonl)显示四组字典在首次查询时就缺标记，另外四组对象始终保留。已完成结果、图片状态、历史和调用次数均通过原断言。恢复层未丢失已写入的标记。

建议在结果写入边界识别当前调用的工具消息，覆盖对象与框架支持的字典表示。只更新匹配项，保留同批其他消息、附加字段、状态更新和返回顺序。验证 Goal 等于直接 B、不同于直接 A，覆盖同名和缺名两种字典。不要通过重跑工具补记录。

### 2. 错误结果缺少 name 时主模型与评估端读到不同信息

使用与 test_tool_approval.py 中 MandatoryGuard 类似的测试拦截器。审批通过后，拦截器返回包含 tool_call_id 和 error 状态、没有 name 的 ToolMessage。工具执行次数为零。三种回执配置下都写入了编辑标记，主模型看不到 B，Evaluator 可以看到 B，Goal 未计成功。只补 name 就恢复一致。工具本身抛异常，由 ToolErrorHandlingMiddleware 生成带名错误时也正常。

agents/middlewares/tool_result_meta.py:56、78 依赖结果自身的 name。runtime/goal.py:300 则允许从配对的调用取名。建议在审批层确认调用 ID 匹配后，用已知调用名补齐缺失项；已有冲突名称仍按不匹配处理。两端均应说明提交前改过，保留拒绝原因，不能暗示工具已执行。未确认默认内置拦截器普遍返回无名结果。

## 上下文压缩的范围需要明确

之前的 SQLite 重开测试特意把编辑过的消息保留在最近三条内。本轮把它移出保留窗口，实际截取 summarization_middleware.py:448 的摘要源文本。Full、Delta 均保留 A 与 OK，丢掉 B。A 改 B 和 A 改 C 的摘要源完全相同。压缩前两者的 Goal 键不同。这里没有推断摘要模型必然如何回答，也未证明压缩会重置已保存的 Goal 计数。

这是原有摘要读取方式留下的缺口。建议将本 PR 承诺限定为原始工具消息仍在上下文时的可见性，单独跟进摘要。如果要求压缩后也能区分批准值，应补摘要输入与变更检测的测试。仅给摘要提示词加一句提醒无法恢复缺失的数据。

## 谁写入，谁读取

| 数据 | 来源与变化 | 下游影响 |
|---|---|---|
| 原始提议 A | AIMessage.tool_calls 保持不变。参数句柄可在审批前被解析，审批卡片可能已与原提议不同 | 模型、循环检测、摘要和回执匹配仍可能读取 A |
| 审批卡与批准参数 B | _prepare 记录卡片，_validate_response 校验后用 override 传给后续中间件 | B 表示批准提交的参数。后续可拒绝、报错或继续处理 |
| id、name、proposal、actual | approved_args_identity 绑定调用与两份参数摘要，_record_edit 附在匹配结果的 additional_kwargs | 读取器校验 ID、名称和摘要格式。Goal 另核对原提议摘要。两端展示不做该额外比对 |
| operation | 仅在既有沙箱工具忽略 UI description 会改变摘要时出现 | Goal 比较操作身份。普通业务工具不应统一忽略 description |
| changes | 对比审批卡与批准参数，按顶层字段生成，详情限 1024 字节。审批时开启 PII 则省略 | 进入检查点、请求副本、评估文本。后续开启脱敏不会自动抹掉旧值。配置切换与历史重放归 P12 |
| 原始结果、status、回执与变换标记 | 工具或中间件返回，回执所见参数取决于顺序。ToolErrorHandling 在模型请求副本生成 reviewer_edit | 回执匹配后复用输出证据。已变换结果缺少可信回执时不能简单把截断文本当原结果。错误不计进展 |
| 历史与派生状态 | Gateway 清理客户端同名元数据。旧写入省略跳过已编辑条目。Worker 依据当前可见消息和待提交写入恢复 | 跳过旧写入省略依赖标记先写成功。没有结果时不推断执行成败。审批表不参与每次模型请求的回查 |

## 模式与证据边界

- **权限模式**。Ask 测了编辑、原样编辑、批准、拒绝。Auto 测了直通、拒绝、转人审编辑，自动审核只调用一次。Full 通常直通，always_ask_tools 命中时仍可编辑。以上正常工具对照符合预期。权限 Full 和存储 Full 属于不同配置。
- **回执**。关闭、外层记录提议、内层记录批准参数三种组装分别比较。正常编辑都得到 B。顺序实验手动组装中间件，实际 Gateway 路径另见[二轮实验](review-v2-801ae95.jsonl)。[#9317](https://github.com/bytedance/deer-flow/pull/9317) 本轮仍开放，调整顺序不能单独消除上面两个问题。
- **恢复和长期证据**。复跑 [#9822](https://github.com/bytedance/deer-flow/pull/9822) 的重放拒绝、混合审批和委派摘要测试，检查首次拒绝、既有授权、禁止擅自重试、调用次数。子代理桥、线程授权、同步和异步路径复用既有测试。没有穷举所有模式的笛卡尔积。
- **循环检测**。loop_detection_middleware.py:639 读取原提议与返回值。实际调用 _previous_observation，A 改 B 与 A 改 C 的非空成功记录相同。Goal 操作键不同。未证明实际跨 Run 触发错误停机，保留为语义差异。
- **评估时序**。两次修改的 Evaluator 输入不同，visible_conversation_signature 相同。runtime/goal.py:237 只采集可见用户与助手文本。Worker 另有检查点等条件。本轮未复现旧评估覆盖新状态，不据此认定并发故障。
- **未覆盖**。真实模型重试、全部长期记忆后端、真实外部调度、所有供应商及跨版本历史重放。不能从脚本模型收到通知推导出它一定遵循通知。

## 下一版验收

先将两条阻塞问题固化为仓库红测，再修结果写入边界。重跑字典/对象、缺名/有名、成功/失败、同批无关消息和中断恢复。比较工具执行次数、原始结果、持久标记、主模型输入、评估文本与 Goal 操作键。保持 #9740 和 #9822 的既有断言。摘要范围另行决定。
