# pytest 文档问答助手

LLM-RAG 第四周提交版本。以 12 页 pytest 官方文档为知识库，通过本地检索和 Ollama 模型完成问答，支持引用原文展开、证据门控、证据不足拒答及异常提示。

默认使用混合检索，Top-K 为 3，门控关闭，门控阈值为 0.35。

## 目录

| 路径 | 内容 |
| --- | --- |
| `demo/` | 网页、FastAPI 接口与问答编排 |
| `llm_rag/` | 检索、模型适配、生成、评分和索引构建 |
| `tests/` | 原有测试及新增 Demo 测试 |
| `data/` | 文档语料、评测数据及片段清单 |
| [文档](文档/README.md) | 需求、设计、测试和使用说明 |
| `reports/` | HTML 验收报告、接口记录与演示截图 |
| `ask.py` | 命令行问答入口 |
| `pyproject.toml`、`uv.lock` | 依赖配置和锁文件 |

## 安装与启动

准备 Python 3.12、uv、Ollama 和现代浏览器。完整解压后，在本 README 所在目录执行命令。首次准备需要联网获取依赖和模型。

```powershell
uv sync --locked --python 3.12
ollama pull llama3.2
uv run python -m llm_rag.scripts.build_index
```

确认 Ollama 已启动并监听 `http://localhost:11434`。建库命令会获取嵌入模型，并使用包内语料生成本地 `.chroma/` 索引；验收时共生成 192 个片段。

如需使用“混合检索 + 重排”，在启动服务前缓存重排模型：

```powershell
uv run python -c "from llm_rag.retrievers import reranker; reranker.default_reranker()"
```

启动服务：

```powershell
uv run python -m demo.scripts.serve
```

浏览器访问 **http://127.0.0.1:8000**。端口冲突时可加 `--port 8010`。服务启动后使用模型库离线模式，所需嵌入和重排模型应在准备阶段缓存完毕。模型权重和本地索引不包含在提交包中。

## 使用

输入问题，选择检索方式后提交。页面显示检索、生成和审核阶段；回答中的引用编号可点击展开来源原文。

| 示例 | 观察内容 |
| --- | --- |
| `Which command lists all available markers in pytest?` | 查询 `pytest --markers` 并核对引用原文 |
| `How to bake a cake?`，开启门控 | 低相似度问题提前拒答，模型调用和公开引用均为 0 |
| pytest 与 unittest 的区别 | 同话题问题可能通过门控，仍需检查文档是否支持回答 |

模型输出可能波动；检索漏召回或审核保守时，库内问题也可能被拒答。具体场景与处理方法见[使用说明](文档/05-使用说明.md)。

## 测试

Demo 自动化测试不需要真实模型或预建索引：

```powershell
uv run pytest tests/demo -q --html=reports/local-demo-tests.html --self-contained-html
```

全量测试需先准备索引并启动 Ollama：

```powershell
uv run pytest --html=reports/local-full-regression.html --self-contained-html
```

随附的第四周验收记录：Demo 测试 18 项通过；全量 250 项中，223 项通过、24 项预期失败、1 项非严格意外通过、2 项失败。两项原有失败分别涉及 `ooc-002` 的严格预期失败标记和 `ooc-004` 的拒答断言。完整结果见[测试报告](文档/04-测试报告.md)。

## 实现入口

从 `demo/app.py` 查看接口，从 `demo/qa.py` 查看门控、引用校验、重试和支持性审核，从 `demo/search.py` 查看检索组织方式。网页交互位于 `demo/web/`，对应的业务测试位于 `tests/demo/test_qa.py`。

## 开源来源

本项目基于 `sbezjak/llm-rag` 开发，小组新增网页交互、接口和 Demo 问答编排。原作者版权信息与 MIT 许可保留在 [LICENSE](LICENSE) 中。
