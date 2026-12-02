"use strict";

const byId = (id) => document.getElementById(id);
const form = byId("ask-form");
const stageText = { retrieving: "正在检索文档…", generating: "正在生成回答…", reviewing: "正在审核证据…" };
const scoreLabels = { hybrid: "RRF", vector: "向量", bm25: "BM25", "hybrid-rerank": "重排" };
const resultLabels = { answered: "有文档依据", refused: "证据不足，已拒答", gate_rejected: "门控拦截，未调用模型" };

function notice(message) {
  const element = byId("notice");
  element.textContent = message;
  element.hidden = !message;
}

function clearResult() {
  notice("");
  byId("result").hidden = true;
  for (const id of ["answer", "citations", "evidence", "diagnostics"]) byId(id).replaceChildren();
  document.querySelector(".diagnostics").open = false;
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
    details.id = `source-${index + 1}`;
    details.append(
      textElement("summary", `[${index + 1}] ${source.id}`),
      textElement("p", `${source.source} · ${source.section}`, "hint"),
      textElement("div", source.text, "quote")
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
      const button = textElement("button", `[${index + 1}]`, "cite-button");
      button.type = "button";
      button.setAttribute("aria-controls", details.id);
      button.setAttribute("aria-label", `查看引用 ${index + 1} 原文`);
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

function renderResult(data) {
  if (data.status === "error") {
    byId("status").textContent = "处理失败";
    notice(data.error.message);
    return;
  }
  byId("status").textContent = "已完成";
  byId("result-label").textContent = resultLabels[data.status];
  const answer = data.status === "answered" ? data.answer : "现有文档没有提供足够依据来回答这个问题。";
  renderAnswer(answer, data.citations);
  const label = scoreLabels[data.diagnostics.retriever];
  for (const entry of data.evidence) {
    const item = document.createElement("li");
    item.append(
      textElement("strong", entry.id),
      textElement("p", `${entry.source} · ${entry.section} · ${label} ${entry.score.toFixed(4)}`, "hint"),
      textElement("p", entry.snippet)
    );
    byId("evidence").append(item);
  }
  if (!data.evidence.length) byId("evidence").append(textElement("li", "没有找到候选片段。"));
  byId("diagnostics").textContent = JSON.stringify(data.diagnostics, null, 2);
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
        if (event.type === "stage") byId("status").textContent = stageText[event.stage];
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

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  clearResult();
  const query = byId("query").value.trim();
  if (!query) {
    byId("status").textContent = "请检查输入";
    notice("请输入问题后再提交。");
    byId("query").focus();
    return;
  }
  const request = {
    query, retriever: byId("retriever").value,
    top_k: Number(byId("top-k").value), gate: byId("gate").checked,
    min_score: Number(byId("threshold").value)
  };
  const controls = Array.from(form.elements);
  for (const control of controls) control.disabled = true;
  form.setAttribute("aria-busy", "true");
  byId("status").textContent = "正在提交…";
  try {
    const response = await fetch("/api/ask/stream", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(request)
    });
    await receive(response);
  } catch {
    byId("status").textContent = "处理失败";
    notice("连接中断。请确认 Demo 仍在运行，然后重试。");
  } finally {
    for (const control of controls) control.disabled = false;
    form.removeAttribute("aria-busy");
  }
});

for (const button of document.querySelectorAll("[data-query]")) {
  button.addEventListener("click", () => {
    byId("query").value = button.dataset.query;
    byId("query").focus();
  });
}

byId("clear").addEventListener("click", () => {
  byId("query").value = "";
  byId("status").textContent = "等待提问";
  clearResult();
  byId("query").focus();
});
