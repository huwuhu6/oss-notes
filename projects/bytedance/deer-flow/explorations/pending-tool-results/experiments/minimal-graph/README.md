# 最小图：普通输入与恢复输入对照

独立 LangGraph + SQLite 实验，不使用 DeerFlow、API 或模型。Python 3.12，依赖版本见 [requirements.txt](requirements.txt)。

在隔离目录复制本实验文件，安装依赖后运行：

```bash
python -m pip install -r requirements.txt
python minimal.py > reproduction.jsonl
```

[脚本](minimal.py) 在三条或四条任务写入持久化后、下一份完整快照提交前主动退出子进程（77）。复制同一 SQLite 存档，分别测试普通输入、invoke(None) 后追问、Command(update=...)。两种写入完整度共六组。输出 stored、view、next、output 和 ran，最后一项记录恢复阶段实际执行的任务。

[历史结果](graph.jsonl)：普通输入不执行缺失 C，但不继承旧结果；另外两种输入在部分写入场景执行 C。完整批次与部分批次都需比较。列表追加 reducer 的顺序不能直接推广到所有消息 reducer。此实验不验证审批、真实模型或完整 Gateway 行为。

[专题与方案取舍](../../README.md)。
