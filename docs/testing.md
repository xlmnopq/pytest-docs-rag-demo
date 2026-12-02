# 测试说明

## 范围与结果

附带报告分属于首版与后续优化，测试集合不同，不能把一次专项结果解释为完整回归结论。

| 阶段 | 范围 | 记录结果 | 证据 |
| --- | --- | --- | --- |
| 第四周首版 | Demo API | 18 通过 | [原始报告](../reports/history/demo-tests.html) |
| 第四周首版 | 环境冒烟 | 2 通过 | [原始报告](../reports/history/demo-environment-smoke.html) |
| 第四周首版 | 全量 250 项 | 223 通过、24 预期失败、1 非严格意外通过、2 失败 | [原始报告](../reports/history/demo-regression.html) |
| 后续优化 | Demo 20 项与检索 64 项，共 84 项 | 82 通过、2 预期失败；Demo 20 项通过 | [专项报告](../reports/final/demo-ui-refresh-tests.html) |

首版 `ooc-002` 因严格预期失败标记遇到意外通过，计为失败；`ooc-004` 在原生成链路中未满足拒答零引用断言。后续专项的两项预期失败为混合检索 `ret-007` 在 Top-K 5 和 10 下的原有标记。保留失败记录与原断言，便于继续分析。

首版全量 250 项不含后续新增的两项查询复用用例，后续 84 项也不覆盖整个测试套件。结项时保留这些已完成运行的证据，不把不同范围的数字合并成一次运行。

## 重复执行

安装依赖后，Demo 测试使用模拟证据和模型 HTTP 响应，不需要真实模型和索引：

```powershell
uv run pytest tests/demo -q --html=reports/local-demo-tests.html --self-contained-html
```

真实索引和模型准备完毕后运行完整套件：

```powershell
uv run pytest --html=reports/local-full-regression.html --self-contained-html
```

静态检查：

```powershell
uv run ruff check demo llm_rag tests ask.py
uv run ruff format --check demo tests/demo
node --check demo/web/app.js
```

重新运行使用 `local-` 报告名，避免覆盖历史验收证据。模型响应具有波动性，复测可能与历史结果不同，应同时记录代码、语料、模型和参数。

## 场景证据

[首版门控对照](../reports/history/demo-live-cases.json)、[引用重试复测](../reports/history/demo-final-near-miss.json)和[漏召回样本](../reports/history/demo-retrieval-miss.json)保留了真实接口记录。后续[库内问答记录](../reports/final/demo-ui-refresh-answer.json)与[页面截图](images/answer.png)记录交互优化后的行为。

门控只在低于阈值时提前拦截。同话题问题可能放行，后续仍需引用校验和支持性判断。故障页面的受控响应注入与真实连接、超时测试分别说明，不将注入截图作为模型服务稳定性证明。

## 性能与限制

首版浏览器样本约 67.6 秒，后续样本约 5.7 秒，运行负载与缓存条件不同。这些单次记录不能用于计算固定提速比例或 P95。当前仍可能发生检索漏召回、审核误拒答和模型输出波动。

## 2026-12-02 发布复核

本次从独立发布目录运行 Demo 测试，20 项全部通过；全量收集为 252 项。Python 静态检查、Demo Python 格式检查和前端 JavaScript 语法检查通过。接口用例以 HTTP 模拟响应隔离真实模型，并在测试进程中隔离外部代理变量，未修改测试断言。报告保留一条测试客户端弃用提示。

本次未重跑完整的真实模型回归。[本次 Demo 报告](../reports/final/release-demo-tests.html)与第四周首版及后续专项记录分别保存。
