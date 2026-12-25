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
