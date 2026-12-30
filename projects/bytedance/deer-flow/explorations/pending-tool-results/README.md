# P11｜普通追问丢失已持久化工具结果

**工具结果已保存，普通追问仍可能让模型看到“执行中断”。** 原版处理新输入时没有带上末批待合并的结果。修复把能够可靠配对的结果按原顺序放回追问之前。只覆盖当前会话最新位置的普通输入，不处理审批恢复、历史重放或编辑重跑，也不推断缺失结果的工具是否执行。

[Issue #9738](https://github.com/bytedance/deer-flow/issues/9738)、[PR #9740](https://github.com/bytedance/deer-flow/pull/9740)，北京时间 2026-12-25 06:46 合并至 [60b7852](https://github.com/bytedance/deer-flow/commit/60b78525b50067bb487eea7f1b8be258e4980c8a)。基线 6472fc7。[完整案例](../../case-studies/persisted-tool-results-lost-on-followup.md)。

## 实验索引

| 要判断什么 | 证据入口 | 基线与层级 |
|---|---|---|
| 为什么普通追问不能直接恢复整个步骤 | [最小图](experiments/minimal-graph/README.md)，比较 fresh / resume / command，重点看 partial 与 ran | 独立 LangGraph + SQLite，版本见该组依赖 |
| 真实接口何时丢回执，工具是否重跑 | [Gateway](experiments/gateway/README.md)，比较 partial / complete / advance | 6472fc7 与首版补丁，关闭审批、脚本模型、进程重启 |
| 为什么恢复回执后仍看不到图片，为什么 Full 跳过字典 | [Review](experiments/review/README.md)，查 imageprobe、more、p2red、p2focus | 6a6d0da、本地中间版、14e0a04，内存图与工具探针 |

## 证据与机制

下表用 CP27、CP28、CP29 代称相邻快照，S/H/AI 分别为系统、用户和助手消息。完整批次中 CP27 含四个工具调用，A/B/C/D 的结果还在关联写入里。P11 是我们对这项实验的编号。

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

只测完整批次，第二种很像答案。少一条结果后，这个办法会把 C 跑起来。第三种还改变了顺序。最小图用列表追加验证调度，不把这个顺序直接推广到所有消息合并器。见[原始六行结果](experiments/minimal-graph/graph.jsonl)和[独立脚本](experiments/minimal-graph/minimal.py)。复现步骤及限制见[最小图实验说明](experiments/minimal-graph/README.md)。

| 路径 | 能否恢复真实内容 | 代价与风险 |
|---|---|---|
| 只改缺失结果的占位文案 | 不能 | 改动小，但模型仍拿不到已有结果 |
| 自动继续原工具步骤 | 可能 | 可能执行未完成的任务，普通消息被赋予恢复操作的意义 |
| 复用回滚快照并选择末批工具结果 | 对既可见又有写入支持的结果可以 | 需要按批次和调用 ID 筛选，防止把旧结果带回 |

## 首版遗漏的反例

- **只恢复回执**。图片读成功但中间件找不到图片，文件展示列表也只剩旧项。恢复范围按执行任务关联。若换状态合并方式，先查追加历史是否重复、显式输入能否覆盖，以及新轮是否仍会清空上一轮工具选择。
- **只识别 ToolMessage 对象**。只测 Delta 看不出问题。Full 的原始字典在视图中已转为对象，旧匹配却跳过两条回执。更换 LangGraph 版本时同时检查原始写入与下一节点输入，不能只看线程 GET。详见 [p2red](experiments/review/observations-20261224.txt)。

## 选择与限度

采用回滚快照筛选末批结果。只在当前会话头的普通用户输入上处理，按原顺序将结果放到追问前。跳过历史重放、编辑重跑及审批恢复。保留真实的失败结果，遇到无法可靠配对的批次不猜测。无需新增数据库读取。

没有解决审批等待丢失、外部副作用不确定或已损坏的历史。若框架改变新输入合并语义、出现结果重复，或工具输出不再位于末尾，应先重跑 [对照实验](experiments/gateway/README.md)，再决定是否移除或替换这段逻辑。

## 最终补丁与验证

| 版本 | 用途 | 证据和边界 |
|---|---|---|
| `6472fc7` | 原版复现 | [关闭审批、脚本模型、重启后的普通追问](experiments/gateway/README.md) |
| `6a6d0da` | 首版 | [仍遗漏图片状态和字典回执](#首版遗漏的反例) |
| `14e0a04` | 修正两个遗漏 | [定向测试](experiments/review/README.md) 1186 通过、87 跳过，未完成全量后端测试 |
| `60b7852` | 合并提交 | 下文链接实现。定向结果来自 `14e0a04`，不能算作合并后重跑 |

- 首版 [6a6d0da](https://github.com/huwuhu6/deer-flow/commit/6a6d0da9c27d75dd954dfaf870acc0b1d3c19a2c)：复用回滚快照，筛选末批真实 ToolMessage，缺失 C 仍走旧占位。
- [Codex 的 P1](https://github.com/bytedance/deer-flow/pull/9740#discussion_r5046041516) 指出图片回执恢复了，viewed_images 却丢失。[维护者的 P2](https://github.com/bytedance/deer-flow/pull/9740#discussion_r5046407304) 发现 Full 下字典回执本身就没被识别。两处一起修于 [14e0a04](https://github.com/huwuhu6/deer-flow/commit/14e0a04c407983d906e820b9015127eeaccfe2df)。这里的 P1/P2 与审批看板编号无关。
- [最终实现](https://github.com/bytedance/deer-flow/blob/60b78525b50067bb487eea7f1b8be258e4980c8a/backend/packages/harness/deerflow/runtime/runs/worker.py#L3646-L3697)：逐条 convert_to_messages，跳过转换失败的值。由 tool_call_id 找到写入任务，再从同 task_id 取可写字段名。只保留末批在当前视图可见的回执，重复 ID 时放弃匹配。LangGraph 1.2.14 在保存 DeltaChannel 前调用 ensure_message_ids，列表中的已知消息字典可能已被转成对象，Full 不保证这一步。
- 取的是字段合并后的值，同字段多任务写入时并不分离每个任务的贡献。Reducer 字段用 Overwrite，避免把历史再次追加。新输入显式提供的非消息字段优先，回执按视图顺序放在用户消息之前。保留已有 error 回执，不把没有回执的任务当作已完成。
- [首版 Gateway](experiments/gateway/README.md)验证普通追问；[Review 回归与真实工具探针](experiments/review/README.md)验证字典、畸形条目、图片载荷、文件去重和跨轮过滤。1186 通过、87 跳过是最终定向套件，不能与首版 624 相加。
