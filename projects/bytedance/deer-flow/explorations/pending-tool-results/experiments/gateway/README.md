# P11 · 真实工具结果在普通追问时消失

[Issue #9738](https://github.com/bytedance/deer-flow/issues/9738) · [PR #9740](https://github.com/bytedance/deer-flow/pull/9740) · [提交 6a6d0da](https://github.com/huwuhu6/deer-flow/commit/6a6d0da9c27d75dd954dfaf870acc0b1d3c19a2c)

验证版本为 6472fc7ce1ae18e720fa5574d8a477570821ec69，修复分支为 huwuhu6/deer-flow 的 fix/preserve-pending-tool-results。对照日志 [before.txt](before.txt) 和 [after.txt](after.txt) 分别来自此基线和应用同一补丁的基线。这两份日志均早于 Review。PR 后续修订并合并，最终验证单列在 [Review 实验](../review/README.md)。

## 重跑

以下命令从本目录开始，在 Linux、Python 3.12、全新临时目录中执行。依赖安装和获取源码需要网络。无需模型密钥。只想核对存档时，执行第一行即可。

```bash
python3 check.py before.txt after.txt
lab=$(mktemp -d)
git clone https://github.com/huwuhu6/deer-flow.git "$lab/repo"
git -C "$lab/repo" checkout --detach 6472fc7ce1ae18e720fa5574d8a477570821ec69
python3.12 -m venv "$lab/venv"
source "$lab/venv/bin/activate"
python -m pip install -r requirements.txt
bash run.sh "$lab/repo" > "$lab/before.txt"
git -C "$lab/repo" checkout --detach 6a6d0da9c27d75dd954dfaf870acc0b1d3c19a2c
bash run.sh "$lab/repo" > "$lab/after.txt"
python check.py "$lab/before.txt" "$lab/after.txt"
```

若 Fork 分支已删，优先从上游拉取 refs/pull/9740/head 并核对历史提交。run.sh 在独立子进程内故障注入，只有进程按协议退出才算执行完成。check.py 检查业务结果，运行时不要开启 Python 优化选项。每组取最后三次带工具的模型输入，避免把对照组崩溃前的调用算成追问。

| SQLite 两种模式各做一次 | 修复前 | 修复后 |
|---|---|---|
| partial，只有 A/B/D 完成 | 四个占位错误 | 仅 C 占位，文件 0 字节 |
| complete，四个结果已写，下一快照未提交 | 四个占位错误 | 四个成功，文件 2 字节 |
| advance，新快照已提交 | 四个成功 | 四个成功，文件 2 字节 |

每组追问三次。未见工具重复进入。禁用了人工审批，日志中 call_hitl_1 是测试工具 C 的固定 ID。脚本使用真实 Gateway TestClient 和本地工具，模型只按脚本返回下一步。它验证模型收到的输入，不能证明真实模型下一次会不会主动重试。

首版回归用例在 backend/tests/test_run_worker_delta_resume.py，搜索 test_fresh_input_preserves_completed_tool_writes_without_restarting_tools。两种模式 × 部分/全部写入。补丁版 624 项相关测试通过，Ruff 通过。完整后端测试未完成，另有 4 个代理证书信任测试在原版和修复版均失败。PR 里有正式说明。更早基于 24c0139 的打包版本仅作历史备份。
