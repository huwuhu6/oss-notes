# DeerFlow 截断后手动续接实验

Linux x86_64，安装 uv、curl、tar，解压到独立目录运行 bash run.sh。首次下载固定版本源码与依赖需要网络，测试使用 httpx.MockTransport，无需密钥。已在已有源码和虚拟环境下运行，未单独测试从空目录安装。

基线 adce4bf83bef86ed0aa902bf9f615c62a2d6f34e。运行器在临时副本中只改长度中间件的一处判断。上游 66 项，新增对照 4 项，新增截断实验 16 项。预期基线 4 项失败，候选 86 项通过。用例名参数依次为工具数量、响应 ID、自动续接、流式。matrix.txt 每行另附第二次请求中的 previous_response_id、input 项数、累计工具执行次数。

真实 LangChain create_agent + DeerFlow 长度中间件 + 内存检查点。模拟服务端返回截断后，用户再发送 Continue。失败表示后续请求沿用被清理的响应 ID，不能推断真实服务端一定报错。未覆盖完整主 Agent 中间件栈。相关既有 PR https://github.com/bytedance/deer-flow/pull/9312

## 288f311 主 Agent 中间件链

[用例](test_chain.py)复用本目录原有的两组测试，替换图构造入口，调用 build_middlewares（memory_enabled=False）和线程状态规范化，实际 30 个中间件见[输出](chain-288f311.txt)。固定单个计数工具、内存检查点、模拟 Responses HTTP，未经过 Gateway、真实供应商或可选扩展。Linux Python 3.12.16，langchain 1.3.14、langchain-openai 1.2.1、langgraph 1.2.14、openai 2.32.0。

独立检出 288f311ed710fc68ca91f5f7945a3ed4d93c4895，按[环境说明](../../../workspace/environment.md)同步依赖。将本目录复制到独立临时目录，在副本中设置 b 为检出的 backend 绝对路径，运行以下命令。链测试和上游测试须分进程，避免测试中的构图替换影响上游对照。

```bash
export DEER_FLOW_HOME=$PWD/home PYTHONPATH="$PWD:$b/packages/harness:$b/packages/extension-api:$b:$b/tests"; mkdir -p home
mkdir -p candidate
cp -R "$b/packages/harness/deerflow" candidate/
sed -i 's/if interrupted else last.response_metadata/if (interrupted or contains_tool_call) else last.response_metadata/' candidate/deerflow/agents/middlewares/model_length_finish_reason_middleware.py
for x in base fixed; do
  if [ "$x" = fixed ]; then export PYTHONPATH="$PWD/candidate:$PYTHONPATH"; fi
  "$b/.venv/bin/python" -m pytest --noconftest -q -s test_chain.py -k 'not earlier'
  "$b/.venv/bin/python" -m pytest --noconftest -q -s test_chain.py -k earlier
  "$b/.venv/bin/python" -m pytest --noconftest -q "$b/tests/test_model_length_responses.py" "$b/tests/test_model_length_finish_reason_middleware.py"
done
```

RESULT 依次记录工具数、ID、自动续接、流式、实际续接 ID、input 长度、执行次数。PRIOR 记录流式、实际续接 ID、input 长度、是否含原任务、截断提示、追问。预期丢弃工具后不续接该响应，正常调用和纯文本截断保留续接。原版三组分别失败 4、2、0 项，候选均通过。PRIOR 首轮历史直接注入正常 AIMessage，验证前一轮 ID 的选择和载荷，未验证服务端是否仍保存该 ID。
