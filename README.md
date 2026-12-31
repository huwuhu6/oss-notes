# 开源项目研究笔记

这里记录我读开源项目时遇到的问题、做过的实验，以及哪些证据改变了我的判断。每个项目都有自己的阅读路线和研究看板。

## 选一个项目

| 项目 | 从源码读起 | 看一次完整调查 | 继续研究 |
|---|---|---|---|
| [DeerFlow](projects/bytedance/deer-flow/README.md) | [一次请求经过哪些模块？](projects/bytedance/deer-flow/knowledge/architecture/overview.md) | [工具已经成功，为什么追问时却显示失败？](projects/bytedance/deer-flow/case-studies/persisted-tool-results-lost-on-followup.md) | [研究看板](projects/bytedance/deer-flow/workspace/board.md) |

第一次读可以从项目名进入，按自己的疑问选路线。想复核结论，先从项目主页找到对应的实验记录，核对源码版本和复现步骤。

## 继续一项研究

从看板找到任务编号，查看当前进展、下一步和资料入口。换会话时，先查同编号的交接记录，再对照目标版本的源码。旧实验能说明当时发生了什么，当前行为需要重新核实。

## 加入新项目

在仓库根目录运行以下命令，将 `owner/repo` 替换为上游仓库名。维护脚本统一使用 Python 3.12。Windows PowerShell 可将下列命令中的 `python3.12` 换成 `.\scripts\python.ps1`，从 PATH 自动选取 3.12。

```bash
python3.12 scripts/init_project.py owner/repo
python3.12 scripts/check_projects.py
```

第一条命令在 `projects/<owner>/<repo>/` 创建笔记目录，遇到已有项目会停止。第二条检查所有项目的目录、文件、看板表头和入口链接，不修改文件。按[启动与检查](research-workflow.md#启动与检查)补充项目背景和阅读入口。

## 维护资料

- [协作入口](AGENTS.md)和[研究工作流](research-workflow.md)说明怎样认领任务、保存实验和交接。
- [写作工作流](writing/writing-workflow.md)说明怎样把研究记录整理成文章。写作时可参考[写作偏好](writing/writing.md)、[示例](writing/writing-examples.md)和[模板](templates/)。
- 推送前在仓库根目录运行 `python3.12 -X utf8 scripts/check.py`（Windows PowerShell 用 `.\scripts\python.ps1 scripts/check.py`），推送后确认对应提交的 [Notes checks](https://github.com/huwuhu6/oss-notes/actions/workflows/check.yml) 通过。详见[提交与检查](research-workflow.md#提交与检查)。
