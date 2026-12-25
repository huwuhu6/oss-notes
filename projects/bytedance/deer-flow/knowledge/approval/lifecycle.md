# 用户点批准后，运行从哪里恢复

A/B/D 已完成，C 等待审批。R1 是触发等待的 Run，R2 是提交决定后启动的 Run。

主 Agent 的这条路径会再次向 runs 接口提交 command.resume.responses。里面有审批 request_id、模型 tool_call_id 和 option_id（如 approve）。它们各自指审批事项、工具调用和用户选择。LangGraph 还有自己的中断标识，交给框架恢复时由服务端匹配。

1. Gateway 核对当前暂停和响应，创建 R2。服务端消费 R1 对应的等待，再交给 Worker 执行。正常样本里 R1 变成 success，R2 由 pending 到 running。R1 成功仅说明这次等待已处理，不能推出 C 成功。
2. Worker 从保存的进度恢复。直觉上像回到 interrupt 的下一行，实际会从相应节点或任务入口重新进入，重新走到 interrupt 时拿到恢复值。此前保存过的任务结果可被复用。写在 interrupt 前且未受保护的副作用有重复风险。
3. 审批中间件校验恢复值，记录决定，再把获准的调用交给后续检查和工具处理器。如果拒绝，就返回拒绝结果。记录 approve 只表示授权，后面的检查、执行、结果写入都有可能失败。
4. 正常批准样本里，文件由 0 变为 2 字节，写入可见 __resume__ 和 messages，图向前推进，R2 最终 success。正常拒绝则文件仍为 0，C 得到 error，A/B/D 保留成功。两条路径都能让对话继续。

**Checkpoint 会保存 approve 吗？** 图里可有恢复值、任务状态和结果等相关信息。业务决定直接查 tool_approvals。此次样本里没有一次把“决定、文件写入、结果、下一份快照”共同提交的事务。即使增加一次批准后的 checkpoint，文件已写、结果未落盘的窗口仍在。

**有 interrupt 和 resume 就能判断待审批吗？** 只适合作为检查线索。Gateway 会看当前快照任务、已知任务写入、必要时的历史与 Run 记录。历史回退代码在看到较新的 resume 时会停止寻找旧暂停。处理多任务、分支或多个审批时，不能统计整张 writes 表中标记的个数来做判断。旧 interrupt 留在表里本身很正常。

[项目索引](../../README.md) · [术语](../../glossary.md) · [源码定位](../../explorations/approval-recovery/README.md#源码与证据定位)

## 在数据库前停三次

| 停在哪儿 | R1 / R2 | C 的审批表 | C 的任务写入 |
|---|---|---|---|
| 等用户 | waiting_for_input / 尚无 | 未见用户决定 | interrupt |
| 放行工具前 | success / running | approve | 故障样本里仍只有 interrupt |
| 工具正常交回结果 | success / 执行中或已结束 | approve | 可同时看到 interrupt、resume、messages |

这里的“只有”限定在原中断任务的相关通道，准备计划是另一个任务。正常观测中，审批决定先记录，图任务完成后才看到恢复值和结果。数据库里残留 interrupt 不代表现在还得回答它。仅存在 resume 也不能推出任务有输出。

正常拒绝时也会有匹配 C 的 ToolMessage，状态为 error。这个任务已完成处理，下一次模型请求可以解释用户拒绝了什么。在同一批 B、C 都需审批的对照中，用户分别批准 B、拒绝 C，只有 B 新增执行，先前 A 和 D 没有重跑。该对照使用分进程图实验，具体 Gateway 异常恢复仍需独立验证。

[四张表的键](../persistence/data-model.md) · [若此刻崩溃](../persistence/recovery.md)
