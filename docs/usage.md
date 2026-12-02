# 使用与演示说明

## 1. 准备环境

安装 Python 3.11 或更新版本、uv、Ollama 和 Edge 或 Chrome。从仓库根目录执行以下命令。启动 Ollama 后确认其监听本机 `11434` 端口。

```powershell
uv sync --locked
ollama pull llama3.2
uv run python -m llm_rag.scripts.build_index
uv run python -m demo.scripts.serve
```

仓库已带 12 页 pytest 文档。已有可用索引时可以跳过建库。缺少语料时，在建库前执行 `uv run python -m llm_rag.scripts.fetch_corpus`。首次建库会获取嵌入模型。若要演示混合检索加重排，提前缓存重排模型。

```powershell
uv run python -c "from llm_rag.retrievers.reranker import default_reranker; default_reranker()"
```

打开浏览器中的 `http://127.0.0.1:8000`。端口冲突时使用 `uv run python -m demo.scripts.serve --port 8010`。在 `/api/health` 可查看索引就绪状态。模型连通性在实际提问时检查。

## 2. 答辩演示顺序

| 场景 | 操作 | 观察点 |
| --- | --- | --- |
| 正常问答 | 点击“查看可用标记”并提交。 | 状态依次进入检索、生成、审核，随后显示 `pytest --markers`。点击行内编号，展开原文、来源和章节。 |
| 同话题缺少答案 | 选“同话题库外”，分别关闭和开启证据门控。 | 打开诊断区，核对实际向量分数、是否提前拦截、审核终态和引用数。 |
| 完全无关问题 | 选“完全无关问题”，开启默认 0.35 阈值并提交。 | 门控拦截时页面显示零引用，诊断中的 `model_calls` 为 0。 |
| 空白与运行异常 | 清空后提交，或在演示环境退出 Ollama，再用关闭门控的库内问题提交。 | 空白在页面拦截。模型不可用时出现错误提示。恢复 Ollama 后重试。 |
| 回归与技术复用 | 打开测试报告和软件设计，展示引用修复、门控及审核测试。 | 对照开源模块与新增 Demo 代码，说明向量相似度和证据支撑的区别。 |

## 3. API 快速检查

```powershell
$body = @{query='Which command lists all available markers in pytest?'} | ConvertTo-Json
Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/ask' -Method Post -ContentType 'application/json' -Body $body
```

## 4. 常见问题

- 索引未就绪。运行建库命令，确认本地嵌入权重已缓存，再重启 Demo。
- Ollama 未连接。确认本机服务已启动且 `ollama list` 包含 `llama3.2`。
- 重排失败。先执行准备阶段的重排模型缓存命令，或切换为混合检索。
- 库内问题被拒答。先查看候选片段是否确实命中；可切换到向量检索，或用目标章节中的完整问题重新查询。审核保守时也可能拒答。
- 问答等待较长。首次调用可能包含模型加载，审核也需要模型推理。诊断区分别显示检索、生成和审核耗时。

[测试报告](history/week4-testing.md)收录本轮验证记录。提交源码时包含锁文件、建库脚本和许可，按需重新生成本地虚拟环境、模型缓存和索引。

## 5. 交互说明

支持 Ctrl+Enter 提交、等待计时、停止等待与复制回答。停止等待后可以重新提问，但已在服务端开始的推理可能继续执行。页面索引状态只说明索引已加载，模型连通性仍在实际提问时检查。
