# DeerFlow 工具执行与进程崩溃实验

实验版本为 bytedance/deer-flow 的 64c63b17dd4e060f3cb8dbc69d5476f9439329d1。Linux、Python 3.12、LangGraph 1.2.14、LangChain 1.3.14。使用仓库自带的 Gateway TestClient 和模拟模型，真实运行 SQLite、LangGraph、工具、审批和 HTTP 路由。未测试浏览器、PostgreSQL 或真实模型推理。不需要密钥。

## 如何阅读

matrix.csv 汇总 15 个场景在 Full 和 Delta 下的 30 组观测。As 表示 A 返回 success，Ce 表示 C 返回 error。results.json 包含按时间排列的接口、数据库摘要，以及模型入口截取的工具状态与错误消息。每组保留一次有效结果。初期修改工具函数导致校验拒绝的试跑已排除。后续改在 LocalSandbox.write_file 注入退出，保持被审批工具函数本身不变。

四工具场景中 A/B/D 读目录，C 追加写入两个字节 ok。starts 统计 A/B/D 工具入口和 C 的底层文件写入函数入口，进入函数不等于写完。bytes 为实际文件长度。head=pause 表示仍位于原工具步骤，single 中也用此标签，但没有审批。writes 仅列出 C 任务的相关通道，single 只取当前步骤的消息写入。HTTP 200 仅表示受理，terminal 才是本次运行结束状态。action 记录已返回的 HTTP 响应，进程在响应之前退出时没有对应行。测试在重启后若发现待审批，按新消息、批准、若批准失败则拒绝、再发新消息的顺序操作。若没有待审批则直接发新消息。恢复阶段的模型只读，不再生成工具。

## 复现

使用独立的源码目录和空虚拟环境。在本目录的独立副本执行，最后一个命令为全量实验。

```bash
git clone https://github.com/bytedance/deer-flow.git upstream
git -C upstream checkout --detach 64c63b17dd4e060f3cb8dbc69d5476f9439329d1
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python run.py upstream single natural advance --storage both > focused.jsonl
python run.py upstream --storage both > all.jsonl
```

run.py 使用临时目录，子进程通过 os._exit(77) 模拟突然退出，独立进程打开同一数据库并重新请求。输出为每个场景一行 JSON，退出码 0 表示实验流程结束，需检查里面的业务结果。仅在测试环境运行。安装依赖和部分可选资源加载可能需要网络。脚本有 120 秒单进程超时，资源有限时用 --jobs 1。

## 故障点

| 场景 | 设置 |
|---|---|
| normal / reject | 正常批准或拒绝 |
| live | 暂缓 R1 写入等待状态，立即批准，解除暂缓，等待状态落地后重试，无崩溃 |
| early | 同上，读到审批后、收到用户决定前退出 |
| pause | R1 已经在等待，用户还没批准 |
| admit | R2 已建立，尚未消费 R1 |
| consume | R1 已消费，R2 尚未挂接 Worker |
| worker | R2 已运行，即将进入 C 的审批决定逻辑 |
| before | 已记录 approve，进入文件写入函数但尚未写入 |
| after | 文件 fsync 后，写入函数返回前 |
| natural | 保存 C 的任务写入后立即退出，不推迟下一份快照。异步提交时可能与新快照竞速，需核对 head |
| writes | 同上，额外延迟下一份快照，固定 P11 窗口 |
| advance | 新快照首次写完即退出 |
| next | 模型第二次接收到工具结果后退出 |
| single | 关闭人工审批，仅保留 C。让先前快照落盘，延迟下一份快照，在 C 消息写入提交后退出 |

## 关键对照

- live 首次批准遇到 active run 409，稍后可批准。early 崩溃恢复后，即使用户从未决定，也只能通过拒绝清掉残留审批。行为由人为放大的窗口触发，未测自然发生率。
- before 和 after 恢复前都只有旧中断，审批表为 approve。恢复时拒绝都会覆盖成 reject，模型收到未执行。after 中实际已写入。
- natural / writes 在原任务的结果写入已存在、下一快照未落地时重启。GET 可看到四个成功结果，普通新输入后模型看到四个错误。advance 保留了四个成功结果。single 表明此问题独立于审批。旧 writes 仍在，丢失的是后续上下文中的结果。

## 进一步定位

检查 LangGraph 的 pregel/_loop.py 中 _first 对普通新输入与恢复输入的不同处理，以及 DeerFlow 的 DanglingToolCallMiddleware。前者是调查入口，后者为缺少返回值的调用生成占位消息。不能仅靠更改占位消息修复历史缺失。此处是原始实验记录。后续结果丢失问题已提交 [PR #9740](https://github.com/bytedance/deer-flow/pull/9740)。

## 两次基线的覆盖范围

[6472fc7 的复测](recheck-6472fc7.jsonl)仅含 pause、admit、consume、before、after、live，各有 full / delta。执行 `python3 verify.py recheck-6472fc7.jsonl` 按场景键逐项比较 [64c63b1 的记录](results.json)，12 条完整轨迹一致。其余 9 个场景只在首轮 30 组中记录。不要把两个版本加成 42 个不同场景。

复测时若只取 P6 三组，用 `python run.py upstream pause admit consume --storage both --jobs 2 > p6.jsonl`。verify.py 要求这六条键齐全，另有键也会比较。匹配表示复现旧行为。若要判断审批后的动作是否生效，继续读 terminal、finalDB、file_bytes 和工具进入次数。

原表 single、natural、writes、advance 的追问异常与反例，后续见[关闭审批后的独立验证](../../../pending-tool-results/experiments/gateway/README.md)。审批故障的历史结论不随 #9740 合并而改变。

## P10 就绪窗口

[a908bea](https://github.com/bytedance/deer-flow/commit/a908bea1cd9c126c7261d0fcff34d3fa4cbfc1bb)，Linux、Python 3.12.16、后端 uv.lock，LangGraph 1.2.14、LangChain 1.3.14。按[环境说明](../../../../workspace/environment.md)同步依赖。将 run.py、probe.py、[readiness.py](readiness.py) 复制到空目录运行，DF 指向独立检出的绝对路径。最后一组只在临时副本改写 probe.py。

```bash
py="$DF/backend/.venv/bin/python"
"$py" run.py "$DF" live early --storage both --jobs 2 > plain.jsonl
"$py" readiness.py
"$py" run.py "$DF" live early --storage full --jobs 2 > stream.jsonl
```

[普通接口](p10-a908bea.jsonl)四条与 results.json 同名键逐项相等。[流式对照](p10-stream-a908bea.jsonl)在预期冲突的批准前额外查 Run 列表，向 /runs/stream 提交一次批准，断言 409 并重读同一个 request_id。后续操作仍用 /runs，early 多一条失败 Run。收集时打开了子进程 stderr 用于诊断。live 是人为延迟场景名，与子代理 live 审批无关。未测浏览器、流式成功响应或自然触发频率。见[判断](../../README.md#p10-审批就绪)。

### P10 浏览器复核

复用 a908bea 的 Full / early。将本组原版 probe.py、[bridge.py](bridge.py)、[web.mjs](web.mjs) 复制到临时目录 web，与独立上游检出 df 同级。后端环境同上。Linux、Node 24.24.0、pnpm 11.25.0、Playwright 1.62.1。先在 df/frontend 启动开发服务器，再在同一网络环境的 web 目录执行第二组命令。

```bash
pnpm install --frozen-lockfile --ignore-scripts
SKIP_ENV_VALIDATION=1 DEER_FLOW_AUTH_DISABLED=1 NEXT_PUBLIC_EXTENSION_REGISTRY_URL=https://extension-registry.e2e.invalid/catalog.json node_modules/.bin/next dev -H 127.0.0.1 -p 3180
```

```bash
npm install --ignore-scripts --no-audit --no-fund @sparticuz/chromium@158.0.1
node web.mjs > observed.txt
```

Chromium 打开普通聊天页。进程在用户决定前退出，重启后 Playwright 将线程、历史、Run 与审批请求交给同一个 Gateway TestClient。每次提交校验原 request_id。项目 E2E 模拟登录、会话列表等外围数据，功能开关由脚本提供，模型模拟，SQLite 和审批逻辑真实执行。桥接仅传方法、路径和请求体，省略查询参数，缓冲流式响应，不验证网络时序。不得归档临时目录和服务日志。

[中文实测输出](p10-web-a908bea.txt)按点击顺序记录两次批准、一次全拒绝和最后一次刷新，末尾为同一过程的数据库摘要。第一次与第二次批准之间执行 page.reload()。拒绝后等卡片隐藏，再刷新并等待模型回复 status 出现后统计卡片。两次批准均未写入 C 的决定，拒绝后 C 为 reject，文件始终 0 字节。head 仅比较最新快照与旧中断写入的快照 ID，advanced 不代表暂停已经解除。英文预跑提示和结果相同，外围接口未全部接入，归档以中文复测为准。
