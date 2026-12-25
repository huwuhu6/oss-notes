# DeerFlow 审批后崩溃复现

Linux，Python 3.12，DeerFlow 64c63b17dd4e060f3cb8dbc69d5476f9439329d1。请使用该版本的独立源码目录。依赖清单来自实验虚拟环境。无需模型密钥。

在解压目录执行

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
bash run.sh /path/to/deer-flow
```

使用上游 test_hitl_approval_api 的模型替身、真实 Gateway TestClient、本地文件工具与 SQLite。首次模型请求只产生一个追加写调用。批准后在真实写入前退出 71，或在写入并 fsync 后、结果返回框架前退出 72。第二个进程复用同一临时目录，直接拒绝旧审批，再提交新消息。恢复后的模型替身不发起工具调用。delta 模式在首次创建配置时设置，重启沿用同一配置。

results.txt 为实测摘要。脚本成功表示复现当前行为。写前对照无文件，写后两组文件都等于 ok，但三组同一调用的工具消息均声称未执行。修复后应调整脚本中的消息断言。脚本退出时清理临时数据库、测试会话与原始日志。仅测试进程崩溃，不模拟整机断电，也不推断真实模型会如何重试。
