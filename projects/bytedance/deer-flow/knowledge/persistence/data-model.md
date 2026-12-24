# 四张表怎样拼出一次执行现场

同一个 SQLite 文件里，先查会话 T1 的运行记录，再查当前图分支和调用 C。下面的键用于追踪关系，省去了内部命名空间与存储编码细节。

| 表 | 查什么 | 关键线索 |
|---|---|---|
| runs | 哪次运行还在等用户 | thread_id、run_id、status、stop_reason、metadata 中的 hitl_approval |
| tool_approvals | 哪项操作的决定已经记录 | request_id、fingerprint、kind、status、decision，结合所属会话与用户 |
| checkpoints | 当前图进度 | thread_id、checkpoint_ns、checkpoint_id、parent_checkpoint_id、通道值与版本 |
| writes | 这个快照出发的任务留下了什么 | 同一快照和命名空间下的 task_id、idx、channel、value |

## 不要把几个 ID 直接等值关联

工具 C 的 tool_call_id 在模型消息中出现。审批载荷同时给出工具调用和审批请求的标识。LangGraph 的 task_id 则标识执行任务。先借中断载荷找到审批和任务，再按相同任务查看写入。不能假设这三个 ID 同名同值，也不能只凭工具名或最大的 checkpoint_id 跨线程取最新一条。

## 读一次已批准但没有结果的现场

此时 R1 可以是 success，等待元数据已移除，R2 为 running。审批记录可见 consumed / approve。图当前位置仍然是 CP27，A、B、D 有 messages 写入，C 只见中断。这里每条记录都在回答不同的问题。

要判断 C 有没有执行，先查相应任务有没有结果，再验证文件或外部回执。仅凭审批表无法回答。要判断是否能再次批准，还得检查 Gateway 是否有可消费的等待记录。

历史实验摘要过滤了 allow 决定，空数组不能解释成审批表没有记录。完整字段与时间点见[采集脚本](../../explorations/approval-recovery/experiments/probe.py)，快速读一行可先看[矩阵](../../explorations/approval-recovery/experiments/matrix.csv)。

[快照与增量](checkpoint.md) · [审批决策](../approval/lifecycle.md)
