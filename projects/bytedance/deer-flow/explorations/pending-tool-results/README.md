# P11｜普通追问丢失已持久化工具结果

已结束：[Issue #9738](https://github.com/bytedance/deer-flow/issues/9738)、[PR #9740](https://github.com/bytedance/deer-flow/pull/9740)，2026-12-24 UTC 合并，60b78525b50067bb487eea7f1b8be258e4980c8a。基线 6472fc7。[完整案例](../../case-studies/persisted-tool-results-lost-on-followup.md)。

## 证据与机制

CP27 含模型发出的四个工具调用，A/B/C/D 的结果还在关联写入里。P11 是我们对这项实验的编号。

把人工审批完全关掉也能复现。最关键的一次对照是文件里已经有 ok，四份结果写入也都存在，GET 也能读到。收到普通新消息后，模型却认为四个工具全部中断。

- 原版从已提交的 CP27 继续处理普通新输入，没把之前的待合并结果一起带进去。新分支上的消息变成 AI 调用后直接跟 Human 追问。
- DanglingToolCallMiddleware 在组装模型输入时发现缺失配对，补入带原 tool_call_id 的错误 ToolMessage，内容为 `[Tool call was interrupted and did not return a result.]`。连续三次追问都看见它，GET 却没有真实结果。不能把临时补齐等同于持久修复。

| 位置 | 内容 |
|---|---|
| CP27 本体 | S、H、AI |
| 关联任务写入 | A、B、C、D 的成功结果 |
| GET 当前状态 | S、H、AI、四条真实结果 |
| 新输入路径 CP28 | S、H、AI，新问题在输入写入里 |
| CP29 | S、H、AI、H2 |
| 发往模型 | S、H、AI、四条临时占位、H2 |
| 回答之后 | S、H、AI、H2、新回答 |

此处 CP28 是普通新输入产生的快照。沿原图正常完成时，同一编号代表另一条路径的下一份快照。不能把两条路径拼成一条时间线。真实结果仍在旧写入里。占位处理只改模型请求。连续追问三次，均看到同样的问题。

## 方案取舍

| 输入方式 | 四项都写入 | 只有 A、B、D 写入 | 缺少 C 时新执行 |
|---|---|---|---|
| 普通输入 | H2 | H2 | 无 |
| 先 invoke(None) 再追问 | A B C D H2 | A B C D H2 | C |
| Command(update=...) | H2 A B C D | H2 A B C D | C |

只测完整批次，第二种很像答案。少一条结果后，这个办法会把 C 跑起来。第三种还改变了顺序。最小图用列表追加验证调度，不把这个顺序直接推广到所有消息合并器。见[原始六行结果](experiments/minimal-graph/graph.jsonl)和[独立脚本](experiments/minimal-graph/minimal.py)。在干净的 Python 3.12 环境中进入 experiments/minimal-graph，安装 requirements.txt 后执行 `python minimal.py`。实验会主动退出子进程。

| 路径 | 能否恢复真实内容 | 代价与风险 |
|---|---|---|
| 只改缺失结果的占位文案 | 不能 | 改动小，但模型仍拿不到已有结果 |
| 自动继续原工具步骤 | 可能 | 可能执行未完成的任务，普通消息被赋予恢复操作的意义 |
| 复用回滚快照并选择末批工具结果 | 对既可见又有写入支持的结果可以 | 需要按批次和调用 ID 筛选，防止把旧结果带回 |

## 选择与限度

选第三项。只在当前会话头的普通用户输入上处理，按原顺序将结果放到追问前。跳过历史重放、编辑重跑及审批恢复。保留真实的失败结果，遇到无法可靠配对的批次不猜测。无需新增数据库读取。

没有解决审批等待丢失、外部副作用不确定或已损坏的历史。若框架改变新输入合并语义、出现结果重复，或工具输出不再位于末尾，应先重跑 [对照实验](experiments/gateway/README.md)，再决定是否移除或替换这段逻辑。

## 最终补丁与验证

- 首版 [6a6d0da](https://github.com/huwuhu6/deer-flow/commit/6a6d0da9c27d75dd954dfaf870acc0b1d3c19a2c)：复用回滚快照，筛选末批真实 ToolMessage，缺失 C 仍走旧占位。
- Review 后 [14e0a04](https://github.com/huwuhu6/deer-flow/commit/14e0a04c407983d906e820b9015127eeaccfe2df)：调用 ID 映射 task ID，恢复同任务可写 companion channels 的已物化值，reducer 字段用 Overwrite；逐条 convert_to_messages 兼容 Full 原始 dict 和 Delta ToolMessage，异常条目跳过、重复 ID 放弃猜测。
- 1186 focused tests passed，87 skipped；非完整后端套件。Review、真实图回归和限制见案例。
- [Gateway 六组对照及复现](experiments/gateway/README.md)；[原审批矩阵](../approval-recovery/README.md#源码与证据定位)。不解决审批阻塞、未知外部副作用或旧损坏历史。
