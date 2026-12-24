# DeerFlow 截断后手动续接实验

Linux x86_64，安装 uv、curl、tar，解压到独立目录运行 bash run.sh。首次下载固定版本源码与依赖需要网络，测试使用 httpx.MockTransport，无需密钥。已在已有源码和虚拟环境下运行，未单独测试从空目录安装。

基线 adce4bf83bef86ed0aa902bf9f615c62a2d6f34e。运行器在临时副本中只改长度中间件的一处判断。上游 66 项，新增对照 4 项，新增截断实验 16 项。预期基线 4 项失败，候选 86 项通过。用例名参数依次为工具数量、响应 ID、自动续接、流式。matrix.txt 每行另附第二次请求中的 previous_response_id、input 项数、累计工具执行次数。

真实 LangChain create_agent + DeerFlow 长度中间件 + 内存检查点。模拟服务端返回截断后，用户再发送 Continue。失败表示后续请求沿用被清理的响应 ID，不能推断真实服务端一定报错。未覆盖完整主 Agent 中间件栈。相关既有 PR https://github.com/bytedance/deer-flow/pull/9312
