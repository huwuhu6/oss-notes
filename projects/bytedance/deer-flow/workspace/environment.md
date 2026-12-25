# 复现实验环境

审批与追问实验用 Linux、Python 3.12 和独立环境。故障点由本地脚本控制，无需模型密钥。已确认存在私有仓库 huwuhu6/ai-lab。后续确实需要真实模型时，先核对该仓库当时的工作流和 Secrets 名称；过去使用 DASHSCOPE_API_KEY 由 Actions 注入。不要把密钥发到对话、写进归档或暴露给未审查的外部 PR。Fork 保留正式修复，研究仓库保存解释和证据。

[回到项目](../README.md)

## 共享缓存与独立环境

各会话使用自己的源码和 `backend/.venv`，只共享 uv 缓存。已有可用环境且锁文件未变时直接使用。新建环境或更新依赖前，确认检出版本、工作区、解释器及环境归属。不要为节省空间重建他人的环境。

从 oss-notes 根目录取得[同步脚本](uv-sync.sh)的绝对路径。令 `REPO` 指向本次可信的 DeerFlow 源码根目录，以下命令在同一个 shell 运行：

```bash
sync="$PWD/projects/bytedance/deer-flow/workspace/uv-sync.sh"
cd "$REPO/backend" || exit 1
bash "$sync" || exit 1
.venv/bin/python -m pytest tests/test_run_worker_delta_resume.py -q
```

最后一行是可选的恢复测试，按任务替换。脚本只为这次 `uv sync --locked` 选择缓存和链接方式，不改全局设置。后续用本地解释器，避免误用别的会话的激活环境。实验若指定了独立 requirements 或其他 Python 版本，遵循该组复现说明。

- 云端默认缓存为 `/workspace/scratch/oss-dev/cache/uv`。同卷且可写时优先 hardlink。缓存可重建，缺包时正常联网下载。只验证离线复用时用 `UV_OFFLINE=1 bash "$sync"`。没有共享卷、跨卷或存在显式配置时沿用 uv 自身设置；若平台拒绝硬链接，可用 `UV_LINK_MODE=copy bash "$sync"` 新建独立环境。
- 硬链接共享文件内容。不要在 site-packages 内编辑、打补丁或批量改权限。需要更改依赖文件时用全新副本、独立缓存和 copy 模式。未经审查的代码不使用共享缓存。不要删除共享缓存来清理单个任务，也不要链接到其他会话的 .venv。
- 查看容量用 `df -h /workspace` 和 `df -i /workspace`。同一条 `du -sk "$cache" "$venvA" "$venvB"` 会去掉重复硬链接，单独统计后求和会高估。源码、字节码、构建产物和不同依赖版本仍会增加占用。

### 已验证的范围

2026-12-25，DeerFlow [71fdc18](https://github.com/bytedance/deer-flow/commit/71fdc186f90a825f689a4752362e13bccaa1339d)，Linux ext4、CPython 3.12.16、uv 0.13.15。同一工作空间内两个独立检出，第二份离线安装 231 包。抽查 langchain_core 同一文件的设备和 inode 相同，pytest 启动器独立，deerflow 导入路径各自指向当前源码。第二份 .venv 单看约 950 MiB，按第一份、第二份顺序一起统计，第二份新增约 22 MiB，跑完恢复测试约 57 MiB，不含源码。删除临时副本的环境后，原环境离线同步及同一组 20 项测试仍通过。没有测试跨机器持久性。

这版 `uv pip check` 提示 lark-oapi 要求 websockets <16，而项目强制 16.0。两份环境一致，保持上游锁文件。飞书相关筛选测试 366 项通过，未验证真实服务连接。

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
