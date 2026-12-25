# 读得回来，为什么一追问就丢？

> 完整的发现、修复、两轮 Review 与验证过程已整理为 [DeerFlow PR #9740 案例文章](../../case-studies/persisted-tool-results-lost-on-followup.md)。本页保留原始探索记录与实验入口。

**P11 · 已合并（2026-12-24 UTC） · 已提交 [Issue #9738](https://github.com/bytedance/deer-flow/issues/9738) 和 [PR #9740](https://github.com/bytedance/deer-flow/pull/9740)。** 以下讲原版行为。想先理解存档结构，读[快照、任务写入与查询](../../knowledge/persistence/checkpoint.md)。

## 1. 把崩溃往后挪一步

一开始追的是文件已写却没有回执。我们让 C 再往下跑，等工具结果也写入 SQLite，赶在下一份快照提交之前退出。重启后 GET 返回四条成功消息。照最初的判断，问题应该到此为止。

用户再问一句“刚才怎么样了”，模拟模型入口却读到四条中断消息。随后 GET 里原先的成功结果也消失了。关掉审批，只留一个写工具依旧复现。把退出点推迟到下一快照提交后，异常消失。于是查找范围从审批决定缩到了新输入怎样继承图状态。

## 2. 同一份历史有三种样子

下面用旧实验的逻辑编号表示消息顺序。S 为系统消息，H 为用户，AI 为一次返回四个调用的回复，H2 为追问。

| 位置 | 内容 |
|---|---|
| CP27 本体 | S、H、AI |
| 关联任务写入 | A、B、C、D 的成功结果 |
| GET 当前状态 | S、H、AI、四条真实结果 |
| 新输入路径 CP28 | S、H、AI，新问题在输入写入里 |
| CP29 | S、H、AI、H2 |
| 发往模型 | S、H、AI、四条临时占位、H2 |
| 回答之后 | S、H、AI、H2、新回答 |

此处 CP28 是普通新输入产生的快照。沿原图正常完成时，同一编号代表另一条路径的下一份快照。不能把两条路径拼成一条时间线。真实结果仍在旧写入里。[占位处理](history.md)只改模型请求。连续追问三次，均看到同样的问题。

## 3. 最小图推翻了最省事的修复

脱离 DeerFlow，把四个任务改为往列表追加字母，复制同一份故障数据库走三条路径。表里省略开头的 first，H2 代表 followup。

| 输入方式 | 四项都写入 | 只有 A、B、D 写入 | 缺少 C 时新执行 |
|---|---|---|---|
| 普通输入 | H2 | H2 | 无 |
| 先 invoke(None) 再追问 | A B C D H2 | A B C D H2 | C |
| Command(update=...) | H2 A B C D | H2 A B C D | C |

只测完整批次，第二种很像答案。少一条结果后，这个办法会把 C 跑起来。第三种还改变了顺序。最小图用列表追加验证调度，不把这个顺序直接推广到所有消息合并器。见[原始六行结果](minimal/graph.jsonl)和[独立脚本](minimal/minimal.py)。在干净的 Python 3.12 环境中进入 minimal，安装 requirements.txt 后执行 `python minimal.py`。实验会主动退出子进程。

## 4. 把恢复数据和继续工作分开

我们需要拿回已经知道的结果，同时不把普通追问变成继续执行指令。Worker 原本就为回滚读取了当前视图和关联写入。补丁只挑末批中两边都能核实的真实结果，按顺序放到 H2 前。不把真实 error 当成缺失，也不替未完成的 C 伪造成功。

[方案取舍与范围](decision.md) · [六组 Gateway 复现、修复前后日志和回归测试](experiments/README.md) · [返回原来的审批探索](../approval-recovery/README.md)

## 最终状态与证据

[PR #9740](https://github.com/bytedance/deer-flow/pull/9740) 已合并，合并提交 60b78525b50067bb487eea7f1b8be258e4980c8a。独立贡献基线 6472fc7，首版补丁 [6a6d0da](https://github.com/huwuhu6/deer-flow/commit/6a6d0da9c27d75dd954dfaf870acc0b1d3c19a2c)，后续 Review 与最终验证见 [案例文章](../../case-studies/persisted-tool-results-lost-on-followup.md)。原审批矩阵的版本和证据见 [来源专题](../approval-recovery/README.md#源码与证据定位)。本修复不解决审批阻塞或执行结果未知。
