# #9740 Review 验证｜结果识别与同任务状态

目的：用能独立失败的断言分别检查工具回执和回执之外的状态。这里的 P1、P2 是 GitHub 审查优先级，均属看板 P11。以下是本地历史结果，见[脱敏日志摘录](observations-20261224.txt)。

| 证据键 | 条件和观测 | 结果 |
|---|---|---|
| revred / revgreen | 首版 6a6d0da 与本地 P1 修复对比，Full / Delta × 部分 / 全部写入 | 4 组缺失 viewed_images → 4 组通过。另验证追加历史不重复、新输入覆盖 marker。 |
| imageprobe-red.log / imageprobe.log | [图片探针](probe_image.py)调用真实 view_image，补齐缺失工具回执后构造模型请求 | 4 组都返回 No images have been viewed. → 4 组均得到唯一且与 PNG 字节相符的图片 URL。状态不含 Base64。 |
| more-red / more-green | [联合探针](probe_more.py)并行展示 x、y 并选择 mcp_a。原有 old，部分完成组另有一个中断任务 | 4 组只剩 old → 4 组各有 old、x、y 一份。旧轮选择在下一节点可读，新轮过滤后只有 active_c 可见。 |
| p2red | 已含 P1 的本地版本，真实 ToolNode 返回 Command，参数为模式、partial、as_dict | 8 组中 2 组失败，均为 Full 字典。下一节点只见 batch 和 question。Delta 对应写入为 ToolMessage。 |
| p2focus | 最终 14e0a04 定向套件 | 1186 通过、87 跳过、1 条弃用告警。含 8 组组合和 1 组坏条目测试。未完成全量后端测试。 |

首版和最终提交之间没有单独推送 P1。日志保留 pytest 进度前缀，RAW 行来自本地临时打印。P1 的两种探针在最终代码上合计 8 组也通过，单独运行，不计入 1186。首版 [Gateway 对照](../gateway/README.md)使用 SQLite 与进程退出；本组使用 InMemorySaver、同步持久化和故障注入。部分完成时等已完成任务保存写入后令另一任务抛错，全部完成时令下一次 checkpoint 提交抛错。随后普通追问，检查下一节点、保存历史、工具次数。没有调用外部模型或真实 MCP 服务。

## 复现

Linux、CPython 3.12、LangGraph 1.2.14、langgraph-prebuilt 1.1.3、langchain-core 1.4.9、pytest 9.0.3。归档时从图片测试中提取相关用例，共享上游测试辅助函数，对脚本排版。以下为整理后的复现入口，本轮只校验存档。用独立环境，从本目录执行：

```bash
lab=$(mktemp -d)
probe=$PWD
git clone https://github.com/bytedance/deer-flow.git "$lab/repo"
git -C "$lab/repo" fetch origin refs/pull/9740/head
git -C "$lab/repo" checkout --detach 14e0a04c407983d906e820b9015127eeaccfe2df
cd "$lab/repo/backend"
uv sync --locked
source .venv/bin/activate
export PYTHONPATH="$PWD:$PWD/packages/harness:$PWD/packages/extension-api:$PWD/tests"
python -m pytest -c pyproject.toml "$probe/probe_image.py" "$probe/probe_more.py" -qs
python -m pytest tests/test_run_worker_delta_resume.py -k 'fresh_input or malformed_pending' -q
```

复看首版时，切换到 6a6d0da9c27d75dd954dfaf870acc0b1d3c19a2c，只运行外部两支探针。最终版的坏条目测试引用了首版没有的辅助函数。中间版本的两组失败只按 p2red 追溯。定向套件范围如下：

```bash
python -m pytest tests/test_run_worker*.py tests/test_checkpoint*.py tests/test_view_image*.py tests/test_dangling_tool*.py tests/test_present_file*.py tests/test_deferred*.py tests/test_thread_state_promoted.py tests/test_hitl_approval_api.py tests/test_harness_boundary.py -q --tb=short
```

[回到 P11](../../README.md) · [最终测试](https://github.com/bytedance/deer-flow/blob/60b78525b50067bb487eea7f1b8be258e4980c8a/backend/tests/test_run_worker_delta_resume.py)
