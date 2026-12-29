# DeerFlow 研究看板

**选题或接手前先读[项目定位与设计边界](HANDOFF.md#项目定位与设计边界)。** DeerFlow 面向通用智能体。假如部署中只有发邮件和排日程的工具，你准备依赖的字段和行为还成立吗？

2026-12-28 · P1 已合并，原多工具矩阵仍限 64c63b1 和 6472fc7。#9740 的 Review 优先级 P1、P2 均归 P11。

[认领规则](../../../../research-workflow.md#任务认领) · 负责会话为 — 表示无人负责。仅推荐不认领，暂停不释放。

| 编号 | 问题 | 状态 | 负责会话 | 当前进展 | 下一步 | 资料入口 |
|---|---|---|---|---|---|---|
| P1 | 已写文件却报告未执行 | 已结束 | — | [#9821](https://github.com/bytedance/deer-flow/issues/9821) 已关闭，[PR #9822](https://github.com/bytedance/deer-flow/pull/9822) 已合并。恢复拒绝时保留执行结果未知的提示，覆盖委派摘要 | — | [修复与验证](../explorations/approval-recovery/README.md#p1-p2执行结果未知) |
| P2 | Reject 覆盖 Approve | 研究中 | 原会话保留 | 288f311 与 75d84ee 均按处理拒绝的 Run 展示结果。P1 留下授权标记，原授权类型仍无法区分 | 建议暂缓实现，先确认逐次审计需求或可见影响 | [上游依据](../explorations/approval-recovery/README.md#p2-上游设计依据) |
| P3–P5 | 残留暂停、双 409、拒绝解锁 | 待推进 | — | 新消息和批准均 409，全拒绝后可追问。UI 未测 | 浏览器刷新后验证按钮及提示 | [阻塞](../explorations/approval-recovery/README.md#p3-p6-p10审批阻塞) |
| P6 | 消费等待与图进度不同步 | 待推进 | `P6-bd1d4b387e40` | 6472fc7 上 admit 保留等待，consume 丢失等待。[#9834](https://github.com/bytedance/deer-flow/pull/9834) 仍开放，针对协调 Worker | 在 288f311 复跑普通线程，比较消费前后及写入前后的持久化证据 | [下一步](../explorations/approval-recovery/README.md#p6-最小对照) |
| P7 | 多工具审批部分完成后崩溃 | 待推进 | — | P1 候选下 8 组双工具对照通过，已保存的成功或拒绝结果均保持 | 若独立追查，补无补丁同基线对照 | [对照](../explorations/approval-recovery/experiments/approval-controls/README.md#p1-与-p7-双工具复测) |
| P8 | 会话授权跨异常恢复 | 待推进 | — | 48d4b7e 先撤销再拒绝保留 revoked。75d84ee 未撤销时重启仍列出授权，拒绝后消失 | 若独立推进，验证未拒绝时同参及变参的实际调用 | [同参对照](../explorations/approval-recovery/experiments/single-tool/README.md#p2-授权类型与-run-归属) |
| P9 | 审批编辑对模型与 Goal Evaluator 的可见性 | 等待复审 | `P9-6f37f9ed1b1a` | [Issue #10012](https://github.com/bytedance/deer-flow/issues/10012) · [PR #10013](https://github.com/bytedance/deer-flow/pull/10013)，17c49c5 修复脱敏后的远程响应链复用，已合入上游主线变更 | 已[回复审查](https://github.com/bytedance/deer-flow/pull/10013#discussion_r5083380175)，跟进 CI 与复审 | [复现与修复](../explorations/approval-recovery/README.md#p9-脱敏后的响应链) |
| P10 | 审批提前可见 | 研究中 | `P10-acfec66f84c9` | a908bea 重启后网页两次批准均 409，刷新仍提示重试，全拒绝后卡片消失 | 验证服务端能否区分收尾中、可批准与只能拒绝，复用前端刷新顺序保护 | [网页证据与边界](../explorations/approval-recovery/README.md#p10-审批就绪) |
| P11 | 普通追问丢失已持久化结果 | 已结束 | — | 修复合并 [#9740](https://github.com/bytedance/deer-flow/pull/9740)，含回执及同任务状态，2026-12-25 北京时间 | — | [独立专题](../explorations/pending-tool-results/README.md) |
| P12 | 审批信息的脱敏边界 | 待探索 | — | 从 P9 拆出，尚未确认上游缺陷 | 区分现有模型请求、评估输入和配置切换后的历史重放 | [待验证范围](../explorations/approval-recovery/README.md#p12-审批信息的脱敏边界) |
| P13 | 审批变更在摘要中的保留 | 待探索 | — | 从 P9 拆出，Full 和 Delta 均复现不同批准值产生相同摘要输入 | 检查摘要输入与压缩后历史，结合 P12 明确可见范围 | [对照](../explorations/approval-recovery/README.md#p13-审批变更在摘要中的保留) |
| P14 | 审批编辑后的 Goal 进度判重 | 研究中 | P14-6968a17226aa | 937aeed 独立版及复用 P9 版通过 12 组 Gateway，覆盖字典结果、无审批和 SQLite 重开 | 优先按 #10013 最终结构整理独立判重提交，复核 #9317 及非默认配置。如 P9 停滞可改用独立版 | [接手与复现](../explorations/approval-recovery/README.md#p14-审批编辑后的-goal-进度判重) |
| P15 | Command 字典结果漏记状态、回执与工具进度 | 待推进 | P15-ba6a373a82b0 | 3c0763f 复用现有入口，主子链验证，354 项通过，叠加存档 P9、P14 后 908 项通过 | 独立 PR 候选，保留提前返回和历史恢复边界，补正式回归测试 | [路径与原型](../explorations/command-messages/README.md#结果入口的覆盖范围) |
| T1 | 截断自动恢复 | 待推进 | — | 直连百炼单题 3 次无正文，策略未定 | 确认无人值守需求与成本约束，再扩充真实样本 | [截断](../explorations/output-truncation/README.md) |
| T2 | 响应 ID 续接（源自 T1） | 研究中 | `T2-e2326f53e0cf` | 288f311 主链模拟 6 例续接截断 ID，候选 88 项通过。#9312 关闭未合并 | 先核实 #9312 关闭原因及原作者后续，再决定是否补充复现。真实服务端未测 | [主链实验](../explorations/response-history/README.md#主链复测) |
| T3 | 等待前排队消息的恢复 | 已结束 | — | 288f311 普通 Web 三组对照证伪消息丢失。批准、拒绝后均保留原文供手动重试，符合 API 约定 | 上游明确要求自动续发时重开 | [排队对照](../explorations/approval-recovery/README.md#t3-审批前排队) |
| T4 | 并发审批 | 已结束 | — | 6472fc7 单进程同一登录态 8 组并发答复均一方成功、一方 409，未重复写入 | 多进程共享数据库出现重复执行证据时重开 | [并发审批](../explorations/approval-recovery/README.md#t4-并发审批) |

## 任务关联

- **P15** 与 P9、P14 共用工具结果入口。无审批即可复现，P11 的历史恢复另走读取路径。

- **P14 可与 P9 并行**。复现和判重规则研究无需等待 #10013 或 [#9317](https://github.com/bytedance/deer-flow/pull/9317) 合并。独立版与 P9 有 4 个文件冲突。复用版可并行验证，直接面向 main 提交增量需先有 P9 对应结构。#9317 影响关闭句柄解析且输出外置时的计数。旧写入省略与 P14 共用反例，单独评估。
- **P12 与 P13** 可并行调查脱敏范围和摘要输入。P13 若要保留审批信息，先核对 P9 提供的字段及 P12 允许展示的范围。

- **P9 与 P1、P2 相关**。恢复拒绝的文案见已合并的 P1，审批历史见 P2。P9 的正常成功对照可独立推进。

- **P2 对 P1 是软依赖。** 审批历史的需求调查和对照实验可独立进行。实现前以 c43665e 为起点核对历史授权标记和写入路径。
- **P10 可独立处理就绪与提示**。P3–P5 共用重启证据，T4 相关的换批反例已由上游测试覆盖。恢复批准与 P6 有软依赖，若改等待记录需先对齐消费边界。P1、P2 不阻塞交互验证。
- **P6 与 P3–P5、P10** 共用[审批矩阵](../explorations/approval-recovery/README.md#实验索引)。从双 409 查起，先用 live 区分暂时竞争，再比较 early 与 consume。P6 的最小对照是 pause / admit / consume。
- **P6 可与 P2 并行验证**。恢复方案需考虑执行结果和授权证据。任何允许重新批准的方案都要过 before / after 对照。只凭等待消失就重试，可能重复已生效的写入。P7 已为 P1 提供部分执行崩溃对照。
- **P11 从审批矩阵独立拆出**。natural / writes 暴露追问丢结果，single 关闭审批仍复现。[修复](../explorations/pending-tool-results/README.md#最终补丁与验证)只处理普通追问。遇到审批阻塞回 P6，遇到文件已写却称未执行回 P1。
- **T1 派生 T2**。T1 查当前截断批次是否执行，T2 查下一请求是否继续引用旧响应。两者与进程崩溃的注入点不同。T3 关注排队消息归属，T4 关注并发消费，均不能从 P6 的串行请求推断。

[项目交接](HANDOFF.md) · [实验环境](environment.md)
