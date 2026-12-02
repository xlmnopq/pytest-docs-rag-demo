"use strict";

const byId = (id) => document.getElementById(id);
const form = byId("ask-form");
const progress = document.querySelector(".progress");
const steps = Array.from(document.querySelectorAll("[data-stage]"));
const stageText = { retrieving: "正在检索文档…", generating: "正在生成回答…", reviewing: "正在审核证据…" };
const retrieverNames = { hybrid: "混合检索", vector: "向量检索", bm25: "BM25 关键词检索", "hybrid-rerank": "混合检索 + 重排" };
const scoreLabels = { hybrid: "RRF", vector: "向量", bm25: "BM25", "hybrid-rerank": "重排" };
const resultLabels = { answered: "有文档依据", refused: "证据不足，已拒答", gate_rejected: "门控拦截，未调用模型" };
let activeRequest = null;

function notice(message) {
  const element = byId("notice");
  element.textContent = message;
  element.hidden = !message;
}

function clearResult() {
  notice("");
  byId("result").hidden = true;
  byId("copy-status").hidden = true;
  for (const id of ["answer", "citations", "evidence", "metrics", "diagnostics"]) byId(id).replaceChildren();
  for (const details of document.querySelectorAll(".diagnostics, .raw-diagnostics")) details.open = false;
}

function resetProgress() {
  progress.hidden = true;
  byId("waiting-time").textContent = "";
  byId("status").textContent = "等待提问";
  for (const step of steps) {
    step.classList.remove("is-complete");
    step.removeAttribute("aria-current");
  }
}

function setStage(stage) {
  const current = steps.find((step) => step.dataset.stage === stage);
  if (!current) return;
  for (const step of steps) {
    if (step.hasAttribute("aria-current") && step !== current) step.classList.add("is-complete");
    step.removeAttribute("aria-current");
  }
  current.setAttribute("aria-current", "step");
  byId("status").textContent = stageText[stage];
}

function finishProgress(message, completed = false) {
  const current = steps.find((step) => step.hasAttribute("aria-current"));
  if (current) {
    if (completed) current.classList.add("is-complete");
    current.removeAttribute("aria-current");
  }
  byId("status").textContent = message;
}

function textElement(tag, text, className) {
  const element = document.createElement(tag);
  element.textContent = text;
  if (className) element.className = className;
  return element;
}

function renderAnswer(answer, citations) {
  const target = byId("answer");
  const citationList = byId("citations");
  const lookup = new Map();
  citations.forEach((source, index) => {
    const details = document.createElement("details");
    details.id = "source-" + (index + 1);
    const quote = textElement("div", source.text, "quote");
    quote.tabIndex = 0;
    quote.setAttribute("role", "region");
    quote.setAttribute("aria-label", "引用 " + (index + 1) + " 的文档原文");
    details.append(
      textElement("summary", "[" + (index + 1) + "] " + (source.section || source.source || source.id)),
      textElement("p", source.source, "hint"),
      textElement("code", source.id, "chunk-id"),
      quote
    );
    lookup.set(source.id, { details, index });
    citationList.append(details);
  });

  let offset = 0;
  for (const match of answer.matchAll(/\[([^\]]+)\]/g)) {
    const ids = match[1].trim().split(/[,\s]+/);
    if (!ids.every((id) => lookup.has(id))) continue;
    target.append(answer.slice(offset, match.index));
    for (const id of ids) {
      const { details, index } = lookup.get(id);
      const button = textElement("button", "[" + (index + 1) + "]", "cite-button");
      button.type = "button";
      button.setAttribute("aria-controls", details.id);
      button.setAttribute("aria-label", "查看引用 " + (index + 1) + " 原文");
      button.addEventListener("click", () => {
        details.open = true;
        details.querySelector("summary").focus();
      });
      target.append(button);
    }
    offset = match.index + match[0].length;
  }
  target.append(answer.slice(offset));
  if (!citations.length) citationList.append(textElement("p", "本次未产生引用。", "hint"));
}

function renderDiagnostics(diagnostics) {
  const gate = diagnostics.gate_enabled
    ? diagnostics.gate_applied ? "已拦截" : "已放行"
    : "关闭";
  const metrics = {
    "处理时间": (diagnostics.elapsed_ms / 1000).toFixed(1) + " 秒",
    "向量相似度": diagnostics.vector_top1_score.toFixed(4),
    "证据门控": gate + (diagnostics.gate_enabled ? " · 阈值 " + diagnostics.min_score : ""),
    "模型调用": diagnostics.model_calls + " 次"
  };
  for (const [label, value] of Object.entries(metrics)) {
    byId("metrics").append(textElement("dt", label), textElement("dd", value));
  }
  byId("diagnostics").textContent = JSON.stringify(diagnostics, null, 2);
}

function renderResult(data) {
  if (data.status === "error") {
    finishProgress("处理失败");
    byId("waiting-time").textContent = "";
    notice(data.error.message);
    return;
  }

  finishProgress("已完成", true);
  byId("waiting-time").textContent = (data.diagnostics.elapsed_ms / 1000).toFixed(1) + " 秒";
  const label = byId("result-label");
  label.textContent = resultLabels[data.status];
  label.dataset.status = data.status;
  byId("copy-answer").hidden = data.status !== "answered";
  const answer = data.status === "answered" ? data.answer : "现有文档没有提供足够依据来回答这个问题。";
  renderAnswer(answer, data.citations);

  const scoreLabel = scoreLabels[data.diagnostics.retriever];
  const citedIds = new Set(data.citations.map(({ id }) => id));
  byId("evidence-count").textContent = data.evidence.length + " 个片段";
  for (const entry of data.evidence) {
    const item = document.createElement("li");
    item.append(textElement("strong", entry.section || entry.id));
    if (citedIds.has(entry.id)) item.append(textElement("span", "已引用", "used"));
    item.append(
      textElement("p", entry.source + " · " + scoreLabel + " " + entry.score.toFixed(4), "hint"),
      textElement("code", entry.id, "chunk-id"),
      textElement("p", entry.snippet)
    );
    byId("evidence").append(item);
  }
  if (!data.evidence.length) byId("evidence").append(textElement("li", "没有找到候选片段。"));
  renderDiagnostics(data.diagnostics);
  byId("result").hidden = false;
}

async function receive(response) {
  if (!response.ok) {
    renderResult(await response.json());
    return;
  }

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffered = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) throw new Error("Missing final response");
      buffered += value;
      const lines = buffered.split("\n");
      buffered = lines.pop();
      for (const line of lines) {
        if (!line.trim()) continue;
        const event = JSON.parse(line);
        if (event.type === "stage") setStage(event.stage);
        if (event.type === "result") {
          renderResult(event.data);
          return;
        }
      }
    }
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

function syncSettings() {
  const gate = byId("gate").checked;
  const threshold = byId("threshold");
  threshold.disabled = !gate || activeRequest !== null;
  byId("settings-summary").textContent = [
    retrieverNames[byId("retriever").value],
    "Top-K " + (byId("top-k").value || "—"),
    gate ? "门控开启" : "门控关闭"
  ].join(" · ");
}

function setBusy(busy) {
  for (const control of form.elements) {
    if (control.id !== "cancel") control.disabled = busy;
  }
  byId("cancel").hidden = !busy;
  form.setAttribute("aria-busy", String(busy));
  syncSettings();
}

form.addEventListener("input", (event) => {
  if (event.target.id === "query" && event.target.value.trim()) {
    event.target.removeAttribute("aria-invalid");
    notice("");
  }
  syncSettings();
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (activeRequest) return;
  const queryField = byId("query");
  const query = queryField.value.trim();
  if (!query) {
    queryField.setAttribute("aria-invalid", "true");
    byId("status").textContent = "请检查输入";
    notice("请输入问题后再提交。");
    queryField.focus();
    return;
  }

  const gate = byId("gate").checked;
  const threshold = byId("threshold");
  const request = {
    query, retriever: byId("retriever").value, top_k: Number(byId("top-k").value),
    gate, min_score: Number(gate ? threshold.value : threshold.defaultValue)
  };
  clearResult();
  resetProgress();
  progress.hidden = false;
  byId("status").textContent = "正在提交…";
  const controller = new AbortController();
  activeRequest = controller;
  setBusy(true);
  const started = performance.now();
  const timer = setInterval(() => {
    byId("waiting-time").textContent = "已等待 " + Math.floor((performance.now() - started) / 1000) + " 秒";
  }, 1000);

  try {
    const response = await fetch("/api/ask/stream", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request), signal: controller.signal
    });
    await receive(response);
  } catch {
    if (controller.signal.aborted) {
      finishProgress("已停止等待，可以重新提问");
    } else {
      finishProgress("处理失败");
      notice("连接中断。请确认 Demo 仍在运行，然后重试。");
    }
    byId("waiting-time").textContent = "";
  } finally {
    clearInterval(timer);
    activeRequest = null;
    setBusy(false);
    if (controller.signal.aborted) byId("submit").focus();
  }
});

byId("query").addEventListener("keydown", (event) => {
  if (!event.isComposing && event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
    event.preventDefault();
    form.requestSubmit(byId("submit"));
  }
});

for (const button of document.querySelectorAll("[data-query]")) {
  button.addEventListener("click", () => {
    const query = byId("query");
    query.value = button.dataset.query;
    query.removeAttribute("aria-invalid");
    notice("");
    query.focus();
  });
}

byId("cancel").addEventListener("click", () => activeRequest?.abort());
byId("clear").addEventListener("click", () => {
  const query = byId("query");
  query.value = "";
  query.removeAttribute("aria-invalid");
  clearResult();
  resetProgress();
  query.focus();
});

byId("copy-answer").addEventListener("click", async () => {
  const status = byId("copy-status");
  try {
    await navigator.clipboard.writeText(byId("answer").textContent);
    status.textContent = "已复制回答。";
  } catch {
    status.textContent = "复制失败，请选中回答后手动复制。";
  }
  status.hidden = false;
});

async function updateIndexStatus() {
  const status = byId("index-status");
  try {
    const response = await fetch("/api/health", { signal: AbortSignal.timeout(3000) });
    if (!response.ok) throw new Error("Health check failed");
    const data = await response.json();
    status.dataset.state = data.index_ready ? "ready" : "unavailable";
    status.textContent = data.index_ready ? "索引就绪 · " + data.chunk_count + " 个片段" : "文档索引未就绪";
  } catch {
    status.dataset.state = "unavailable";
    status.textContent = "索引状态暂不可用";
  }
}
syncSettings();
updateIndexStatus();

