# 仓库入口

- **项目入口**。按上游 `owner/repo` 定位 `projects/<owner>/<repo>/`。新项目按[启动与检查](research-workflow.md#启动与检查)初始化。已有项目先读本项目 `workspace/PROJECT.md` 和 `workspace/board.md`，不要套用其他项目的结论。
- **手动写作**：仅当用户明确要求撰写或修订对应内容时才改 `knowledge/` 和 `case-studies/`，包括其中的 README、链接和目录结构。先读 [写作工作流](writing/writing-workflow.md)，遵循 [写作偏好](writing/writing.md)，按需读 [写作示例](writing/writing-examples.md)。
- **自动维护**：研究记录按[任务小节写法](research-workflow.md#按任务写研究记录)整理，[按进展更新](research-workflow.md#按进展维护)相关实验、专题、看板、交接、上述两个目录外的 README 和 glossary。按阶段集中同步，不等用户提醒。普通问答无需写库。
- **设计与审查**：定方案前先扫项目的检查方法表（[DeerFlow](projects/bytedance/deer-flow/workspace/review-lessons.md#检查方法)），用相关条目设计测试。提交前独立自审，再对照查漏。见[审查与复盘](research-workflow.md#审查与复盘)。
- 从项目 `workspace/board.md` 按问题、PR 或本会话上下文定位任务，接手时先查同编号的 `workspace/handoffs/<编号>.md`（如有），再读对应专题小节和 `PROJECT.md` 中适用的共同约束。方向不明时按[重新选题](research-workflow.md#重新选题)比较候选，不能用其他会话的最后一次提交推定用户意图。
- **长期认领**：只问进度或推荐时不占任务。获准开工后先同步，按[任务认领](research-workflow.md#任务认领)核对远端归属。自主选题遇到占用就换候选，指定任务不擅自换题。暂停和等待复审都保留归属，交接后原会话停止。
- DeerFlow 后端需要装依赖时，先看[共享缓存与独立环境](projects/bytedance/deer-flow/workspace/environment.md#共享缓存与独立环境)。可信检出优先用项目的 uv 同步脚本。仅阅读或选题时跳过安装。
- 首次用 `git clone https://github.com/huwuhu6/oss-notes.git`。已有副本先确认远端、分支和工作区，干净的跟踪分支用 `git pull --ff-only`。保留他人改动。遇到 TLS、认证、无终端或只能读不能推，按[同步与回退](research-workflow.md#同步与回退)处理。
- 在授权范围内审阅 diff，维护脚本统一用 Python 3.12。推送前在 Windows PowerShell 运行 `.\scripts\python.ps1 scripts/check.py`，其他环境运行 `python3.12 -X utf8 scripts/check.py`，推送后核对远端内容和该提交的 Notes checks 结果。按[提交与检查](research-workflow.md#提交与检查)处理失败或环境限制，不强制覆盖远端。
- 按需加载，不整库读取。查原理跳到具体小节，日志按实验键取用。读取源码优先固定提交，旧版本行为和 PR 状态须重新核对才能作当前判断。
- 对外发帖、提交或修改其他仓库按用户授权执行。只归档审查过的脚本和脱敏证据，不写入凭据、原始会话或数据库。
