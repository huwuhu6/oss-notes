# 开源项目研究笔记

从读源码时卡住的一个问题开始，沿着数据找到答案。每项研究都可以停在一个有证据的结论、一个反例，或者一个待验证的猜想。

| 项目 | 理解系统 | 回顾探索 | 接着做 |
|---|---|---|---|
| [DeerFlow](projects/bytedance/deer-flow/README.md) | [从一次请求开始](projects/bytedance/deer-flow/knowledge/architecture/overview.md) | [研究看板](projects/bytedance/deer-flow/workspace/board.md) | [项目背景](projects/bytedance/deer-flow/workspace/PROJECT.md) |

按[启动与检查](research-workflow.md#启动与检查)建立新项目。研究目录放在 `projects/<owner>/<repo>/`。先写一条有内容的阅读路径，等遇到独立主题再拆页。正式代码保留在 Fork，需密钥的实验放在私有实验仓库。

[写作工作流](writing/writing-workflow.md) · [写作偏好](writing/writing.md) · [写作示例](writing/writing-examples.md) · [案例文章模板](templates/case.md) · [决策模板](templates/adr.md) · [研究维护工作流](research-workflow.md) · [协作规则](AGENTS.md)

在仓库根目录运行 `sha256sum -c SHA256SUMS` 校验实验文件。
