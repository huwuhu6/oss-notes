# 复现实验环境

审批与追问实验用 Linux、Python 3.12 和独立环境。故障点由本地脚本控制，无需模型密钥。已确认存在私有仓库 huwuhu6/ai-lab。后续确实需要真实模型时，先核对该仓库当时的工作流和 Secrets 名称；过去使用 DASHSCOPE_API_KEY 由 Actions 注入。不要把密钥发到对话、写进归档或暴露给未审查的外部 PR。Fork 保留正式修复，研究仓库保存解释和证据。

[回到项目](../README.md)

## 本地实验位置

仓库获取与推送见[同步与回退](../../../../research-workflow.md#同步与回退)。以 P6 为例，脚本继续维护在[已有矩阵目录](../explorations/approval-recovery/experiments/crash-matrix/README.md)，不要为每轮复测新建专题。下面从 oss-notes 根目录开始，只准备运行副本：

```bash
group=projects/bytedance/deer-flow/explorations/approval-recovery/experiments/crash-matrix
work=$(mktemp -d)
cp -R "$group" "$work/matrix"
cd "$work/matrix"
```

按[三组最小对照](../explorations/approval-recovery/README.md#p6-最小对照)准备独立上游版本和环境。新基线先记完整 SHA，结果可命名为 `p6-<短SHA>-pause-admit-consume.jsonl`。只把审查后的结果带回原实验组，记录与以前的差别。脚本如有修改，在仓库中修改后重新复制，确保运行版与归档版一致。

## 选哪一层实验

| 问题 | 最小环境 | 观察什么 |
|---|---|---|
| 长度耗尽能否完全没有正文 | [真实供应商](../explorations/output-truncation/experiments/README.md) | 推理、正文、终止原因和消耗 |
| 后续请求是否继续引用响应 ID | [MockTransport](../explorations/response-history/experiments/README.md) | 第二次 HTTP 请求体 |
| 新输入是否继承增量 | [最小图](../explorations/pending-tool-results/experiments/minimal-graph/README.md) | 同一存档复制后换三种输入 |
| 回执和附带状态是否同时恢复 | [真实 ToolNode 与定向工具探针](../explorations/pending-tool-results/experiments/review/README.md) | 下一节点、历史、图片载荷和跨轮过滤 |
| 会话是否还能继续 | [Gateway 与 SQLite](../explorations/approval-recovery/experiments/crash-matrix/README.md) | HTTP、Run 终态、写入和实际文件 |

真实模型用于确认供应商可能怎样响应。要在指定时刻杀死进程，确定性模型更容易重复。成本和凭据只在第一类出现。真实实验由人手动触发，先核对模型、请求次数、输出上限和重试。预算停用可能有延迟。只在受控步骤注入密钥，禁止向实验归档复制环境、完整请求头、会话凭据或未脱敏日志。

复现脚本会下载依赖、创建临时目录或强制退出子进程。复制到隔离目录运行，避免覆盖归档的 candidate.txt 等原始输出。

## 实验归档

更新复现说明和专题证据入口，按[研究维护工作流](../../../../research-workflow.md)更新校验清单、提交并核对远端。私有实验仓库只转移脱敏证据，不复制凭据或原始会话。
