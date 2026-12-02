# pytest 文档问答助手

基于 [sbezjak/llm-rag](https://github.com/sbezjak/llm-rag) 开发的本地文档问答 Demo。知识范围为 12 页 pytest 官方文档，使用 Chroma、BM25 和 Ollama 实现检索、回答、引用追溯与证据不足拒答。

本项目是对开源项目的学习、分析、维护和应用开发。上游提供 RAG 与评测基础，小组新增网页、FastAPI 接口、问答编排与证据审核，并完成交互和检索优化。原作者 Sara Bezjak 的版权与 [MIT 许可](LICENSE)完整保留，贡献范围见[来源与复用说明](docs/upstream.md)。

**阶段状态：本阶段开发与材料整理完成。** 小组成员：柳佳洋、杨晓玉。

## 功能

- 四种检索方式：Vector、BM25、Hybrid 和 Hybrid + Rerank。
- 默认混合检索，Top-K 为 3；可选证据门控，默认关闭，阈值为 0.35。
- 引用编号校验、一次有条件生成重试、原文支持性审核，以及单段上下文的受限漏引补齐。
- 回答中的编号可展开来源、章节和原文；候选证据与公开引用分别展示。
- 检索、生成和审核的实际阶段提示，等待计时、停止等待、回答复制及窄屏布局。
- 证据不足零引用拒答；输入无效、索引缺失、模型不可用和超时采用可辨别的错误提示。
- 同一请求复用混合检索的向量候选，减少重复查询。

## 页面

![回答与引用原文](docs/images/answer.png)

[门控拒答截图](docs/images/gate.png) · [窄屏截图](docs/images/mobile.png)

## 快速运行

准备 Python 3.12、[uv](https://docs.astral.sh/uv/) 和 [Ollama](https://ollama.com/)，克隆本仓库后在根目录执行：

```powershell
git clone https://github.com/xlmnopq/pytest-docs-rag-demo.git
cd pytest-docs-rag-demo
uv sync --locked --python 3.12
ollama pull llama3.2
uv run python -m llm_rag.scripts.build_index
```

确认 Ollama 服务已启动并监听 `http://localhost:11434`。仓库包含原始文档，首次建库会获取嵌入模型并生成本地 `.chroma/` 索引。第四周验收时共生成 192 个片段。

如需使用“混合检索 + 重排”，在启动服务前缓存重排模型：

```powershell
uv run python -c "from llm_rag.retrievers import reranker; reranker.default_reranker()"
```

启动网页：

```powershell
uv run python -m demo.scripts.serve
```

浏览器访问 **http://127.0.0.1:8000**。端口冲突时添加 `--port 8010`。服务启动后，嵌入和重排模型只使用本地缓存。模型权重、虚拟环境与向量数据库不随源码上传。

## 问答链路

```mermaid
flowchart TD
    Q["网页提问与请求校验"] --> R["检索与可选门控"]
    R -->|"证据为空或门控拦截"| F["拒答，公开引用为空"]
    R -->|"放行"| G["生成草稿"]
    G --> V["引用校验、重试与支持性审核"]
    V -->|"通过"| A["回答与可展开原文"]
    V -->|"不合规或缺少支持"| F
```

NDJSON 接口推送业务处理阶段与最终结果，模型的单次生成仍等待完整响应。停止等待会结束浏览器等待，不保证服务端推理同步停止。

## 示例与接口

| 示例 | 观察点 |
| --- | --- |
| `Which command lists all available markers in pytest?` | 返回 `pytest --markers`，展开原文核对 |
| `How to bake a cake?`，开启门控 | 低相关问题提前拒答，模型调用与公开引用均为 0 |
| pytest 与 unittest 的区别 | 同话题问题可能通过门控，仍需判断原文是否包含比较依据 |

| 接口 | 用途 |
| --- | --- |
| `GET /api/health` | 索引状态、片段数与模型配置 |
| `GET /api/meta` | 默认参数和语料范围 |
| `POST /api/ask` | 一次性 JSON 问答 |
| `POST /api/ask/stream` | NDJSON 阶段事件及最终结果 |

## 测试与结果

Demo 测试使用可控证据和模型响应，不要求真实模型或预建索引：

```powershell
uv run pytest tests/demo -q --html=reports/local-demo-tests.html --self-contained-html
uv run ruff check demo llm_rag tests ask.py
uv run ruff format --check demo tests/demo
```

全量测试需要真实索引与 Ollama：

```powershell
uv run pytest --html=reports/local-full-regression.html --self-contained-html
```

随附结果来自不同阶段，分别统计：

| 阶段与范围 | 记录结果 |
| --- | --- |
| 第四周首版 Demo | 18 项通过 |
| 第四周首版全量 250 项 | 223 通过、24 预期失败、1 非严格意外通过、2 失败 |
| 后续 Demo 与检索专项 84 项 | 82 通过、2 预期失败；其中 Demo 20 项全部通过 |
| 2026-12-02 发布复核 | Demo 20 项通过；全量收集 252 项，未重新运行完整模型回归 |

首版全量的两项原有失败分别涉及 `ooc-002` 的严格预期失败标记和 `ooc-004` 的拒答断言。后续专项结果不替代首版全量结果，也不表示结项代码的全量回归全部通过。详见[测试说明](docs/testing.md)与[运行证据](reports/README.md)。

## 文档与代码

| 内容 | 入口 |
| --- | --- |
| 完整项目分析与汇报材料 | [全部报告、PPT、压缩包及源码提交副本](docs/reports/README.md) |
| 项目阶段总结 | [结项总结](docs/project-summary.md) |
| 功能与验收标准 | [需求分析](docs/requirements.md) |
| 架构、引用和错误处理 | [软件设计](docs/architecture.md) |
| 测试策略与实测结果 | [测试计划](docs/test-plan.md)、[测试说明](docs/testing.md) |
| 环境、演示与故障处理 | [使用说明](docs/usage.md) |
| 上游复用与本组新增 | [来源说明](docs/upstream.md) |
| 应用与页面 | `demo/` |
| RAG 基础组件 | `llm_rag/` |
| 自动化测试 | `tests/` |
| 语料和评测集 | `data/` |

## 已知限制

知识范围限于所附 12 页文档。混合检索可能漏召回，支持性审核可能保守拒答，模型对事实支持的判断也可能出错。0.35 是演示与对照使用的阈值，不能替代事实核对。模型输出和耗时可能波动；单次样本计时不代表稳定的延迟指标。首版按本地课程演示设计，尚未验证公网部署和多用户并发能力。
