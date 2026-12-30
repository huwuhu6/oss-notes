# P15 工具返回字典时为什么没有执行回执

**工具已经执行，回执却可能缺失。** 当工具通过 `Command` 返回字典时，负责记录状态、回执和工具进度的代码看到的还是字典。等框架把它变成工具消息对象时，这几步已经结束。关闭审批也能复现。

**候选范围。** 在正常执行路径上，只转换属于当前调用的字典。提前返回和历史恢复可能绕过这个位置，不能补造执行记录，也不能推断 P14 的目标进度判重已经修复。以下均为实验原型，未跑完整服务或全套后端测试。

| 版本 | 比较范围 | 证据与限制 |
|---|---|---|
| `937aeed` | 原版与进程内原型各 12 组 | [初次对照](#实验与限制)。原版 8 组字典缺状态和回执，原型与对象结果一致 |
| `3c0763f` | 原版、独立原型、叠加存档 P9 和 P14 的组合版各 8 组 | [路径与原型](#结果入口的覆盖范围)。只取主、子两条工具处理链验证，没有启动完整父子任务 |

## 初次复现

在 [937aeed](https://github.com/bytedance/deer-flow/commit/937aeed19c8ae730518a59ccf30e05a02a1d47db) 上，预约工具通过 Command 返回相同内容。对象和字典最后都成为 ToolMessage，但中间件只给对象记录状态与回执。关闭审批也能复现。[初版脚本](experiments/probe.py)只在实验进程内替换处理函数。

[对照脚本](experiments/probe.py) · [原版与原型输出](experiments/result.txt) · [P11 历史写入对照](../pending-tool-results/experiments/review/README.md) · [P14 结果来源](../approval-recovery/README.md#p14-审批编辑后的-goal-进度判重)

## 为什么错过

[上游 #4977](https://github.com/bytedance/deer-flow/pull/4977) 已处理 Command 包裹的 ToolMessage。锁定的 langgraph-prebuilt 1.1.0 在 ToolNode._validate_tool_command 中调用 convert_to_messages 校验局部列表，并未把列表写回 Command。此时中间件仍可收到字典。

- [状态归一化](https://github.com/bytedance/deer-flow/blob/937aeed19c8ae730518a59ccf30e05a02a1d47db/backend/packages/harness/deerflow/agents/middlewares/tool_result_meta.py#L219-L249) 遍历时跳过字典。
- [工具进度](https://github.com/bytedance/deer-flow/blob/937aeed19c8ae730518a59ccf30e05a02a1d47db/backend/packages/harness/deerflow/agents/middlewares/tool_progress_middleware.py#L190-L205) 与 [回执](https://github.com/bytedance/deer-flow/blob/937aeed19c8ae730518a59ccf30e05a02a1d47db/backend/packages/harness/deerflow/agents/middlewares/tool_receipt_middleware.py#L77-L95) 分别筛选对象。最终消息转换不会补跑它们。
- P11 在[恢复时读取历史写入](https://github.com/bytedance/deer-flow/blob/937aeed19c8ae730518a59ccf30e05a02a1d47db/backend/packages/harness/deerflow/runtime/runs/worker.py#L3867)，不经过新结果入口。后端 git grep 'def _message_type(' 找到 7 处，部分只读 type，部分还映射 user 和 assistant。用途不同，不能据此认定七处缺陷。

## 实验与限制

固定模型，真实 create_agent 和预约工具，仅挂回执与错误处理中间件。每版按同步或异步、成功或错误、对象或 role/type 字典跑 12 组。输出依次是异步标志、表示、内容、状态、提取出的回执状态。原版 4 组对象正确，8 组字典均为 None 和空列表。原型 12 组对齐。另以同步 web_search 模拟请求串接工具进度和错误处理，连续问题次数从对象 1、两种字典无记录变为全部 1。此计数属于 ToolProgress，不能推导 Goal 判重已修复。

仅在进程内替换错误处理中间件引用的 normalize_tool_result。第一版无条件复制列表型 Command，原有 37 项中 3 项要求保留对象身份。改成仅发生转换才复制，五个文件 318 项通过，3 条警告。未测完整 Gateway 或全套后端。没有确认内置工具默认产生这种字典。

初版留下的混合调用、异常条目和容器问题，见 [3c0763f 的边界用例](experiments/routes-3c0763f/test_boundary.py)。不能据此删除审批兼容逻辑。

## 复现

按[环境说明](../../workspace/environment.md)同步基线依赖。在 backend 下将 PROBE 设为上方脚本绝对路径，使用 Bash。

```bash
export PYTHONPATH=tests:.
.venv/bin/python "$PROBE"
.venv/bin/python "$PROBE" --tests tests/test_{command_tool_result_semantics,tool_receipt_middleware,tool_progress_middleware,tool_result_meta,tool_error_handling_middleware}.py
```

## 结果入口的覆盖范围

**五组实际执行的调用恢复了工具名、状态元数据和回执。** 两组拒绝和一组人工提前返回都没有执行工具，原型保留原行为。每版均为这 8 组。[逐组输出](experiments/routes-3c0763f/results.txt)还记录了独立版 354 项测试通过、组合版 908 项通过。两套测试范围不同，不能相加，也不能当作已合并版本的验证。

[3c0763f](https://github.com/bytedance/deer-flow/commit/3c0763f716cc57a202d405a27757f47ccc6564e4) 上建议复用已有 normalize_tool_result。实际执行的工具返回 Command 时，转换匹配当前非空调用 ID 的工具字典，再沿用状态处理。工具名取本次调用值，与 ToolNode 给对象赋名一致。仅发生转换才复制容器。无需增加中间件或改动回执、工具进度、审批。见[两文件原型](experiments/routes-3c0763f/entry.patch)。

| 结果来源 | 谁先拿到结果 | 判断 |
|---|---|---|
| 主 Agent、嵌入客户端与子 Agent 的常规工具 | [共享构建器](https://github.com/bytedance/deer-flow/blob/3c0763f716cc57a202d405a27757f47ccc6564e4/backend/packages/harness/deerflow/agents/middlewares/tool_error_handling_middleware.py#L605-L645) 注册错误处理中间件。[顺序约束](https://github.com/bytedance/deer-flow/blob/3c0763f716cc57a202d405a27757f47ccc6564e4/backend/packages/harness/deerflow/extensions/ordering.py#L94-L106) 保证进度和回执层包在外面 | 可覆盖这两个消费者。内侧扩展仍可读到原始值。客户端仅查构建代码 |
| 提前返回 | [审批](https://github.com/bytedance/deer-flow/blob/3c0763f716cc57a202d405a27757f47ccc6564e4/backend/packages/harness/deerflow/approvals/middleware.py#L59)拒绝直接产生错误对象。关闭句柄解析时审批移到最外层，拒绝连回执层也不经过 | 拒绝没有执行，不补成功。外层自定义扩展直接返回字典也绕过转换。新增最内层 hook 同样会被跳过 |
| 内存与恢复 | Full 的 add_messages、Delta 的 merge_message_writes 会把字典合并为对象。[P11](../pending-tool-results/README.md) 则需识别尚未合并的写入 | 合并时已经错过进度与回执处理。恢复时不根据旧消息补造执行回执 |
| 自定义工厂 | [默认特性链](https://github.com/bytedance/deer-flow/blob/3c0763f716cc57a202d405a27757f47ccc6564e4/backend/packages/harness/deerflow/agents/factory.py#L278)包含该入口，完全接管 middleware 时由调用方决定 | 不强插额外中间件，不改变 TOOL_RAW 扩展看到的内容 |

[路径脚本](experiments/routes-3c0763f/routes.py)取主、子构建器中实现工具包装的中间件，主链加入审批。固定模型、实际 create_agent、内存检查点、异步图调用同步预约工具。未启动完整 Gateway 或父子任务。工具返回字典且省略 name。[输出](experiments/routes-3c0763f/results.txt)每组先列包装顺序，再列子链标志、句柄解析、动作、实际参数、归一化入参类型、最终工具名、消息状态、状态元数据、回执状态。base 为原版，df 为原型，combo 叠加存档的 P9、P14。

- 每版 8 组。四次主链批准或编辑和一次子链直调都执行一次，编辑实参为 B。原版五组缺名、缺元数据和回执，两种原型全部恢复。
- 两次拒绝均未执行，开启句柄解析时有错误回执，关闭时没有。early 是人工插在错误处理外侧的短路反例。三组在各版均保持原行为。
- [边界用例](experiments/routes-3c0763f/test_boundary.py)验证混合 ID、异常条目、已带元数据、列表和元组、其他状态和 goto、无转换时对象身份以及内存合并。元组仅在函数层验证。未覆盖自定义协议和所有插件。保留 P9、P14 的字典处理，因为它们还处理未经过该入口或不属于当前调用的消息。

### 复跑路径实验

按环境说明准备三个独立检出，R 指向复制出来的 routes-3c0763f。原版不改，独立版在根目录运行 `git apply "$R/entry.patch"`。组合版先按 [P14 复用 P9](../approval-recovery/experiments/single-tool/README.md#p14-结果来源与恢复) 应用 p14-base-10013.patch、p14-on-p9.patch 并生成 test_stack.py，再应用 entry.patch。三版分别在 backend 运行下列 Bash 命令，使用锁定环境的 Python。

```bash
export PYTHONPATH="$PWD/packages/harness:$PWD/packages/extension-api:$PWD:$PWD/tests"
python "$R/routes.py"
# 独立版，354 项通过
python -m pytest "$R/test_boundary.py" tests/test_{command_tool_result_semantics,tool_receipt_middleware,tool_progress_middleware,tool_result_meta,tool_error_handling_middleware,run_worker_delta_resume}.py -q
# 组合版，908 项通过，1 条弃用警告
python -m pytest "$PROBES/test_stack.py" tests/test_goal_operation_progress{,_worker}.py tests/test_tool_approval.py tests/test_tool_result_meta.py tests/test_gateway_services.py tests/test_serialization.py -q
```
