# 下一题｜审批等待已消费，Worker 尚未挂接

**问题定义**：用户批准后，原等待 Run 已被消费，恢复 Run 还未挂接 Worker 就宕机。图里仍有原审批，用户却无法批准，也不能发新消息。先判断这里是否能安全恢复原选择，不把所有孤儿 Run 统一重试。

## 三组最小对照

| 注入点 | 退出时的 Run | 恢复后先发消息、再批准 |
|---|---|---|
| pause | R1 waiting_for_input | 409 → 200 |
| admit | R1 waiting_for_input，R2 pending | 409 → 200 |
| consume | R1 success，R2 pending | 409 → 409，随后全拒绝 200，追问 200 |

固定基线为 6472fc7ce1ae18e720fa5574d8a477570821ec69。复测结果在 [recheck-6472fc7.jsonl](experiments/recheck-6472fc7.jsonl)。[原始矩阵](experiments/matrix.csv) 和 [首次轨迹](experiments/results.json) 的版本是 64c63b1，见 [实验说明](experiments/README.md)。

在 experiments 子目录用 Linux 和 Python 3.12 执行：

```bash
lab=$(mktemp -d)
git clone https://github.com/bytedance/deer-flow.git "$lab/upstream"
git -C "$lab/upstream" checkout --detach 6472fc7ce1ae18e720fa5574d8a477570821ec69
python3.12 -m venv "$lab/venv"
source "$lab/venv/bin/activate"
python -m pip install -r requirements.txt
python run.py "$lab/upstream" pause admit consume --storage both --jobs 2 > "$lab/next.jsonl"
python verify.py "$lab/next.jsonl"
```

在该子目录用 `python3 verify.py recheck-6472fc7.jsonl` 可直接对照存档。脚本比较的是旧故障特征，修复版跑出差异后应检查新行为，不能一律视为失败。运行结束不代表业务成功，需读 trace 中的 action 和 terminal。探针会主动终止自己的子进程，勿接入实际服务或用户目录。

## 调研顺序和验收条件

1. 在新 main 上对照审批消费操作与任务挂接之间的持久化事实。确认请求身份、审批 ID、执行权、租约和 Run 状态是否足以证明 Worker 绝未开始。探针知道自己在哪儿退出，生产恢复代码未必知道。
2. 区分临时竞争和持续失败。live 只是早到的批准，待 R1 收尾即可成功。early、worker、before、after 分别作为边界，不默认归入同一个补丁。
3. 先讨论能否让“明确未开始”的请求重新获得批准机会、拒绝仍有效；确认不会消费新的暂停、绕过身份校验、重复调度或改变正常并发准入。无法证明副作用时应显式表示执行情况未知，不建议自动重跑。
4. 单独评估 after 的错误提示及可见审批决定变化。未证明审计记录完全丢失，也未证明发生了重复执行。先查现有 Issue、PR 和设计理由，再决定是否另报。
