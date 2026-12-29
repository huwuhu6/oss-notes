# 审批对照｜正常恢复、取消与直接恢复图

这组历史对照解释了为什么后来改用 Gateway 故障矩阵。实验关联当时的 [64c63b1](https://github.com/bytedance/deer-flow/tree/64c63b17dd4e060f3cb8dbc69d5476f9439329d1) 源码快照，调用计数文件自身没有版本戳。Linux、Python 3.12、模拟模型，依赖复用[矩阵版本](../crash-matrix/requirements.txt)。

| 入口 | 记录 | 能判断什么 |
|---|---|---|
| [hitlcheck.py](hitlcheck.py) | [mixed1](mixed1-calls.txt) | 前十行来自暂停前的普通任务。只审批 C 时 A/B/D 各一次；审批 B/C 时 A/D 各一次。恢复时 B 总获批准，C 依场景批准或拒绝。BC-reject 只新增 B。未注入部分审批执行后崩溃，不能关闭 P7。 |
| [test_wait_cancel.py](test_wait_cancel.py) | [pytest 摘录](cancel-20261223.txt) | 正常 waiting_for_input 时 cancel 返回 409，审批 ID 仍可用于 reject，后者受理。混跑时第二种模式启动失败，单独运行 Delta 才通过。此处没有消费等待后的崩溃。 |
| [graphprobe.py](graphprobe.py) | [direct1](direct1-calls.txt) | C 的追加记录出现两次，A/B/D 各一次。直接图脚本在 C 追加并 fsync 后可退出 72。原始计数没有逐次启动参数，不能认定哪次恢复造成第二次进入，更不能归因于 Gateway 普通追问。 |

调用文件每行由“待审批集合-给 C 的决定”和实际进入的工具字母拼接而成。顺序受并发调度影响。这里的写入是探针自己的调用标记，和[矩阵](../crash-matrix/README.md)中真实文件的两个字节分开看。

## 复现入口

以下为按脚本整理的对照命令，未保留原终端命令。仅使用独立临时目录。令 REPO 指向上述提交，先在隔离环境安装依赖。从本目录执行：

```bash
lab=$(mktemp -d)
mkdir "$lab/mixed" "$lab/direct"
b="$REPO/backend"
export PYTHONPATH="$b:$b/packages/harness:$b/packages/extension-api:$b/tests"
python hitlcheck.py "$lab/mixed" start
python hitlcheck.py "$lab/mixed" resume
cat "$lab/mixed/calls"
python -m pytest -c "$b/pyproject.toml" test_wait_cancel.py -q -k full
python -m pytest -c "$b/pyproject.toml" test_wait_cancel.py -q -k delta
python graphprobe.py "$lab/direct" start
python graphprobe.py "$lab/direct" crash || test "$?" = 72
cat "$lab/direct/calls"
```

最后一组只建立故障现场。若已另行决定验证恢复策略，应从同一故障现场复制独立目录。脚本的 restart 分支传入 None，resume 分支重新提交决定。不能把二者或重复调用混入同一次计数。不要上传数据库。

## P1 与 P7 双工具复测

2026-12-26 · [53d6666](https://github.com/bytedance/deer-flow/tree/53d66663edba77954d1c006e9d9a656911928335) 加[第二版候选](../single-tool/candidate-53d6666.patch)。与旧矩阵分开读。[脚本](mixed.py)使用真实 Gateway、SQLite、两个追加文件和上游模拟模型。每个场景从新数据库开始。模型输入里的 OK 有时包在 deerflow_tool_meta 中，脚本同时检查状态和内容。

在仓库外复制 experiments 下的两个目录，使用[独立环境](../../../../workspace/environment.md)。DF 为干净的上游检出绝对路径。从复制的 approval-controls 目录执行，补丁只应用一次。与 50aa5d2 的后端锁文件相同，实测依赖同[单工具复测](../single-tool/README.md#p1-与-p2复测-50aa5d2)。

```bash
set -eu
test "$(git -C "$DF" rev-parse HEAD)" = 53d66663edba77954d1c006e9d9a656911928335
test -z "$(git -C "$DF" status --porcelain)"
git -C "$DF" apply "$PWD/../single-tool/candidate-53d6666.patch"
py="$DF/backend/.venv/bin/python"
"$py" mixed.py "$DF"
"$py" ../single-tool/p1.py "$DF" unknown
(cd "$DF/backend" && PYTHONPATH="$DF/backend/packages/harness:$DF/backend/packages/extension-api:$DF/backend:$DF/backend/tests" "$py" -m pytest -q tests/test_tool_approval.py tests/test_hitl_approval_api.py)
```

[逐组结果](mixed-53d6666.jsonl)中的 1、2 对应 A、B。approved 是重点观察的工具编号，both 同时批准两项。每组先分别单交一项，再交换两项的 request_id，均断言 422、原暂停不变且无新 Run。最后按 B、A 顺序完整提交。pending 取自线程接口，model 按工具编号排序。write 在文件写入并 fsync 后记录。所有生效文件都断言内容恰好为 ok，未批准的文件不存在。

| 场景 | 注入点 | 恢复时待决 | 最终模型输入 A / B |
|---|---|---|---|
| normal | 批 A 拒 B，正常完成 | 无需恢复 | 成功 / 本次未执行 |
| settled | 等 B 的拒绝消息写入 Writes，再让 A 写完后退出 72 | A | 未知 / 本次未执行 |
| crash | 延迟 A 的拒绝记录，B 写完退出 72，恢复全拒绝，B 拒绝决定保存后再次退出 73 | 首次恢复 A、B，第二次以实际 pending 为准 | 本次未执行 / 未知 |
| both | 都批准，等 A 的成功消息写入 Writes，再让 B 写完退出 72 | B | 成功 / 未知 |

通过 AsyncSqliteSaver.aput_writes 返回后的信号控制顺序。恢复只拒绝仍在等待的项目。仅覆盖上述时序，不推断任意并发下的执行次数。撤销授权用图快照测试，未通过浏览器或真实外部服务验证。

## T4 并发审批

[脚本](test_t4.py) · [逐组结果](t4-6472fc7.jsonl) · [源码](https://github.com/huwuhu6/deer-flow/tree/6472fc7ce1ae18e720fa5574d8a477570821ec69/backend)

Windows，Python 3.12.1，按 backend/uv.lock 安装，LangGraph 1.2.14。复用 tests/test_hitl_approval_api.py 的模拟模型和临时 SQLite 数据库。复制脚本到仓库外，进入独立检出的 backend。PowerShell 中将 $probe 指向复制后的脚本，分进程运行两种模式。同进程从 full 切到 delta 时应用要求重启，该次启动失败未计入结果。

~~~powershell
$env:PYTHONPATH = "$PWD\tests"
foreach ($mode in 'full','delta') {
    .\.venv\Scripts\python.exe -m pytest $probe -q -s --tb=short -k $mode
}
~~~

两个线程共用同一登录态和 TestClient。两次真实校验都返回同一审批编号后才放行。choices0 至 choices3 依次为批准/批准、批准/拒绝、拒绝/批准、拒绝/拒绝。http 按提交者排列，不能据此判断谁先到。只保留输出中 T4DATA 后的 JSON。

每组预期一个 200 和一个 409。检查被接受的运行结果、最终会话状态、工具消息和 LocalSandbox.write_file 的实际调用次数。写入相同内容两次也能计数。未模拟不同进程、崩溃或不同账号。

8 组均通过。3 组批准生效，各调用一次写入并返回 OK。5 组拒绝生效，均未写入且返回拒绝理由。每组只有一条工具结果，最终均为 idle。
