# 审批恢复｜P1–P10、P12–P14、T3–T4

任务状态：[Board](../../workspace/board.md)。历史基线 64c63b1（30 组）、6472fc7（12 组复测）。P1 单工具另测 [50aa5d2](https://github.com/bytedance/deer-flow/commit/50aa5d2b91004af5021894b69558e3394dd8a222)，另在 53d6666 上验证 P1 双工具恢复，未复跑整个旧矩阵。

## 复用审批实验前

先核对源码提交，区分原版、候选补丁和已合并版本。按问题选证据。

- **用户批准后，工具真的执行了吗？** 分开核对授权、实际执行和结果保存。批准不能证明写入成功，缺少回执也不能证明工具没运行。决定是否重试前，对照[写入前后退出](#p1-p2执行结果未知)和[等待记录何时消失](#p6-最小对照)。
- **现在还有授权吗？** 历史上批准过的记录可能已被撤销。修改审批记录前，核对[授权查询和拒绝后的行为](#p2-保留什么)。
- **拒绝结果属于哪次运行？** 创建审批记录的运行与收到拒绝结果的运行可能不同。见[P2 上游设计依据](#p2-上游设计依据)和[接口复跑](experiments/single-tool/README.md#p2-拒绝结果归属)。
- **工具最终执行了模型提议的操作吗？** 先确认版本是否包含 [P9 合并提交](#p9-合并复盘) `6c59fab`。该版本保留原始提议，匹配的工具结果可携带 `deerflow_approval_edit`。编辑详情可能省略，执行失败也可能出现通知。判断操作是否相同和执行是否成功时，需另查实际调用和结果。

## 实验索引

| 要判断什么 | 先读哪组 | 基线与层级 |
|---|---|---|
| T4 两个请求能否同时答复 | [结论](#t4-并发审批) · [复现](experiments/approval-controls/README.md#t4-并发审批) | 6472fc7，单进程 Gateway + SQLite，8 组 |
| P14 判重为何会同时漏计和多计 | [结论](#p14-审批编辑后的-goal-进度判重) · [复现](experiments/single-tool/README.md#p14-判重对照) · [候选比较](experiments/single-tool/README.md#p14-结果来源与恢复) | 937aeed 两版修复与 12 组 Gateway。7691782，8 组 Gateway、12 组非文件审批图、[顺序与变换](experiments/single-tool/README.md#p14-回执顺序与提前返回)、[单字段原型](experiments/single-tool/README.md#p14-单字段与句柄) |
| P9 合并后模型与评估器能看到什么 | [合并复盘](#p9-合并复盘) · [内置工具](#发布后的内置工具验证) · [响应链](#p9-脱敏后的响应链) · [离线输入](experiments/single-tool/README.md#p9-离线邮件输入) · [合并后反馈](#p9-合并后反馈) | 6c59fab 合并代码，[5ee0453 独立复现](experiments/single-tool/README.md#p9-合并后独立复现) |
| P9 拆分前的 v4 候选 | [完整补丁 v4](experiments/single-tool/review-v4-dda5a2c.patch) · [仅看自审修复](experiments/single-tool/review-v3-to-v4.patch) · [结论](#p9-自审修复) · [复现](experiments/single-tool/README.md#p9-自审修复) | dda5a2c，不依赖 #9317 |
| P9 v3 独立自审 | [审查结论和数据流](experiments/single-tool/review-v3.md) · [复现](experiments/single-tool/README.md#p9-v3-独立自审) | 801ae95 + v3，发现两个合并前需修复的问题 |
| P9 三轮审查入口 | [完整候选补丁 v3](experiments/single-tool/review-v3-801ae95.patch) · [通用参数变更](#p9-通用参数变更) · [复现](experiments/single-tool/README.md#p9-通用参数变更) | 801ae95，文件读回、批量审批与模拟邮件 |
| P9 是否依赖文件工具 | [内置工具对照](#p9-内置非文件工具对照) · [复现](experiments/single-tool/README.md#p9-内置非文件工具对照) | 801ae95 + v3，定时任务与后台任务列表各三组 |
| P9 二轮审查入口 | [完整候选补丁 v2](experiments/single-tool/review-v2-801ae95.patch) · [二轮审查](#p9-二轮审查) · [复现](experiments/single-tool/README.md#p9-二轮审查) | 801ae95，含旧写入省略修正，未改中间件顺序 |
| P9 首版审查入口 | [完整候选补丁](experiments/single-tool/review-801ae95.patch) · [设计与取舍](#p9-合并版审查) · [复现](experiments/single-tool/README.md#p9-合并版审查) | 801ae95 含 #9822，保留作对照 |
| P9 能否只复用回执 | [结论](#p9-回执能否替代审批信息) · [对照](experiments/single-tool/README.md#p9-回执能否替代审批信息) | 5a117df，关闭回执的 Gateway 实验与描述字段反例 |
| P9 回执与审批顺序 | [本轮结论](#p9-回执与审批顺序) · [实验及增量补丁](experiments/single-tool/README.md#p9-回执与审批顺序) | 5a117df，保留原始提议，复核单字段原型 |
| P9 前期设计（已重新讨论） | [两个 PR 的边界](#p9-设计定稿) · [复现](experiments/single-tool/README.md#p9-设计定稿) | d6ca62b，计数候选回归、展示大小与截断 |
| P9 两条编辑能否统一处理 | [批量恢复](#p9-批量恢复) · [实验](experiments/single-tool/README.md#p9-批量恢复) | 317f7af 加候选补丁，真实 Gateway、脚本模型 |
| P9 审批后如何理解一次操作 | [提议和执行](#p9-提议和执行) · [复现](experiments/single-tool/README.md#p9-提议和执行) | 同一 Run 的结果配对、并发回写和模型读回 |
| P9 候选版代码和压缩恢复验证 | [完整补丁](experiments/single-tool/review-317f7af.patch) · [审查顺序](#p9-候选补丁审查) | 317f7af，421 项通过、5 组 Gateway、2 组跨进程 |
| P9 输出变成预览后能否保留实际操作 | [补丁与测试](experiments/single-tool/README.md#p9-分开记录参数和输出) · [方案比较](#p9-独立参数摘要) | 317f7af，5 组 Gateway、234 项定向测试 |
| P9 不同提议最终都读 A 会继续吗 | [读写对照](experiments/single-tool/README.md#p9-反向去重与操作标识) · [结论](#p9-重复读取被算作新进展) | 317f7af，7 组 Gateway、6 项函数对照 |
| P9 编辑后 Goal 会提前停止吗 | [复现](experiments/single-tool/README.md#p9-四文件-goal) · [结论](#p9-编辑路径让-goal-提前停跑) | 399b0f1、e7340a2，9 组 Gateway，含两组实验干预 |
| P9 编辑路径后回执指向哪个文件 | [实验](experiments/single-tool/README.md#p9-改路径与回执) · [结论](#p9-改路径后的回执归属) | 399b0f1，8 组 Gateway + 3 组 Goal 函数对照 |
| P9 编辑后的写入与模型看到的参数是否相同 | [脚本与结果](experiments/single-tool/README.md#p9-编辑参数与模型输入) · [结论](#p9-编辑参数与执行证据) | ecea155，Gateway + SQLite，6 组轨迹和 2 组正常对照 |
| T3 审批恢复会自动接手排队消息吗 | [排队消息对照](experiments/single-tool/README.md#t3-排队消息对照) · [结论](#t3-审批前排队) | 288f311，普通 Web Gateway + SQLite，3 组 |
| P2 审批行和用户消息是否归到同一 Run | [接口对照](experiments/single-tool/README.md#p2-拒绝结果归属) · [设计依据](#p2-上游设计依据) | 288f311 与 75d84ee，4 组 Gateway + SQLite |
| P2、P8 带 P1 标记时还能区分哪种授权 | [同参对照](experiments/single-tool/README.md#p2-授权类型与-run-归属) · [取舍](#p2-保留什么) | PR 75d84ee，Gateway + SQLite + 授权列表，合并前测得 |
| P2、P8、P9 原答复能否找回，编辑、撤销、重试有什么差别 | [恢复与接口](experiments/single-tool/README.md#p2-恢复输入与历史) · [结论](#p2-恢复证据与边界) | 48d4b7e，12 组 Gateway + SQLite，另做 LangGraph 重放对照 |
| P2 批准在哪一步消失，主动刷盘能保留什么 | [原版与刷盘对照](experiments/single-tool/README.md#p2-原版审批与事件对照) · [结论](#p2-审批行与事件) | 53d6666，Gateway + SQLite + Journal 缓冲 |
| P6 为什么批准失败，R1 何时消失 | [三组最小对照](#p6-最小对照) · [复测轨迹](experiments/crash-matrix/recheck-6472fc7.jsonl)，按模式查 pause / admit / consume | 6472fc7，Gateway + SQLite，12 组中取 6 组 |
| P10 重读审批能否消除 409 | [普通与流式对照](experiments/crash-matrix/README.md#p10-就绪窗口) · [判断](#p10-审批就绪) | a908bea，6 组 Gateway + SQLite，另有 [Chromium 复核](experiments/crash-matrix/README.md#p10-浏览器复核) |
| P3–P5、P10 是短暂冲突还是重启后仍阻塞 | [矩阵说明](experiments/crash-matrix/README.md) · [汇总](experiments/crash-matrix/matrix.csv)，比较 live / early / worker | 64c63b1，接口与进程退出，未测 UI |
| P1、P7 同时审批是否会混淆工具 | [双工具说明](experiments/approval-controls/README.md#p1-与-p7-双工具复测) · [轨迹](experiments/approval-controls/mixed-53d6666.jsonl) | 53d6666 + 第二版候选，Full/Delta，8 组进程实验 |
| P1 模型看到什么，P2 独立事件是否保留批准 | [复跑说明](experiments/single-tool/README.md#p1-与-p2复测-50aa5d2) · [原版](experiments/single-tool/before-50aa5d2.jsonl) · [候选版](experiments/single-tool/after-50aa5d2.jsonl) · [事件](experiments/single-tool/db-50aa5d2.jsonl) | 50aa5d2，Gateway 进程退出、模型输入、SQLite |
| P1、P2 拒绝清理后，文件和审批记录是否一致 | [单工具](experiments/single-tool/README.md)直接拒绝；[四工具](experiments/crash-matrix/results.json)查 before / after，拒绝前先尝试批准 | 64c63b1，Gateway + 文件；四工具另有 6472fc7 复测 |
| P7 正常混合审批会执行哪些工具 | [approval-controls](experiments/approval-controls/README.md) 的 mixed1 | 关联 64c63b1，直接图调用，计数无版本戳 |
| P11 关闭审批后还丢结果吗 | 矩阵 single → [独立验证](../pending-tool-results/README.md#实验索引) | 64c63b1 发现，6472fc7 独立复现 |

## 来源与转向

MiniClaude 截断恢复 → [T1](../output-truncation/README.md)、[T2](../response-history/README.md) → 审批恢复与幂等性。历史选题抽样：50 个未分配 bug，37 个 active-pr、8 个相关 PR、5 个开发者跟进；不是贡献成功率。[并行工具](../../knowledge/agent/tool-execution.md) 实验推翻第三项等待阻塞第四项的预期；正常跨进程批准未重放 A/B/D，C 只写一次，遂注入崩溃。

[早期对照与调用记录](experiments/approval-controls/README.md)分开保存了正常单项/混合审批、等待中取消和直接图调用。直接图的 C 标记有两条，无法从计数还原恢复命令。以下 Gateway 结论只适用于对应注入点与请求序列。

## P1-P2：执行结果未知

**P1｜恢复时拒绝，不能证明上一次没写文件。** 首次拒绝只说明这次没执行。同一审批请求曾获批准时，先核对外部结果，未经重新授权不能重试。[PR #9822](https://github.com/bytedance/deer-flow/pull/9822) 于 2026-12-28 合入 [c43665e](https://github.com/bytedance/deer-flow/commit/c43665ebae0244ed377aa4d2e4f5493d72356f20)。以下本地实验没有在合并提交上重跑。

**[P2 授权记录](#p2-历史授权记录)复用前注意。** “曾获授权”无法还原当初批准的类型，也补不回已覆盖且没留标记的记录。基于 `53d6666` 的第二版候选分两步读取和更新审批记录。使用同一生产实现的送审补丁在[同一实例的六组重叠提交](experiments/single-tool/overlap-53d6666.jsonl)中，第二个请求都收到 409，只有第一次进入保存步骤。这没有验证多个进程同时写入会不会覆盖，也没有证明合并版存在该问题。撤销授权的反例见下文。

| 版本 | 角色 | 证据与限制 |
|---|---|---|
| `50aa5d2` | 复现原版及第一版候选的基础 | [写入前后对照](experiments/single-tool/README.md#p1-与-p2复测-50aa5d2)，两种退出都缺回执 |
| `53d6666` | 第二版候选及送审对照的基础 | [撤销授权](experiments/single-tool/README.md#53d6666-第二版候选)与[重叠提交](experiments/single-tool/README.md#53d6666-送审复核)是不同实验 |
| `bb1187a` | 正式修复，取代候选补丁 | [审批测试和单双工具复测](experiments/single-tool/README.md#pr-9822-验证)，未重跑重叠提交 |
| `822736d` | 补充委派任务摘要 | [两条摘要用例](experiments/single-tool/README.md#pr-9822-验证)在 `bb1187a` 失败，补交后通过 |
| `75d84ee` | 最终送审版 | 六项自动检查通过 |
| `c43665e` | 合并提交 | 八个文件的增删行与送审版一致，未重跑本地实验 |

**为什么不能只看最后一次决定（50aa5d2，早期候选）**。原版的 `ApprovalRuntime.record_decision` 先记录批准，再调用工具。实际写入 `ok` 后退出，恢复拒绝和普通追问时模型都收到“未执行”。`ApprovalStore.finish` 允许更新已消费的行，`middleware.denial` 固定说没执行。连续两次拒绝时，上一次决定已经是拒绝，会漏掉更早的批准。[第一版补丁](experiments/single-tool/candidate-50aa5d2.patch)把曾授权标记和拒绝一起保存，保留首次拒绝时的明确提示。该标记不能保证工具只执行一次。

**为什么逐项判断（53d6666，第二版候选）**。[Gateway](https://github.com/bytedance/deer-flow/blob/53d66663edba77954d1c006e9d9a656911928335/backend/app/gateway/hitl_approval.py#L321-L371)按当前待决集合校验数量和两种 ID，再按 interrupt 分发。前端逐项选择、整批提交。单交或错配均 422，完整逆序提交成功。批次内各工具独立保存决定和结果。只按整批是否恢复来提示未知会误伤未获批准的项。只读 `__resume__` 也不能证明实际执行。保留按审批 request_id 判断的方案。

**撤销授权的反例（53d6666，第二版候选）**。[审批 API](https://github.com/bytedance/deer-flow/blob/53d66663edba77954d1c006e9d9a656911928335/backend/app/gateway/tool_approvals.py#L45-L70)只返回 live 请求和授权的 payload，答复接口限定 live。audit 行初始 response 为空。第二版仅在 audit 的拒绝路径合并标记，保留原有 JSON 键。授权执行后撤销，再恢复旧暂停并拒绝，`finish` 不允许改写已撤销的行。第一版错误地声称未执行。第二版保留撤销状态，提示此前结果未知，禁止自行重试。此处用图快照模拟。服务异常时仍禁止未经授权重试。首次服务异常也可能出现未知提示，不能反推曾获批准，也不能从撤销推断服务宕机。

**为什么还改委派摘要（822736d）**。[维护者复现](https://github.com/bytedance/deer-flow/pull/9822#discussion_r5059541423)后，[补交并回复](https://github.com/bytedance/deer-flow/pull/9822#discussion_r5059567016)。正式修复先说明拒绝或审批处理失败，再说明执行结果，工具消息仍保留用户反馈。长反馈可能截断委派任务的错误摘要，因此摘要优先保留执行结果和重新授权要求，并区分审批拒绝与普通取消，避免提示换方案重试。

## P2 历史授权记录

**普通批准后再恢复拒绝，审批行的当前决定会改为拒绝。P1 的标记能说明曾获授权，但无法还原授权类型。** 以下对照均覆盖 Full 和 Delta。

- [原版 48d4b7e](experiments/single-tool/recovery-48d4b7e.jsonl) 的普通批准组在写入后崩溃，恢复时拒绝。所查记录只留下拒绝，见[取证范围](#p2-恢复证据与边界)。
- [P1 审查版 75d84ee](experiments/single-tool/scope-75d84ee.jsonl) 中，批准、编辑后参数不变、会话授权三种操作在拒绝后都留下 `reject` 和曾授权标记。
- 结果归属与授权历史分开判断。288f311 和 75d84ee 的接口对照均把拒绝结果归给处理答复的 Run。尚无证据表明上游要求保留逐次授权，见[上游设计依据](#p2-上游设计依据)。

### 早期取证的限制

**50aa5d2 · P2**　测试夹具默认运行事件在内存，空表不能用于判断。改用 db 后，候选版两种模式的 after-repeat 在三次采样中分别有 6、8、23 条总事件，对应审批事件为空、为空、仅 reject。审批表同步观察到 approve、reject、reject。普通拒绝能读到 reject。同版本原版未跑，后续在 53d6666 补齐原版对照。

### P2 审批行与事件

**53d6666 原版，同一请求有两处独立变化。** 工具写入 ok 后进程退出，批准已在审批表，批准事件尚在内存。重启拒绝会更新原行。最终只查这两处，结果与首次拒绝一样，都只见 reject。[6 组原版快照与 4 组缓冲对照](experiments/single-tool/README.md#p2-原版审批与事件对照)在 Full、Delta 一致。

1. [record_decision](https://github.com/bytedance/deer-flow/blob/53d66663edba77954d1c006e9d9a656911928335/backend/packages/harness/deerflow/approvals/runtime.py#L85-L102) 仅在没有旧行时创建 audit 行。[finish](https://github.com/bytedance/deer-flow/blob/53d66663edba77954d1c006e9d9a656911928335/backend/packages/harness/deerflow/approvals/store.py#L119-L134) 允许更新 consumed 行，按同一 request_id 和归属范围更新 decision 并提交。重启拒绝把 approve 改成 reject。
2. 数据库提交后才调 [record_middleware](https://github.com/bytedance/deer-flow/blob/53d66663edba77954d1c006e9d9a656911928335/backend/packages/harness/deerflow/runtime/journal.py#L1685-L1739)。本次在所属循环直接走 [_put](https://github.com/bytedance/deer-flow/blob/53d66663edba77954d1c006e9d9a656911928335/backend/packages/harness/deerflow/runtime/journal.py#L1273-L1287)，返回时批准事件已在缓冲，2 条未达 20 条阈值。写后退出时库里无批准事件。批准后主动等待 [flush](https://github.com/bytedance/deer-flow/blob/53d66663edba77954d1c006e9d9a656911928335/backend/packages/harness/deerflow/runtime/journal.py#L1823-L1835) 则重启拒绝后两条事件都在，审批行仍是 reject。

[引入审批的 PR #8033](https://github.com/bytedance/deer-flow/pull/8033) 提到持久化审批决定，未明确承诺逐次历史。P1 的历史授权标记用于提示，不能还原动作序列。仅凭两张表不能断言其他存储没有批准痕迹，也不能从批准推断工具执行成功。

**方案边界**　若要求保留每次决定，单独刷盘仍有 finish 提交到事件写入之间的退出窗口，且事件后端可为内存。候选是在审批事务内记录决定变更，先区分真实新决定与恢复重放，再验证重复拒绝、撤销授权和线程删除。若只要求当前决定，需先确认用户从哪里查看历史，避免提前引入新表。

### P2 恢复证据与边界

**48d4b7e 原版，普通批准后写入成功、工具返回前退出，恢复拒绝后无法从所查记录还原首次批准。** [12 组结果及采样边界](experiments/single-tool/README.md#p2-恢复输入与历史)。崩溃后 writes 的 __return__、__interrupt__ 仍含请求 ID，线程和历史接口也能看到暂停。它们证明发起了审批，不能证明选了 approve。此时唯一明确记录首次批准的已查位置是审批行。拒绝后该行、__resume__、审批事件都只见 reject。正常完成对照能读出 approve。所查 Checkpoint 本体、Run 输入和完成快照均未匹配该 ID。

**为什么没有提前保存答复**　[Gateway](https://github.com/bytedance/deer-flow/blob/48d4b7eaa8ffa85875fedf03dabb4c23038b2984/backend/app/gateway/hitl_approval.py#L363-L370) 按中断 ID 分发 v2 答复，[构造 Command](https://github.com/bytedance/deer-flow/blob/48d4b7eaa8ffa85875fedf03dabb4c23038b2984/backend/app/gateway/services.py#L2866-L2885)。按锁定的 LangGraph 1.2.14 源码，pregel/_loop.py 955–978 将映射交给任务，跳过该映射的初始 RESUME 写入。types.py 1011–1025 中 interrupt 返回答复并发送 RESUME 到任务写入列表。pregel/_runner.py 575–616 在任务结束或再次中断等路径提交写入。本次在工具内直接退出，未走到提交。不能推广到旧版非映射输入或所有故障点。

| 对照 | 改变方案选择的事实 |
|---|---|
| P9 编辑 | 原参数 ok，编辑为 edited，文件和审批 payload 都为 edited。拒绝后 decision 为 reject，payload 仍是 edited。[创建时保存参数](https://github.com/bytedance/deer-flow/blob/48d4b7eaa8ffa85875fedf03dabb4c23038b2984/backend/packages/harness/deerflow/approvals/runtime.py#L85-L101)，后续 finish 不刷新 payload。仅凭参数不能还原批准顺序 |
| P8 撤销 | 先在审批接口看到有效授权，撤销后消失。随后拒绝，writes 记 reject，[finish](https://github.com/bytedance/deer-flow/blob/48d4b7eaa8ffa85875fedf03dabb4c23038b2984/backend/packages/harness/deerflow/approvals/store.py#L119-L135) 无法更新 revoked，行仍为 revoked / approve_thread，事件接口为空。恢复输入、成功记录的决定和授权状态必须分开 |
| 重复与重放 | 两次主动拒绝均进入记录方法。正常完成后同键重发复用 Run，只进入一次。[幂等身份](https://github.com/bytedance/deer-flow/blob/48d4b7eaa8ffa85875fedf03dabb4c23038b2984/backend/app/gateway/services.py#L1176-L1191) 保存摘要。另一个纯框架实验只提交 B，却再次返回 A 的旧答复。不能按每次方法进入追加，也不能只按 request_id 和动作去重 |

**设计约束**　[配置说明](https://github.com/bytedance/deer-flow/blob/48d4b7eaa8ffa85875fedf03dabb4c23038b2984/backend/docs/CONFIGURATION.md#L3068-L3096) 要求记录随线程删除，批准只允许尝试执行。[#8033](https://github.com/bytedance/deer-flow/pull/8033) 及所查讨论未明确要求逐次历史。[审批接口](https://github.com/bytedance/deer-flow/blob/48d4b7eaa8ffa85875fedf03dabb4c23038b2984/backend/app/gateway/tool_approvals.py#L45-L64) 仅列活动子请求和有效授权。live 行的 response 供[等待方读取](https://github.com/bytedance/deer-flow/blob/48d4b7eaa8ffa85875fedf03dabb4c23038b2984/backend/packages/harness/deerflow/approvals/runtime.py#L59-L78)，[重复答复按完整对象比较](https://github.com/bytedance/deer-flow/blob/48d4b7eaa8ffa85875fedf03dabb4c23038b2984/backend/packages/harness/deerflow/approvals/store.py#L90-L117)。本组原版 audit 行的 response 为空，P1 已使用其中的历史标记。不能统一给 live 和 audit 的 response 追加历史。

优先讨论两种目标。若只要求恢复拒绝不抹掉首次授权，先比较限 audit 行保留首次决定和 P1 标记，检查原子更新及旧数据。若要逐次审计，另需明确记录用户提交还是已生效变更、撤销是否单列，以及重放去重和删除策略。尚未选定存储方案。

### P2 保留什么

**P1 已能证明该请求曾获授权。剩下的问题是能否还原授权类型和决定所属的 Run。** [同参实验](experiments/single-tool/README.md#p2-授权类型与-run-归属)固定写入参数，分别选择单次批准、原样编辑后批准、会话授权。恢复拒绝后，三个场景的审批行都为 reject、prior_authorization=true，事件和 __resume__ 只剩拒绝。原版 48d4b7e 的“批准不可还原”结论不能直接套到带标记的 PR 上。

- [创建行](https://github.com/huwuhu6/deer-flow/blob/75d84ee2dc9eb65016a12196f8460b7cef4f7ef2/backend/packages/harness/deerflow/approvals/runtime.py#L43-L58)写入初始 run_id 和 created_at。[恢复拒绝](https://github.com/huwuhu6/deer-flow/blob/75d84ee2dc9eb65016a12196f8460b7cef4f7ef2/backend/packages/harness/deerflow/approvals/runtime.py#L95-L111)读取旧决定并传入标记，[finish](https://github.com/huwuhu6/deer-flow/blob/75d84ee2dc9eb65016a12196f8460b7cef4f7ef2/backend/packages/harness/deerflow/approvals/store.py#L119-L134)只更新状态、决定和可选 response。row_run=1 表示创建行的 Run，不能据此把后续拒绝归给首次批准的 Run。未发现字段契约要求 run_id 跟随最新决定，故不单独判定为缺陷。
- 未手工撤销时，approve_thread 在重启后仍能查到，拒绝后从授权列表消失。[授权查询](https://github.com/huwuhu6/deer-flow/blob/75d84ee2dc9eb65016a12196f8460b7cef4f7ef2/backend/packages/harness/deerflow/approvals/store.py#L68-L89)要求 consumed 且 decision=approve_thread。直接把旧决定留在当前 decision 中会让授权继续有效。与先撤销再拒绝的对照分开看。

**建议讨论的最小范围**　仅在 audit 行第一次从授权转为拒绝时保留被替换的动作及本次拒绝的 Run，沿用已有标记。记录的是一次变化，未承诺每次点击。重复拒绝不能覆盖这对证据，旧标记缺少动作时不猜测。授权查询仍以当前状态为准，live 响应不变。只要求提醒模型时，P1 已覆盖本组，不需要另提改动。

**验收门槛**　动手前确认谁会读取该证据。若确认需要，旧决定与更新须针对同一行版本，覆盖并发拒绝和撤销，核对内存与 SQL 行为、旧响应键、线程删除及 P1 的两处提示。若要求逐次审计或跨请求检索，固定字段不足，再单独评估历史表和去重依据。

### P2 上游设计依据

**2026-12-27 判断**　暂不以 run_id 错误或通用 Journal 缺陷提 PR。[4 组接口对照](experiments/single-tool/README.md#p2-拒绝结果归属)符合现有消息归属约定。审批行保留创建 Run，更新当前决定。没有找到维护者明确要求保留或丢弃每次旧授权的说明。

| 依据 | 能确认的边界 |
|---|---|
| 11 月 9 日 [#7979 崩溃窗口](https://github.com/bytedance/deer-flow/pull/7979#discussion_r4504262981)及[旧拒绝误清新暂停](https://github.com/bytedance/deer-flow/pull/7979#discussion_r4506490154) | 对应暂停仍在时允许全部拒绝，且须匹配原请求。[代码](https://github.com/bytedance/deer-flow/blob/288f311ed710fc68ca91f5f7945a3ed4d93c4895/backend/app/gateway/services.py#L3534-L3550)所说的已消费行指暂停 Run。当时尚未引入 0053 审批表，不能据此推断审批历史的覆盖策略 |
| 11 月 10 日 [#8073 复审](https://github.com/bytedance/deer-flow/pull/8073#pullrequestreview-5835322630)、[现行约定](https://github.com/bytedance/deer-flow/blob/288f311ed710fc68ca91f5f7945a3ed4d93c4895/backend/docs/RUN_INTERACTION_POLICY.md#L62-L66)和[测试](https://github.com/bytedance/deer-flow/blob/288f311ed710fc68ca91f5f7945a3ed4d93c4895/backend/tests/test_hitl_resolution_history.py#L50-L73) | 审批结果随实际处理答复的 Run 写入历史，拒绝原因要可见，不能重复记。这里查 llm.tool.result，区别于审批动作事件 |
| 11 月 11 日 [#8033](https://github.com/bytedance/deer-flow/pull/8033) 及[审查](https://github.com/bytedance/deer-flow/pull/8033#pullrequestreview-5820483538) | 明确提到持久化审计决定、授权和线程删除。审查版 877c66f 与合并版 3d826c6 已允许 [finish 更新 consumed](https://github.com/bytedance/deer-flow/blob/288f311ed710fc68ca91f5f7945a3ed4d93c4895/backend/packages/harness/deerflow/approvals/store.py#L119-L134)。合并至 288f311 期间 store、runtime、表模型和 Gateway 审批接口没有后续提交。[并发答复测试](https://github.com/bytedance/deer-flow/blob/288f311ed710fc68ca91f5f7945a3ed4d93c4895/backend/tests/test_tool_approval.py#L844-L869)验证 decide 的幂等及授权边界，不覆盖恢复后的 finish 历史 |
| [4 月 Journal 历史评估](https://github.com/bytedance/deer-flow/blob/288f311ed710fc68ca91f5f7945a3ed4d93c4895/docs/superpowers/specs/2026-04-11-runjournal-history-evaluation.md#L64-L66)及[计划](https://github.com/bytedance/deer-flow/blob/288f311ed710fc68ca91f5f7945a3ed4d93c4895/docs/superpowers/plans/2026-04-10-event-store-history.md#L380-L384) | 早已意识到硬退出会丢缓冲，将降低阈值单列为可选优化。文档早于 HITL，不代表批准证据丢失获得认可。[#9710](https://github.com/bytedance/deer-flow/pull/9710)讨论数据库提交后的断电耐久性，覆盖不了尚在内存的事件 |

**现有读取方**　[Gateway](https://github.com/bytedance/deer-flow/blob/288f311ed710fc68ca91f5f7945a3ed4d93c4895/backend/app/gateway/tool_approvals.py#L47-L64)返回活动子请求和有效授权，[前端](https://github.com/bytedance/deer-flow/blob/288f311ed710fc68ca91f5f7945a3ed4d93c4895/frontend/src/core/threads/tool-approvals.ts#L47-L61)提取请求与授权数量。检查后端审批存储调用和前端审批入口，未发现按审批行 run_id 还原历史决定的内置读取方。外部直接查询数据库的使用情况未知。

**重启条件**　若出现按请求核查原始授权方式的实际消费者、上游确认需保留被替换的决定，或能复现消息丢失、归错 Run、授权状态错误，再推进对应范围。仅凭当前行无法区分授权类型，属于已经证实的信息缺口，尚未证明违反既有接口约定。

### 历史矩阵与单工具对照


重启后，拒绝残留审批。先把容易干扰判断的再次批准步骤拿掉。[单工具复现](experiments/single-tool/README.md)直接拒绝，[四工具矩阵](experiments/crash-matrix/matrix.csv)则在拒绝前还尝试了新消息和批准。

| 证据 | before | after |
|---|---|---|
| 崩溃时的审批决定 | approve | approve |
| 图里 C 的结果 | 无 | 无 |
| 拒绝后可查到的决定 | reject | reject |
| 真实文件 | 未写入 | 两字节 ok |

从[单工具实测记录](experiments/single-tool/results.txt)还能读到相同的工具消息。

> The tool was not executed. The user rejected the operation. Do not retry without new user authorization.

最后一句保护了后续授权。第一句却在 after 中被文件内容直接推翻。把故障注入移到工具内部以后，进入函数的计数也失去了单独证明写入成功的能力。我们真正需要核对的是外部效果。

- 注入：C 追加 ok；before 在修改前退出，after 在 fsync 后、返回图之前退出。进入函数次数不证明副作用。
- 机制：Gateway 无等待 Run 时允许符合条件的全拒绝清理；中间件沿普通拒绝路径生成确定未执行消息。after 反证该语义。可见决定 approve→reject，不证明全部审计历史丢失。
- 候选：区分普通拒绝与恢复清理，后者表达结果未知、可能生效、先核对且不自动重试；UNKNOWN 不是已确定的数据库枚举。授权快照不能原子提交外部效果；幂等键/外部回执须实际验证。
- 验收：普通拒绝、before、after 三组；检查独立审计事件。这组 Gateway 记录没有重复写入，模拟模型不验证真实重试。[审批原理](../../knowledge/approval/lifecycle.md)。

## P7 多工具审批恢复

**已经保存的成功或拒绝结果在恢复后仍保留。** 两个工具都获批时，A 的成功已保存，B 写入后崩溃，恢复时只有 B 的结果未知。若 B 的拒绝已经保存，恢复后仍是拒绝。

[双工具脚本](experiments/approval-controls/mixed.py)使用 Gateway、SQLite 和模拟模型，Full、Delta 各测四种场景。[53d6666 加 P1 第二版候选](experiments/approval-controls/mixed-53d6666.jsonl)和 [P1 提交 bb1187a](experiments/approval-controls/mixed-bb1187a.jsonl) 各通过 8 组。[复测说明](experiments/approval-controls/README.md#p1-与-p7-双工具复测)中缺少同基线无补丁对照，不能归功于补丁，也不能推断任意并发顺序下都成立。

## P8 会话授权恢复

**重启后仍能列出会话授权，能否用它直接执行下一次调用尚未验证。** 两组 Full、Delta 实验的撤销顺序不同，不能用来判断版本变化。

- [48d4b7e](experiments/single-tool/recovery-48d4b7e.jsonl) 先撤销再拒绝。有效授权消失，审批行仍为 `revoked`，见[恢复证据](#p2-恢复证据与边界)。
- [75d84ee](experiments/single-tool/scope-75d84ee.jsonl) 未先撤销。`approve_thread` 组在重启后、拒绝后、追问后的授权可见性依次为有、无、无。见[实验步骤](experiments/single-tool/README.md#p2-授权类型与-run-归属)。

要判断授权能否复用，需在拒绝前分别用相同和不同参数调用工具，检查是否再次要求审批及工具实际进入次数。

## P10 审批就绪

**同一个审批 ID 在重读后仍可见，不能据此判断能否批准。** `a908bea` 的[六组对照](experiments/crash-matrix/README.md#p10-就绪窗口)在原 Run 写入 waiting_for_input 前暂停。此时线程已 interrupted，工具 C 未执行。

- live 放行后原批准成功，C 仅写一次。提前提交的 409 未提取到结构化错误码。上游 [#9828](https://github.com/bytedance/deer-flow/pull/9828) 还指出 Run 接口可先于持久化显示等待，测试需等 join 结束再核实状态。本文没有注入这一更晚的窗口。
- early 在用户决定前退出。重启后原 Run 为 error/orphan_recovered，新消息被 approval_pending 拦住。Full 流式批准报 no_pending_approval，重读同一 ID，普通批准仍冲突。全拒绝后追问成功，C 写入零字节。[#9421](https://github.com/bytedance/deer-flow/pull/9421) 已合并，修正测试关闭客户端的时机，记录的是取消后 interrupted，与本次进程退出有别。

[运行管理器](https://github.com/bytedance/deer-flow/blob/a908bea1cd9c126c7261d0fcff34d3fa4cbfc1bb/backend/packages/harness/deerflow/runtime/runs/manager.py#L1722-L1730)需要匹配审批 ID 的等待 Run。[Gateway](https://github.com/bytedance/deer-flow/blob/a908bea1cd9c126c7261d0fcff34d3fa4cbfc1bb/backend/app/gateway/services.py#L3526-L3549)找不到时拒绝批准，只给匹配当前暂停的全拒绝保留恢复路径。不能仅凭残留中断放开执行，参见 P6 的消费后反例。

**页面条件。** [请求提取](https://github.com/bytedance/deer-flow/blob/a908bea1cd9c126c7261d0fcff34d3fa4cbfc1bb/frontend/src/core/threads/hooks.ts#L210-L242)可从线程中断直接构造卡片，[普通审批按钮](https://github.com/bytedance/deer-flow/blob/a908bea1cd9c126c7261d0fcff34d3fa4cbfc1bb/frontend/src/components/workspace/messages/message-list.tsx#L1952-L1958)受 [isLoading](https://github.com/bytedance/deer-flow/blob/a908bea1cd9c126c7261d0fcff34d3fa4cbfc1bb/frontend/src/core/threads/hooks.ts#L4339-L4343) 限制。持续连接时可能已挡住提前点击。

**重启后网页实测（a908bea，Full，early）。** [普通聊天页](experiments/crash-matrix/p10-web-a908bea.txt)两次点击全部批准，中间整页刷新。两次均提交原 request_id 并收到 409。弹窗称审批已不再挂起，建议重新加载，卡片同时建议检查决定后重试。全部拒绝并结束返回 200，Run 成功，再刷新卡片数为零。[错误映射](https://github.com/bytedance/deer-flow/blob/a908bea1cd9c126c7261d0fcff34d3fa4cbfc1bb/frontend/src/core/threads/hooks.ts#L2194-L2202)和[卡片通用失败提示](https://github.com/bytedance/deer-flow/blob/a908bea1cd9c126c7261d0fcff34d3fa4cbfc1bb/frontend/src/components/workspace/messages/human-input-card.tsx#L703-L719)来源不同。测试没有模拟用户在崩溃前抢点。

**建议范围。** 值得先验证前端提示修正。对 no_pending_approval 先刷新审批数据，只有同一请求仍可见且允许全拒绝时，说明本次无法批准、可放弃本批操作。避免同时显示通用重试提示，不自动拒绝或执行。对照其他标签页已答复、请求已换、刷新失败、普通网络失败和 live 子代理。不能根据 409 断言工具从未执行。[#9502](https://github.com/bytedance/deer-flow/pull/9502)处理协调 Worker 的旧快照，本例普通线程刷新后服务端仍返回审批。对比 da4424c 与 a908bea，改动集中在 GitHub 注册和 Agent 存储，未在新提交重跑。


### P10 验收与反例

同一个 no_pending_approval 至少对应三种不同结果。除网页残留外，[正常完成后重复批准](https://github.com/bytedance/deer-flow/blob/a908bea1cd9c126c7261d0fcff34d3fa4cbfc1bb/backend/tests/test_hitl_approval_api.py#L302-L312)应移除旧卡，[旧拒绝撞上新批](https://github.com/bytedance/deer-flow/blob/a908bea1cd9c126c7261d0fcff34d3fa4cbfc1bb/backend/tests/test_hitl_approval_api.py#L661-L711)必须保留新卡。a908bea 后端执行 `python -m pytest -q tests/test_hitl_approval_api.py -k 'test_approval_pause_then_approve_executes or test_stale_all_reject_cannot_dismiss_newer_pause'`，Full / Delta 共 4 项通过。前端执行 `node_modules/.bin/rstest run tests/unit/core/threads/hitl-approval.dom.test.tsx`，[31 项现有测试](https://github.com/bytedance/deer-flow/blob/a908bea1cd9c126c7261d0fcff34d3fa4cbfc1bb/frontend/tests/unit/core/threads/hitl-approval.dom.test.tsx#L1318-L1550)通过。只验证原行为，2a4c8f7 的相关审批代码无变化。

优先让服务端明确同批能否提交，前端沿用[读取顺序保护](https://github.com/bytedance/deer-flow/blob/a908bea1cd9c126c7261d0fcff34d3fa4cbfc1bb/frontend/src/core/threads/hooks.ts#L4232-L4280)。正常收尾期间自动更新，就绪后允许用户决定。冲突后用新读核对线程及整批 tool_call_id → request_id。原批仍在不等于只能拒绝。只有服务端确认不能批准且允许全拒绝才收窄操作。无法确认时保留选择并提供重新检查，禁自动重放决定。恢复授权另需证明首次暂停尚未消费，通过 P6 的写入前后反例。

## P3-P6-P10：审批阻塞

**P3–P5 共用一次重启后的操作顺序。** P3 是重启后仍能看到暂停的工具 C，P4 是发新消息和批准都返回 409，P5 是全部拒绝后可以继续追问。解锁不能证明工具此前没执行。

[64c63b1 接口矩阵](experiments/crash-matrix/matrix.csv)的 Full、Delta 均在 early、worker、consume、before、after 出现上述现象。进程仍在的 live 组等原 Run 收尾后就能批准。[6472fc7 复测](experiments/crash-matrix/recheck-6472fc7.jsonl)中，before 和 after 解锁时文件分别已写入 0 和 2 字节。[P10 网页实测](#p10-审批就绪)仅覆盖 a908bea 的 Full、early 重启场景，其他窗口的按钮和提示仍需验证。

- live：延迟 R1 收尾，GET 可见 C，立即批准 409，收尾后成功。仅接口证据，UI 未测。
- early：同窗口退出，用户尚未决定；重启 R1 error，残留 C，新消息与首次批准均 409。
- admit/consume：R2 均 pending，区别是 R1 是否已被消费。不能仅凭 interrupt 存在且等待 Run 缺失允许批准，否则 after 也被放行；全部要求拒绝又损害 early 的批准机会。
- 历史关联：[7979 消费窗口](https://github.com/bytedance/deer-flow/pull/7979#discussion_r4504262981)、[拒绝清理](https://github.com/bytedance/deer-flow/pull/7979#discussion_r4506490154)、[#8033 工具级审批](https://github.com/bytedance/deer-flow/pull/8033)、[#9421 测试等待](https://github.com/bytedance/deer-flow/pull/9421)（不证明生产窗口消失）。
- 候选设计（未实施）：审批表完整生命周期、图仅存引用；或审批与执行拆节点，先提交授权。均需处理并发消费与未知副作用。交互区分拒绝授权与放弃恢复。[逐表变化](../../knowledge/persistence/recovery.md)。

## P6 最小对照

**为什么重启后既不能发消息，也不能批准？** 在 `6472fc7` 的普通会话中，恢复请求已经把原审批标成已答复，工具执行进度却仍停在等待。此时退出再重启，新消息会被尚未解除的审批挡住，重新批准又找不到可用的等待记录。两次都返回 409，原因不同。

**不能据此重试。** 写入前后退出时，重启后的运行状态相同，文件却分别为 0 和 2 字节。先核对外部结果。托管任务的 [#9834](https://github.com/bytedance/deer-flow/pull/9834) 已于 2026-12-29 合入 [5858b2f](https://github.com/bytedance/deer-flow/commit/5858b2f13bb0daffe3bec225f5550a10d0fb568d)。它处理托管协调任务在进入执行图前恢复失败的情况，不能证明普通会话也已修复。

| 版本 | 核对方式 | 证据与边界 |
|---|---|---|
| `64c63b1` | 首次故障实验 | [原始矩阵](experiments/crash-matrix/matrix.csv) · [首次轨迹](experiments/crash-matrix/results.json) |
| `6472fc7` | Linux、Python 3.12、Gateway、SQLite，Full 与 Delta 两种保存方式 | [12 条复测记录](experiments/crash-matrix/recheck-6472fc7.jsonl)中，下面三种退出时机各有两条 |
| `288f311` | 2026-12-27 只核对[普通会话代码](https://github.com/bytedance/deer-flow/blob/288f311ed710fc68ca91f5f7945a3ed4d93c4895/backend/app/gateway/services.py#L3524-L3553) | 先标记已答复，再挂接执行任务。找不到等待记录时批准返回 409，全拒绝还要核对当前请求。未在此版本复跑 |
| `0580d3a` | [#9834 早期实现](https://github.com/bytedance/deer-flow/commit/0580d3a149c50ad350e75edb2f83e66dffbab7b7) | 可参考原中断、请求集合与 `__resume__` 的检查。普通会话没有相同的协调执行记录 |

R1 是原工具批次所在的 Run，R2 是收到批准请求后新建的恢复 Run。以 C 为唯一审批工具。对照先读 [probe.py](experiments/crash-matrix/probe.py) 的 consume 包装函数：admit 在调用 mark_approval_answered 前退出，consume 在它成功返回后退出。两者都已经创建 R2。

| 注入点 | 退出时 R1 / R2 | 重启清理后 R1 / R2 | 新消息 → 批准 | 最终文件 |
|---|---|---|---|---|
| pause | waiting_for_input / 无 | waiting_for_input / 无 | 409 → 200 | 2 字节 |
| admit | waiting_for_input / pending | waiting_for_input / error (orphan_recovered) | 409 → 200 | 2 字节 |
| consume | success / pending | success / error (orphan_recovered) | 409 → 409，再全拒绝 200，追问 200 | 0 字节 |

两组重启后 R2 都已被清理，差别在 R1 是否仍可消费。consume 的 GET 仍为 interrupted，A/B/D 成功，写入里有 __interrupt__。新消息因 approval_pending 被拒，批准却返回 no_pending_approval。拒绝清理后 C 为 error。HTTP 200 只表示请求受理，另查 terminal。审批表摘要 C 过滤了 allow，空列表不能证明没有审批请求。

关键反例：before 与 after 在重启时同样缺少可消费的 R1，R2 都已变为 error/orphan_recovered，但 C 的实际文件分别是 0 和 2 字节。两者的决定均已记录 approve，consume 则没有这个决定。只看 Run 终态、图中断或 409 不能断定可以重试。生产代码能否证明未开始仍待核实。

**尚未验证的另一种情况。** [消费时只查最近五条 Run](https://github.com/bytedance/deer-flow/blob/288f311ed710fc68ca91f5f7945a3ed4d93c4895/backend/packages/harness/deerflow/runtime/runs/manager.py#L1722-L1729)。若连续 admit 退出产生的错误行一直保留，连同本次新建的 R2，可能挤出仍在等待的 R1。比较 R1 排第 5 和第 6 时的实际查询结果与批准响应，先确认正常准入路径能形成该历史。

[实验说明](experiments/crash-matrix/README.md) · [采集脚本](experiments/crash-matrix/run.py) · [存档核对脚本](experiments/crash-matrix/verify.py)

在 experiments/crash-matrix 子目录用 Linux 和 Python 3.12 执行：

```bash
lab=$(mktemp -d)
git clone https://github.com/bytedance/deer-flow.git "$lab/upstream"
git -C "$lab/upstream" checkout --detach 6472fc7ce1ae18e720fa5574d8a477570821ec69
python3.12 -m venv "$lab/venv"
source "$lab/venv/bin/activate"
python -m pip install -r requirements.txt
python run.py "$lab/upstream" pause admit consume --storage both --jobs 2 > "$lab/next.jsonl"
python verify.py "$lab/next.jsonl"
```

在该子目录用 `python3 verify.py recheck-6472fc7.jsonl` 可直接对照存档。脚本比较的是旧故障特征，修复版跑出差异后应检查新行为，不能一律视为失败。运行结束不代表业务成功，需读 trace 中的 action 和 terminal。探针会主动终止自己的子进程，勿接入实际服务或用户目录。

## 已排除的判断与重查条件

| 原判断 | 反例或证据缺口 | 再考虑的条件 |
|---|---|---|
| 看到审批就能立即批准 | live 首次 409，等待 R1 收尾后 200。early 退出后无法等到这一步 | 找到表示审批已可消费的信号，分别验证有无崩溃 |
| R2 已被孤儿清理就能判定未执行 | consume 与 after 都留下 error/orphan_recovered，after 文件已写。自动重试有风险，尚未观察到 Gateway 重复写入 | 能证明旧执行者未取得执行权，或外部操作有可核对的幂等回执 |
| 一律全拒绝就能安全恢复 | early 尚无用户决定，拒绝会放弃原批准机会；after 的未执行提示与文件相矛盾 | 分开验证释放会话、保留审批决定、表述执行结果三个目标 |

## 调研顺序和验收条件

1. 在新 main 上对照审批消费操作与任务挂接之间的持久化事实。确认请求身份、审批 ID、执行权、租约和 Run 状态是否足以证明 Worker 绝未开始。探针知道自己在哪儿退出，生产恢复代码未必知道。
2. 区分临时竞争和持续失败。live 只是早到的批准，待 R1 收尾即可成功。early、worker、before、after 分别作为边界，不默认归入同一个补丁。
3. 先讨论能否让“明确未开始”的请求重新获得批准机会、拒绝仍有效；确认不会消费新的暂停、绕过身份校验、重复调度或改变正常并发准入。无法证明副作用时应显式表示执行情况未知，不建议自动重跑。
4. 单独评估 after 的错误提示及可见审批决定变化。未证明审计记录完全丢失，也未证明发生了重复执行。先查现有 Issue、PR 和设计理由，再决定是否另报。

## 其他边界

多工具部分完成见 [P7](#p7-多工具审批恢复)，会话授权撤销见 [P8](#p8-会话授权恢复)，P9 编辑的早期实验见 [P2 对照](#p2-恢复证据与边界)。T3 见[排队对照](#t3-审批前排队)，T4 见[并发审批](#t4-并发审批)。P11 在无审批时仍复现，下一快照提交后消失，已独立修复：[专题](../pending-tool-results/README.md)。不能用进程崩溃实验推断模型截断行为。

## 源码与证据定位

- [上游基线 6472fc7](https://github.com/bytedance/deer-flow/tree/6472fc7ce1ae18e720fa5574d8a477570821ec69) · [审批中间件](https://github.com/bytedance/deer-flow/blob/6472fc7ce1ae18e720fa5574d8a477570821ec69/backend/packages/harness/deerflow/approvals/middleware.py#L209-L265) · [Gateway 查找暂停](https://github.com/bytedance/deer-flow/blob/6472fc7ce1ae18e720fa5574d8a477570821ec69/backend/app/gateway/hitl_approval.py#L171-L218) · [消费等待与拒绝例外](https://github.com/bytedance/deer-flow/blob/6472fc7ce1ae18e720fa5574d8a477570821ec69/backend/app/gateway/services.py#L3521-L3554)
- 先读 [matrix.csv](experiments/crash-matrix/matrix.csv)，按 full-before、full-after、full-consume 等键查 [results.json](experiments/crash-matrix/results.json)。C 列过滤 allow，writes 列只截取相关任务。[复测](experiments/crash-matrix/recheck-6472fc7.jsonl)。
- 历史矩阵 64c63b1 共 30 组，各组一次有效记录；6472fc7 复测 12 组。强制终止与延时用于命中窗口，不代表生产故障率。这两轮未实测 UI、PostgreSQL、多机、真实供应商或子 Agent 审批恢复。

以下路径相对于 [6472fc7 的 backend](https://github.com/bytedance/deer-flow/tree/6472fc7ce1ae18e720fa5574d8a477570821ec69/backend)，harness 指 packages/harness/deerflow。

| 问题 | 入口 |
|---|---|
| 新任务与恢复 | app/gateway/routers/thread_runs.py、services.py |
| 判断暂停 | app/gateway/hitl_approval.py：find_pending_interrupts、validate_resume_request |
| 消费等待与孤儿清理 | harness/runtime/runs/manager.py：mark_approval_answered、reconcile_orphaned_inflight_runs |
| 用户决定 | harness/approvals/middleware.py：_decide，runtime.py：record_decision，store.py：finish |
| 回滚状态 | harness/runtime/runs/worker.py：_capture_rollback_point，runtime/checkpoint_state.py |
| 缺失结果 | harness/agents/middlewares/dangling_tool_call_middleware.py 请求覆盖逻辑 |

LangGraph 1.2.14 [执行循环](https://github.com/langchain-ai/langgraph/blob/1.2.14/libs/langgraph/langgraph/pregel/_loop.py) 的 _first、after_tick、_put_checkpoint 可核对输入与提交。P11 独立证据见 [专题](../pending-tool-results/README.md)。历史动机不代表已重新核验全部上游状态。

## T4 并发审批

**结论。** 八组均只受理一个请求，另一个收到 HTTP 409（冲突）。双批准两组各写一次，双拒绝两组都没写。意见不同的四组中，批准生效一次，拒绝生效三次，不能据此判断谁优先。

**适用范围。** `6472fc7`，Windows，Python 3.12.1，单进程、同一登录态、SQLite、模拟模型。完整保存（full）和增量保存（delta）各四组。没有验证多进程、不同账号或崩溃恢复。

**复核。** [测试脚本](experiments/approval-controls/test_t4.py#L29-L50)让两个请求各自通过初步校验后一起继续。[写入计数](experiments/approval-controls/test_t4.py#L24-L27)能发现相同内容的重复写入。对照[八组原始结果](experiments/approval-controls/t4-6472fc7.jsonl)的 `http` 和 `writes`，复跑时按[运行说明](experiments/approval-controls/README.md#t4-并发审批)分进程切换保存方式。

[入口检查](https://github.com/huwuhu6/deer-flow/blob/6472fc7ce1ae18e720fa5574d8a477570821ec69/backend/app/gateway/services.py#L2873)通过后还要[申请创建运行](https://github.com/huwuhu6/deer-flow/blob/6472fc7ce1ae18e720fa5574d8a477570821ec69/backend/app/gateway/services.py#L3430-L3455)，并[核对审批编号](https://github.com/huwuhu6/deer-flow/blob/6472fc7ce1ae18e720fa5574d8a477570821ec69/backend/app/gateway/services.py#L3524-L3549)。实验没有区分具体哪一步返回 409。现有证据不足以支持修改源码。

## T3 审批前排队

**普通网页会话中，审批前排队的文字仍在，需手动重试。** 在 `288f311`（Linux、Python 3.12.16、Full、SQLite）上，批准和拒绝都不会自动续发。手动重试可以送达。未覆盖附件、托管 Worker 或重启。

[三组对照与命令](experiments/single-tool/README.md#t3-排队消息对照) · [脚本](experiments/single-tool/queue_probe.py) · [原始结果](experiments/single-tool/queue-288f311.jsonl)

1. [Worker 收尾](https://github.com/bytedance/deer-flow/blob/288f311ed710fc68ca91f5f7945a3ed4d93c4895/backend/packages/harness/deerflow/runtime/runs/worker.py#L2364-L2369)遇到 waiting_for_input 调用 [pause](https://github.com/bytedance/deer-flow/blob/288f311ed710fc68ca91f5f7945a3ed4d93c4895/backend/packages/harness/deerflow/runtime/runs/inputs.py#L128-L135)，原队列从 pending 转为 not_applied。
2. [Gateway](https://github.com/bytedance/deer-flow/blob/288f311ed710fc68ca91f5f7945a3ed4d93c4895/backend/app/gateway/services.py#L3375-L3379)只传当前 Run。[派发函数](https://github.com/bytedance/deer-flow/blob/288f311ed710fc68ca91f5f7945a3ed4d93c4895/backend/app/gateway/run_inputs.py#L277-L291)只处理成功且无停止原因的 Run 中仍 pending 的 queue。单改 pause 无法跨 Run 接手。

[#8116](https://github.com/bytedance/deer-flow/pull/8116) 尝试保留队列并关联前后 Run，关闭未合并，未找到明确关闭理由。[#9506](https://github.com/bytedance/deer-flow/pull/9506) 已合并，修复派发被拒后无法移除的问题。[API 约定](https://github.com/bytedance/deer-flow/blob/288f311ed710fc68ca91f5f7945a3ed4d93c4895/backend/docs/API.md#L318-L325)将审批等待列入手动重试或移除的范围。暂不恢复旧方案。若上游明确要求批准后自动续发，再区分批准、拒绝和澄清，避免排队文本被当成新问题的答案。

## P9 编辑参数与执行证据

**先区分三个问题。** 模型是否得知审批改动，见 [#10013 合并结论](#p9-合并复盘)。批准值被工具改写、历史详情读取失败，见 [#10083 跟进](#p9-合并后反馈)。同一操作是否应重复计入进展，见 [P14](#p14-审批编辑后的-goal-进度判重)。

**早期复现。** 审批行能说明用户改了什么，不能说明改后的内容是否写入。即使正常成功，模型也可能只看到原提议和 OK。 [复现与原始结果](experiments/single-tool/README.md#p9-编辑参数与模型输入)

| ecea155，Full 和 Delta | 工具入口 | 文件 | 审批行 | 模型收到的调用参数与结果 |
|---|---|---|---|---|
| 正常结束 | 编辑值 | 编辑值 | edit、编辑值 | ok，成功 |
| 写前退出，重启拒绝 | 编辑值 | 无 | edit → reject，保留编辑值 | ok，未执行 |
| 写后退出，重启拒绝 | 编辑值 | 编辑值 | edit → reject，保留编辑值 | ok，未执行 |

六组均只进入一次工具。后两行的审批字段、拒绝文案一致，实际文件不同。写后误报属于 P1。恢复时不能把编辑参数当成已执行的凭据，也不能据此自动重写。

正常路径还有一处信息差。Full 下直接批准写入 ok，编辑后批准写入 edited。两次模型收到的提议都是 ok，回执都是 success / OK。[审批中间件](https://github.com/bytedance/deer-flow/blob/ecea15578e2ff6256b4ac761eaeefe10130a9813/backend/packages/harness/deerflow/approvals/middleware.py#L241-L265)将新参数传给本次工具处理器，保留模型原提议。[写入工具](https://github.com/bytedance/deer-flow/blob/ecea15578e2ff6256b4ac761eaeefe10130a9813/backend/packages/harness/deerflow/sandbox/tools.py#L3922-L3924)成功后只返回 OK。仅靠这一对消息无法判断落盘内容。

候选方向是保留原提议，实际参数变更且工具成功时提示模型已编辑，涉及具体内容时重新读取。先验证改路径后能否定位正确文件，避免把用户编辑的正文直接复制进回执。原样批准、原样编辑、失败和结果未知要分别对照。尚无真实模型误报证据，未决定提 PR。

### P9 改路径后的回执归属

[399b0f1 实验](experiments/single-tool/README.md#p9-改路径与回执)。A 为 hitl-test-1.txt，B 为 P9-B.txt。Full 和 Delta 中，直接批准后只有 A 可读，改为 B 后只有 B 可读。两次提议均为 A，工具回复均为 success / OK，读取前模型消息正文和调用参数未出现 B。第二次读取由脚本指定，不能据此断言真实模型必然读错。

**同一次路径编辑在不同配置下得到不同的回执语义。** 默认配置下，审批行和文件指向 B，成功回执的 args_sha256 匹配 A。Full 仅关闭 resolve_handles_in_args 后，文件仍为 B，摘要改为匹配 B。两组都用普通路径，没有引用占位符。

[回执层排在文件引用解析之前](https://github.com/bytedance/deer-flow/blob/399b0f1881f0317c8a08b7831021b670cdf57bc7/backend/packages/harness/deerflow/agents/middlewares/tool_error_handling_middleware.py#L517-L533)，[审批层插入解析之后，无解析时插在最前](https://github.com/bytedance/deer-flow/blob/399b0f1881f0317c8a08b7831021b670cdf57bc7/backend/packages/harness/deerflow/agents/lead_agent/agent.py#L933-L937)。[回执层按自己收到的请求记录参数](https://github.com/bytedance/deer-flow/blob/399b0f1881f0317c8a08b7831021b670cdf57bc7/backend/packages/harness/deerflow/agents/middlewares/tool_receipt_middleware.py#L64-L111)，因此只有位于审批内层时才能直接看到编辑值。

**单改摘要不够。** [Goal 的进度计算](https://github.com/bytedance/deer-flow/blob/399b0f1881f0317c8a08b7831021b670cdf57bc7/backend/packages/harness/deerflow/runtime/goal_progress.py#L77-L108)会依据原提议校对回执。函数级对照中，已有 A 后，提议和摘要分别为 A/A、A/B、B/B 时新增操作数是 0、0、1。尚未证明实际 Goal 提前停止。

优先验证保留原提议、单独传递实际操作证据的方案。成功时让模型能定位最终文件，避免回显正文。两种配置对相同编辑应有相同解释。保留外层回执对短路结果的覆盖，拒绝、失败和结果未知不得算作新成功。尚未验证候选实现。

### P9 编辑路径让 Goal 提前停跑

**已验证用户可见的影响。** [九组 Gateway 对照](experiments/single-tool/README.md#p9-四文件-goal)中，没有崩溃。目标是每轮写一个文件，共四个。审批改路径后，A、B、C 都写入成功，但第三轮结束后没有第四张审批卡。当前 Run 成功，Goal 仍 active，停止自动续跑的原因为 no_progress_detected。

| 路径来源 | 每轮新增操作数 | 实际文件 |
|---|---|---|
| 模型直接提议不同路径 | 1、1、1、1 | A、B、C、D |
| 模型始终提议 A，用户依次改路径 | 1、0、0 | A、B、C |
| 编辑组关闭文件引用解析 | 1、0、0 | A、B、C |
| 编辑组仅在进度计算时采用实际路径 | 1、1、1、1 | A、B、C、D |

[上游 #7271](https://github.com/bytedance/deer-flow/pull/7271)用成功操作识别进展，避免回复相同导致提前停止。[进度计算](https://github.com/bytedance/deer-flow/blob/e7340a2398c88f1a0fae432a7d5a7552a4750025/backend/packages/harness/deerflow/runtime/goal_progress.py#L60-L109)仍按原调用配对，三次看到的都是 A 和 OK。[无进展计数](https://github.com/bytedance/deer-flow/blob/e7340a2398c88f1a0fae432a7d5a7552a4750025/backend/packages/harness/deerflow/runtime/goal.py#L720-L735)从 0 升到 2，触发[续跑上限判断](https://github.com/bytedance/deer-flow/blob/e7340a2398c88f1a0fae432a7d5a7552a4750025/backend/packages/harness/deerflow/runtime/runs/worker.py#L3190-L3201)。此前的函数级推断在 399b0f1 和 e7340a2 的 Full 均复现，399b0f1 另测 Delta。

建议优先修正 Goal 对实际操作的识别。实验只替换路径，未解决模型如何得知编辑值。正式方案应避免复制原始正文，区分操作参数与描述字段，并验证不同提议最终落到同一操作时仍去重。还需覆盖同步工具、错误和拒绝、旧消息兼容及压缩恢复。脚本模型验证特定序列的确定性后果，不估计线上频率。

### P9 重复读取被算作新进展

**Goal 的误判有两个方向。** 317f7af 的[读写对照](experiments/single-tool/README.md#p9-反向去重与操作标识)表明，即使实际文件和读取结果完全相同，只要模型每轮提议不同文件，审批改回同一文件后仍会继续发起审批。

| 场景 | 上游行为 | 实验中按审批后操作计数 |
|---|---|---|
| 提议 A、B、C，实际连续三次读 A | 三次都算新读取，继续请求审批 | 仅第一次算新读取，后两次重复，停止续跑 |
| 直接连续三次读 A | 仅第一次算新读取，停止续跑 | 作为未编辑基准 |
| 始终提议 A，逐次写 A、B、C、D | C 后停止 | 四个文件均成功写入 |

因此不能把每次编辑都当成进展，也不能通过提高阈值解决。对照中保留原提议，在工具返回后记录编辑前后两个操作标识，Goal 识别到原标识才替换为实际标识。这样没有把路径或正文再复制进新字段。它只验证了计数方案，没有改模型收到的 OK 或全局回执。

**正式实现还需解决结果转换。** 操作标识包含输出。若持久化前输出发生变化，函数对照显示匹配失败会回退，仍可能按旧提议计数。优先比较只传递实际参数摘要、沿用原输出判定的方案。检查原生工具的 description 排除规则、同步与异步、拒绝与错误、压缩恢复和旧消息。当前实验字段只用于隔离测试，未定义正式字段来源和兼容规则。

### P9 独立参数摘要

**早期判重设想，后续见 [P14](#p14-审批编辑后的-goal-进度判重)。** 当时只给 Goal 补充审批后的参数摘要，复用现有成功判断和输出回执。 [317f7af 实验补丁与验证](experiments/single-tool/README.md#p9-分开记录参数和输出)。Full 和 Delta 都能写完四个不同文件，连续读同一个文件时第二、三次读取不再刷新进度。关闭文件引用解析后也能写完四个。

| 同一输入 | 上轮存两个操作标识 | 本轮分开记录参数与输出 |
|---|---|---|
| 大输出转预览，原始回执匹配提议 | 识别实际参数 | 识别实际参数 |
| 大输出转预览，原始回执匹配实际参数 | 未认出新操作 | 识别实际参数 |
| 普通正文被改写，没有原始回执和转换标记 | 回退至提议 | 采用实际参数和当前正文 |
| 转预览后缺少原始回执 | 不认定新增操作 | 不认定新增操作 |

审批层在返回的 ToolMessage 上记录调用 ID、工具名、提议参数摘要、实际参数摘要和去掉原生工具展示说明后的计数摘要。最后一项用于识别同一操作，前两份摘要用于匹配回执。新增字段不含参数原文。Goal 仍从原回执取得输出信息，原始结果不同仍算新进展。同步审批覆盖批准、编辑、原样编辑和拒绝。历史消息沿用旧判断，无法追溯从未记录的编辑。

**范围。** 该实验未修正模型收到的 OK，未覆盖 Command 返回、真实压缩及跨版本恢复。正式实现前应复用回执参数计算，避免未编辑调用重复序列化，核查实际工具执行前还有哪些参数改写，以及中间件对附加字段的保留。暂不把实验字段作为稳定格式。

### P9 候选补丁审查

[查看完整差异](experiments/single-tool/review-317f7af.patch) · [复现和测试范围](experiments/single-tool/README.md#p9-候选补丁复核) · [逐轮轨迹](experiments/single-tool/review-317f7af.jsonl)

**审查目标是 Goal 是否按用户批准的操作计算进展。** 原版在真实写 A、B、C 后会误停，连续读同一文件却会继续要求审批。候选版写完 A 到 D，重复读取连续两次无进展后停止。模型仍保留原始提议，审批界面、工具正文、数据库结构、全局回执和停止阈值均未改。

| 阅读顺序 | 关键取舍 | 主要反例 |
|---|---|---|
| approvals/middleware.py | 仅在 edit 时对照当前 AI 消息与批准参数。回到 ToolMessage 或 Command 时按调用 ID 绑定 | 同批其他工具、错误结果和未修改参数不能带上本次编辑 |
| runtime/goal_progress.py | 新摘要与工具名、调用 ID、原提议一致才使用。允许原始回执对应编辑前或编辑后参数 | 大结果只剩预览且没有可匹配回执时，不以预览路径制造进展 |
| agents/middlewares/tool_receipt.py | 提取原有参数编码。未编辑的普通调用继续复用已有摘要，原生工具只在有展示说明时去掉说明再算 | 仅改变 UI 说明不能重置计数，旧消息没有摘要时保持旧行为 |
| 三个测试模块和 docs/guide/context.md | 从图执行、消息、Worker 三层验证。Full 和 Delta 另做独立进程复测 | 压缩后保留的调用对重开后仍按编辑值去重，原值仍可算新进展 |

**边界。** 此版处理审批传给下游的参数。内置文件引用解析通常在审批前，若存在则从当前 AI 消息取原提议。没有覆盖任意第三方工具在审批后改参。摘要不保存参数原文，模型仍无法从 OK 得知新路径。历史消息缺失的编辑值无法补齐。补丁未发往上游。

## P9 提议和执行

模型两次都想写 A，用户分别改成 B 和 D，两次都返回 OK。模型重复了提议，Agent 却写了两个文件。反过来，模型先提 A 再提 C，用户都改成 B，输出也相同，Goal 只能得到一种成功操作。这两组在未修改的上游分别计为 1 和 2，给 Goal 单独传入按实际路径构造的消息副本后变为 2 和 1。操作数只是一项进展证据，不能单独判定任务完成或陷入循环。参见 [Goal 的进展判定背景](https://github.com/bytedance/deer-flow/pull/7271)。

为什么不直接把历史调用改成 B？[循环检测中间件](https://github.com/bytedance/deer-flow/blob/e70dd912f6ebf0ff35fa0b04689d34bdc35621a1/backend/packages/harness/deerflow/agents/middlewares/loop_detection_middleware.py#L1419-L1436) 在结果回来前已记下提议。用同一 Run 连续调用两次 after_model，观察它能否把结果归到先前的提议，以及记下哪个文件被写入。

| 处理方式 | 结果配对 | 已写入路径 |
| --- | --- | --- |
| 只保留 A | 成功 | A |
| 整条改成 B | 失败 | 无 |
| 用 A 配对，用 B 记录写入 | 成功 | B |

这里验证的是同一 Run 的状态变化。跨 Run 恢复能否沿用这段状态还需验证，也没有观察到实际误停。

旧 Checkpoint 和新 Checkpoint 可以表达不同阶段。真正的问题出在并行编辑。两个任务都从同一条含 A、C 的消息出发，分别生成 B、C 和 A、D，按相同消息 ID 写回，后者覆盖前者。反向写入则丢失 D。Full 和 Delta 重新打开后都能读到旧的 A、C。合并后一次写回能保留 B、D。这是对备选实现的模拟，未证明上游已发生这种覆盖。

建议保留原始调用和原始结果，将编辑信息关联到这一次工具结果。模型和 [Goal 评估器](https://github.com/bytedance/deer-flow/blob/e70dd912f6ebf0ff35fa0b04689d34bdc35621a1/backend/packages/harness/deerflow/runtime/goal.py#L378-L419) 各自在构造输入时看到 A 改成 B。Goal 计数使用执行参数和原始结果，避免把说明文字差异计成进展。循环检测保留提议用于配对，执行效果按结果记录。批准、尝试和成功要分开，不能从批准 B 推出已写入 B。

[复现实验](experiments/single-tool/README.md#p9-提议和执行) 只用路径演示。现有候选补丁只修正 Goal 计数，参数摘要无法还原 B。下一步验证跨 Run 恢复、失败和编辑信息的保存范围，尤其是大参数和不宜重复展示的值。

## P9 批量恢复

上一节的两个反例不能直接否定原生审批的统一改写。前端合并同批待审批调用，一次提交两条决定。[Gateway 校验后按 interrupt ID 分发](https://github.com/bytedance/deer-flow/blob/317f7af/backend/app/gateway/hitl_approval.py#L360-L371)。测试用一次 POST 先交 C 改 D，再交 A 改 B。两次模型调用分属不同 Run，循环检测第二次进入时没有第一轮的历史。这限定了上节同一 Run 配对反例的适用范围。

| 处理位置 | 两条编辑后的助手调用 | 写入文件 | 第二条被拒绝时写入 |
| --- | --- | --- | --- |
| 原候选 | A、C | B、D | B |
| 随 Command(resume=..., update=...) 一次更新 | B、D | B、D | B |
| 结果齐备后在 abefore_model 一次更新 | B、D | B、D | B |
| 按回执展示编辑 | A、C，结果另带 B、D | B、D | B |

Full 和 Delta 的结果相同。实验中的统一更新只测调用改写，未附加原始提议说明，也未处理提供商续接。测试用单会话夹具保留原消息引用，生产实现还需根据当前暂停准确定位消息。

把第二个工具改为审批后、写入前返回错误，三条路径的差异才明显。提前改写留下 D 和错误，D 可以表示批准参数，不能证明已经写文件。只按成功结果改写留下 C 和错误，读者看不出失败对应 D。只对成功结果展示编辑也会漏掉 D。

建议保留原提议，按回执展示批准参数和结果状态。成功操作的计数继续使用已有候选补丁。原生审批暂不需要为同一 Run 的配对问题改动循环检测。路径之外的参数如何限长、哪些可对模型展示，以及缺失回执时的恢复，仍是扩大实现范围前需要解决的问题。

## P9 设计定稿

**历史设计，最终范围见[合并复盘](#p9-合并复盘)。** 模型提议写 A，用户批准写 B，工具返回 OK。保留 AssistantMessage 中的 A 和 ToolMessage 原文 OK。审批中间件知道用户改了什么，在本次调用返回时把必要信息放在对应 ToolMessage 的 additional_kwargs 中。应用端不改写历史调用，不重新查询审批表，不需要在恢复时统一改写整批消息。

同一处识别编辑，两种信息分开保存。Goal 需要比较操作是否相同，参数摘要足够。模型需要知道下一步该读哪个文件，摘要无法还原 B。反过来，展示用的短提示可能省略正文，拿它算操作会把内容不同的两次写入合并。两者不能互相替代。

### PR 1 按批准参数计算 Goal 进展

[候选补丁](experiments/single-tool/review-317f7af.patch) 已可审查。[审查顺序与反例](#p9-候选补丁审查)。只改成功操作的识别，保留现有结果指纹、失败过滤和停止阈值。相同提议分别获批 B、D，结果均为 OK，应该得到两种操作。不同提议均获批 B 且结果相同，只得到一种。审批被拒、失败和结果未知不能增加成功操作。无编辑或旧消息沿用已有逻辑。

### PR 2 给模型和 Goal 评估器展示审批修改

设计已定，代码为实验。第一版覆盖有配对文本回执的审批编辑。按以下规则实现。

1. 在审批决定处比较模型提议和批准参数，沿用 PR 1 的按次匹配逻辑。同步和异步、直接返回和 Command 更新均只处理对应的结果。同批倒序、跨轮重用 ID 都不能串到其他调用。普通批准、参数未变和拒绝不加编辑提示。
2. 新增独立的 approval_edit 提示。内置 read_file、write_file、str_replace 的路径发生变化时才展示新路径，其他参数只标是否改变。其他工具仅报告参数已改。路径值只取自已验证的审批参数，不能从工具正文提取。校验字段类型，忽略不匹配或畸形数据。
3. 提示对象按紧凑、ASCII 转义 JSON 最多 512 字节，这是本设计的预算。超出时省略整条路径，保留路径已改标志，不能用截断路径继续操作。提示不复制文件正文、替换文本、命令或任意外部工具参数。原提议由原消息提供。审批表和 Checkpoint 的既有保存策略不变。
4. 将提示放在模型请求副本的工具结果正文前。保留 DeerFlow 原有状态与数据分离的约定，已有结构化结果只加一层字段，普通文本保留原文和已知状态，避免重复封装。Goal 评估器单独在结果标签后、正文截断前展示同一提示，不能假设它会收到模型请求副本。计数仍读取未加工结果。未改的消息保持原样，多模态块不转字符串。
5. 有错误回执也展示批准路径，保留真实错误。成功、部分成功和错误沿用工具报告，不从审批推断。无回执时不补造结果，不从审批表重建执行事实。

| 必测场景 | 下一次模型请求和 Goal 评估证据 | 成功操作 |
| --- | --- | --- |
| A 改 B，成功 | 原提议 A，批准 B，原始结果 OK | 按 B |
| C 改 D，写入前报错 | 原提议 C，批准 D，错误原文 | 0 |
| 只改大段正文 | 提示其他参数已改，不重复正文 | 用批准参数摘要区分 |
| 路径超预算 | 明示路径已变且值省略 | 仍可计数 |
| 无结果且仅有审批决定 | 不宣称执行成功或失败 | 0 |

PR 2 合入前应在真实 Gateway 上用正式实现复跑上述场景，加上 Full、Delta 重开，重复渲染、并行混合审批、长结果和旧消息兼容。展示层无需等待 PR 1 才能验证，但建议先合计数改动，避免两个 PR 同时改审批中间件。若只接收第一个，计数修复仍完整有效。

### 与既有研究的边界

[批量恢复](#p9-批量恢复) 证明统一改写可行。它仍需另外保存原提议并处理服务端历史续接，且无法省掉失败提示，所以本设计放弃改写。原生审批跨 Run 无需调整循环检测。同一 Run 的反例不外推到全部审批路径。

[#9740](https://github.com/bytedance/deer-flow/pull/9740) 处理已经写入但尚未形成下一份 Checkpoint 的结果。副作用发生但没有持久化回执的场景由 P1 跟踪，同批部分完成由 P7 跟踪。P9 不新增恢复任务。只有出现已保存的编辑信息在恢复中单独丢失的证据，才另开研究。

## P9 回执与审批顺序

[LangChain #40463](https://github.com/langchain-ai/langchain/pull/40463) 在 2026 年 9 月合并，保留模型原始调用，改执行请求，并向模型说明变更。此前本地 LangChain 1.3.14 的行为不能代表后续设计。DeerFlow 自有中间件还要照顾 Goal、工具输出变换与回执。保留提议，在模型输入副本与 Goal 评估文本里展示同一条短说明，持久化正文保持原样。

[注册代码](https://github.com/bytedance/deer-flow/blob/5a117df92f96cffc05b338947c775e1b77ad0f56/backend/packages/harness/deerflow/agents/lead_agent/agent.py#L932-L937) 优先把审批放在引用解析之后。没有引用解析层时，审批插在首位。两次真实 Gateway 批量审批均提议 A、C，写入 B、D，但实际回执不同。

| 配置 | 回执参数 | 经过截断或外部化后，原有 Goal 能否走到计算操作键的代码 |
| --- | --- | --- |
| 开启引用解析，默认配置 | A、C | 能 |
| 关闭引用解析 | B、D | 不能 |

表中前两列来自 Gateway。第三列由单独的中间件组合实验验证。原有 Goal 在回执不匹配且结果已经转换时提前退出，避免把预览当成原始结果。因此只替换最终操作键会漏计，需要在确认是本次审批编辑后，同时允许回执对应提议或批准参数。没有匹配回执的已转换结果仍不计进展。

**单字段实验。** 沿用候选补丁的摘要匹配，换成一个内部字段 deerflow_approval_edit，里面存操作识别信息和一句受长度约束的说明。模型只看到说明，不需要读取摘要或字段差异。只保存摘要无法告诉模型 B 是什么；完整保存批准参数又会重复写入正文。50 万字节写入样例的单条消息序列化增量从完整复制的 500047 字节降到原型的 202 字节。不是整库体积或 token 数。

**范围。** [增量补丁与复现](experiments/single-tool/README.md#p9-回执与审批顺序) 是设计实验。原型还在审批层识别几个文件工具，其他工具只显示参数已改。尚未确定跨工具的可展示值策略，尤其是审批人填入但未授权发往模型的值。还需验证脱敏、子代理、异常回执、线上模型是否会重试。上节的两个 PR 方案作为历史对照保留，当前没有提交上游。

## P9 回执能否替代审批信息

**停止只靠 ToolReceipt 识别审批编辑的方案。** 保留上一节单字段原型作为候选，继续复用匹配回执的原始结果摘要。P9 不调整全局回执含义或中间件顺序。

[引入回执的 PR #4659](https://github.com/bytedance/deer-flow/pull/4659) 给每次工具调用提供运行时生成的执行证据，允许关闭。它没有约定人工修改时应使用哪一版参数。[子代理的引用检查 #5076](https://github.com/bytedance/deer-flow/pull/5076) 核对编号、成功状态和可选工具名。账本向模型展示参数摘要，改它会改变账本文本，但引用检查本身不比较参数摘要。[Goal #7271](https://github.com/bytedance/deer-flow/pull/7271) 后来引入不同的比较规则。当前上游代码中，Goal 是直接读取 args_sha256 做业务比较的消费者。循环检测另读消息。原型的新字段进入正式补丁时也应纳入 Gateway 的运行时元数据处理。

即使假设每张回执都拿到了批准参数，完整摘要也无法单独满足 Goal 的需要。两次 write_file 写入同一文件、正文相同、结果都是 OK，只改 description，回执不同，Goal 应合并。换成 create_issue，description 是业务正文，Goal 应分开。用同一种规则删除所有工具的 description 也会出错。

关闭回执后，真实 Gateway 用两个独立线程分别提议 A、A 和 A、C，均批准 B、D。第一组原版计 1，原型计 2。跨组比较第二次写入 D，原版给出不同键，原型给出相同键。所有文件均实际写入，结果均为 OK。对照只用已配对的成功结果，保留变换后缺少可信回执时不计进展的既有规则。

外层可以通过调用期间暂存的摘要获得批准参数，但这无法解决回执关闭或描述归一化。简单把回执移到审批内层，审批提前返回的拒绝就不会经过它。若上游明确要求统一回执语义，另行论证如何覆盖提前返回与历史回执。当前不需要增加任务。

## P9 合并版审查

**801ae95 上的首轮组合候选，未按此范围合并。** [完整候选补丁](experiments/single-tool/review-801ae95.patch) · [验证记录](experiments/single-tool/README.md#p9-合并版审查) · [六组 Gateway 结果](experiments/single-tool/review-801ae95.jsonl)

**先看一条消息。** 模型提议写 A，审批人改为 B，工具返回 OK。保存的调用仍是 A，结果正文仍是 OK。给模型的工具结果增加一条 reviewer_edit 说明，告诉它审批人修改了参数，批准路径为 B。只有审批信息参与提示，执行状态沿用原回执。Goal 评估器在截断结果前展示同一句话。用于判断进展的成功操作按 B 和未加提示的结果计算。

### 建议审查顺序

1. 先看审批中间件和 Gateway。只有参数确实改变且返回了相应工具结果才附加一项运行时元数据。普通通过、拒绝、审批异常不产生新提示。已有 P1 恢复提示沿用上游行为。客户端输入不能设置这个内部字段。
2. 再看 goal_progress 和 tool_receipt。复用现有参数编码，保留原有回执格式、开关与中间件顺序。编辑记录与提议摘要、名称、调用 ID 对应才参与计数。错误不算进展，回执缺失时沿用已有输出判定。计数不读取人类可读提示。
3. 最后看 tool_result_meta 和 goal。请求副本渲染说明，哈希不进入这段说明。只展示绑定到内置 read_file、write_file、str_replace 实现的短工作区路径。启用 PII 脱敏时审批阶段省略新路径。外部工具、非路径参数和过长路径只提示已编辑。文件正文、命令、收件人等值不额外复制到说明中。

### 需要审查的取舍

本版把计数和模型可见性放在同一份补丁中供审查，尚未向上游发 PR。保守展示会让部分任务只能知道“改过”，无法自动还原改后的参数。关闭脱敏时工作区文件名会出现在提示里，路径仍可能包含个人信息。当前策略在记录编辑时生效，不会因日后切换配置自动清除历史元数据。无回执不推断结果，不改循环检测，不增加数据库查询。未验证真实模型是否会重试原提议。

## P9 二轮审查

**801ae95 上的第二版候选。** [完整补丁 v2](experiments/single-tool/review-v2-801ae95.patch) 保留原提议和工具原文。模型和 Goal Evaluator 会明确看到原调用只是提议、审批人在提交前改过参数。工具结果协议解释了 reviewer_edit，提醒模型不要仅因审批修改就重发原调用。工具失败后仍可根据失败原因决定下一步。

### 审批顺序由谁修

在 801ae95 上关闭 resolve_handles_in_args，同一批里 A 改成 B，C 被拒绝。B 确实写入了，第一条回执记录 B，第二条没有回执。只把审批移到回执内层，两条回执便分别记录 A 和 C。主代理和子代理共用插入函数。[上游 #9317](https://github.com/bytedance/deer-flow/pull/9317) 已覆盖这个插入位置，审查时尚未合并。实验只模拟了位置变化，未运行该 PR 的全部代码。

因此暂不单独提顺序修复。当前基线仍会产生两种回执，若直接删去批准参数匹配，经过截断或外部化的结果可能失去有效的输出证据。等上游顺序确定后再评估精简。没有编辑标记的旧消息仍沿用原逻辑，不从历史推断审批结果。

### 为什么保留有限路径

同一个 write_file(A) 返回 OK。审批人分别改成 B 和 D，去掉批准路径后，离线生成的两份 OpenAI Chat Completions 请求完全相同。模型凭这两条消息无法区分目标。保留短工作区路径时请求可区分。这个实验只能证明信息可见，无法预测模型是否会重试。文件名本身也可能敏感，路径展示仍是需要评审的取舍。其他工具只提示改过，不复制参数值。

### 哪条写入会被误省略

开启旧写入省略后，先写 A，再读 A，第二次读取被改成读 B。系统原先仍会把读 A 当成已发生，把早先写 A 的正文从请求副本里省掉。现在有编辑标记的调用既不能作为被省略的写入，也不能作为后来读写原路径的证据。首次写入、后来读取、后来写入被改的三条回归用例均先失败再通过。代价是仅改正文时也会保留该写入。摘要、记忆与循环检测未改。

[复现步骤](experiments/single-tool/README.md#p9-二轮审查) · [实验输出](experiments/single-tool/review-v2-801ae95.jsonl)

## P9 通用参数变更

**801ae95 上的第三版候选。** [第三版补丁](experiments/single-tool/review-v3-801ae95.patch) 取消文件工具身份、模块加载状态和工作区路径特判。保留原始调用、工具结果和第二版的 Goal、回执、旧写入省略处理。[#9317](https://github.com/bytedance/deer-flow/pull/9317) 复核时仍开放且包含顺序调整，本版未改插入顺序。

以模拟邮件为例，模型先提议发给 a@example.org，审批人改收件人，工具返回 OK。原提议留在 AIMessage。模型请求副本和 Goal 评估证据共用同一段通知。

> The recorded call is your original proposal. A reviewer changed the arguments before submission. Approved changes: "recipient" = "b@example.org"

通知只描述提交给后续处理的参数。是否成功由工具结果说明。比较审批卡片与批准参数，保留新增、修改、删除的顶层字段。按 JSON 编码区分 true 和 1。嵌套对象作为一个值，可能包含未改动的子字段。编辑详情以 UTF-8 的 1024 字节为实验上限，不含固定提示语和外层 JSON 转义。字段按名称排序，放不下的值整项省略，剩余字段仍可显示。预算用尽后只提示有省略。Goal 使用完整参数摘要，不依赖展示文本。

[十组输出](experiments/single-tool/review-v3-801ae95.jsonl) 覆盖文件批准与编辑、Full 与 Delta、并行编辑与拒绝、模拟邮件和 480000 字节正文。两次改动合并提交时，历史为 A、C，文件和评估证据为 B、D，Goal 计两次。脚本模型可以读回 B。未验证真实模型的判断或重试行为。第三版对基线新增 411 行，较第二版多 30 行，其中生产代码多 5 行、测试多 25 行。减少的是工具相关分支。

## P12 审批信息的脱敏边界

**尚未确认上游缺陷。已测的是审批时是否保存详情，以及重开会话后如何发送请求。** 这两项都不能证明旧数据已清除。

- [P9 v3 候选（基于 801ae95）](experiments/single-tool/review-v3.md)开启脱敏时不保存变更详情，关闭时短值可能进入工具消息元数据、检查点、模型和 Goal Evaluator 请求。之后打开开关不会自动清除旧元数据。
- [17c49c5 修复](#p9-脱敏后的响应链)已随 P9 合入 6c59fab。重开会话时若需隐藏已保存的详情，会清除请求中的 `previous_response_id`。四组离线请求检查通过，未验证供应商端的历史数据。

后续先明确用户编辑的工具参数允许进入哪些上下文，再分别检查现有 PII 中间件、评估输入和历史重放。用合成值对比原提议、编辑值和工具输出，区分原有行为与 P9 引入的差异。未确认上游缺陷，未发 Issue。

## P9 内置非文件工具对照

固定在 801ae95 + v3。每张图只注册一个 DeerFlow 内置工具，无文件工具。分别直接批准 A、把 A 改为 B、直接批准 B。每组内的工具结果保持一致，以排除输出变化对 Goal 的影响。

| 内置工具 | 审批修改 | 验证结果 |
|---|---|---|
| [schedule_task](https://github.com/bytedance/deer-flow/blob/801ae95b98fd2b16163cd41056fb7abc30aeb66a/backend/packages/harness/deerflow/tools/scheduled_tasks.py#L34) | schedule_spec.run_at 从 09:00 改到 10:00 | 调度接口收到 10:00，通知展示修改后的 schedule_spec 对象 |
| [list_background_tasks](https://github.com/bytedance/deer-flow/blob/801ae95b98fd2b16163cd41056fb7abc30aeb66a/backend/packages/harness/deerflow/tools/builtins/background_tasks_tool.py#L52) | active_only 从 false 改为 true | 查询接口收到布尔值 true，通知包含新筛选条件 |

两种工具都保留原提议，编辑后的模型投影和评估证据均含新值，直接批准无通知。Goal 操作键均满足 A ≠ (A 改为 B) = B。[六组输出](experiments/single-tool/native-nonfile-v3.jsonl)仅验证工具与审批图，底层服务用内存替身。

v3 的通用变更提示没有读取 path。两处专属行为有独立边界。基线 [Goal](https://github.com/bytedance/deer-flow/blob/801ae95b98fd2b16163cd41056fb7abc30aeb66a/backend/packages/harness/deerflow/runtime/goal_progress.py#L102) 对指定沙箱工具忽略仅用于界面说明的 description，v3 让批准参数沿用同一规则。旧写入省略只在已有文件优化中跳过编辑记录。剩余局限是按顶层字段展示，单个嵌套对象超预算时其中的短字段也会一起省略。

## P9 自审修复

**dda5a2c 上的第四版候选，后续拆分。** [第四版](experiments/single-tool/review-v4-dda5a2c.patch)在上游 [dda5a2c](https://github.com/bytedance/deer-flow/commit/dda5a2c9a4d8e3df9f846a38ac18eb3563697e02) 验证。与 v3 相比，[自审增量](experiments/single-tool/review-v3-to-v4.patch)仅修改审批中间件与对应测试。五个新增用例在 v3 失败，修复后通过。

- **字典结果**。审批写回按工具角色和调用 ID 识别 Command 中的原始字典，保留其他消息、状态与已有元数据。兼容 role 和 type。重新运行预约图后，工具执行 B，主模型与评估端都能看到 B，Goal 与直接调用 B 一致。
- **无名错误**。只有调用 ID 匹配且确有编辑时才补齐缺失名称。已有冲突名称不覆盖。拦截器拒绝时实际工具调用次数为零，两端可见审批改动，原拒绝文本保留，Goal 不计成功。
- **中断与回滚**。新基线包含 [#9847](https://github.com/bytedance/deer-flow/pull/9847)。在对象或字典、Full 或 Delta、完整或部分批次、普通追问或追问回滚的 16 种组合中，已完成调用的标记和变更详情都保留，原调用次数断言通过。

### 与 #9317 的关系

[#9317](https://github.com/bytedance/deer-flow/pull/9317) 复核时未合并。P9 保持当前上游插入顺序，兼容提议摘要、批准摘要和无回执三种输入。Gateway 对照只模拟把审批移到回执内层，没有套用该 PR 的全部改动。两组中 A 改 B、C 被拒绝，文件只有 B，Goal 都计一次。现有顺序下拒绝项缺回执的问题仍归顺序议题。P9 可独立评审，若上游顺序变化再复测。

待做的是外部审查、确认本次承诺限于保留工具消息的上下文，以及真实模型是否误重试的验证。P12 负责脱敏边界。循环检测与评估签名差异仍未证实引起实际错误，不单独宣称已修复。

## P13 审批变更在摘要中的保留

**两次批准的值不同，送去生成摘要的文本却相同。** [P9 v3 候选（基于 801ae95）](experiments/single-tool/review-v3.md)与 [v4 候选 dda5a2c 复测](experiments/single-tool/review-v4-dda5a2c.jsonl)对比同一提议 A 分别改为 B 和 C 的情况。工具都返回 OK，原消息移出保留窗口后，Full 和 Delta 的摘要输入都无法区分这两次编辑。

这里只比较候选版的输入，未验证最终摘要或合并版表现。尚未改摘要模块。下一步检查来源变更检测和压缩后的历史，按 [P12](#p12-审批信息的脱敏边界) 的可见范围核对批准值，避免重新带入隐藏详情。

## P9 审批编辑可见性提交前验证

拆分后的[独立候选补丁](experiments/single-tool/visibility-eb72216.patch)基于 [eb72216](https://github.com/bytedance/deer-flow/commit/eb72216472fd4331d278995efaff8acc977d22c9)。保留原始提议和原始结果，按本次调用 ID 关联审批改动，供模型请求和 Goal 评估读取。已移出 v4 的 Goal 判重和旧写入省略逻辑。上游 [#9317](https://github.com/bytedance/deer-flow/pull/9317) 已覆盖回执顺序，单独验证其 0a80923 对应变更与本补丁共存，审批和扩展排序测试 174 项通过。

模型提议给 A 发邮件，审批改成 B，模拟工具只返回成功或临时失败。首次提议固定，真实模型只回答下一轮。百炼 DeepSeek V4.1 Flash 关闭思考，在 dda5a2c 原版和独立可见性补丁上各运行成功、失败各五次。原版 0/10 正确报告 B，修复后 10/10，两组都能判断发送成败。修复后五次主动提议另发给 A，两组均未调用工具重发，不能推断重试率变化。本次在 eb72216 上重新生成的四份请求与实验输入逐字节一致。

自审发现输入过滤未覆盖 REST 和 SSE。先在工具消息对象和字典上复现内部编辑信息出现在输出，再在公共序列化时剔除该键，保留其他元数据和原始消息。写入时启用脱敏会永久省略通知详情，读取时启用则隐藏已有详情。这不保证原提议或工具输出已脱敏，也不阻止模型在回答中复述获准查看的信息。

[验证步骤](experiments/single-tool/README.md#p9-单独验证审批变更可见性)包括 1003 项后端测试和 645 项 API、序列化与分享测试，另有 67 项跳过，未跑全量。两条同步和异步可见性用例在未修复版本失败。已保存结果的 16 组恢复对照通过。恢复到审批中断点再拒绝时，原版和修复版的五种回放用例均通过，执行结果未知的提示保持不变。未落盘的编辑不能从缺失结果重建。原消息离开上下文后的摘要保留另见 P13。

## P9 提交记录

[Issue #10012](https://github.com/bytedance/deer-flow/issues/10012) 与 [PR #10013](https://github.com/bytedance/deer-flow/pull/10013) 已发布。[提交 95022ed](https://github.com/huwuhu6/deer-flow/commit/95022ed2ee8181f49da8333a44e0ecf115522b25) 基于 bb78b6d65，与 eb72216 的候选补丁相同。提交时重跑四个改动过的测试文件，800 项通过，和前述回归有重叠。未修改后端的两份模拟邮件请求与原版实验输入一致。最终结果见[合并复盘](#p9-合并复盘)。

### 发布后的内置工具验证

[Issue #10012](https://github.com/bytedance/deer-flow/issues/10012) 的摘要已改为描述通用的审批参数可见性问题，邮件仅作为模拟复现。[PR #10013](https://github.com/bytedance/deer-flow/pull/10013) 的 Validation 补充了两种内置工具的实际写入对照，代码仍为 95022ed。

将提议的 Weekly briefing 改为 Monthly briefing 后，两个版本的 `update_agent` 都把新描述写入临时 Agent 配置，`str_replace` 也都把新文本写入临时文件。前者只报告改过 description，后者只返回 OK。原版的下一轮请求和 Goal 评估输入都缺少新值，修复版两处均能读到。原样批准时两版都没有编辑通知。详见[八组对照](experiments/single-tool/README.md#审批编辑与内置工具实际写入)。这里验证的是输入可见性，真实模型回答见前面的模拟邮件实验。

### P9 脱敏后的响应链

[WillemJiang 的审查](https://github.com/bytedance/deer-flow/pull/10013#discussion_r5082672016)指出，审批时未脱敏、重开 SQLite 后开启脱敏，本地通知虽然已隐藏编辑值，ChatOpenAI 仍可能只发送新问题和指向旧上下文的 previous_response_id。原先的 Chat Completions 实验没有覆盖 Responses API 的这种行为。

[回归测试和修复](https://github.com/huwuhu6/deer-flow/commit/17c49c5fa00d57e43d211e15e99fe98a42fbc776)扩展了 test_approval_notice_after_sqlite_reopen。在 95022ed 及仅合入上游 f72e80390 的版本上，离线构造 Responses API 请求，四种组合均为一项失败、三项通过。失败请求的 input 只有 What happened?，并携带 resp_after_edit。修复后四项通过。

| 写入时脱敏 | 重开后脱敏 | 本次需要隐藏已保存的变更详情 | 测试中能否沿用响应 ID |
|---|---|---|---|
| 关 | 开 | 是 | 否，重放省略详情的工具结果 |
| 关 | 关 | 否 | 能 |
| 开 | 开 | 否，原本未保存详情 | 能 |
| 开 | 关 | 否，原本未保存详情 | 能 |

先检查原始工具消息，因为构造通知时会移除内部元数据。需要隐藏详情时，对请求副本的每条消息调用 without_response_chain_id，避免适配器向前找到更早的响应。原 Checkpoint 保留 ID。只要这份详情仍在请求历史中且开启脱敏，就继续重放，可能增加输入用量。断链不会删除服务商已接收的历史，也不解决压缩后原始工具消息消失的情况。此次仅检查序列化载荷，没有调用线上模型。

本次相关测试两组分别通过 1093 项和 674 项，另有 67 项跳过。后端 Ruff 与格式检查通过。未运行完整后端测试。

## P9 合并复盘

**#10013 让下一轮模型和目标评估器知道审批人改过参数。** 例如把收件人 A 改成 B，工具只返回 OK，后续请求仍能看到审批改动。详情可能因长度或脱敏省略。通知不能证明工具成功，也不能保证保存的值不会再变。后两项反馈另见 [#10083](#p9-合并后反馈)。

北京时间 2026-12-30 00:10，WillemJiang [批准](https://github.com/bytedance/deer-flow/pull/10013#pullrequestreview-6547698540)后，[#10013](https://github.com/bytedance/deer-flow/pull/10013) 合入 main，[#10012](https://github.com/bytedance/deer-flow/issues/10012) 随后关闭。[6c59fab](https://github.com/bytedance/deer-flow/commit/6c59fabc4ee481c6734c52af32bd549550efbe24) 与最终 PR 的补丁一致，涉及 6 个生产文件和 4 个测试文件。下述实验在各节标明的版本上运行，合并后只核对差异。

| 版本 | 用途 | 能据此判断什么 |
|---|---|---|
| `801ae95` 上的前三版、`dda5a2c` 上的第四版 | [拆分前的候选](#p9-自审修复) | 包含判重等其他改动，不能当作最终合并范围 |
| `eb72216` 上的独立补丁 → `95022ed` | [提交时的实现](#p9-提交记录) | 两者补丁相同。内置工具写入对照用后者 |
| `17c49c5` | [重开会话后隐藏旧详情](#p9-脱敏后的响应链) | 检查发出的请求内容，没有线上模型调用 |
| `6c59fab` | 合并结果 | 比对最终补丁，未在此提交重跑上述实验 |

审批把 A 改成 B，工具按 B 执行却只返回 OK。保留原提议能解释模型当时想做什么，保留原输出能核对工具实际报告了什么。两者都没有告诉下一轮 B 是谁。最终方案把有限的结构化变更附在同一调用的工具结果上，在构造模型请求和 Goal 评估输入时才生成通知。Gateway 过滤客户端伪造字段，公开 REST 和 SSE 输出不透传内部记录。

- **怎么证明修到了用户看到的问题？** [固定首轮的模拟邮件实验](#p9-审批编辑可见性提交前验证)中，真实模型正确报告 B 从 0/10 变为 10/10。两组都没有重发，修复后仍有五次提议另发给 A，不能据此声称减少重试。[内置工具对照](#发布后的内置工具验证)再把实际写入与两个消费者的输入逐项比对。
- **自审漏了什么？** 本地消息已隐藏 B，供应商仍可凭旧响应 ID 续接看到 B 的上下文。[维护者指出后](#p9-脱敏后的响应链)，我们只在需要隐藏已存详情时清除请求副本的响应 ID，保留检查点和正常续接。[审查回复](https://github.com/bytedance/deer-flow/pull/10013#discussion_r5083380175)记录了 SQLite 重开后四组离线载荷验证。
- **为什么单独拆出判重？** 展示允许因长度或脱敏省略值，写入时省略的值之后无法恢复。不同操作可能显示同样的通知，不能拿通知判断操作相同。P14 另验进度判重。P12 继续界定其他字段的脱敏范围，P13 负责原消息退出上下文后的摘要。结果落盘前崩溃仍可能缺少编辑记录。

## P9 合并后反馈

**两条反馈已独立复现，后续分支已通过针对这两条反馈的测试。** 2026-12-30 核对 [#10083](https://github.com/bytedance/deer-flow/pull/10083) 时，最新提交为 `077bdb5b8`，尚未合并。下表区分上游原版和后续分支。复用前先查 PR 最新状态。

| 版本 | 观测或修复 | 验证范围 |
|---|---|---|
| `4931a670a` | 维护者在原 PR 复现下列两项 | 当时交接只核对代码 |
| `5ee0453` | 合入 #10013 后的上游原版，独立复现两项及列表增长超限 | [复现步骤与候选对照](experiments/single-tool/README.md#p9-合并后独立复现) |
| `2d51350f8` | 保存审批时的值，读取时检查历史详情 | Windows 六个测试文件 463 项通过、3 项跳过。非列表详情仍可能让提示消失 |
| `077bdb5b8` | 补上非列表详情处理 | 同六个文件 465 项通过、3 项跳过。更大范围测试遇到原版也有的飞书权限失败，原因未定 |

北京时间 2026-12-30 08:05，[WillemJiang 追加审查](https://github.com/bytedance/deer-flow/pull/10013#pullrequestreview-6553230160)。评论中的 P2 表示审查优先级，与看板任务 P2 无关。

1. [批准值被工具原地修改](https://github.com/bytedance/deer-flow/pull/10013#discussion_r5092629178)。同步和异步中，审批把 `payload.items` 从 `["A"]` 改为 `["B"]`，工具收到 B 后清空列表，检查点、下一轮模型和评估器均显示 `[]`。写入时通过预算检查的对象仍可能被修改。维护者报告执行前深拷贝已接受的条目可保留 B。清空已复现，后续增长突破预算是风险推断。
2. [历史详情未在读取时校验和限长](https://github.com/bytedance/deer-flow/pull/10013#discussion_r5092629185)。SQLite 重开后，含 `bytes` 的变更让两处消费者在 JSON 序列化时报 TypeError，基线能处理同一检查点。另一个 5,000 字符的值越过写入端 1,024 字节预算，到达两处输入。维护者建议读取时验证条目和预算，异常时仍提示发生过编辑并省略详情，让会话继续。

两者分别涉及批准时的值能否保持不变，以及历史记录是否满足当前读取约束。原有的长字段写入测试与脱敏开关测试没有回答这两个问题。

### P9 独立复核与取舍

2026-12-30，[main 5ee0453](https://github.com/bytedance/deer-flow/commit/5ee04537c66bdcddfeb24e49f38f6aaef71a02b6) 含 6c59fab，此后两个相关文件未改。[独立复现与候选对照](experiments/single-tool/README.md#p9-合并后独立复现)证实两条反馈，另证实列表增长能突破写入上限。

- [写入](https://github.com/bytedance/deer-flow/blob/5ee04537c66bdcddfeb24e49f38f6aaef71a02b6/backend/packages/harness/deerflow/approvals/middleware.py#L71-L99)直接保留 after[key]。第 346 行生成记录后同一对象继续交给工具，等工具返回才附到结果。只复制最外层字典仍共享列表。建议在调用前仅对已选中的 changes 做一次深拷贝，保留键顺序，跳过已省略的大值。实验用 JSON 往返独立验证复制时机，正式版可避免重复编码。代价是复制最多 1024 字节 JSON 所描述的内容。工具参数、原提议、执行状态、P14 判重与 P15 结果入口保持原义。
- [读取](https://github.com/bytedance/deer-flow/blob/5ee04537c66bdcddfeb24e49f38f6aaef71a02b6/backend/packages/harness/deerflow/agents/middlewares/tool_result_meta.py#L56-L67)只检查外层。在两处共用的 approval_notice 校验非空字符串数组路径和互斥的 value、removed=true、omitted=true，允许 null 值。按紧凑 JSON 的 UTF-8 字节数限制整个 changes，复用编码结果展示。开启脱敏就跳过详情。已知编辑的详情异常或超限时整组省略并提示，代价是混合记录中的合法项也不可见，避免把部分变更误当全部。无标记仍无通知。单修读取救不回已被清空的合法列表，单修写入救不了旧记录。
- 候选阶段列出的复核项包括错误结果、深嵌套、异常外层、无关元数据、合法空详情、两端脱敏开关及旧响应 ID。实验限定展示长度，未限制编码瞬时内存。沿用[响应链对照](#p9-脱敏后的响应链)，检查隐藏详情时远端是否仍可复用旧内容。
- 交接保留的线索仅供复查。旧会话观察到部分原生 Gemini 同名并行结果逆序时缺调用 ID，未证明错配。列表结果只改状态时 Anthropic 有 is_error 差异，其他多数所测载荷相同。未覆盖 Ollama，缺逐适配器脚本与原始载荷，不能作为回归结论。[邮件输入](experiments/single-tool/README.md#p9-离线邮件输入)可重新生成。

### P9 合并后修复与复测

[已回复维护者](https://github.com/bytedance/deer-flow/pull/10013#issuecomment-8207185419)。基于 5ee04537c，本地分支 fix/approval-edit-snapshot-and-replay 的 2d51350f8 在通过大小检查后深拷贝每个入选项。读取时同时生成通知和是否隐藏了已存详情的标记，让模型请求仅在需要时清除旧响应 ID。未改变无效外层记录的识别规则。

**Windows Python 3.12.1，首轮对照。** 原版同步与异步列表清空、SQLite 重开后二进制、超长中文、错误路径共五例失败，四组脱敏对照通过。修复后这九例和 1024/1025 字节边界均通过。backend/tests 下 test_tool_approval、test_tool_result_meta、test_tool_error_handling_middleware、test_goal_runtime、test_goal_continuation_pii、test_serialization 六个文件的结果见上表，跳过的三项涉及 POSIX 命令。Ruff 检查和格式通过。用[既有探针](experiments/single-tool/README.md#p9-合并后独立复现)直接运行正式代码，16 组观测与候选一致。两次 Windows 阻塞 I/O 检查各 564 项通过、7 项跳过。

**全套测试的限制。** 更大范围的后端测试在飞书挂载目录权限用例停止（test_aio_sandbox_provider.py:621，PowerShell Get-Acl 失败）。同机同一 Python 3.12.1 环境，分别核对源码导入路径，单跑 tests/test_aio_sandbox_provider.py::test_get_lark_cli_runtime_mounts_uses_user_auth_dirs。上游原版 5ee04537c 和修复版 077bdb5b8 均在 tests/_windows_acl_helpers.py:63 调用 PowerShell 时退出码为 1。该失败在 P9 修改前已存在，具体原因未定位。

**后续提交 `077bdb5b8`。** 补充处理 changes 存在、类型不是列表而 omitted 为布尔值的记录。SQLite 重开后，普通字符串和空字符串在 2d51350f8 让通知消失，现保留编辑提示并省略详情，不沿用旧响应 ID。未改变缺少标记的处理。六文件重跑结果见本节表格，Ruff 通过。重复路径冲突和嵌套数字键与字符串键重名仅在人工历史中观察到，用户决定暂缓。

2026-12-30，[后续 PR #10083](https://github.com/bytedance/deer-flow/pull/10083) 已提交，头提交 [077bdb5b8](https://github.com/huwuhu6/deer-flow/commit/077bdb5b822c1d7749d65ba225e1cbedcbcad635)，关联 #10013 和已关闭的 #10012。已在原审查下分别回复[批准值快照](https://github.com/bytedance/deer-flow/pull/10013#discussion_r5093771551)和[读取校验](https://github.com/bytedance/deer-flow/pull/10013#discussion_r5093771913)。

## P14 审批编辑后的 Goal 进度判重

**审批把提议 A 改成 B 后，不能继续按 A 统计进展。** 这会把不同写入当作重复操作，也会把重复读取当作新进展。在 `937aeed` 的默认配置下，[两种候选](experiments/single-tool/README.md#p14-结果来源与恢复)都让四次不同写入完成，重复读取则在首次读取后连续两次新增为零，停止自动续跑。原始结果的 `new` 为 `1,1,0,0`，首项是创建文件，后三项才是读取。

**候选建议与限制。** 优先复用 P9 的编辑记录，单独提交判重改动。两版都保留原回执校验。关闭句柄解析且输出外置时仍可能漏计。复用版叠加的是存档补丁，尚未在包含 P9 合并提交 `6c59fab` 的主线上复核。固定模型和评估器的实验不能估算线上发生频率。

| 版本与用途 | 实测范围 | 证据 |
|---|---|---|
| `7691782` 原版复现 | Full、Delta 下分别比较直接操作与审批编辑，共 8 组 | [判重对照](experiments/single-tool/README.md#p14-判重对照) |
| `937aeed` 独立候选 | 两种保存方式各跑直接写、编辑写、重复读、编辑读，共 8 组 | [原始结果](experiments/single-tool/p14-gateway-937aeed.jsonl)中 `independent` |
| `937aeed` 复用 P9 候选 | 两种保存方式只跑编辑写、编辑读，共 4 组 | 同一文件中 `on-p9`。没有另跑两组直接操作 |

这 12 组使用 Linux、Python 3.12.16，实际读写文件，未叠加 #9317。字典结果、无审批和 SQLite 重开属于另行验证。重开连接没有模拟进程崩溃。

| 方案 | 生产代码增量 | 取舍 |
|---|---|---|
| 独立字段 | 6 文件，+70 / −14 | 可直接基于 main。与 #10013 按 937aeed 做文件级三方合并时，services、tool_result_meta、审批中间件及 serialization 均冲突 |
| 在 P9 编辑记录中加 operation | 4 文件，+31 / −12 | 复用调用匹配、输入过滤、公共输出过滤。只从完整批准参数计算摘要，展示详情省略时仍能判重。提交前需按 P9 最终结构复核 |

**验证中改变方案的反例。** 工具可返回 Command 包含字典，LangChain 转换时会把顶层附加字段并入 additional_kwargs。仅在审批层检查 ToolMessage 既漏掉字典，也无法清理关闭审批时工具自带的字段。两版都在结果进入时先清理，匹配审批后再写入。P9 版工具失败仍保留编辑说明，失败结果不产生操作键。无标记旧消息沿用原规则，未还原历史编辑。SQLite 重开后直接 B 与编辑到 B 的键相同，已有 B 时新增为零。

P9 的 [#10013](https://github.com/bytedance/deer-flow/pull/10013) 让模型和评估器看到审批改动。P14 单独研究 Goal 如何判断一次成功操作是否带来了新进展。以下实验沿用拆分前的 P9 编号。

- [漏计](#p9-编辑路径让-goal-提前停跑)：每轮提议写 A，实际依次写 A、B、C。新增操作数为 1、0、0，第四轮未启动。直接提议各目标时四轮都执行。
- [多计](#p9-重复读取被算作新进展)：依次提议读 A、B、C，审批后都读 A，结果相同却计了三次。直接重复读 A 只计一次。

**7691782 复测。** [八组 Gateway 对照](experiments/single-tool/README.md#p14-判重对照)在 Full 和 Delta 一致。写入组实际完成 A、B、C 后因连续两轮无进展停止自动续跑，Goal 仍 active。重复读组先创建 A，再读三次 A。直接读的新增数为 1、0、0，编辑组为 1、1、1，已等候第四次读取审批。此时停止观测，未批准第四次读取。固定模型与评估器排除了回答差异，不能估计线上频率。

**为什么交换顺序无效。** [审批](https://github.com/bytedance/deer-flow/blob/7691782931d70c034069436aabec411895463c84/backend/packages/harness/deerflow/approvals/middleware.py#L287-L303)将改后的参数交给下游，历史提议仍是 A。[回执](https://github.com/bytedance/deer-flow/blob/7691782931d70c034069436aabec411895463c84/backend/packages/harness/deerflow/agents/middlewares/tool_receipt_middleware.py#L62-L74)记录所在层看到的参数。[Goal](https://github.com/bytedance/deer-flow/blob/7691782931d70c034069436aabec411895463c84/backend/packages/harness/deerflow/runtime/goal_progress.py#L60-L109)用调用 ID 配对，再按工具名、参数摘要、输出摘要和字节数判重。定时任务从 09 点改到 10 点、后台查询从全部改为仅活跃，服务替身均收到新参数，每种工具的输出保持相同。

| 回执位置 | 编辑 A 到 B 时记录 | Goal 对普通结果的处理 |
|---|---|---|
| 审批外层 | A | 与原提议匹配，按 A 计 |
| 审批内层 | B | 与原提议不匹配，回退到 A 重新计算 |

两种顺序都得到「直接 A = 编辑到 B ≠ 直接 B」。

**只在最后替换参数摘要会漏掉哪些操作？** [复测](experiments/single-tool/README.md#p14-回执顺序与提前返回)发现 [回执组装](https://github.com/bytedance/deer-flow/blob/7691782931d70c034069436aabec411895463c84/backend/packages/harness/deerflow/agents/middlewares/tool_error_handling_middleware.py#L514-L533)后还有[审批插入](https://github.com/bytedance/deer-flow/blob/7691782931d70c034069436aabec411895463c84/backend/packages/harness/deerflow/agents/lead_agent/agent.py#L963-L967)。关闭 resolve_handles_in_args 时审批插在第 0 位。Gateway 同样写 B、D，开启时回执记提议 A、C，关闭时记批准 B、D。单独测试输出外置和截断，四组批准回执均在计算 args_key 前返回 None，四组提议回执都生成键。只改最后一步的方案需要先保证回执始终在审批外层，或提前处理批准回执。Edit 只覆盖 args，工具名不变。

**7691782 单字段原型（非默认配置的反例）。** [Gateway 复测](experiments/single-tool/README.md#p14-单字段与句柄)保持回执校验不变，编辑后附加归一化参数摘要。小输出两种顺序均为 1、1、1、1。默认开启解析时外置也一致。关闭解析且外置时为 1、0、0，编辑摘要仍在，但回执校验提前返回。仅叠加 [#9317](https://github.com/bytedance/deer-flow/pull/9317) 的审批插入改动后，四次操作键逐个等于默认外置组。该 PR 复核时仍开放。当时倾向独立推进单字段。后续候选比较见本节开头，合并前仍要复核顺序。勿将当前漏计固定为长期测试预期。

**句柄。** 将 A 的句柄编辑为 B 路径，与直接使用 B 路径得到相同键。直接传 B 的句柄却得到另一个键，三次实际都写 B。后两组均无编辑，表明既有判重区分句柄与路径。暂不统一别名，也不要求审批层解析后的参数摘要与原始句柄摘要相等。

**早期验收设想（尚未应用补丁时）。** [#10013](https://github.com/bytedance/deer-flow/pull/10013) 明确保留原判重，通知可省略字段。先从[旧 v4](experiments/single-tool/review-v4-dda5a2c.patch)分离与展示无关的参数摘要，在审批层关联原提议和批准参数，成功结果才计数。验证直接 A ≠ 编辑到 B = 直接 B，两组续跑与直接组一致。保持原始结果变化可计数、仅原生沙箱忽略界面 description、失败不计、旧消息兼容。额外验证回执缺失、错配与外置预览。实现前复核 [#9317](https://github.com/bytedance/deer-flow/pull/9317) 顺序约束。

**关联问题**：[旧写入误省略](#哪条写入会被误省略)也可能源于把原提议当作实际操作。它影响模型请求保留的写入正文，单独复核，不纳入判重修复的验收范围。
